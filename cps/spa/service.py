# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

"""Business logic helpers for GhoLib SPA: edition grouping, status, refresh, companions."""

from __future__ import annotations

import os
import re as _top_re
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .. import config, logger
from ..kindle_usb.service import (
    build_opf_and_cover_from_candidate,
    fetch_online_metadata_and_cover,
    normalize_key,
    resolve_calibre_binary,
    run_calibredb,
    search_core_title,
    search_metadata_candidates,
)

log = logger.create()


_TRAILING_ARTICLE_RE = _top_re.compile(r",\s*(?:the|a|an)\s*$", _top_re.IGNORECASE)
_TRAILING_QUALIFIER_RE = _top_re.compile(
    r"\s+(?:a\s+novel|a\s+thriller|a\s+memoir|a\s+biography|a\s+mystery|a\s+story|"
    r"complete\s+edition|unabridged\s+edition|illustrated\s+edition|revised\s+edition|"
    r"special\s+edition|anniversary\s+edition|unabridged)\s*$",
    _top_re.IGNORECASE,
)
_LEADING_ARTICLE_RE = _top_re.compile(r"^(?:the|a|an)\s+", _top_re.IGNORECASE)


def canonical_work_title(title: str) -> str:
    """Normalize a book title for edition grouping & duplicate matching.

    Strips subtitles, trailing edition/genre qualifiers (e.g. 'A Novel'),
    and leading/inverted English articles ('The Assassini A Novel' -> 'assassini').
    """
    raw = _TRAILING_ARTICLE_RE.sub("", (title or "").strip())
    core = normalize_key(search_core_title(raw))
    if not core:
        return ""
    stripped = _TRAILING_QUALIFIER_RE.sub("", core).strip()
    if len(stripped) >= 2:
        core = stripped
    no_article = _LEADING_ARTICLE_RE.sub("", core).strip()
    if len(no_article) >= 2:
        core = no_article
    return core


def work_group_key(title: str, authors: list[str] | None = None) -> str:
    """Compute a stable normalized work key for grouping owned editions of the same book."""
    core = canonical_work_title(title or "")
    first_author = ""
    if authors:
        parts = normalize_key(authors[0]).split()
        first_author = parts[-1] if parts else ""
    return f"{core}::{first_author}" if first_author else core


