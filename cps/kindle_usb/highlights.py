# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

"""Parser, deduplicating importer, and Markdown exporter for Kindle My Clippings.txt."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from typing import Any

from .. import calibre_db, db, ub
from ..external_books.models import ExternalBook
from .client import KindleBridgeClient, KindleBridgeError
from .highlights_model import BookHighlight
from .service import normalize_key, search_core_title

CLIPPING_SEPARATOR = "=========="
TITLE_AUTHOR_RE = re.compile(r"^(?P<title>.+?)\s*\((?P<author>[^()]+)\)\s*$")
ADDED_ON_RE = re.compile(r"Added on\s+(.+)$", re.IGNORECASE)


def _compute_hash(book_title: str, kind: str, location: str, content: str) -> str:
    raw = f"{normalize_key(book_title)}|{kind}|{location.strip().lower()}|{content.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def parse_kindle_clippings(raw_text: str) -> list[dict[str, str]]:
    """Parse Amazon Kindle ``My Clippings.txt`` into structured highlight/note entries."""
    cleaned = (raw_text or "").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    entries: list[dict[str, str]] = []

    for block in cleaned.split(CLIPPING_SEPARATOR):
        lines = [line.strip("\ufeff").strip() for line in block.strip().split("\n")]
        non_empty = [line for line in lines if line]
        if len(non_empty) < 2:
            continue

        header = non_empty[0]
        meta_line = non_empty[1]
        body = "\n".join(non_empty[2:]).strip()

        # Skip empty bookmarks or clipping limit notices
        if not body or body.startswith("<You have reached the clipping limit"):
            continue

        title = header
        author = ""
        m_title = TITLE_AUTHOR_RE.match(header)
        if m_title:
            title = m_title.group("title").strip()
            author = m_title.group("author").strip()

        meta_lower = meta_line.lower()
        if "your note" in meta_lower:
            kind = "note"
        elif "your bookmark" in meta_lower:
            kind = "bookmark"
        else:
            kind = "highlight"

        highlighted_at = ""
        m_date = ADDED_ON_RE.search(meta_line)
        if m_date:
            highlighted_at = m_date.group(1).strip()

        # Extract location/page segment before "| Added on"
        loc_part = meta_line.lstrip("-").strip()
        if "|" in loc_part:
            parts = [p.strip() for p in loc_part.split("|")]
            loc_parts = [p for p in parts if not p.lower().startswith("added on")]
            location = " · ".join(loc_parts)
        else:
            location = ""

        entries.append(
            {
                "book_title": title[:300],
                "book_author": author[:300],
                "kind": kind,
                "location": location[:120],
                "highlighted_at": highlighted_at[:64],
                "content": body,
            }
        )

    return entries


def _build_book_lookup(calibre_books: list[Any], external_books: list[Any]):
    cal_by_norm: dict[str, int] = {}
    ext_by_norm: dict[str, int] = {}

    for b in calibre_books:
        full = normalize_key(getattr(b, "title", ""))
        core = normalize_key(search_core_title(getattr(b, "title", "")))
        if full:
            cal_by_norm.setdefault(full, int(b.id))
        if core:
            cal_by_norm.setdefault(core, int(b.id))

    for b in external_books:
        full = normalize_key(getattr(b, "title", ""))
        core = normalize_key(search_core_title(getattr(b, "title", "")))
        if full:
            ext_by_norm.setdefault(full, int(b.id))
        if core:
            ext_by_norm.setdefault(core, int(b.id))

    return cal_by_norm, ext_by_norm


def import_clippings_text(
    raw_text: str,
    *,
    session=None,
    calibre_books: list[Any] | None = None,
    external_books: list[Any] | None = None,
    source: str = "kindle_clippings",
) -> dict[str, int]:
    """Parse and upsert Kindle clippings into ``book_highlight``, auto-linking to library books."""
    db_sess = session or ub.session
    parsed = parse_kindle_clippings(raw_text)
    if not parsed:
        return {"parsed": 0, "imported": 0, "skipped": 0}

    if calibre_books is None:
        try:
            calibre_books = calibre_db.session.query(db.Books).all()
        except Exception:
            calibre_books = []
    if external_books is None:
        try:
            external_books = db_sess.query(ExternalBook).all()
        except Exception:
            external_books = []

    cal_map, ext_map = _build_book_lookup(calibre_books, external_books)

    existing_hashes = {
        row[0] for row in db_sess.query(BookHighlight.content_hash).all()
    }

    imported = 0
    skipped = 0
    seen_batch: set[str] = set()

    for item in parsed:
        h = _compute_hash(item["book_title"], item["kind"], item["location"], item["content"])
        if h in existing_hashes or h in seen_batch:
            skipped += 1
            continue
        seen_batch.add(h)

        norm = normalize_key(item["book_title"])
        core = normalize_key(search_core_title(item["book_title"]))
        cal_id = cal_map.get(norm) or cal_map.get(core)
        ext_id = None if cal_id is not None else (ext_map.get(norm) or ext_map.get(core))

        rec = BookHighlight(
            content_hash=h,
            book_title=item["book_title"],
            book_author=item["book_author"],
            calibre_book_id=cal_id,
            external_book_id=ext_id,
            kind=item["kind"],
            location=item["location"],
            highlighted_at=item["highlighted_at"],
            content=item["content"],
            source=source,
        )
        db_sess.add(rec)
        imported += 1

    if imported:
        db_sess.commit()

    return {"parsed": len(parsed), "imported": imported, "skipped": skipped}


def sync_clippings_from_kindle(client: KindleBridgeClient | None = None, session=None) -> dict[str, Any]:
    """Download ``My Clippings.txt`` from a connected Kindle via the host bridge and import it."""
    bridge = client or KindleBridgeClient()
    candidates = (
        "/Volumes/Kindle/documents/My Clippings.txt",
        "documents/My Clippings.txt",
    )
    raw_bytes = None
    last_err = None
    for path in candidates:
        try:
            _name, data = bridge.download_book(path)
            raw_bytes = data
            break
        except KindleBridgeError as exc:
            last_err = str(exc)

    if raw_bytes is None:
        raise RuntimeError(
            last_err or "Could not find 'documents/My Clippings.txt' on the connected Kindle."
        )

    text = raw_bytes.decode("utf-8", errors="replace")
    stats = import_clippings_text(text, session=session, source="kindle_clippings")
    return stats


def export_highlights_markdown(highlights: list[BookHighlight]) -> str:
    """Render highlights grouped by book as clean Obsidian/Markdown."""
    grouped: dict[tuple[str, str], list[BookHighlight]] = defaultdict(list)
    for h in highlights:
        grouped[(h.book_title, h.book_author)].append(h)

    lines = ["# GhoLib 👻 Highlights & Notes", ""]
    for (title, author), items in sorted(grouped.items(), key=lambda kv: kv[0][0].lower()):
        heading = f"## {title}" + (f" — *{author}*" if author else "")
        lines.append(heading)
        lines.append("")
        for item in items:
            meta = " · ".join(p for p in (item.location, item.highlighted_at) if p)
            lines.append(f"> {item.content}")
            if item.note:
                lines.append(f"> **Note:** {item.note}")
            if meta:
                lines.append(f"— _{meta}_")
            lines.append("")
    return "\n".join(lines).strip() + "\n"
