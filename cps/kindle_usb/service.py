# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

"""Service layer for Kindle USB sync, conversion, and library matching."""

from __future__ import annotations

import concurrent.futures
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import requests

from .. import config, logger, ub
from ..external_books.models import ExternalBook
from .client import KindleBridgeClient, KindleBridgeError

log = logger.create()
_CALIBREDB_LOCK = threading.Lock()
_TRANSIENT_CALIBRE_ERR_TOKENS = (
    "munmap_chunk",
    "double free",
    "corrupted size",
    "another calibre program",
    "database is locked",
)


def _calibre_cli_env(config_dir: Path | None = None) -> dict[str, str]:
    """Return a clean environment for Calibre CLI subprocesses.

    Strips GhoLib's PYTHONPATH/PYTHONHOME so our venv/app modules never collide with
    Calibre's bundled Python/C-extensions, and gives Calibre a writable config dir.
    """
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    env.setdefault("MALLOC_ARENA_MAX", "2")
    if config_dir is not None:
        env["CALIBRE_CONFIG_DIR"] = str(config_dir)
        env["HOME"] = str(config_dir)
    elif env.get("CALIBRE_CONFIG_DIR"):
        env["HOME"] = str(Path(env["CALIBRE_CONFIG_DIR"]).parent)
    return env


def _is_transient_calibredb_failure(proc: subprocess.CompletedProcess[str]) -> bool:
    if proc.returncode == 0:
        return False
    if proc.returncode < 0 or proc.returncode in (134, 139):
        return True
    combined = f"{proc.stderr or ''}\n{proc.stdout or ''}".lower()
    return any(tok in combined for tok in _TRANSIENT_CALIBRE_ERR_TOKENS)


def run_calibredb(
    cmd: list[str],
    *,
    timeout: int = 120,
    retries: int = 1,
) -> subprocess.CompletedProcess[str]:
    """Run a ``calibredb`` command serialized under a process-wide lock with clean env & retry."""
    last_proc: subprocess.CompletedProcess[str] | None = None
    for attempt in range(retries + 1):
        with tempfile.TemporaryDirectory(prefix="gholib-calibre-cfg-") as cfg_dir:
            env = _calibre_cli_env(Path(cfg_dir))
            with _CALIBREDB_LOCK:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    check=False,
                    env=env,
                )
        last_proc = proc
        if proc.returncode == 0:
            return proc
        # If `calibredb add` already committed and emitted the new book ID before a shutdown crash,
        # do NOT retry (retrying would create a duplicate record).
        if len(cmd) > 1 and cmd[1] == "add" and _parse_calibredb_added_id(f"{proc.stdout}\n{proc.stderr}") is not None:
            return proc
        if attempt < retries and _is_transient_calibredb_failure(proc):
            log.warning(
                "Transient calibredb failure (rc=%s, attempt %s/%s): %s — retrying...",
                proc.returncode,
                attempt + 1,
                retries + 1,
                (proc.stderr or proc.stdout or "").strip()[:200],
            )
            time.sleep(0.5 * (attempt + 1))
            continue
        return proc
    assert last_proc is not None
    return last_proc

SEND_TARGET_FORMATS = ("azw3", "mobi", "pdf", "original")
IMPORT_TARGET_FORMATS = ("original", "epub", "azw3", "mobi", "pdf")
SOURCE_FORMAT_PRIORITY = ("epub", "azw3", "mobi", "kfx", "pdf", "fb2", "docx", "rtf", "txt")
KFX_CATALOG_ONLY_FORMATS = {"kfx", "azw4", "pobi"}
ASIN_FILENAME_RE = re.compile(r"(?:[_\s\-.]|^)(B0[A-Z0-9]{8})(?:\.|$|\s)", re.IGNORECASE)


def extract_asin_from_filename(path_or_name: str) -> str:
    """Extract an Amazon ASIN (e.g. B08THH7R49) from a Kindle filename or title if present."""
    base = os.path.basename((path_or_name or "").replace("\\", "/"))
    match = ASIN_FILENAME_RE.search(base)
    return match.group(1).upper() if match else ""


def clean_kindle_title(raw_title: str, path_or_name: str = "") -> str:
    """Strip trailing ASIN suffixes (underscore, space, or dash separated) from Kindle titles."""
    title = (raw_title or "").strip()
    if not title and path_or_name:
        title = os.path.splitext(os.path.basename(path_or_name.replace("\\", "/")))[0]
    title = re.sub(r"[_\s\-.]+B0[A-Z0-9]{8}$", "", title, flags=re.IGNORECASE).strip()
    return title or "Untitled Kindle Book"


def search_core_title(raw_title: str) -> str:
    """Strip Kindle marketing subtitles, double-space subtitles, parentheticals, and ASINs."""
    title = clean_kindle_title(raw_title)
    # Remove parentheticals like "(Pulitzer Prize Winner)" or "(A Novel)"
    title = re.sub(r"\s*\([^)]*\)", "", title).strip()
    # Keep text before subtitle separators (":", "_ ", " - ", or Kindle's double-space "  ")
    for sep in (":", "_ ", " - ", "  "):
        if sep in title:
            head = title.split(sep, 1)[0].strip()
            if len(head) >= 3:
                title = head
                break
    title = re.sub(r"\s+", " ", title).strip()
    return title or clean_kindle_title(raw_title)


class KindleServiceError(RuntimeError):
    """Raised when converting, sending, or importing a Kindle book fails."""


def normalize_key(text: str) -> str:
    """Normalize titles/authors for fuzzy matching between Kindle and Calibre."""
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def format_bytes(num_bytes: int | None) -> str:
    """Render a byte count into a human-friendly size string."""
    if num_bytes is None or num_bytes < 0:
        return "—"
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024.0
    return f"{value:.1f} TB"


def resolve_calibre_binary(name: str, explicit_path: str | None = None) -> str | None:
    """Locate a Calibre CLI binary (ebook-convert, calibredb, fetch-ebook-metadata)."""
    converter = getattr(config, "config_converterpath", None)
    converter_dir = str(Path(converter).parent) if converter else None
    candidates = [
        explicit_path,
        converter if name == "ebook-convert" else None,
        str(Path(converter_dir) / name) if converter_dir else None,
        shutil.which(name),
        f"/usr/bin/{name}",
        f"/opt/calibre/{name}",
        f"/Applications/calibre.app/Contents/MacOS/{name}",
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def resolve_ebook_convert(explicit_path: str | None = None) -> str | None:
    """Locate Calibre's ``ebook-convert`` binary."""
    return resolve_calibre_binary("ebook-convert", explicit_path)


def resolve_ingest_dir(explicit_dir: str | None = None) -> Path:
    """Return the CWA ingest directory where imported Kindle books should be dropped."""
    raw = explicit_dir or os.environ.get("CWA_INGEST_DIR") or "/cwa-book-ingest"
    return Path(raw)


def convert_ebook_file(
    source_path: Path,
    target_format: str,
    dest_dir: Path,
    converter_path: str | None = None,
    timeout: int = 180,
    cover_path: Path | None = None,
    title: str | None = None,
    authors: list[str] | None = None,
) -> Path:
    """Convert ``source_path`` to ``target_format`` inside ``dest_dir`` using ``ebook-convert``."""
    fmt = target_format.lower().lstrip(".")
    binary = resolve_ebook_convert(converter_path)
    if not binary:
        raise KindleServiceError(
            "Calibre's ebook-convert binary was not found. Configure the converter path in Admin settings."
        )
    out_path = dest_dir / f"{source_path.stem}.{fmt}"
    cmd = [binary, str(source_path), str(out_path)]
    if cover_path is not None and cover_path.is_file():
        cmd.extend(["--cover", str(cover_path)])
    if title:
        cmd.extend(["--title", str(title)])
    clean_authors = [str(a).strip() for a in (authors or []) if str(a).strip()]
    if clean_authors:
        cmd.extend(["--authors", " & ".join(clean_authors)])
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False, env=_calibre_cli_env())
    except subprocess.TimeoutExpired as exc:
        raise KindleServiceError(f"Format conversion to {fmt.upper()} timed out.") from exc
    except OSError as exc:
        raise KindleServiceError(f"Could not start ebook-convert: {exc}") from exc

    if proc.returncode != 0 or not out_path.is_file():
        detail = (proc.stderr or proc.stdout or "").strip()
        raise KindleServiceError(
            f"Conversion to {fmt.upper()} failed: {detail[:300] or f'exit code {proc.returncode}'}"
        )
    return out_path


