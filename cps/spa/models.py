# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

"""SQLAlchemy models for GhoLib reading/watching status and progress tracking."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Float, Integer, String, Text, UniqueConstraint

from ..ub import Base

BOOK_STATUSES = ("unread", "reading", "finished", "dnf")
MOVIE_STATUSES = ("unwatched", "watching", "watched")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class MediaStatus(Base):
    """Per-item reading/watching status and progress percentage stored in app.db."""

    __tablename__ = "media_status"
    __table_args__ = (UniqueConstraint("media_kind", "item_id", name="uq_media_status_item"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    media_kind = Column(String(20), nullable=False, index=True)  # calibre | personal | movie
    item_id = Column(Integer, nullable=False, index=True)
    status = Column(String(20), nullable=False, default="unread", index=True)
    progress_pct = Column(Integer, nullable=False, default=0)
    finished_at = Column(String(32), nullable=False, default="")
    updated_at = Column(DateTime, nullable=False, default=_utc_now, onupdate=_utc_now)

    def to_dict(self) -> dict:
        return {
            "media_kind": self.media_kind,
            "item_id": int(self.item_id),
            "status": self.status,
            "progress_pct": int(self.progress_pct or 0),
            "finished_at": self.finished_at or "",
            "updated_at": self.updated_at.isoformat() if self.updated_at else "",
        }


class MediaReview(Base):
    """Per-user companion review (spoiler-free + spoiler-protected) for books and movies."""

    __tablename__ = "media_review"
    __table_args__ = (UniqueConstraint("user_id", "media_kind", "item_id", name="uq_media_review_user_item"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    user_name = Column(String(120), nullable=False, default="")
    media_kind = Column(String(20), nullable=False, index=True)  # calibre | personal | movie
    item_id = Column(Integer, nullable=False, index=True)
    rating = Column(Float, nullable=True)  # 0.5 .. 5.0
    verdict = Column(String(80), nullable=False, default="")
    spoiler_free = Column(Text, nullable=False, default="")
    spoiler_text = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=_utc_now)
    updated_at = Column(DateTime, nullable=False, default=_utc_now, onupdate=_utc_now)

    def to_dict(self, *, current_user_id: int | None = None) -> dict:
        return {
            "id": int(self.id) if self.id is not None else 0,
            "user_id": int(self.user_id),
            "user_name": self.user_name or "Reader",
            "is_mine": current_user_id is not None and int(self.user_id) == int(current_user_id),
            "media_kind": self.media_kind,
            "item_id": int(self.item_id),
            "rating": float(self.rating) if self.rating is not None else None,
            "verdict": self.verdict or "",
            "spoiler_free": self.spoiler_free or "",
            "spoiler_text": self.spoiler_text or "",
            "has_spoilers": bool((self.spoiler_text or "").strip()),
            "created_at": self.created_at.isoformat() if self.created_at else "",
            "updated_at": self.updated_at.isoformat() if self.updated_at else "",
        }


class CommunityReview(Base):
    """Cached community reviews downloaded from TMDB / book providers, classified into spoiler-free vs spoiler."""

    __tablename__ = "community_review"
    __table_args__ = (
        UniqueConstraint("media_kind", "item_id", "source", "external_id", name="uq_community_review_ext"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    media_kind = Column(String(20), nullable=False, index=True)  # calibre | personal | movie
    item_id = Column(Integer, nullable=False, index=True)
    source = Column(String(40), nullable=False, default="TMDB")
    external_id = Column(String(120), nullable=False, default="")
    author = Column(String(160), nullable=False, default="")
    rating = Column(Float, nullable=True)  # 0.5 .. 5.0
    is_spoiler = Column(Integer, nullable=False, default=0)  # 0 = spoiler-free, 1 = contains spoilers
    content = Column(Text, nullable=False, default="")
    url = Column(String(1000), nullable=False, default="")
    published_at = Column(String(32), nullable=False, default="")
    fetched_at = Column(DateTime, nullable=False, default=_utc_now)

    def to_dict(self) -> dict:
        return {
            "id": int(self.id) if self.id is not None else 0,
            "media_kind": self.media_kind,
            "item_id": int(self.item_id),
            "source": self.source or "TMDB",
            "external_id": self.external_id or "",
            "author": self.author or "Reviewer",
            "rating": float(self.rating) if self.rating is not None else None,
            "is_spoiler": bool(self.is_spoiler),
            "content": self.content or "",
            "url": self.url or "",
            "published_at": self.published_at or "",
        }


class BookPageCount(Base):
    """Cached or user-edited page count per book (Calibre or personal) for sorting by length."""

    __tablename__ = "book_page_count"
    __table_args__ = (UniqueConstraint("media_kind", "item_id", name="uq_book_page_count_item"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    media_kind = Column(String(20), nullable=False, index=True)  # calibre | personal
    item_id = Column(Integer, nullable=False, index=True)
    page_count = Column(Integer, nullable=False)
    source = Column(String(40), nullable=False, default="estimated")  # calibre | ade | apnx | epub | pdf | cbz | google_books | openlibrary | manual
    updated_at = Column(DateTime, nullable=False, default=_utc_now, onupdate=_utc_now)


class BookRating(Base):
    """Cached online or user-edited rating (0.5..5.0) & vote count per book (Calibre or personal)."""

    __tablename__ = "book_rating"
    __table_args__ = (UniqueConstraint("media_kind", "item_id", name="uq_book_rating_item"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    media_kind = Column(String(20), nullable=False, index=True)  # calibre | personal
    item_id = Column(Integer, nullable=False, index=True)
    rating = Column(Float, nullable=False)  # 0.5 .. 5.0
    ratings_count = Column(Integer, nullable=True)
    source = Column(String(40), nullable=False, default="openlibrary")  # google_books | openlibrary | calibre | manual
    updated_at = Column(DateTime, nullable=False, default=_utc_now, onupdate=_utc_now)


TV_STREAMING_SERVICES = (
    "HBO / Max",
    "Netflix",
    "Amazon Prime",
    "Apple TV+",
    "Disney+",
    "Hulu",
    "Paramount+",
    "Peacock",
    "Other",
)


class TvShow(Base):
    """One TV show / series tracked in GhoLib with its primary streaming service."""

    __tablename__ = "tv_show"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(300), nullable=False, index=True)
    tagline = Column(String(500), default="")
    overview = Column(Text, default="")
    first_air_date = Column(String(10), default="", index=True)
    seasons = Column(Integer, nullable=True)
    episodes = Column(Integer, nullable=True)
    creator = Column(String(300), default="")
    cast_members = Column(Text, default="")
    genres = Column(String(300), default="")
    tmdb_id = Column(Integer, nullable=True, index=True)
    tmdb_rating = Column(Float, nullable=True)
    personal_rating = Column(Float, nullable=True)  # 0.5 .. 5.0
    streaming_service = Column(String(60), nullable=False, default="HBO / Max", index=True)
    status = Column(String(20), nullable=False, default="unwatched", index=True)  # unwatched | watching | watched
    current_season = Column(Integer, nullable=True)
    current_episode = Column(Integer, nullable=True)
    poster_url = Column(String(500), default="")
    backdrop_url = Column(String(500), default="")
    trailer_url = Column(String(300), default="")
    notes = Column(Text, default="")
    created_at = Column(DateTime, nullable=False, default=_utc_now, index=True)
    updated_at = Column(DateTime, nullable=False, default=_utc_now, onupdate=_utc_now)

    def to_dict(self) -> dict:
        cs = int(self.current_season) if self.current_season is not None else None
        ce = int(self.current_episode) if self.current_episode is not None else None
        ep_label = f"S{cs or 1:02d} E{ce or 1:02d}" if (cs is not None or ce is not None) else ""
        return {
            "id": int(self.id) if self.id is not None else 0,
            "title": self.title or "",
            "tagline": self.tagline or "",
            "overview": self.overview or "",
            "first_air_date": self.first_air_date or "",
            "release_year": (self.first_air_date or "")[:4],
            "seasons": int(self.seasons) if self.seasons is not None else None,
            "episodes": int(self.episodes) if self.episodes is not None else None,
            "creator": self.creator or "",
            "cast_members": self.cast_members or "",
            "genres": self.genres or "",
            "tmdb_id": int(self.tmdb_id) if self.tmdb_id is not None else None,
            "tmdb_rating": float(self.tmdb_rating) if self.tmdb_rating is not None else None,
            "personal_rating": float(self.personal_rating) if self.personal_rating is not None else None,
            "streaming_service": self.streaming_service or "Other",
            "status": self.status or "unwatched",
            "current_season": cs,
            "current_episode": ce,
            "episode_progress": ep_label,
            "poster_url": self.poster_url or "",
            "backdrop_url": self.backdrop_url or "",
            "trailer_url": self.trailer_url or "",
            "notes": self.notes or "",
            "added_at": self.created_at.isoformat() if self.created_at else "",
        }


def ensure_tv_show_columns(engine) -> None:
    """Safely add newly introduced columns to an existing tv_show table in app.db."""
    extra_cols = (
        ("tagline", "VARCHAR(500) DEFAULT ''"),
        ("cast_members", "TEXT DEFAULT ''"),
        ("backdrop_url", "VARCHAR(500) DEFAULT ''"),
        ("trailer_url", "VARCHAR(300) DEFAULT ''"),
        ("current_season", "INTEGER"),
        ("current_episode", "INTEGER"),
    )
    try:
        with engine.begin() as conn:
            existing = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(tv_show)").fetchall()}
            if not existing:
                return
            for col_name, col_def in extra_cols:
                if col_name not in existing:
                    conn.exec_driver_sql(f"ALTER TABLE tv_show ADD COLUMN {col_name} {col_def}")
    except Exception:
        pass
