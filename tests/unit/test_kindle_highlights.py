# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from cps import ub
from cps.kindle_usb.highlights import (
    export_highlights_markdown,
    import_clippings_text,
    parse_kindle_clippings,
)
from cps.kindle_usb.highlights_model import BookHighlight

SAMPLE_CLIPPINGS = """\ufeffDune (Frank Herbert)
- Your Highlight on page 12 | Location 180-182 | Added on Friday, November 27, 2026 9:15:22 PM

I must not fear. Fear is the mind-killer.
==========
Dune (Frank Herbert)
- Your Note on page 12 | Location 182 | Added on Friday, November 27, 2026 9:16:00 PM

Iconic Bene Gesserit litany.
==========
Founding Brothers: The Revolutionary Generation (Joseph J. Ellis)
- Your Highlight on Location 402-405 | Added on Saturday, November 28, 2026 10:00:00 AM

No one present at the creation imagined the republic would last without compromise.
==========
Empty Bookmark Book (Someone)
- Your Bookmark on Location 10 | Added on Saturday, November 28, 2026 10:05:00 AM


==========
"""


@pytest.mark.unit
def test_parse_kindle_clippings_extracts_highlights_and_notes():
    entries = parse_kindle_clippings(SAMPLE_CLIPPINGS)
    assert len(entries) == 3
    assert entries[0]["book_title"] == "Dune"
    assert entries[0]["book_author"] == "Frank Herbert"
    assert entries[0]["kind"] == "highlight"
    assert "Fear is the mind-killer" in entries[0]["content"]
    assert entries[1]["kind"] == "note"
    assert entries[2]["book_title"] == "Founding Brothers: The Revolutionary Generation"


@pytest.mark.unit
def test_import_clippings_links_calibre_books_dedupes_and_exports_md():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    ub.Base.metadata.create_all(engine)
    sess = sessionmaker(bind=engine)()

    calibre_books = [
        SimpleNamespace(id=1, title="Dune"),
        SimpleNamespace(id=14, title="Founding Brothers"),
    ]
    try:
        first = import_clippings_text(
            SAMPLE_CLIPPINGS,
            session=sess,
            calibre_books=calibre_books,
            external_books=[],
        )
        assert first == {"parsed": 3, "imported": 3, "skipped": 0}

        # Re-importing the exact same file skips all 3 duplicates
        second = import_clippings_text(
            SAMPLE_CLIPPINGS,
            session=sess,
            calibre_books=calibre_books,
            external_books=[],
        )
        assert second == {"parsed": 3, "imported": 0, "skipped": 3}

        rows = sess.query(BookHighlight).order_by(BookHighlight.id.asc()).all()
        assert len(rows) == 3
        assert rows[0].calibre_book_id == 1
        assert rows[2].calibre_book_id == 14  # Matched via core title!

        md = export_highlights_markdown(rows)
        assert "# GhoLib 👻 Highlights & Notes" in md
        assert "## Dune — *Frank Herbert*" in md
        assert "> I must not fear. Fear is the mind-killer." in md
    finally:
        sess.close()
        engine.dispose()