def group_book_editions(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group multiple owned editions (Calibre + Personal/Kindle/Physical/Audiobook) under one work card."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    order: list[str] = []
    for card in cards:
        key = work_group_key(card.get("title", ""), card.get("authors"))
        if key not in groups:
            order.append(key)
        groups[key].append(card)

    merged: list[dict[str, Any]] = []
    for key in order:
        editions = groups[key]
        # Prefer a card with a cover, then Calibre over Personal
        primary = max(
            editions,
            key=lambda c: (1 if c.get("has_cover") else 0, 1 if c.get("source") == "calibre" else 0),
        )
        combined = dict(primary)
        all_formats: list[str] = []
        seen_fmt: set[str] = set()
        for ed in editions:
            for fmt in ed.get("formats") or []:
                if fmt not in seen_fmt:
                    seen_fmt.add(fmt)
                    all_formats.append(fmt)
        combined["formats"] = all_formats
        combined["on_kindle"] = any(bool(ed.get("on_kindle")) for ed in editions)
        combined["edition_count"] = len(editions)
        combined["editions"] = [
            {
                "id": ed["id"],
                "source": ed["source"],
                "media_type": ed["media_type"],
                "formats": ed.get("formats") or [],
                "location": ed.get("location") or "",
            }
            for ed in editions
        ]
        # Preserve highest rating or active status across editions
        ratings = [ed["rating"] for ed in editions if ed.get("rating") is not None]
        if ratings and combined.get("rating") is None:
            combined["rating"] = max(ratings)
        merged.append(combined)
    return merged


def group_movie_editions(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group multiple physical/digital copies of the same movie (e.g. 4K UHD + Blu-ray)."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    order: list[str] = []
    for card in cards:
        key = f"{normalize_key(card.get('title', ''))}::{card.get('release_year') or ''}"
        if key not in groups:
            order.append(key)
        groups[key].append(card)

    merged: list[dict[str, Any]] = []
    for key in order:
        editions = groups[key]
        primary = max(editions, key=lambda c: (1 if c.get("has_poster") else 0, 1 if c.get("media_format") == "4K UHD" else 0))
        combined = dict(primary)
        formats = []
        for ed in editions:
            fmt = ed.get("media_format")
            if fmt and fmt not in formats:
                formats.append(fmt)
        combined["all_formats"] = formats
        combined["edition_count"] = len(editions)
        combined["editions"] = [
            {
                "id": ed["id"],
                "media_format": ed.get("media_format") or "",
                "location": ed.get("location") or "",
            }
            for ed in editions
        ]
        merged.append(combined)
    return merged


def companion_deep_links(*, title: str, kind: str) -> list[dict[str, str]]:
    """Build deep-search links to Plex, Jellyfin, Audiobookshelf, or Grimmory when configured."""
    q = quote((title or "").strip())
    links: list[dict[str, str]] = []
    if kind == "movie":
        plex = os.environ.get("PLEX_URL", "").strip().rstrip("/")
        jellyfin = os.environ.get("JELLYFIN_URL", "").strip().rstrip("/")
        if plex.startswith(("http://", "https://")):
            links.append({"name": "Plex", "url": f"{plex}/web/index.html#!/search?query={q}"})
        if jellyfin.startswith(("http://", "https://")):
            links.append({"name": "Jellyfin", "url": f"{jellyfin}/web/index.html#!/search.html?query={q}"})
    elif kind == "book":
        abs_url = os.environ.get("AUDIOBOOKSHELF_URL", "").strip().rstrip("/")
        grimmory = os.environ.get("GRIMMORY_URL", "").strip().rstrip("/")
        if abs_url.startswith(("http://", "https://")):
            links.append({"name": "Audiobookshelf", "url": f"{abs_url}/search?q={q}"})
        if grimmory.startswith(("http://", "https://")):
            links.append({"name": "Grimmory", "url": f"{grimmory}/?q={q}"})
    return links


def _extract_book_authors_and_asin(book: Any) -> tuple[list[str], str]:
    authors = [a.name.replace("|", ",") for a in (getattr(book, "authors", None) or [])]
    asin = ""
    for ident in getattr(book, "identifiers", None) or []:
        if str(getattr(ident, "type", "")).lower() in ("amazon", "mobi-asin"):
            asin = str(getattr(ident, "val", "") or "").strip().upper()
            break
    return authors, asin


def list_calibre_book_metadata_candidates(
    book: Any,
    *,
    query_override: str = "",
) -> dict[str, Any]:
    """Return ranked online metadata candidates for a Calibre book (Kindle/Amazon prioritized first)."""
    authors, asin = _extract_book_authors_and_asin(book)
    core = search_core_title(book.title or "")
    default_query = f"{core} {authors[0]}".strip() if authors else core
    effective_query = (query_override or "").strip() or default_query
    candidates = search_metadata_candidates(
        title=book.title or "",
        authors=authors,
        asin=asin,
        query_override=(query_override or "").strip(),
    )
    return {
        "query": effective_query,
        "asin": asin,
        "candidates": candidates,
    }


def refresh_calibre_book_metadata(
    book: Any,
    *,
    candidate: dict[str, Any] | None = None,
    library_root: Path | None = None,
    calibredb_path: str | None = None,
) -> dict[str, Any]:
    """Re-fetch online metadata & cover (or apply a chosen candidate) for a Calibre book via calibredb."""
    calibredb_bin = resolve_calibre_binary("calibredb", calibredb_path)
    if not calibredb_bin:
        raise RuntimeError("calibredb binary not found.")

    lib_dir = library_root
    if lib_dir is None:
        raw_path = config.get_book_path()
        lib_dir = Path(raw_path) if raw_path else None
    if not lib_dir or not lib_dir.is_dir():
        raise RuntimeError("Calibre library directory not found.")

    authors, asin = _extract_book_authors_and_asin(book)

    with tempfile.TemporaryDirectory(prefix="gholib-refresh-") as tmpdir:
        if candidate:
            opf_path, cover_path, resolved_title = build_opf_and_cover_from_candidate(
                candidate,
                fallback_title=book.title or "",
                fallback_authors=authors,
                asin=asin,
                dest_dir=Path(tmpdir),
            )
        else:
            opf_path, cover_path, resolved_title = fetch_online_metadata_and_cover(
                title=book.title or "",
                authors=authors,
                asin=asin,
                dest_dir=Path(tmpdir),
            )
        if opf_path is None and cover_path is None:
            return {"updated": False, "has_cover": False, "title": book.title, "message": "No online metadata match found."}

        cmd = [calibredb_bin, "set_metadata", str(book.id)]
        if opf_path is not None:
            cmd.append(str(opf_path))
        if cover_path is not None:
            cmd.extend(["--field", f"cover:{cover_path}"])
        cmd.append(f"--library-path={lib_dir}")
        proc = run_calibredb(cmd, timeout=60, retries=1)
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout or "calibredb set_metadata failed")[:300])

        source_label = ""
        if candidate and candidate.get("source_name"):
            source_label = f" from {candidate['source_name']}"
        return {
            "updated": True,
            "has_cover": cover_path is not None,
            "metadata_enriched": opf_path is not None,
            "title": resolved_title or book.title,
            "message": f"Refreshed metadata{' & cover' if cover_path else ''}{source_label} for '{resolved_title or book.title}'.",
        }


import re as _re

_SPOILER_PATTERNS = _re.compile(
    r"\b("
    r"spoilers?|spoiler\s+alert|ending|final\s+scene|final\s+act|third\s+act|"
    r"plot\s+twist|twist\s+ending|the\s+twist|climax|epilogue|dies\s+at\s+the\s+end|"
    r"gets\s+killed|kills\s+him|kills\s+her|turns\s+out\s+to\s+be|revealed\s+to\s+be|"
    r"in\s+the\s+end|post[- ]credits"
    r")\b",
    _re.IGNORECASE,
)


def classify_review_spoiler(text: str) -> bool:
    """Return True if a review likely contains spoilers based on explicit warnings or ending/twist language."""
    if not text:
        return False
    return bool(_SPOILER_PATTERNS.search(text))