def _calibre_author_names(book: Any) -> list[str]:
    authors = getattr(book, "authors", None) or []
    return [str(getattr(a, "name", a)).replace("|", ",") for a in authors if a]


def annotate_library_and_device_books(
    device_books: list[dict[str, Any]],
    calibre_books: list[Any],
    external_books: list[Any] | None = None,
) -> tuple[list[dict[str, Any]], set[int]]:
    """Cross-match books on the Kindle with Calibre and Personal (ExternalBook) records.

    Matches Calibre books by UUID, Amazon/mobi-asin identifier, exact normalized title+author,
    exact normalized title, and core title (with Kindle marketing subtitles stripped).
    Returns ``(annotated_device_books, on_device_calibre_ids)``.
    """
    by_uuid: dict[str, Any] = {}
    by_asin: dict[str, Any] = {}
    by_title_author: dict[tuple[str, str], Any] = {}
    by_title: dict[str, Any] = {}
    by_core_title: dict[str, Any] = {}

    for book in calibre_books:
        book_uuid = str(getattr(book, "uuid", "") or "").strip().lower()
        if book_uuid:
            by_uuid[book_uuid] = book
        for ident in getattr(book, "identifiers", None) or []:
            id_type = str(getattr(ident, "type", "") or "").strip().lower()
            id_val = str(getattr(ident, "val", "") or "").strip().upper()
            if id_type in ("amazon", "mobi-asin", "asin") and id_val:
                by_asin.setdefault(id_val, book)
        raw_title = getattr(book, "title", "") or ""
        norm_title = normalize_key(raw_title)
        core_norm = normalize_key(search_core_title(raw_title))
        authors = _calibre_author_names(book)
        if norm_title:
            by_title.setdefault(norm_title, book)
        if core_norm:
            by_core_title.setdefault(core_norm, book)
        for author in authors:
            norm_author = normalize_key(author)
            if norm_author:
                if norm_title:
                    by_title_author.setdefault((norm_title, norm_author), book)
                if core_norm:
                    by_title_author.setdefault((core_norm, norm_author), book)

    ext_by_asin: dict[str, Any] = {}
    ext_by_title: dict[str, Any] = {}
    for ext in external_books or []:
        asin = str(getattr(ext, "asin", "") or "").strip().upper()
        if asin:
            ext_by_asin.setdefault(asin, ext)
        norm_title = normalize_key(getattr(ext, "title", ""))
        if norm_title:
            ext_by_title.setdefault(norm_title, ext)

    on_device_ids: set[int] = set()
    annotated: list[dict[str, Any]] = []

    for item in device_books:
        entry = dict(item)
        matched = None
        matched_ext = None
        dev_uuid = str(entry.get("uuid") or "").strip().lower()
        dev_path = str(entry.get("path") or entry.get("lpath") or "")
        dev_asin = extract_asin_from_filename(dev_path)
        clean_title = clean_kindle_title(str(entry.get("title") or ""), dev_path)
        norm_title = normalize_key(clean_title)
        core_norm = normalize_key(search_core_title(clean_title))

        if dev_uuid and dev_uuid in by_uuid:
            matched = by_uuid[dev_uuid]
        elif dev_asin and dev_asin in by_asin:
            matched = by_asin[dev_asin]
        else:
            dev_authors = entry.get("authors") or []
            for candidate_title in (norm_title, core_norm):
                if not candidate_title or matched is not None:
                    continue
                for author in dev_authors:
                    matched = by_title_author.get((candidate_title, normalize_key(str(author))))
                    if matched is not None:
                        break
            if matched is None and norm_title:
                matched = by_title.get(norm_title)
            if matched is None and core_norm:
                matched = by_core_title.get(core_norm)

        if matched is None:
            if dev_asin and dev_asin in ext_by_asin:
                matched_ext = ext_by_asin[dev_asin]
            elif norm_title and norm_title in ext_by_title:
                matched_ext = ext_by_title[norm_title]
            elif core_norm and core_norm in ext_by_title:
                matched_ext = ext_by_title[core_norm]

        if matched is not None:
            on_device_ids.add(int(matched.id))
            entry["in_library"] = True
            entry["library_source"] = "calibre"
            entry["library_book_id"] = int(matched.id)
            entry["library_title"] = matched.title
        elif matched_ext is not None:
            entry["in_library"] = True
            entry["library_source"] = "personal"
            entry["library_book_id"] = int(matched_ext.id)
            entry["library_title"] = matched_ext.title
        else:
            entry["in_library"] = False
            entry["library_source"] = None
            entry["library_book_id"] = None
            entry["library_title"] = None
        entry["asin"] = dev_asin
        entry["clean_title"] = clean_title
        entry["is_kfx"] = str(entry.get("format") or "").lower() in KFX_CATALOG_ONLY_FORMATS
        entry["size_display"] = format_bytes(entry.get("size"))
        annotated.append(entry)

    return annotated, on_device_ids


def catalog_kindle_book_as_external(
    *,
    device_path: str,
    title: str = "",
    authors: list[str] | None = None,
    session=None,
) -> dict[str, Any]:
    """Create (or reuse) a Personal Kindle book record in app.db for KFX/Kindle Store books."""
    db_sess = session or ub.session
    asin = extract_asin_from_filename(device_path)
    cleaned_title = clean_kindle_title(title, device_path)
    author_list = [a.strip() for a in (authors or []) if isinstance(a, str) and a.strip()]

    existing = None
    if asin:
        existing = (
            db_sess.query(ExternalBook)
            .filter(ExternalBook.asin == asin, ExternalBook.media_type == "kindle")
            .first()
        )
    if existing is None:
        norm = normalize_key(cleaned_title)
        for row in db_sess.query(ExternalBook).filter(ExternalBook.media_type == "kindle").all():
            if normalize_key(row.title) == norm:
                existing = row
                break

    if existing is not None:
        return {
            "mode": "catalog",
            "created": False,
            "external_book_id": int(existing.id),
            "title": existing.title,
            "asin": existing.asin or asin,
        }

    record = ExternalBook(
        title=cleaned_title[:300],
        media_type="kindle",
        location="Kindle (USB)",
        asin=asin[:20],
        notes="Imported from connected Kindle via USB (Kindle Store KFX format).",
    )
    record.authors = author_list
    db_sess.add(record)
    db_sess.commit()
    return {
        "mode": "catalog",
        "created": True,
        "external_book_id": int(record.id),
        "title": record.title,
        "asin": record.asin,
    }


def _select_book_file(book: Any, target_format: str, library_root: Path) -> tuple[Path, str]:
    """Choose the best existing format file on disk for ``book``."""
    data_rows = list(getattr(book, "data", None) or [])
    if not data_rows:
        raise KindleServiceError(f"'{book.title}' has no ebook files attached.")

    by_fmt: dict[str, Path] = {}
    for row in data_rows:
        fmt = str(getattr(row, "format", "") or "").lower()
        name = str(getattr(row, "name", "") or "")
        if not fmt or not name:
            continue
        candidate = library_root / book.path / f"{name}.{fmt}"
        if candidate.is_file():
            by_fmt[fmt] = candidate

    if not by_fmt:
        raise KindleServiceError(f"No readable ebook files were found on disk for '{book.title}'.")

    if target_format != "original" and target_format in by_fmt:
        return by_fmt[target_format], target_format

    for preferred in SOURCE_FORMAT_PRIORITY:
        if preferred in by_fmt:
            return by_fmt[preferred], preferred

    fmt, path = next(iter(by_fmt.items()))
    return path, fmt


