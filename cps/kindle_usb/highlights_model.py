# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

"""SQLAlchemy model for Kindle & physical-book highlights and notes in app.db."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Integer, String, Text

from ..ub import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class BookHighlight(Base):
    """One highlight, quote, or note imported from Kindle My Clippings.txt or added manually."""

    __tablename__ = "book_highlight"

    id = Column(Integer, primary_key=True, autoincrement=True)
    content_hash = Column(String(64), nullable=False, unique=True, index=True)
    book_title = Column(String(300), nullable=False, index=True)
    book_author = Column(String(300), nullable=False, default="")
    calibre_book_id = Column(Integer, nullable=True, index=True)
    external_book_id = Column(Integer, nullable=True, index=True)
    kind = Column(String(20), nullable=False, default="highlight")  # highlight | note | bookmark
    location = Column(String(120), nullable=False, default="")
    highlighted_at = Column(String(64), nullable=False, default="")
    content = Column(Text, nullable=False, default="")
    note = Column(Text, nullable=False, default="")
    source = Column(String(32), nullable=False, default="kindle_clippings")
    created_at = Column(DateTime, nullable=False, default=_utc_now, index=True)

    def to_dict(self) -> dict:
        return {
            "id": int(self.id),
            "book_title": self.book_title,
            "book_author": self.book_author,
            "calibre_book_id": self.calibre_book_id,
            "external_book_id": self.external_book_id,
            "kind": self.kind,
            "location": self.location,
            "highlighted_at": self.highlighted_at,
            "content": self.content,
            "note": self.note,
            "source": self.source,
            "created_at": self.created_at.isoformat() if self.created_at else "",
        }