def select_best_community_reviews(
    raw_reviews: list[dict[str, Any]],
    *,
    max_per_bucket: int = 6,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Classify reviews into (spoiler_free, spoilers) and pick the highest-quality entries for each."""

    def _quality_score(r: dict[str, Any]) -> tuple[int, int]:
        content = str(r.get("content") or "").strip()
        length = len(content)
        has_rating = 1 if r.get("rating") is not None else 0
        # Prefer thoughtful mid-length reviews (150..2200 chars) over 1-liners or massive essays
        length_score = 3 if 150 <= length <= 2200 else (2 if 60 <= length < 150 else 1)
        return (has_rating * 2 + length_score, min(length, 1500))

    spoiler_free: list[dict[str, Any]] = []
    spoilers: list[dict[str, Any]] = []
    for r in raw_reviews:
        content = str(r.get("content") or "").strip()
        if len(content) < 25:
            continue
        item = dict(r)
        is_sp = bool(item.get("is_spoiler")) or classify_review_spoiler(content)
        item["is_spoiler"] = is_sp
        if is_sp:
            spoilers.append(item)
        else:
            spoiler_free.append(item)

    spoiler_free.sort(key=_quality_score, reverse=True)
    spoilers.sort(key=_quality_score, reverse=True)
    return spoiler_free[:max_per_bucket], spoilers[:max_per_bucket]


_COUNTRY_NAMES: dict[str, str] = {
    "US": "United States", "GB": "United Kingdom", "CA": "Canada", "DE": "Germany", "FR": "France",
    "JP": "Japan", "KR": "South Korea", "AU": "Australia", "NZ": "New Zealand", "NL": "Netherlands",
    "ES": "Spain", "IT": "Italy", "BR": "Brazil", "MX": "Mexico", "IN": "India", "SG": "Singapore",
    "SE": "Sweden", "NO": "Norway", "DK": "Denmark", "FI": "Finland", "CH": "Switzerland", "AT": "Austria",
    "BE": "Belgium", "IE": "Ireland", "PL": "Poland", "PT": "Portugal", "CZ": "Czechia", "HU": "Hungary",
    "RO": "Romania", "GR": "Greece", "TR": "Turkey", "ZA": "South Africa", "AR": "Argentina", "CL": "Chile",
    "CO": "Colombia", "HK": "Hong Kong", "TW": "Taiwan", "TH": "Thailand", "PH": "Philippines",
    "MY": "Malaysia", "ID": "Indonesia", "IL": "Israel", "AE": "UAE", "SA": "Saudi Arabia", "UA": "Ukraine",
}
_PRIORITY_REGIONS = ("GB", "CA", "DE", "FR", "JP", "KR", "AU", "NL", "ES", "IT", "CH", "SE", "BR", "MX", "IN", "SG", "IE")
_NETFLIX_PROVIDER_IDS = frozenset({8, 175, 1796})
_HBO_PROVIDER_IDS = frozenset({31, 384, 425, 616, 1825, 1899})
_PRIME_PROVIDER_IDS = frozenset({9, 10, 119, 613, 2100})


def _match_streaming_service(provider_id: Any, provider_name: str) -> str | None:
    """Map a TMDB/JustWatch provider to canonical service id ('netflix' | 'hbo' | 'prime') if matched."""
    low = (provider_name or "").strip().lower()
    if provider_id in _NETFLIX_PROVIDER_IDS or "netflix" in low:
        return "netflix"
    if (
        provider_id in _HBO_PROVIDER_IDS
        or "hbo" in low
        or low == "max"
        or low.startswith("max ")
        or " max" in low and "cinemax" not in low
    ):
        return "hbo"
    if provider_id in _PRIME_PROVIDER_IDS or "amazon prime" in low or "prime video" in low:
        return "prime"
    return None


def country_code_to_flag(code: str) -> str:
    c = (code or "").strip().upper()
    if len(c) != 2 or not c.isalpha():
        return ""
    return chr(0x1F1E6 + ord(c[0]) - ord("A")) + chr(0x1F1E6 + ord(c[1]) - ord("A"))


def summarize_global_streaming(
    raw_providers: dict[str, Any],
    *,
    title: str = "",
    home_region: str = "US",
) -> dict[str, Any]:
    """Summarize TMDB/JustWatch global watch providers for Netflix, HBO/Max, Amazon Prime & all services."""
    home = (home_region or "US").strip().upper() or "US"
    home_flatrate: list[str] = []
    all_countries: list[dict[str, Any]] = []

    svc_meta = (
        ("netflix", "Netflix"),
        ("hbo", "HBO / Max"),
        ("prime", "Amazon Prime"),
    )
    svc_in_home: dict[str, bool] = {sid: False for sid, _ in svc_meta}
    svc_non_home: dict[str, list[dict[str, Any]]] = {sid: [] for sid, _ in svc_meta}
    svc_all: dict[str, list[dict[str, Any]]] = {sid: [] for sid, _ in svc_meta}

    for code_raw, entry in (raw_providers or {}).items():
        if not isinstance(entry, dict):
            continue
        code = str(code_raw).strip().upper()
        flatrate = entry.get("flatrate") or []
        if not isinstance(flatrate, list):
            flatrate = []
        provider_names: list[str] = []
        matched_services: list[str] = []
        for prov in flatrate:
            if not isinstance(prov, dict):
                continue
            pname = str(prov.get("provider_name") or "").strip()
            pid = prov.get("provider_id")
            if pname and pname not in provider_names:
                provider_names.append(pname)
            sid = _match_streaming_service(pid, pname)
            if sid and sid not in matched_services:
                matched_services.append(sid)

        info = {
            "code": code,
            "name": _COUNTRY_NAMES.get(code, code),
            "flag": country_code_to_flag(code),
            "link": str(entry.get("link") or ""),
            "providers": provider_names,
            "services": matched_services,
            "has_netflix": "netflix" in matched_services,
            "has_hbo": "hbo" in matched_services,
            "has_prime": "prime" in matched_services,
        }
        if provider_names:
            all_countries.append(info)
        if code == home:
            home_flatrate = provider_names
            for sid in matched_services:
                svc_in_home[sid] = True
                svc_all[sid].append(info)
        else:
            for sid in matched_services:
                svc_non_home[sid].append(info)
                svc_all[sid].append(info)

    priority_index = {c: idx for idx, c in enumerate(_PRIORITY_REGIONS)}
    for sid, _ in svc_meta:
        svc_non_home[sid].sort(key=lambda c: (priority_index.get(c["code"], 999), c["name"]))
        svc_all[sid].sort(key=lambda c: (0 if c["code"] == home else 1, priority_index.get(c["code"], 999), c["name"]))
    all_countries.sort(key=lambda c: (0 if c["code"] == home else 1, priority_index.get(c["code"], 999), c["name"]))

    services_summary = {
        sid: {
            "id": sid,
            "label": label,
            "in_home": svc_in_home[sid],
            "non_home_countries": svc_non_home[sid],
            "all_countries": svc_all[sid],
            "total_countries": len(svc_all[sid]),
        }
        for sid, label in svc_meta
    }

    q = quote((title or "").strip())
    external_trackers = [
        {"name": "JustWatch", "url": f"https://www.justwatch.com/us/search?q={q}" if q else "https://www.justwatch.com/"},
        {"name": "uNoGS", "url": f"https://unogs.com/search/{q}" if q else "https://unogs.com/"},
        {"name": "Flixtrackr", "url": f"https://flixtrackr.com/?s={q}" if q else "https://flixtrackr.com/"},
        {"name": "AroundTheStream", "url": f"https://aroundthestream.com/search?q={q}" if q else "https://aroundthestream.com/"},
    ]

    return {
        "home_region": home,
        "home_region_name": _COUNTRY_NAMES.get(home, home),
        "home_providers": home_flatrate,
        "services": services_summary,
        "netflix_in_home": svc_in_home["netflix"],
        "netflix_non_home_countries": svc_non_home["netflix"],
        "netflix_total_countries": len(svc_all["netflix"]),
        "all_countries": all_countries,
        "external_trackers": external_trackers,
    }


def read_calibre_custom_pages(library_root: Path | str | None) -> dict[int, int]:
    """Read Calibre's custom `#pages` / `#page_count` column (from Count Pages plugin) if present."""
    if not library_root:
        return {}
    meta_db = Path(library_root) / "metadata.db"
    if not meta_db.is_file():
        return {}
    import sqlite3

    try:
        conn = sqlite3.connect(f"file:{meta_db}?mode=ro", uri=True, timeout=3.0)
        try:
            col = conn.execute(
                "SELECT id FROM custom_columns WHERE lower(label) IN ('pages', 'page_count', 'pagecount') LIMIT 1"
            ).fetchone()
            if not col:
                return {}
            col_id = int(col[0])
            rows = conn.execute(f"SELECT book, value FROM custom_column_{col_id} WHERE value IS NOT NULL").fetchall()
            out: dict[int, int] = {}
            for bid, val in rows:
                try:
                    n = int(round(float(val)))
                    if n > 0:
                        out[int(bid)] = n
                except (TypeError, ValueError):
                    continue
            return out
        finally:
            conn.close()
    except Exception:
        return {}


def estimate_pages_from_ebook_file(file_path: Path, algorithm: str = "apnx") -> tuple[int | None, str]:
    """Estimate page count locally from EPUB, CBZ, PDF, or TXT (inspired by Calibre Count Pages plugin).

    Supported EPUB algorithms:
    - 'apnx' (default): ~275 words/page (Kindle APNX / paperback standard)
    - 'ade': Adobe Digital Editions (ceil(compressed_size / 1024) per XHTML document)
    """
    if not file_path or not file_path.is_file():
        return None, ""
    ext = file_path.suffix.lstrip(".").lower()
    algo = (algorithm or "apnx").strip().lower()
    try:
        if ext == "epub":
            import math
            import zipfile

            with zipfile.ZipFile(file_path, "r") as zf:
                if algo == "ade":
                    ade_pages = 0
                    for info in zf.infolist():
                        low = info.filename.lower()
                        if low.endswith((".xhtml", ".html", ".htm")) and info.compress_size > 0:
                            ade_pages += max(1, math.ceil(info.compress_size / 1024.0))
                    if ade_pages > 0:
                        return ade_pages, "ade"
                words = 0
                for name in zf.namelist():
                    low = name.lower()
                    if low.endswith((".xhtml", ".html", ".htm")):
                        raw = zf.read(name).decode("utf-8", errors="ignore")
                        text = _re.sub(r"<[^>]+>", " ", raw)
                        words += len(text.split())
                if words > 50:
                    return max(1, int(round(words / 275.0))), "epub"
        elif ext == "cbz":
            import zipfile

            with zipfile.ZipFile(file_path, "r") as zf:
                imgs = [
                    n for n in zf.namelist()
                    if not n.endswith("/") and n.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".gif"))
                ]
            if imgs:
                return len(imgs), "cbz"
        elif ext == "pdf":
            raw = file_path.read_bytes()
            pages = len(_re.findall(rb"/Type\s*/Page\b", raw))
            if pages > 0:
                return pages, "pdf"
        elif ext == "txt":
            text = file_path.read_text(encoding="utf-8", errors="ignore")
            words = len(text.split())
            if words > 50:
                return max(1, int(round(words / 275.0))), "txt"
    except Exception:
        pass
    return None, ""