def _safe_stem(title: str, authors: list[str]) -> str:
    base = f"{title} - {authors[0]}" if authors else title
    cleaned = re.sub(r"[^A-Za-z0-9 ._()\-]+", "_", base).strip(" ._")
    return cleaned[:120] or "kindle_book"


def find_worddumb_sidecars(book_dir: Path | None) -> list[Path]:
    """Return WordDumb-generated Kindle sidecar files (.kll Word Wise and .asc X-Ray) in ``book_dir``."""
    if not book_dir or not book_dir.is_dir():
        return []
    found: list[Path] = []
    try:
        for entry in sorted(book_dir.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_file():
                continue
            low = entry.name.lower()
            if (low.startswith("languagelayer.") and low.endswith(".kll")) or (
                low.startswith("xray.entities.") and low.endswith(".asc")
            ):
                found.append(entry)
    except OSError:
        return []
    return found


def get_book_worddumb_status(book: Any, library_root: Path | None = None) -> dict[str, Any]:
    """Inspect whether a Calibre book has Word Wise (.kll) and/or X-Ray (.asc) sidecars on disk."""
    root = library_root
    if root is None:
        try:
            raw_path = config.get_book_path()
            root = Path(raw_path) if raw_path else None
        except Exception:
            root = None
    book_path = getattr(book, "path", None)
    book_dir = (root / book_path) if (root and book_path) else None
    sidecars = find_worddumb_sidecars(book_dir)
    names = [p.name for p in sidecars]
    has_ww = any(n.lower().endswith(".kll") for n in names)
    has_xray = any(n.lower().endswith(".asc") for n in names)
    formats = [str(getattr(d, "format", "") or "").lower() for d in (getattr(book, "data", None) or [])]
    return {
        "has_word_wise": has_ww,
        "has_x_ray": has_xray,
        "sidecars": names,
        "has_azw3": "azw3" in formats,
        "can_generate": any(f in ("epub", "azw3", "mobi", "kfx") for f in formats),
    }


def _worddumb_cli_env() -> dict[str, str]:
    """Return environment for running Calibre's WordDumb plugin via calibre-debug."""
    env = _calibre_cli_env()
    cfg_dir = os.environ.get("CALIBRE_CONFIG_DIR") or "/config/.config/calibre"
    env["CALIBRE_CONFIG_DIR"] = cfg_dir
    env["HOME"] = str(Path(cfg_dir).parent.parent) if Path(cfg_dir).name == "calibre" else "/config"
    env.setdefault("UV_PYTHON_INSTALL_DIR", str(Path(env["HOME"]) / ".local" / "share" / "uv" / "python"))
    env.setdefault("UV_CACHE_DIR", str(Path(env["HOME"]) / ".cache" / "uv"))
    return env


_WW_PHRASE_STOPWORDS = frozenset(
    {
        "a", "an", "the", "of", "to", "in", "on", "upon", "up", "out", "off", "by", "for",
        "with", "from", "into", "at", "as", "over", "under", "than", "about", "after",
        "before", "down", "back", "away", "through", "one", "ones", "one's", "someone",
        "something", "yourself", "myself", "himself", "herself", "be", "have", "get",
        "make", "take", "give", "put", "set", "go", "come", "do",
    }
)
# Zipf frequency thresholds (English log10 occurrences per billion words) -> Kindle difficulty 1..5
# Lower difficulty = harder/rarer word (shown even at "Fewer hints" on Paperwhite).
WORD_WISE_DEFAULT_MAX_ZIPF = 3.55
WORD_WISE_ZIPF_TIERS = (
    (2.25, 1),  # Rarest literary words (plagiaristic, supercilious, meretricious, garrulous, epigram)
    (2.75, 2),  # Advanced literary words (feigned, levity, fractious, turgid, vacuous, abortive)
    (3.05, 3),  # Uncommon words (incredulous, preoccupation, communicative, incessant)
    (3.30, 4),  # Moderate words (contiguous, unmistakable, dignified)
    (3.55, 5),  # Borderline words (intricate, temperament, hesitant)
)


def _lemma_effective_zipf(lemma: str, zipf_fn: Any) -> float:
    """Compute an effective English Zipf frequency for a single word or multi-word idiom."""
    raw = (lemma or "").strip()
    if not raw:
        return 7.0
    if " " not in raw and "/" not in raw:
        return float(zipf_fn(raw, "en"))
    # For multi-word phrases/phrasal verbs (e.g. 'more than', 'open up', 'abide by'),
    # score by the rarest content word so trivial phrases ('turn over', 'more than') are pruned.
    tokens = re.findall(r"[A-Za-z][A-Za-z'\-]*", raw)
    if not tokens:
        return 7.0
    content = [t for t in tokens if t.lower() not in _WW_PHRASE_STOPWORDS]
    targets = content or tokens
    return min(float(zipf_fn(t, "en")) for t in targets)


def score_word_wise_lemma(lemma: str, *, max_zipf: float = WORD_WISE_DEFAULT_MAX_ZIPF, zipf_fn: Any = None) -> int | None:
    """Map a Word Wise lemma to Kindle difficulty ``1..5``, or ``None`` to prune common everyday words."""
    if zipf_fn is None:
        try:
            from wordfreq import zipf_frequency as zipf_fn
        except ImportError:
            return None
    z = _lemma_effective_zipf(lemma, zipf_fn)
    if z > max_zipf:
        return None
    for upper, diff in WORD_WISE_ZIPF_TIERS:
        if z < upper:
            return diff
    return 5


def _resolve_worddumb_kindle_db(explicit_path: Path | None = None) -> Path | None:
    if explicit_path and explicit_path.is_file():
        return explicit_path
    cfg_dir = Path(os.environ.get("CALIBRE_CONFIG_DIR") or "/config/.config/calibre")
    candidates = [
        cfg_dir / "plugins" / "worddumb-lemmas",
        Path("data/config/.config/calibre/plugins/worddumb-lemmas"),
    ]
    for folder in candidates:
        if not folder.is_dir():
            continue
        matches = sorted(folder.glob("kindle_en_en_v*.db"), reverse=True)
        if matches:
            return matches[0]
    return None


def optimize_word_wise_kll(
    kll_path: Path,
    *,
    kindle_db_path: Path | None = None,
    max_zipf: float = WORD_WISE_DEFAULT_MAX_ZIPF,
    zipf_fn: Any = None,
) -> dict[str, Any]:
    """Recalibrate a WordDumb ``LanguageLayer.*.kll`` using modern English word frequency.

    - Prunes overly common everyday words (Zipf > ``max_zipf``, e.g. 'abnormal', 'hostile', 'obvious')
      so they don't clutter pages or crowd out harder words in the same sentence.
    - Promotes genuinely rare/literary words ('feigned', 'levity', 'supercilious', 'incredulous')
      into Kindle difficulty tiers 1-2 so they appear reliably even at lower hint slider levels.
    """
    import sqlite3

    if not kll_path or not kll_path.is_file():
        return {"optimized": False, "reason": "kll_not_found"}

    if zipf_fn is None:
        try:
            from wordfreq import zipf_frequency as zipf_fn
        except ImportError:
            return {"optimized": False, "reason": "wordfreq_not_installed"}

    kdb_path = _resolve_worddumb_kindle_db(kindle_db_path)
    if kdb_path is None:
        return {"optimized": False, "reason": "kindle_db_not_found"}

    kdb = sqlite3.connect(f"file:{kdb_path}?mode=ro", uri=True)
    try:
        sense_to_lemma: dict[int, str] = {
            int(sid): str(lem or "")
            for sid, lem in kdb.execute("SELECT id, lemma FROM senses").fetchall()
        }
    finally:
        kdb.close()

    ll = sqlite3.connect(str(kll_path))
    try:
        rows = ll.execute("SELECT start, sense_id, difficulty FROM glosses").fetchall()
        total_before = len(rows)
        to_delete: list[tuple[int]] = []
        to_update: list[tuple[int, int]] = []
        by_diff: dict[int, int] = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}

        for start, sense_id, old_diff in rows:
            lemma = sense_to_lemma.get(int(sense_id), "")
            if not lemma:
                by_diff[int(old_diff)] = by_diff.get(int(old_diff), 0) + 1
                continue
            new_diff = score_word_wise_lemma(lemma, max_zipf=max_zipf, zipf_fn=zipf_fn)
            if new_diff is None:
                to_delete.append((int(start),))
            else:
                if int(new_diff) != int(old_diff):
                    to_update.append((int(new_diff), int(start)))
                by_diff[int(new_diff)] = by_diff.get(int(new_diff), 0) + 1

        with ll:
            if to_delete:
                ll.executemany("DELETE FROM glosses WHERE start = ?", to_delete)
            if to_update:
                ll.executemany("UPDATE glosses SET difficulty = ? WHERE start = ?", to_update)
        ll.execute("VACUUM")
    finally:
        ll.close()

    kept = total_before - len(to_delete)
    return {
        "optimized": True,
        "total_before": total_before,
        "kept": kept,
        "pruned": len(to_delete),
        "recalibrated": len(to_update),
        "by_difficulty": by_diff,
    }