def _google_books_volume_info(title: str, authors: list[str] | None = None, isbn: str = "") -> dict[str, Any]:
    """Fetch top matching Google Books volumeInfo (free, no API key needed for basic queries)."""
    import requests as _requests

    core = search_core_title(title or "")
    first_author = (authors[0].strip() if authors else "")
    clean_isbn = _re.sub(r"[^0-9Xx]", "", isbn or "")
    if not core and not clean_isbn:
        return {}
    q = f"isbn:{clean_isbn}" if clean_isbn else (f'intitle:"{core}" inauthor:"{first_author}"' if first_author else f'intitle:"{core}"')
    try:
        resp = _requests.get(
            "https://www.googleapis.com/books/v1/volumes",
            params={"q": q, "maxResults": 3},
            headers={"User-Agent": "GhoLib/1.0"},
            timeout=6,
        )
        if resp.status_code == 200:
            items = resp.json().get("items") or []
            for item in items:
                vi = item.get("volumeInfo")
                if isinstance(vi, dict) and (vi.get("pageCount") or vi.get("averageRating")):
                    return vi
            if items and isinstance(items[0].get("volumeInfo"), dict):
                return items[0]["volumeInfo"]
    except Exception:
        pass
    return {}


def fetch_online_page_count(title: str, authors: list[str] | None = None, isbn: str = "") -> tuple[int | None, str]:
    """Look up page count from Google Books & Open Library (works great for KFX & physical books)."""
    import requests as _requests

    core = search_core_title(title or "")
    first_author = (authors[0].strip() if authors else "")
    if not core and not isbn:
        return None, ""

    # 1. Google Books (high coverage for both ebooks and physical editions)
    vi = _google_books_volume_info(title, authors, isbn)
    gb_pages = vi.get("pageCount")
    if isinstance(gb_pages, (int, float)) and 10 <= int(gb_pages) <= 5000:
        return int(gb_pages), "google_books"

    # 2. Open Library median page count fallback
    try:
        params: dict[str, Any] = {"fields": "title,number_of_pages_median", "limit": 5}
        if isbn:
            params["isbn"] = _re.sub(r"[^0-9Xx]", "", isbn)
        else:
            params["title"] = core
            if first_author:
                params["author"] = first_author
        resp = _requests.get(
            "https://openlibrary.org/search.json",
            params=params,
            headers={"User-Agent": "GhoLib/1.0"},
            timeout=6,
        )
        if resp.status_code == 200:
            docs = resp.json().get("docs") or []
            for doc in docs:
                med = doc.get("number_of_pages_median")
                if isinstance(med, (int, float)) and 10 <= int(med) <= 5000:
                    return int(med), "openlibrary"
    except Exception:
        pass
    return None, ""


def fetch_online_book_rating(
    title: str,
    authors: list[str] | None = None,
    isbn: str = "",
) -> tuple[float | None, int | None, str]:
    """Look up community book rating (0.5..5.0) & vote count from Open Library & Google Books."""
    import requests as _requests

    core = search_core_title(title or "")
    first_author = (authors[0].strip() if authors else "")
    if not core and not isbn:
        return None, None, ""

    # 1. Open Library (includes community ratings_average + ratings_count)
    try:
        params: dict[str, Any] = {"fields": "title,ratings_average,ratings_count", "limit": 5}
        if isbn:
            params["isbn"] = _re.sub(r"[^0-9Xx]", "", isbn)
        else:
            params["title"] = core
            if first_author:
                params["author"] = first_author
        resp = _requests.get(
            "https://openlibrary.org/search.json",
            params=params,
            headers={"User-Agent": "GhoLib/1.0"},
            timeout=6,
        )
        if resp.status_code == 200:
            docs = resp.json().get("docs") or []
            for doc in docs:
                avg = doc.get("ratings_average")
                cnt = doc.get("ratings_count")
                if isinstance(avg, (int, float)) and 0.5 <= float(avg) <= 5.0:
                    return round(float(avg), 1), (int(cnt) if isinstance(cnt, (int, float)) and cnt > 0 else None), "openlibrary"
    except Exception:
        pass

    # 2. Google Books fallback (averageRating + ratingsCount)
    vi = _google_books_volume_info(title, authors, isbn)
    gb_avg = vi.get("averageRating")
    gb_cnt = vi.get("ratingsCount")
    if isinstance(gb_avg, (int, float)) and 0.5 <= float(gb_avg) <= 5.0:
        return round(float(gb_avg), 1), (int(gb_cnt) if isinstance(gb_cnt, (int, float)) and gb_cnt > 0 else None), "google_books"

    return None, None, ""


# ---------------------------------------------------------------------------
# Calibre Plugins: Find Duplicates, Extract ISBN, Quality Check
# ---------------------------------------------------------------------------


def _normalize_isbn(raw: str) -> str:
    """Return canonical uppercase digits/X for ISBN-10 or ISBN-13, or '' if invalid."""
    cleaned = _re.sub(r"[^0-9Xx]", "", (raw or "")).upper()
    if len(cleaned) == 13 and cleaned.isdigit():
        total = sum(int(ch) * (1 if idx % 2 == 0 else 3) for idx, ch in enumerate(cleaned[:12]))
        check = (10 - (total % 10)) % 10
        if check == int(cleaned[12]):
            return cleaned
    elif len(cleaned) == 10 and cleaned[:9].isdigit() and (cleaned[9].isdigit() or cleaned[9] == "X"):
        total = sum(int(ch) * (10 - idx) for idx, ch in enumerate(cleaned[:9]))
        last = 10 if cleaned[9] == "X" else int(cleaned[9])
        if (total + last) % 11 == 0:
            return cleaned
    return ""


def _isbn10_to_13(isbn10: str) -> str:
    if len(isbn10) != 10:
        return isbn10
    core = "978" + isbn10[:9]
    total = sum(int(ch) * (1 if idx % 2 == 0 else 3) for idx, ch in enumerate(core))
    check = (10 - (total % 10)) % 10
    return core + str(check)


def _canonical_isbn13(raw: str) -> str:
    norm = _normalize_isbn(raw)
    if len(norm) == 10:
        return _isbn10_to_13(norm)
    return norm