def generate_worddumb_for_book(
    book: Any,
    *,
    create_word_wise: bool = True,
    create_x_ray: bool = True,
    library_root: Path | None = None,
    converter_path: str | None = None,
    calibredb_path: str | None = None,
    calibre_debug_path: str | None = None,
    timeout: int = 600,
) -> dict[str, Any]:
    """Convert EPUB to AZW3 if needed and generate Kindle Word Wise (.kll) & X-Ray (.asc) via WordDumb."""
    if not create_word_wise and not create_x_ray:
        raise KindleServiceError("Select at least one of Word Wise or X-Ray.")

    debug_bin = resolve_calibre_binary("calibre-debug", calibre_debug_path)
    if not debug_bin:
        raise KindleServiceError("Calibre's calibre-debug binary was not found.")

    root = library_root or Path(config.get_book_path())
    book_dir = root / book.path
    if not book_dir.is_dir():
        raise KindleServiceError(f"Book folder not found on disk for '{book.title}'.")

    authors = _calibre_author_names(book)
    cover_file = book_dir / "cover.jpg"
    has_cover_file = cover_file.is_file()

    # Check if book already has an AZW3 file; if not, convert EPUB/source -> AZW3 with embedded cover
    # and register it in Calibre so the exact AZW3 matches the WordDumb ASIN/ACR/revision.
    source_path, source_fmt = _select_book_file(book, "azw3", root)
    azw3_path: Path | None = source_path if source_fmt == "azw3" else None
    converted_azw3 = False

    if azw3_path is None:
        if source_fmt in KFX_CATALOG_ONLY_FORMATS:
            raise KindleServiceError("DRM-protected KFX books cannot be converted for WordDumb.")
        calibredb_bin = resolve_calibre_binary("calibredb", calibredb_path)
        with tempfile.TemporaryDirectory(prefix="worddumb-azw3-") as tmpdir:
            tmp_azw3 = convert_ebook_file(
                source_path,
                "azw3",
                Path(tmpdir),
                converter_path=converter_path,
                cover_path=cover_file if has_cover_file else None,
                title=book.title,
                authors=authors,
            )
            # Preferred: register via calibredb add_format; fallback: copy beside source in book_dir
            added_via_cli = False
            if calibredb_bin:
                add_proc = run_calibredb(
                    [calibredb_bin, "add_format", str(book.id), str(tmp_azw3), f"--library-path={root}"],
                    timeout=120,
                    retries=1,
                )
                if add_proc.returncode == 0:
                    added_via_cli = True
            azw3_candidates = sorted(book_dir.glob("*.azw3"), key=lambda p: p.stat().st_mtime, reverse=True)
            if azw3_candidates:
                azw3_path = azw3_candidates[0]
            else:
                dest_azw3 = book_dir / f"{source_path.stem}.azw3"
                shutil.copy2(tmp_azw3, dest_azw3)
                azw3_path = dest_azw3
                if not added_via_cli:
                    log.warning("Copied %s into book folder directly (calibredb add_format unavailable).", dest_azw3)
            converted_azw3 = True

    cmd = [debug_bin, "-r", "WordDumb", "--"]
    if create_word_wise:
        cmd.append("-w")
    if create_x_ray:
        cmd.append("-x")
    cmd.append(str(azw3_path))

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env=_worddumb_cli_env(),
        )
    except subprocess.TimeoutExpired as exc:
        raise KindleServiceError(f"WordDumb timed out after {timeout}s for '{book.title}'.") from exc
    except OSError as exc:
        raise KindleServiceError(f"Could not launch WordDumb via calibre-debug: {exc}") from exc

    sidecars = find_worddumb_sidecars(book_dir)
    if proc.returncode != 0 and not sidecars:
        detail = (proc.stderr or proc.stdout or f"exit code {proc.returncode}").strip()
        raise KindleServiceError(f"WordDumb failed: {detail[:300]}")

    names = [p.name for p in sidecars]
    has_ww = any(n.lower().endswith(".kll") for n in names)
    has_xray = any(n.lower().endswith(".asc") for n in names)
    if not sidecars:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise KindleServiceError(
            f"WordDumb finished without generating sidecar files. {detail[:240]}".strip()
        )

    ww_optimization: dict[str, Any] | None = None
    for sc in sidecars:
        if sc.name.lower().endswith(".kll"):
            try:
                ww_optimization = optimize_word_wise_kll(sc)
            except Exception as exc:
                log.warning("Word Wise optimization skipped for %s: %s", sc.name, exc)

    return {
        "book_id": int(book.id),
        "title": book.title,
        "converted_azw3": converted_azw3,
        "azw3_filename": azw3_path.name,
        "has_word_wise": has_ww,
        "has_x_ray": has_xray,
        "sidecars": names,
        "word_wise_optimization": ww_optimization,
    }


def send_calibre_book_to_kindle(
    book: Any,
    *,
    target_format: str = "azw3",
    client: KindleBridgeClient | None = None,
    library_root: Path | None = None,
    converter_path: str | None = None,
) -> dict[str, Any]:
    """Convert (if needed) and upload a Calibre book to the connected Kindle via USB bridge."""
    fmt = (target_format or "azw3").lower().strip()
    if fmt not in SEND_TARGET_FORMATS:
        raise KindleServiceError(f"Unsupported Kindle target format: {target_format}")

    bridge = client or KindleBridgeClient()
    root = library_root or Path(config.get_book_path())
    source_path, source_fmt = _select_book_file(book, fmt, root)
    authors = _calibre_author_names(book)

    book_dir = root / book.path
    cover_file = book_dir / "cover.jpg"
    has_cover_file = cover_file.is_file()
    cover_bytes = cover_file.read_bytes() if has_cover_file else None
    sidecar_paths = find_worddumb_sidecars(book_dir)

    converted = False
    with tempfile.TemporaryDirectory(prefix="kindle-send-") as tmpdir:
        tmp_path = Path(tmpdir)
        send_path = source_path
        final_fmt = source_fmt
        if fmt != "original" and source_fmt != fmt:
            send_path = convert_ebook_file(
                source_path,
                fmt,
                tmp_path,
                converter_path=converter_path,
                cover_path=cover_file if has_cover_file else None,
                title=book.title,
                authors=authors,
            )
            final_fmt = fmt
            converted = True
        elif has_cover_file and final_fmt in ("azw3", "mobi", "epub") and not sidecar_paths:
            # Embed library cover into a temp copy so existing AZW3/MOBI files carry the latest cover
            # (skip mutating AZW3 when WordDumb sidecars exist so ASIN/revision offsets remain exact).
            ebook_meta_bin = resolve_calibre_binary("ebook-meta")
            if ebook_meta_bin:
                staged_copy = tmp_path / source_path.name
                shutil.copy2(source_path, staged_copy)
                meta_cmd = [ebook_meta_bin, str(staged_copy), "--cover", str(cover_file)]
                if book.title:
                    meta_cmd.extend(["--title", str(book.title)])
                if authors:
                    meta_cmd.extend(["--authors", " & ".join(authors)])
                try:
                    meta_proc = subprocess.run(
                        meta_cmd,
                        capture_output=True,
                        text=True,
                        timeout=60,
                        check=False,
                        env=_calibre_cli_env(),
                    )
                    if meta_proc.returncode == 0 and staged_copy.is_file():
                        send_path = staged_copy
                except (subprocess.TimeoutExpired, OSError):
                    pass

        filename = f"{_safe_stem(book.title, authors)}.{final_fmt}"
        data = send_path.read_bytes()

    sidecar_payload: list[tuple[str, bytes]] = []
    if final_fmt in ("azw3", "mobi", "kfx") and sidecar_paths:
        for sc in sidecar_paths:
            try:
                sidecar_payload.append((sc.name, sc.read_bytes()))
            except OSError:
                pass

    try:
        res = bridge.upload_book(
            data=data,
            filename=filename,
            title=book.title,
            authors=authors,
            uuid=str(getattr(book, "uuid", "") or ""),
            cover_bytes=cover_bytes,
            sidecars=sidecar_payload or None,
        )
    except KindleBridgeError as exc:
        raise KindleServiceError(str(exc)) from exc

    return {
        "title": book.title,
        "format": final_fmt.upper(),
        "converted": converted,
        "filename": filename,
        "uploaded": res.get("uploaded") or [],
        "sidecars_uploaded": res.get("sidecars_uploaded") or [name for name, _ in sidecar_payload],
    }


ADDED_ID_RE = re.compile(r"(?:Added|Merged|Updated)\s+book\s+ids?:\s*([0-9,\s]+)", re.IGNORECASE)


def _parse_calibredb_added_id(output: str) -> int | None:
    match = ADDED_ID_RE.search(output or "")
    if not match:
        return None
    for part in match.group(1).split(","):
        part = part.strip()
        if part.isdigit():
            return int(part)
    return None


_TITLE_STOPWORDS = frozenset(
    {
        "the", "a", "an", "of", "and", "or", "in", "on", "to", "for", "with", "by", "at", "from", "as", "is",
        "into", "over", "under", "about", "after", "before", "between", "through", "novel", "book", "edition",
    }
)


def _significant_title_words(text: str) -> list[str]:
    words = [w for w in normalize_key(text).split() if len(w) > 1]
    sig = [w for w in words if w not in _TITLE_STOPWORDS]
    return sig or words


def _title_similarity(want_title: str, rec_title: str) -> float:
    """Return a 0.0-1.0 title relevance score to prevent unrelated books from overwriting titles."""
    want_norm = normalize_key(want_title)
    rec_norm = normalize_key(rec_title)
    if not want_norm or not rec_norm:
        return 0.0
    if want_norm == rec_norm:
        return 1.0

    want_sig = _significant_title_words(want_title)
    rec_sig = _significant_title_words(rec_title)
    if not want_sig or not rec_sig:
        return 0.0

    want_set = set(want_sig)
    rec_set = set(rec_sig)
    shared = want_set & rec_set
    if not shared:
        return 0.0

    # Containment ratio relative to the shorter title (handles "The House of Government" vs full subtitle)
    min_len = min(len(want_set), len(rec_set))
    max_len = max(len(want_set), len(rec_set))
    containment = len(shared) / min_len
    jaccard = len(shared) / len(want_set | rec_set)

    # Guard against a 1-word generic title (e.g. "House" or "Revolution") matching a long title
    if len(shared) == 1 and min_len == 1 and max_len >= 3:
        if rec_norm in want_norm and len(rec_norm) >= 6:
            return 0.55
        return 0.25

    if (want_norm in rec_norm or rec_norm in want_norm) and len(shared) >= min(2, min_len):
        return max(0.85, containment)

    return round(0.7 * containment + 0.3 * jaccard, 3)


def _short_meaningful_query(core: str, target_sig_words: int = 3) -> str:
    """Build a shorter fallback query that keeps at least `target_sig_words` non-stop words."""
    words = core.split()
    out: list[str] = []
    sig_count = 0
    for w in words:
        out.append(w)
        norm_w = normalize_key(w)
        if len(norm_w) > 1 and norm_w not in _TITLE_STOPWORDS:
            sig_count += 1
        if sig_count >= target_sig_words:
            break
    return " ".join(out)


def _is_kindle_record(record: Any) -> bool:
    """Return True if a MetaRecord originates from Amazon/Kindle or carries a Kindle ASIN."""
    source = getattr(record, "source", None)
    source_id = str(getattr(source, "id", "") or "").lower()
    if source_id in ("amazon", "amazonjp"):
        return True
    idents = getattr(record, "identifiers", None) or {}
    if isinstance(idents, dict) and (idents.get("amazon") or idents.get("mobi-asin")):
        return True
    url = str(getattr(record, "url", "") or "").lower()
    title = str(getattr(record, "title", "") or "").lower()
    return "amazon." in url or "kindle" in url or "kindle" in title


def _score_metadata_record(
    record: Any,
    core_title: str,
    authors: list[str],
    *,
    asin: str = "",
    prefer_kindle: bool = True,
    provider_rank: int = 0,
) -> int:
    """Rank provider MetaRecord candidates by match quality, Kindle priority, and completeness.

    Returns a negative score when the candidate title is unrelated (and has no exact ASIN match)
    so unrelated books can never overwrite the imported book's real title.
    """
    want_asin = (asin or "").strip().upper()
    idents = getattr(record, "identifiers", None) or {}
    rec_asin = ""
    if isinstance(idents, dict):
        rec_asin = str(idents.get("amazon") or idents.get("mobi-asin") or "").strip().upper()
    exact_asin_match = bool(want_asin and rec_asin and want_asin == rec_asin)

    rec_title_raw = str(getattr(record, "title", "") or "")
    sim = _title_similarity(core_title, rec_title_raw)
    if not exact_asin_match and sim < 0.45:
        return -100

    score = int(round(sim * 45))

    rec_authors = [normalize_key(a) for a in (getattr(record, "authors", None) or [])]
    for want_author in authors:
        na = normalize_key(want_author)
        if not na:
            continue
        last_name = na.split()[-1] if na.split() else na
        if any(na in ra or last_name in ra for ra in rec_authors):
            score += 25
            break

    if exact_asin_match:
        score += 120

    if prefer_kindle and _is_kindle_record(record):
        score += 55 if provider_rank == 0 else 35

    if getattr(record, "cover", ""):
        score += 15
    if getattr(record, "publishedDate", ""):
        score += 10
    if getattr(record, "tags", None):
        score += 10
    if getattr(record, "description", ""):
        score += 8
    if getattr(record, "publisher", ""):
        score += 5
    return score