def find_duplicate_books(records: list[dict[str, Any]], *, mode: str = "all") -> list[dict[str, Any]]:
    """Find duplicate books across Calibre & Personal libraries (inspired by kiwidude68 Find Duplicates).

    Modes:
    - 'all': ISBN matches + exact normalized title/author + fuzzy title matches
    - 'isbn': ISBN-13/ISBN-10 matches only
    - 'title': Title/author exact & fuzzy matches only
    """
    from difflib import SequenceMatcher

    mode = (mode or "all").strip().lower()
    groups: list[dict[str, Any]] = []
    seen_group_sigs: set[tuple[tuple[str, int], ...]] = set()

    def _add_group(reason: str, match_key: str, confidence: str, items: list[dict[str, Any]]):
        if len(items) < 2:
            return
        sig = tuple(sorted((str(it["source"]), int(it["id"])) for it in items))
        if sig in seen_group_sigs:
            return
        seen_group_sigs.add(sig)
        groups.append(
            {
                "id": f"{reason}-{len(groups) + 1}",
                "reason": reason,
                "match_key": match_key,
                "confidence": confidence,
                "items": items,
            }
        )

    # 1. Exact ISBN-13 matches
    if mode in ("all", "isbn"):
        by_isbn: dict[str, list[dict[str, Any]]] = {}
        for rec in records:
            c_isbn = _canonical_isbn13(str(rec.get("isbn") or ""))
            if c_isbn:
                by_isbn.setdefault(c_isbn, []).append(rec)
        for c_isbn, items in by_isbn.items():
            if len(items) >= 2:
                _add_group("isbn", f"ISBN {c_isbn}", "high", items)

    # 2. Exact normalized work key (title + first author)
    if mode in ("all", "title"):
        by_work: dict[str, list[dict[str, Any]]] = {}
        for rec in records:
            key = work_group_key(str(rec.get("title") or ""), list(rec.get("authors") or []))
            if key and key != "|":
                by_work.setdefault(key, []).append(rec)
        for key, items in by_work.items():
            if len(items) >= 2:
                title_label = items[0].get("title") or "Untitled"
                author_label = (items[0].get("authors") or [""])[0]
                label = f"{title_label} — {author_label}" if author_label else title_label
                _add_group("exact_title_author", label, "high", items)

        # 3. Fuzzy title matches (same first author or very high title similarity >= 0.88)
        norm_entries = []
        for rec in records:
            t_norm = canonical_work_title(str(rec.get("title") or ""))
            a_norm = normalize_key((rec.get("authors") or [""])[0]) if rec.get("authors") else ""
            if len(t_norm) >= 5:
                norm_entries.append((rec, t_norm, a_norm))

        used_fuzzy: set[tuple[str, int]] = set()
        for i in range(len(norm_entries)):
            rec_a, ta, aa = norm_entries[i]
            id_a = (str(rec_a["source"]), int(rec_a["id"]))
            if id_a in used_fuzzy:
                continue
            cluster = [rec_a]
            for j in range(i + 1, len(norm_entries)):
                rec_b, tb, ab = norm_entries[j]
                id_b = (str(rec_b["source"]), int(rec_b["id"]))
                if id_b in used_fuzzy:
                    continue
                if ta == tb and aa == ab:
                    continue  # Already caught by exact_title_author
                ratio = SequenceMatcher(None, ta, tb).ratio()
                same_author = bool(aa and ab and (aa == ab or SequenceMatcher(None, aa, ab).ratio() >= 0.85))
                if (same_author and ratio >= 0.82) or ratio >= 0.92:
                    cluster.append(rec_b)
            if len(cluster) >= 2:
                for c in cluster:
                    used_fuzzy.add((str(c["source"]), int(c["id"])))
                _add_group("fuzzy_title", f"Similar to “{rec_a.get('title') or 'Untitled'}”", "medium", cluster)

    return groups


_ISBN_CANDIDATE_RE = _re.compile(
    r"(?:ISBN(?:-1[03])?[:\s]*)?(97[89][-\s]?(?:\d[-\s]?){9}\d|\b(?:\d[-\s]?){9}[\dXx]\b)"
)


def _find_valid_isbns_in_text(text: str) -> list[str]:
    """Extract check-digit-validated ISBNs from raw text, preferring ISBN-13."""
    if not text:
        return []
    found_13: list[str] = []
    found_10: list[str] = []
    for match in _ISBN_CANDIDATE_RE.finditer(text):
        raw = match.group(1) or match.group(0)
        norm = _normalize_isbn(raw)
        if not norm:
            continue
        if len(norm) == 13 and norm not in found_13:
            found_13.append(norm)
        elif len(norm) == 10 and norm not in found_10:
            found_10.append(norm)
    out = list(found_13)
    for i10 in found_10:
        c13 = _isbn10_to_13(i10)
        if c13 not in out:
            out.append(c13)
    return out


def extract_isbn_from_ebook_file(file_path: Path) -> tuple[str, str]:
    """Scan an EPUB, PDF, or TXT ebook for a valid ISBN-13 (inspired by kiwidude68 Extract ISBN plugin)."""
    if not file_path or not file_path.is_file():
        return "", ""
    ext = file_path.suffix.lstrip(".").lower()
    try:
        if ext == "epub":
            import zipfile

            with zipfile.ZipFile(file_path, "r") as zf:
                names = zf.namelist()
                # 1. Check OPF metadata first (most reliable)
                for name in names:
                    if name.lower().endswith(".opf"):
                        text = zf.read(name).decode("utf-8", errors="ignore")
                        isbns = _find_valid_isbns_in_text(text)
                        if isbns:
                            return isbns[0], "epub_opf"
                # 2. Check frontmatter & backmatter XHTML files (copyright page is usually in first 5 or last 2)
                html_files = [n for n in names if n.lower().endswith((".xhtml", ".html", ".htm"))]
                scan_order = html_files[:6] + html_files[-2:]
                seen_files: set[str] = set()
                for name in scan_order:
                    if name in seen_files:
                        continue
                    seen_files.add(name)
                    raw = zf.read(name).decode("utf-8", errors="ignore")
                    plain = _re.sub(r"<[^>]+>", " ", raw)
                    isbns = _find_valid_isbns_in_text(plain)
                    if isbns:
                        return isbns[0], "epub_text"
        elif ext == "pdf":
            raw_bytes = file_path.read_bytes()
            # Scan first 256KB and last 64KB of PDF stream for ASCII ISBN strings
            snippet = (raw_bytes[:262144] + b"\n" + raw_bytes[-65536:]).decode("latin-1", errors="ignore")
            isbns = _find_valid_isbns_in_text(snippet)
            if isbns:
                return isbns[0], "pdf"
        elif ext == "txt":
            text = file_path.read_text(encoding="utf-8", errors="ignore")
            snippet = text[:65536] + "\n" + text[-16384:]
            isbns = _find_valid_isbns_in_text(snippet)
            if isbns:
                return isbns[0], "txt"
    except Exception:
        pass
    return "", ""