def _serialize_metadata_candidate(record: Any, *, score: int, is_kindle: bool, rank: int) -> dict[str, Any]:
    source = getattr(record, "source", None)
    source_id = str(getattr(source, "id", "") or "")
    source_name = str(getattr(source, "description", "") or source_id or "Online")
    raw_date = str(getattr(record, "publishedDate", "") or "").strip()
    return {
        "title": str(getattr(record, "title", "") or "").strip(),
        "authors": [str(a).strip() for a in (getattr(record, "authors", None) or []) if a and str(a).strip()],
        "description": str(getattr(record, "description", "") or "").strip(),
        "publisher": str(getattr(record, "publisher", "") or "").strip(),
        "publishedDate": normalize_pubdate(raw_date) or raw_date,
        "tags": [str(t).strip() for t in (getattr(record, "tags", None) or []) if t and str(t).strip()][:15],
        "languages": [str(l).strip() for l in (getattr(record, "languages", None) or []) if l and str(l).strip()],
        "series": str(getattr(record, "series", "") or "").strip(),
        "series_index": getattr(record, "series_index", None),
        "rating": getattr(record, "rating", None),
        "cover": str(getattr(record, "cover", "") or "").strip(),
        "identifiers": dict(getattr(record, "identifiers", None) or {}),
        "url": str(getattr(record, "url", "") or "").strip(),
        "source_id": source_id,
        "source_name": source_name,
        "is_kindle": is_kindle,
        "score": score,
        "rank": rank,
    }


def normalize_pubdate(raw_date: str) -> str:
    """Normalize provider date strings (YYYY, YYYY-MM, YYYY-MM-DD) to ISO YYYY-MM-DD for Calibre OPF."""
    val = (raw_date or "").strip()
    if not val:
        return ""
    m_full = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", val)
    if m_full:
        y, mo, d = int(m_full.group(1)), int(m_full.group(2)), int(m_full.group(3))
        if 1000 <= y <= 2100 and 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    m_ym = re.search(r"(\d{4})-(\d{1,2})", val)
    if m_ym:
        y, mo = int(m_ym.group(1)), int(m_ym.group(2))
        if 1000 <= y <= 2100 and 1 <= mo <= 12:
            return f"{y:04d}-{mo:02d}-01"
    m_y = re.search(r"\b(1[5-9]\d{2}|20\d{2})\b", val)
    if m_y:
        return f"{int(m_y.group(1)):04d}-01-01"
    return ""


def build_opf_from_record(record: Any, *, fallback_title: str, fallback_authors: list[str], asin: str = "") -> str:
    """Render a Calibre-compatible OPF 2.0 XML document from a MetaRecord."""
    title = (getattr(record, "title", "") or fallback_title or "Untitled").strip()
    authors = [a.strip() for a in (getattr(record, "authors", None) or fallback_authors or []) if a and a.strip()]
    description = (getattr(record, "description", "") or "").strip()
    publisher = (getattr(record, "publisher", "") or "").strip()
    pubdate = normalize_pubdate(getattr(record, "publishedDate", "") or "")
    tags = [t.strip() for t in (getattr(record, "tags", None) or []) if t and t.strip()]
    languages = [l.strip() for l in (getattr(record, "languages", None) or []) if l and l.strip()]
    series = (getattr(record, "series", "") or "").strip()
    series_index = getattr(record, "series_index", None)
    rating = getattr(record, "rating", None)
    identifiers = dict(getattr(record, "identifiers", None) or {})
    if asin and "amazon" not in identifiers:
        identifiers["amazon"] = asin

    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="uuid_id" version="2.0">',
        '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">',
        f"    <dc:title>{xml_escape(title)}</dc:title>",
    ]
    for author in authors:
        lines.append(f'    <dc:creator opf:role="aut">{xml_escape(author)}</dc:creator>')
    if description:
        lines.append(f"    <dc:description>{xml_escape(description)}</dc:description>")
    if publisher:
        lines.append(f"    <dc:publisher>{xml_escape(publisher)}</dc:publisher>")
    if pubdate:
        lines.append(f"    <dc:date>{xml_escape(pubdate)}</dc:date>")
    for lang in languages or ["en"]:
        lines.append(f"    <dc:language>{xml_escape(lang)}</dc:language>")
    for tag in tags[:15]:
        lines.append(f"    <dc:subject>{xml_escape(tag)}</dc:subject>")
    for scheme, val in identifiers.items():
        if val:
            lines.append(
                f'    <dc:identifier opf:scheme="{xml_escape(str(scheme))}">{xml_escape(str(val))}</dc:identifier>'
            )
    if series:
        lines.append(f'    <meta name="calibre:series" content="{xml_escape(series)}"/>')
        if series_index is not None:
            lines.append(f'    <meta name="calibre:series_index" content="{xml_escape(str(series_index))}"/>')
    if rating is not None:
        try:
            r_val = float(rating)
            if r_val > 0:
                lines.append(f'    <meta name="calibre:rating" content="{r_val * 2:.1f}"/>')
        except (TypeError, ValueError):
            pass
    lines.append("  </metadata>")
    lines.append("</package>")
    return "\n".join(lines) + "\n"


def _download_cover_image(url: str, dest_path: Path, timeout: float = 8.0) -> Path | None:
    if not url or not url.startswith(("http://", "https://")):
        return None
    clean_url = url.replace("&edge=curl", "").replace("http://books.google.com/", "https://books.google.com/")
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }
    try:
        resp = requests.get(clean_url, headers=headers, timeout=timeout, allow_redirects=True)
        if resp.status_code != 200:
            return None
        content = resp.content
        if len(content) < 500 or len(content) > 10 * 1024 * 1024:
            return None
        # Basic image magic check (JPEG / PNG / WebP)
        if not (
            content.startswith(b"\xff\xd8\xff")
            or content.startswith(b"\x89PNG\r\n\x1a\n")
            or (content[:4] == b"RIFF" and content[8:12] == b"WEBP")
        ):
            return None
        dest_path.write_bytes(content)
        return dest_path
    except Exception:
        return None


def _try_download_any_cover(urls: list[str], dest_path: Path, timeout: float = 8.0) -> Path | None:
    seen: set[str] = set()
    for raw_url in urls:
        url = (raw_url or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        saved = _download_cover_image(url, dest_path, timeout=timeout)
        if saved is not None:
            return saved
    return None


def _collect_ranked_metadata_records(
    *,
    title: str,
    authors: list[str] | None = None,
    asin: str = "",
    query_override: str = "",
    timeout: int = 8,
    per_provider_limit: int = 5,
    prefer_kindle: bool = True,
) -> tuple[str, list[str], list[tuple[Any, int, bool, int]]]:
    """Query built-in English/international providers in parallel and rank with Kindle/Amazon priority."""
    core = search_core_title(title)
    author_list = [a.strip() for a in (authors or []) if a and a.strip()]
    first_author = author_list[0] if author_list else ""
    primary_query = (query_override or "").strip() or (f"{core} {first_author}".strip() if first_author else core)
    if not primary_query:
        return core, author_list, []

    from .. import search_metadata

    preferred_ids = ("amazon", "google", "openlibrary", "hardcover", "ibdb")
    providers_by_id = {getattr(p, "__id__", ""): p for p in search_metadata.cl}
    providers = [providers_by_id[pid] for pid in preferred_ids if pid in providers_by_id]
    if not providers:
        providers = list(search_metadata.cl)[:4]

    raw_items: list[tuple[Any, int]] = []
    search_queries: list[str] = [primary_query]
    if not query_override:
        if first_author and core and core != primary_query:
            search_queries.append(core)
        short_q = _short_meaningful_query(core, target_sig_words=3)
        if short_q and short_q not in search_queries:
            search_queries.append(short_q)

    scored: list[tuple[Any, int, bool, int]] = []
    if providers:
        for q_try in search_queries:
            batch: list[tuple[Any, int]] = []
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(providers), 6)) as pool:
                futures = [pool.submit(p.search, q_try, "", "en") for p in providers]
                done, _ = concurrent.futures.wait(futures, timeout=timeout)
                for fut in done:
                    try:
                        res = fut.result()
                        if res:
                            for idx, rec in enumerate(res[:per_provider_limit]):
                                batch.append((rec, idx))
                    except Exception:
                        continue
            raw_items.extend(batch)
            # Only stop trying fallback queries once we have at least one title-relevant match
            has_relevant = any(
                _score_metadata_record(
                    rec,
                    core or primary_query,
                    author_list,
                    asin=asin,
                    prefer_kindle=prefer_kindle,
                    provider_rank=idx,
                )
                > 0
                for rec, idx in batch
            )
            if has_relevant:
                break

    for rec, provider_rank in raw_items:
        score = _score_metadata_record(
            rec,
            core or primary_query,
            author_list,
            asin=asin,
            prefer_kindle=prefer_kindle,
            provider_rank=provider_rank,
        )
        scored.append((rec, score, _is_kindle_record(rec), provider_rank))

    scored.sort(key=lambda item: (item[1], 1 if item[2] else 0, -item[3]), reverse=True)
    return core, author_list, scored


def search_metadata_candidates(
    *,
    title: str,
    authors: list[str] | None = None,
    asin: str = "",
    query_override: str = "",
    timeout: int = 8,
    limit: int = 18,
) -> list[dict[str, Any]]:
    """Return a ranked list of online metadata candidates with the first Kindle/Amazon match prioritized."""
    try:
        _, _, scored = _collect_ranked_metadata_records(
            title=title,
            authors=authors,
            asin=asin,
            query_override=query_override,
            timeout=timeout,
            per_provider_limit=6,
            prefer_kindle=True,
        )
    except Exception as exc:
        log.debug("Metadata candidate search failed for %r: %s", title, exc)
        return []

    seen: set[tuple[str, str, str]] = set()
    results: list[dict[str, Any]] = []
    for rec, score, is_kindle, provider_rank in scored:
        item = _serialize_metadata_candidate(rec, score=score, is_kindle=is_kindle, rank=provider_rank)
        dedupe_key = (item["source_id"].lower(), normalize_key(item["title"]), item["cover"])
        if not item["title"] or dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        results.append(item)
        if len(results) >= limit:
            break
    return results


def build_opf_and_cover_from_candidate(
    candidate: dict[str, Any],
    *,
    fallback_title: str,
    fallback_authors: list[str] | None = None,
    asin: str = "",
    dest_dir: Path,
    timeout: int = 8,
) -> tuple[Path, Path | None, str]:
    """Build OPF XML and download cover image for a user-selected metadata candidate dict."""
    from types import SimpleNamespace

    record = SimpleNamespace(
        title=candidate.get("title") or fallback_title,
        authors=candidate.get("authors") or (fallback_authors or []),
        description=candidate.get("description") or "",
        publisher=candidate.get("publisher") or "",
        publishedDate=candidate.get("publishedDate") or "",
        tags=candidate.get("tags") or [],
        languages=candidate.get("languages") or [],
        series=candidate.get("series") or "",
        series_index=candidate.get("series_index"),
        rating=candidate.get("rating"),
        identifiers=candidate.get("identifiers") or {},
        cover=candidate.get("cover") or "",
    )
    opf_path = dest_dir / "selected_metadata.opf"
    cover_path = dest_dir / "selected_cover.jpg"
    opf_xml = build_opf_from_record(
        record,
        fallback_title=fallback_title,
        fallback_authors=fallback_authors or [],
        asin=asin,
    )
    opf_path.write_text(opf_xml, encoding="utf-8")

    cover_urls: list[str] = []
    if record.cover:
        cover_urls.append(str(record.cover))
    idents = dict(record.identifiers or {})
    for key in ("isbn", "isbn13", "isbn10"):
        raw_isbn = re.sub(r"[^0-9Xx]", "", str(idents.get(key) or ""))
        if len(raw_isbn) in (10, 13):
            cover_urls.append(f"https://covers.openlibrary.org/b/isbn/{raw_isbn}-L.jpg?default=false")

    saved_cover = _try_download_any_cover(cover_urls, cover_path, timeout=timeout)
    resolved_title = str(record.title or fallback_title).strip()
    return opf_path, saved_cover, resolved_title


def fetch_online_metadata_and_cover(
    *,
    title: str,
    authors: list[str] | None = None,
    asin: str = "",
    dest_dir: Path,
    fetcher_path: str | None = None,
    timeout: int = 8,
) -> tuple[Path | None, Path | None, str | None]:
    """Fetch full metadata (title, pubdate, tags, description, publisher, cover) quickly in parallel.

    Prioritizes the first Amazon/Kindle match when available and fills missing fields from
    Google Books / Open Library / Hardcover, with a single-shot fallback to Calibre's
    ``fetch-ebook-metadata``. Returns ``(opf_path, cover_path, resolved_title)``.
    """
    core = search_core_title(title)
    author_list = [a.strip() for a in (authors or []) if a and a.strip()]
    first_author = author_list[0] if author_list else ""
    query = f"{core} {first_author}".strip() if first_author else core
    if not query:
        return None, None, None

    opf_path = dest_dir / "fetched_metadata.opf"
    cover_path = dest_dir / "fetched_cover.jpg"

    # 1) Fast parallel search via built-in English/international metadata providers (Kindle/Amazon prioritized)
    try:
        _, _, scored = _collect_ranked_metadata_records(
            title=title,
            authors=author_list,
            asin=asin,
            timeout=timeout,
            per_provider_limit=5,
            prefer_kindle=True,
        )

        # Reject unrelated books (score <= 0) so auto-import/refresh never overwrites the real title
        scored = [item for item in scored if item[1] > 0]

        if scored:
            ranked = [item[0] for item in scored]
            best = ranked[0]
            cover_urls: list[str] = []
            if getattr(best, "cover", ""):
                cover_urls.append(str(best.cover))
            # Merge missing fields (pubdate, tags, description, publisher, cover) from matching candidates
            best_core_norm = normalize_key(search_core_title(getattr(best, "title", "")))
            for other in ranked[1:]:
                other_core_norm = normalize_key(search_core_title(getattr(other, "title", "")))
                if other_core_norm != best_core_norm:
                    continue
                if getattr(other, "cover", ""):
                    cover_urls.append(str(other.cover))
                if not normalize_pubdate(getattr(best, "publishedDate", "") or "") and normalize_pubdate(
                    getattr(other, "publishedDate", "") or ""
                ):
                    best.publishedDate = other.publishedDate
                if not getattr(best, "tags", None) and getattr(other, "tags", None):
                    best.tags = other.tags
                if not getattr(best, "description", "") and getattr(other, "description", ""):
                    best.description = other.description
                if not getattr(best, "publisher", "") and getattr(other, "publisher", ""):
                    best.publisher = other.publisher

            # Add Open Library ISBN cover fallback whenever an ISBN is available
            idents = dict(getattr(best, "identifiers", None) or {})
            for key in ("isbn", "isbn13", "isbn10"):
                raw_isbn = re.sub(r"[^0-9Xx]", "", str(idents.get(key) or ""))
                if len(raw_isbn) in (10, 13):
                    cover_urls.append(f"https://covers.openlibrary.org/b/isbn/{raw_isbn}-L.jpg?default=false")

            opf_xml = build_opf_from_record(
                best,
                fallback_title=core,
                fallback_authors=author_list,
                asin=asin,
            )
            opf_path.write_text(opf_xml, encoding="utf-8")
            saved_cover = _try_download_any_cover(cover_urls, cover_path, timeout=timeout)
            # If online providers returned metadata but cover failed, try Calibre's fetch-ebook-metadata for cover only
            if saved_cover is None:
                binary = resolve_calibre_binary("fetch-ebook-metadata", fetcher_path)
                if binary:
                    cov_cmd = [binary, "--title", (getattr(best, "title", "") or core), "--cover", str(cover_path), "--timeout", "8"]
                    best_authors = getattr(best, "authors", None) or author_list
                    if best_authors:
                        cov_cmd.extend(["--authors", str(best_authors[0])])
                    try:
                        subprocess.run(cov_cmd, capture_output=True, text=True, timeout=12, check=False)
                        if cover_path.is_file() and cover_path.stat().st_size > 500:
                            saved_cover = cover_path
                    except (subprocess.TimeoutExpired, OSError):
                        pass
            resolved_title = (getattr(best, "title", "") or core).strip()
            return opf_path, saved_cover, resolved_title
    except Exception as exc:
        log.debug("Fast metadata provider lookup failed for %r: %s", query, exc)

    # 2) Single fast fallback to Calibre's fetch-ebook-metadata CLI
    binary = resolve_calibre_binary("fetch-ebook-metadata", fetcher_path)
    if not binary:
        return None, None, None

    cmd = [binary, "--title", core, "--opf", str(opf_path), "--cover", str(cover_path), "--timeout", str(timeout)]
    if first_author:
        cmd.extend(["--authors", first_author])
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 5, check=False)
        has_opf = opf_path.is_file() and opf_path.stat().st_size > 0
        has_cover = cover_path.is_file() and cover_path.stat().st_size > 0
        if proc.returncode == 0 and (has_opf or has_cover):
            if has_opf:
                opf_text = opf_path.read_text(encoding="utf-8", errors="ignore")
                m_title = re.search(r"<dc:title[^>]*>(.*?)</dc:title>", opf_text, re.IGNORECASE | re.DOTALL)
                if m_title:
                    opf_title = re.sub(r"<[^>]+>", "", m_title.group(1)).strip()
                    if opf_title and _title_similarity(core, opf_title) < 0.45:
                        log.warning(
                            "Rejecting unrelated fetch-ebook-metadata match %r for requested book %r",
                            opf_title,
                            core,
                        )
                        return None, None, None
            return (opf_path if has_opf else None, cover_path if has_cover else None, core)
    except (subprocess.TimeoutExpired, OSError):
        pass

    return None, None, None