def fetch_online_isbn(title: str, authors: list[str] | None = None) -> tuple[str, str]:
    """Look up canonical ISBN-13 from Google Books or Open Library for books without local text."""
    vi = _google_books_volume_info(title, authors, "")
    for ident in vi.get("industryIdentifiers") or []:
        if isinstance(ident, dict):
            c13 = _canonical_isbn13(str(ident.get("identifier") or ""))
            if c13:
                return c13, "google_books"
    import requests as _requests

    core = search_core_title(title or "")
    first_author = (authors[0].strip() if authors else "")
    if not core:
        return "", ""
    try:
        params: dict[str, Any] = {"title": core, "fields": "isbn", "limit": 3}
        if first_author:
            params["author"] = first_author
        resp = _requests.get(
            "https://openlibrary.org/search.json",
            params=params,
            headers={"User-Agent": "GhoLib/1.0"},
            timeout=6,
        )
        if resp.status_code == 200:
            for doc in resp.json().get("docs") or []:
                for raw_isbn in doc.get("isbn") or []:
                    c13 = _canonical_isbn13(str(raw_isbn))
                    if c13:
                        return c13, "openlibrary"
    except Exception:
        pass
    return "", ""


def run_quality_check(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Audit library books for metadata & file quality issues (inspired by kiwidude68 Quality Check)."""
    categories: dict[str, list[dict[str, Any]]] = {
        "missing_cover": [],
        "missing_author": [],
        "missing_isbn": [],
        "missing_description": [],
        "missing_pages": [],
        "missing_rating": [],
        "missing_file": [],
    }
    total_checks = 0
    passed_checks = 0

    for rec in records:
        item = {
            "id": rec["id"],
            "source": rec["source"],
            "title": rec.get("title") or "Untitled",
            "authors": rec.get("authors") or [],
            "formats": rec.get("formats") or [],
            "cover_url": rec.get("cover_url"),
        }
        authors = [a.strip() for a in (rec.get("authors") or []) if a and a.strip() and a.strip().lower() != "unknown"]
        checks = [
            ("missing_cover", bool(rec.get("has_cover"))),
            ("missing_author", bool(authors)),
            ("missing_isbn", bool((rec.get("isbn") or "").strip())),
            ("missing_description", bool((rec.get("description") or "").strip())),
            ("missing_pages", bool(rec.get("page_count"))),
            ("missing_rating", rec.get("rating") is not None),
        ]
        if rec.get("source") == "calibre":
            checks.append(("missing_file", bool(rec.get("file_ok", True))))

        for key, ok in checks:
            total_checks += 1
            if ok:
                passed_checks += 1
            else:
                categories[key].append(item)

    health_score = int(round((passed_checks / total_checks) * 100)) if total_checks else 100
    return {
        "total_books": len(records),
        "health_score": health_score,
        "counts": {k: len(v) for k, v in categories.items()},
        "issues": categories,
    }


_GENERIC_OL_SUBJECTS = frozenset(
    {
        "in library",
        "accessible book",
        "protected daisy",
        "lending library",
        "overdrive",
        "open library staff picks",
        "reading level-grade 11",
        "reading level-grade 12",
        "large type books",
        "new york times bestseller",
        "nyt:combined-print-and-e-book-fiction",
        "fiction",
        "nonfiction",
        "general",
    }
)


def fetch_book_recommendations(
    title: str,
    authors: list[str] | None = None,
    isbn: str = "",
    *,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Fetch accredited book recommendations via Open Library Subjects & Author catalog (no random guesses)."""
    import requests as _requests

    core = search_core_title(title or "")
    first_author = (authors[0].strip() if authors else "")
    if not core and not isbn:
        return []

    norm_self = normalize_key(core)
    out: list[dict[str, Any]] = []
    seen_titles: set[str] = {norm_self}
    subjects: list[str] = []

    # 1. Look up the book on Open Library to get its accredited subject tags
    try:
        params: dict[str, Any] = {"fields": "key,title,subject,author_name", "limit": 3}
        if isbn:
            params["isbn"] = _re.sub(r"[^0-9Xx]", "", isbn)
        else:
            params["title"] = core
            if first_author:
                params["author"] = first_author
        resp = _requests.get(
            "https://openlibrary.org/search.json",
            params=params,
            headers={"User-Agent": "GhoLib/1.0"},
            timeout=6,
        )
        if resp.status_code == 200:
            for doc in resp.json().get("docs") or []:
                for raw_s in doc.get("subject") or []:
                    s = str(raw_s or "").strip()
                    low = s.lower()
                    if (
                        len(s) >= 4
                        and len(s) <= 45
                        and low not in _GENERIC_OL_SUBJECTS
                        and ":" not in s
                        and not any(ch.isdigit() for ch in s)
                        and s not in subjects
                    ):
                        subjects.append(s)
                if subjects:
                    break
    except Exception:
        pass

    # 2. Fetch top works from the book's primary accredited Open Library subject
    for subj in subjects[:2]:
        if len(out) >= limit:
            break
        slug = _re.sub(r"[^a-z0-9]+", "_", subj.lower()).strip("_")
        if not slug:
            continue
        try:
            sresp = _requests.get(
                f"https://openlibrary.org/subjects/{slug}.json",
                params={"limit": 16},
                headers={"User-Agent": "GhoLib/1.0"},
                timeout=6,
            )
            if sresp.status_code != 200:
                continue
            for work in sresp.json().get("works") or []:
                wtitle = str(work.get("title") or "").strip()
                wnorm = normalize_key(search_core_title(wtitle))
                if not wtitle or not wnorm or wnorm in seen_titles:
                    continue
                seen_titles.add(wnorm)
                wauthors = [
                    str(a.get("name") or "").strip()
                    for a in (work.get("authors") or [])
                    if isinstance(a, dict) and a.get("name")
                ]
                cover_id = work.get("cover_id")
                cover_url = f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg" if cover_id else ""
                wkey = str(work.get("key") or "")
                year = str(work.get("first_publish_year") or "")
                out.append(
                    {
                        "title": wtitle,
                        "authors": wauthors,
                        "year": year,
                        "release_date": year,
                        "overview": "",
                        "poster_url": cover_url,
                        "rating": None,
                        "source": "Open Library",
                        "reason": f"Subject: {subj}",
                        "url": f"https://openlibrary.org{wkey}" if wkey.startswith("/") else "",
                    }
                )
                if len(out) >= limit:
                    break
        except Exception:
            continue

    # 3. Supplement with same-author works from Open Library if needed
    if len(out) < 5 and first_author:
        try:
            aresp = _requests.get(
                "https://openlibrary.org/search.json",
                params={"author": first_author, "fields": "key,title,author_name,first_publish_year,cover_i,ratings_average", "limit": 10},
                headers={"User-Agent": "GhoLib/1.0"},
                timeout=6,
            )
            if aresp.status_code == 200:
                for doc in aresp.json().get("docs") or []:
                    wtitle = str(doc.get("title") or "").strip()
                    wnorm = normalize_key(search_core_title(wtitle))
                    if not wtitle or not wnorm or wnorm in seen_titles:
                        continue
                    seen_titles.add(wnorm)
                    cover_i = doc.get("cover_i")
                    cover_url = f"https://covers.openlibrary.org/b/id/{cover_i}-M.jpg" if cover_i else ""
                    wkey = str(doc.get("key") or "")
                    year = str(doc.get("first_publish_year") or "")
                    avg = doc.get("ratings_average")
                    out.append(
                        {
                            "title": wtitle,
                            "authors": list(doc.get("author_name") or [first_author]),
                            "year": year,
                            "release_date": year,
                            "overview": "",
                            "poster_url": cover_url,
                            "rating": round(float(avg), 1) if isinstance(avg, (int, float)) and 0.5 <= float(avg) <= 5.0 else None,
                            "source": "Open Library",
                            "reason": f"More by {first_author}",
                            "url": f"https://openlibrary.org{wkey}" if wkey.startswith("/") else "",
                        }
                    )
                    if len(out) >= limit:
                        break
        except Exception:
            pass

    return out[:limit]


# ---------------------------------------------------------------------------
# One-Click Encrypted Library Backup & Export (ZIP + AES-256-GCM)
# ---------------------------------------------------------------------------

_BACKUP_MAGIC = b"GHOLIB1\x00"


def build_library_backup_zip(snapshot: dict[str, Any]) -> bytes:
    """Serialize a full GhoLib library snapshot into a compressed ZIP archive."""
    import io
    import json
    import zipfile
    from datetime import datetime, timezone

    counts = {k: len(v) for k, v in snapshot.items() if isinstance(v, list)}
    manifest = {
        "app": "GhoLib",
        "format_version": 1,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "counts": counts,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        for name, data in snapshot.items():
            zf.writestr(f"{name}.json", json.dumps(data, indent=2, ensure_ascii=False))
    return buf.getvalue()


def encrypt_backup_bytes(plaintext: bytes, passphrase: str) -> bytes:
    """Encrypt backup bytes with AES-256-GCM using a PBKDF2-HMAC-SHA256 derived key."""
    import os
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    pw = (passphrase or "").encode("utf-8")
    if not pw:
        raise ValueError("Passphrase is required for encryption.")
    salt = os.urandom(16)
    nonce = os.urandom(12)
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=310000)
    key = kdf.derive(pw)
    ct = AESGCM(key).encrypt(nonce, plaintext, _BACKUP_MAGIC)
    return _BACKUP_MAGIC + salt + nonce + ct


def decrypt_backup_bytes(blob: bytes, passphrase: str) -> bytes:
    """Decrypt a GHOLIB1 AES-256-GCM encrypted backup archive."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    if not blob.startswith(_BACKUP_MAGIC) or len(blob) < len(_BACKUP_MAGIC) + 28:
        raise ValueError("Invalid GhoLib encrypted backup header.")
    offset = len(_BACKUP_MAGIC)
    salt = blob[offset : offset + 16]
    nonce = blob[offset + 16 : offset + 28]
    ct = blob[offset + 28 :]
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=310000)
    key = kdf.derive((passphrase or "").encode("utf-8"))
    return AESGCM(key).decrypt(nonce, ct, _BACKUP_MAGIC)