def import_kindle_book_to_library(
    device_path: str,
    *,
    convert_to: str = "original",
    title: str = "",
    authors: list[str] | None = None,
    client: KindleBridgeClient | None = None,
    library_root: Path | None = None,
    ingest_dir: Path | None = None,
    converter_path: str | None = None,
    calibredb_path: str | None = None,
    fetcher_path: str | None = None,
    fetch_metadata: bool = True,
    on_book_added: Any = None,
) -> dict[str, Any]:
    """Download a book from the Kindle and import the file + full metadata + cover into Calibre.

    Adds the file directly into the Calibre library via ``calibredb add`` (so both DRM-free books
    and Kindle Store ``.kfx`` files are stored with full metadata and cover.jpg, identical to other
    Calibre library books). Falls back to CWA's ingest folder only if ``calibredb`` is unavailable.
    """
    target_fmt = (convert_to or "original").lower().strip()
    if target_fmt not in IMPORT_TARGET_FORMATS:
        raise KindleServiceError(f"Unsupported import format: {convert_to}")

    bridge = client or KindleBridgeClient()
    try:
        filename, raw_bytes = bridge.download_book(device_path)
    except KindleBridgeError as exc:
        raise KindleServiceError(str(exc)) from exc

    asin = extract_asin_from_filename(device_path) or extract_asin_from_filename(filename)
    cleaned_title = clean_kindle_title(title, filename or device_path)
    author_list = [a.strip() for a in (authors or []) if isinstance(a, str) and a.strip()]

    converted = False
    calibredb_bin = resolve_calibre_binary("calibredb", calibredb_path)
    lib_dir = library_root
    if lib_dir is None and calibredb_bin:
        try:
            raw_book_path = config.get_book_path()
            lib_dir = Path(raw_book_path) if raw_book_path else None
        except Exception:
            lib_dir = None

    with tempfile.TemporaryDirectory(prefix="kindle-import-") as tmpdir:
        tmp_path = Path(tmpdir)
        downloaded = tmp_path / os.path.basename(filename)
        downloaded.write_bytes(raw_bytes)
        src_ext = downloaded.suffix.lstrip(".").lower()

        final_file = downloaded
        if target_fmt != "original" and src_ext != target_fmt and src_ext not in KFX_CATALOG_ONLY_FORMATS:
            final_file = convert_ebook_file(
                downloaded,
                target_fmt,
                tmp_path,
                converter_path=converter_path,
            )
            converted = True

        # Preferred path: add directly to Calibre library with full metadata + cover.jpg
        if calibredb_bin and lib_dir and lib_dir.is_dir():
            add_cmd = [
                calibredb_bin,
                "add",
                str(final_file),
                "--automerge",
                "new_record",
                f"--library-path={lib_dir}",
            ]
            if cleaned_title:
                add_cmd.extend(["--title", cleaned_title])
            if author_list:
                add_cmd.extend(["--authors", " & ".join(author_list)])
            if asin:
                add_cmd.extend(["--identifier", f"amazon:{asin}"])

            try:
                add_proc = run_calibredb(add_cmd, timeout=120, retries=1)
            except (subprocess.TimeoutExpired, OSError) as exc:
                raise KindleServiceError(f"Could not add book to Calibre library: {exc}") from exc

            book_id = _parse_calibredb_added_id(add_proc.stdout + "\n" + add_proc.stderr)
            if add_proc.returncode != 0 and book_id is None:
                detail = (add_proc.stderr or add_proc.stdout or "").strip()
                raise KindleServiceError(f"Calibre import failed: {detail[:300]}")
            if callable(on_book_added):
                try:
                    on_book_added(book_id)
                except Exception:
                    pass

            metadata_enriched = False
            has_cover = False
            final_title = cleaned_title
            if book_id is not None and fetch_metadata:
                opf_path, cover_path, resolved_title = fetch_online_metadata_and_cover(
                    title=cleaned_title,
                    authors=author_list,
                    asin=asin,
                    dest_dir=tmp_path,
                    fetcher_path=fetcher_path,
                )
                if resolved_title:
                    final_title = resolved_title
                # Apply OPF metadata and cover in a single calibredb set_metadata call
                if opf_path is not None or cover_path is not None:
                    meta_cmd = [calibredb_bin, "set_metadata", str(book_id)]
                    if opf_path is not None:
                        meta_cmd.append(str(opf_path))
                    if cover_path is not None:
                        meta_cmd.extend(["--field", f"cover:{cover_path}"])
                    meta_cmd.append(f"--library-path={lib_dir}")
                    meta_proc = run_calibredb(meta_cmd, timeout=60, retries=1)
                    if meta_proc.returncode == 0:
                        metadata_enriched = opf_path is not None
                        has_cover = cover_path is not None

            return {
                "mode": "calibre",
                "book_id": book_id,
                "title": final_title,
                "filename": final_file.name,
                "format": final_file.suffix.lstrip(".").upper(),
                "converted": converted,
                "metadata_enriched": metadata_enriched,
                "has_cover": has_cover,
                "asin": asin,
            }

        # Fallback when calibredb is not available (e.g. unit test without Calibre binaries)
        dest_root = resolve_ingest_dir(str(ingest_dir) if ingest_dir is not None else None)
        try:
            dest_root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise KindleServiceError(f"Could not access ingest folder {dest_root}: {exc}") from exc

        dest_file = dest_root / final_file.name
        counter = 1
        while dest_file.exists():
            dest_file = dest_root / f"{final_file.stem}_{counter}{final_file.suffix}"
            counter += 1

        staged = dest_root / f".{dest_file.name}.part"
        staged.write_bytes(final_file.read_bytes())
        staged.replace(dest_file)

    return {
        "mode": "ingest",
        "book_id": None,
        "title": cleaned_title,
        "filename": dest_file.name,
        "format": dest_file.suffix.lstrip(".").upper(),
        "converted": converted,
        "metadata_enriched": False,
        "has_cover": False,
        "ingest_path": str(dest_file),
    }
