# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

"""SPA entrypoint and JSON APIs (/api/v2/...) for GhoLib's React + Tailwind frontend."""

from __future__ import annotations

import concurrent.futures
import html
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import bleach
import requests
from flask import Blueprint, Response, abort, current_app, jsonify, redirect, request, send_from_directory, url_for
from flask_wtf.csrf import generate_csrf
from sqlalchemy.orm import joinedload
from werkzeug.security import check_password_hash, generate_password_hash

from .. import calibre_db, config, db, helper, logger, ub
from ..cw_login import current_user, login_user, logout_user
from ..external_books.models import ExternalBook
from ..kindle_usb.client import KindleBridgeClient, KindleBridgeError
from ..kindle_usb.highlights import (
    _compute_hash,
    export_highlights_markdown,
    import_clippings_text,
    sync_clippings_from_kindle,
)
from ..kindle_usb.highlights_model import BookHighlight
from ..kindle_usb.service import (
    IMPORT_TARGET_FORMATS,
    SEND_TARGET_FORMATS,
    annotate_library_and_device_books,
    format_bytes,
    generate_worddumb_for_book,
    get_book_worddumb_status,
    import_kindle_book_to_library,
    normalize_key,
    send_calibre_book_to_kindle,
)
from ..media.links import library_links
from ..movie_library.metadata import TMDBClient
from ..movie_library.models import Movie
from ..usermanagement import user_login_required
from ..wishlist.models import MediaRequest
from .jobs import kindle_jobs
from .models import (
    BOOK_STATUSES,
    MOVIE_STATUSES,
    TV_STREAMING_SERVICES,
    BookPageCount,
    BookRating,
    CommunityReview,
    MediaReview,
    MediaStatus,
    TvShow,
)
from .service import (
    build_library_backup_zip,
    companion_deep_links,
    encrypt_backup_bytes,
    estimate_pages_from_ebook_file,
    extract_isbn_from_ebook_file,
    fetch_book_recommendations,
    fetch_online_book_rating,
    fetch_online_isbn,
    fetch_online_page_count,
    find_duplicate_books,
    group_book_editions,
    group_movie_editions,
    list_calibre_book_metadata_candidates,
    read_calibre_custom_pages,
    refresh_calibre_book_metadata,
    run_quality_check,
    select_best_community_reviews,
    summarize_global_streaming,
    work_group_key,
)
from .thumbnails import get_or_build_webp_thumbnail

spa = Blueprint("spa", __name__)
log = logger.create()

SPA_DIST_DIR = Path(__file__).resolve().parents[1] / "static" / "spa"
ALLOWED_DESC_TAGS = ["p", "br", "b", "strong", "i", "em", "u", "ul", "ol", "li", "blockquote", "h3", "h4", "a", "span"]
ALLOWED_DESC_ATTRS = {"a": ["href", "title"]}


def sanitize_description_html(raw_html: str) -> str:
    """Strip unsafe scripts/event handlers from Calibre HTML book descriptions."""
    if not raw_html:
        return ""
    return bleach.clean(
        raw_html,
        tags=ALLOWED_DESC_TAGS,
        attributes=ALLOWED_DESC_ATTRS,
        protocols=["http", "https"],
        strip=True,
    )


@spa.after_request
def _add_security_headers(resp: Response) -> Response:
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return resp


def spa_is_built() -> bool:
    return (SPA_DIST_DIR / "index.html").is_file()


def _status_map() -> dict[tuple[str, int], dict[str, Any]]:
    rows = ub.session.query(MediaStatus).all()
    return {(r.media_kind, int(r.item_id)): r.to_dict() for r in rows}


def _page_count_map() -> dict[tuple[str, int], int]:
    """Return {(media_kind, item_id): page_count} merging Calibre's #pages column and cached BookPageCount."""
    out: dict[tuple[str, int], int] = {}
    for bid, pages in read_calibre_custom_pages(config.get_book_path()).items():
        out[("calibre", int(bid))] = int(pages)
    for row in ub.session.query(BookPageCount).all():
        if row.page_count and int(row.page_count) > 0:
            out[(row.media_kind, int(row.item_id))] = int(row.page_count)
    return out


def _rating_map() -> dict[tuple[str, int], dict[str, Any]]:
    """Return {(media_kind, item_id): {rating, ratings_count, source}} from cached BookRating."""
    out: dict[tuple[str, int], dict[str, Any]] = {}
    for row in ub.session.query(BookRating).all():
        if row.rating is not None:
            out[(row.media_kind, int(row.item_id))] = {
                "rating": round(float(row.rating), 1),
                "ratings_count": int(row.ratings_count) if row.ratings_count else None,
                "source": row.source or "",
            }
    return out


def _calibre_cover_version(book: Any) -> str:
    """Return a short mtime-based version token for a Calibre book's cover.jpg for cache-busting."""
    try:
        book_path = getattr(book, "path", None)
        root = config.get_book_path()
        if book_path and root:
            cover = Path(root) / book_path / "cover.jpg"
            if cover.is_file():
                st = cover.stat()
                return f"{st.st_mtime_ns:x}"
    except Exception:
        pass
    return ""


def _calibre_thumb_url(book: Any) -> str | None:
    if not getattr(book, "has_cover", False):
        return None
    base = url_for("spa.serve_thumb", kind="calibre", item_id=book.id)
    v = _calibre_cover_version(book)
    return f"{base}?v={v}" if v else base


def _calibre_cover_url(book: Any) -> str | None:
    if not getattr(book, "has_cover", False):
        return None
    base = url_for("spa.serve_calibre_cover", book_id=book.id)
    v = _calibre_cover_version(book)
    return f"{base}?v={v}" if v else base


def _invalidate_legacy_cover_thumbnails(book_id: int) -> None:
    """Remove stale legacy Calibre-Web thumbnail rows so /cover/<id>/lg stays in sync with cover.jpg."""
    try:
        if hasattr(ub, "Thumbnail"):
            ub.session.query(ub.Thumbnail).filter(ub.Thumbnail.entity_id == int(book_id)).delete()
            ub.session.commit()
    except Exception:
        try:
            ub.session.rollback()
        except Exception:
            pass


def _serialize_calibre_card(
    book: Any,
    *,
    on_kindle: bool = False,
    statuses: dict[tuple[str, int], dict[str, Any]] | None = None,
    page_counts: dict[tuple[str, int], int] | None = None,
    ratings: dict[tuple[str, int], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    authors = [a.name.replace("|", ",") for a in (getattr(book, "authors", None) or [])]
    formats = [str(d.format).upper() for d in (getattr(book, "data", None) or []) if getattr(d, "format", None)]
    cached_r = (ratings or {}).get(("calibre", int(book.id)))
    rating = cached_r["rating"] if cached_r else None
    ratings_count = cached_r["ratings_count"] if cached_r else None
    rating_source = cached_r["source"] if cached_r else ""
    if rating is None and getattr(book, "ratings", None):
        raw_r = book.ratings[0].rating
        if raw_r:
            rating = round(raw_r / 2.0, 1)
            rating_source = "calibre"
    st = (statuses or {}).get(("calibre", int(book.id)))
    pages = (page_counts or {}).get(("calibre", int(book.id)))
    wd = get_book_worddumb_status(book)
    return {
        "id": int(book.id),
        "source": "calibre",
        "media_type": "ebook",
        "title": book.title or "Untitled",
        "authors": authors,
        "formats": formats,
        "rating": rating,
        "ratings_count": ratings_count,
        "rating_source": rating_source,
        "page_count": pages,
        "has_cover": bool(getattr(book, "has_cover", False)),
        "cover_url": _calibre_thumb_url(book),
        "on_kindle": on_kindle,
        "word_wise": wd["has_word_wise"],
        "x_ray": wd["has_x_ray"],
        "status": st["status"] if st else "unread",
        "progress_pct": st["progress_pct"] if st else 0,
        "location": "",
        "added_at": book.timestamp.isoformat() if getattr(book, "timestamp", None) else "",
    }


def _serialize_personal_card(
    book: ExternalBook,
    *,
    statuses: dict[tuple[str, int], dict[str, Any]] | None = None,
    page_counts: dict[tuple[str, int], int] | None = None,
    ratings: dict[tuple[str, int], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    st = (statuses or {}).get(("personal", int(book.id)))
    pages = (page_counts or {}).get(("personal", int(book.id)))
    cached_r = (ratings or {}).get(("personal", int(book.id)))
    rating = cached_r["rating"] if cached_r else (round(book.personal_rating / 2.0, 1) if book.personal_rating else None)
    ratings_count = cached_r["ratings_count"] if cached_r else None
    rating_source = cached_r["source"] if cached_r else ("manual" if book.personal_rating else "")
    return {
        "id": int(book.id),
        "source": "personal",
        "media_type": book.media_type or "physical",
        "title": book.title or "Untitled",
        "authors": book.authors,
        "formats": [book.media_type.replace("_", " ").title()],
        "rating": rating,
        "ratings_count": ratings_count,
        "rating_source": rating_source,
        "page_count": pages,
        "has_cover": bool(book.cover_filename),
        "cover_url": url_for("spa.serve_thumb", kind="personal", item_id=book.id) if book.cover_filename else None,
        "on_kindle": book.media_type == "kindle",
        "status": st["status"] if st else "unread",
        "progress_pct": st["progress_pct"] if st else 0,
        "location": book.location or "",
        "added_at": book.created_at.isoformat() if book.created_at else "",
    }


def _serialize_movie_card(
    movie: Movie,
    *,
    statuses: dict[tuple[str, int], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    st = (statuses or {}).get(("movie", int(movie.id)))
    return {
        "id": int(movie.id),
        "title": movie.title or "Untitled",
        "tagline": getattr(movie, "tagline", "") or "",
        "overview": (movie.overview or "")[:240],
        "release_year": (movie.release_date or "")[:4],
        "release_date": movie.release_date or "",
        "director": movie.director or "",
        "media_format": movie.media_format or "",
        "location": movie.location or "",
        "rating": round(movie.personal_rating / 2.0, 1) if movie.personal_rating else (
            round(float(movie.tmdb_rating) / 2.0, 1) if movie.tmdb_rating else None
        ),
        "runtime": movie.runtime,
        "has_poster": bool(movie.poster_filename),
        "poster_url": url_for("spa.serve_thumb", kind="movie", item_id=movie.id) if movie.poster_filename else None,
        "backdrop_url": f"/movies/{movie.id}/backdrop" if getattr(movie, "backdrop_filename", "") else None,
        "status": st["status"] if st else "unwatched",
        "progress_pct": st["progress_pct"] if st else 0,
        "added_at": movie.created_at.isoformat() if movie.created_at else "",
    }


@spa.route("/")
def root_redirect():
    return redirect("/app/")


@spa.route("/login", methods=["GET"])
def login_redirect():
    if current_user.is_authenticated:
        return redirect("/app/")
    return redirect("/app/login")


@spa.route("/logout", methods=["GET"])
def logout_redirect():
    if current_user.is_authenticated:
        logout_user()
    return redirect("/app/login")


@spa.route("/app/", defaults={"subpath": ""})
@spa.route("/app/<path:subpath>")
def serve_spa(subpath: str):
    if not spa_is_built():
        abort(404)
    if subpath and (SPA_DIST_DIR / subpath).is_file():
        return send_from_directory(str(SPA_DIST_DIR), subpath)
    return send_from_directory(str(SPA_DIST_DIR), "index.html")


@spa.route("/api/v2/auth/csrf", methods=["GET"])
def api_auth_csrf():
    return jsonify(
        {
            "csrf_token": generate_csrf(),
            "authenticated": bool(current_user.is_authenticated),
        }
    )


@spa.route("/api/v2/auth/login", methods=["POST"])
def api_auth_login():
    payload = request.get_json(silent=True) or {}
    username = str(payload.get("username") or "").strip()
    password = str(payload.get("password") or "")
    remember = bool(payload.get("remember", True))
    if not username or not password:
        return jsonify({"ok": False, "error": "Username and password are required."}), 400
    user = ub.session.query(ub.User).filter(ub.User.name == username).first()
    if user is None or not user.password or not check_password_hash(str(user.password), password):
        return jsonify({"ok": False, "error": "Invalid username or password."}), 401
    login_user(user, remember=remember)
    return jsonify(
        {
            "ok": True,
            "user": {"id": int(user.id), "name": user.name},
            "csrf_token": generate_csrf(),
        }
    )


@spa.route("/api/v2/auth/logout", methods=["POST"])
@user_login_required
def api_auth_logout():
    logout_user()
    return jsonify({"ok": True})


@spa.route("/api/v2/settings", methods=["GET"])
@user_login_required
def api_settings_get():
    tmdb_client = TMDBClient()
    return jsonify(
        {
            "user": {
                "id": int(current_user.id),
                "name": current_user.name,
                "email": getattr(current_user, "email", "") or "",
                "kindle_mail": (getattr(current_user, "kindle_mail", "") or "").strip(),
                "is_admin": bool(current_user.role_admin()),
            },
            "system": {
                "app_name": "GhoLib",
                "calibre_library_path": config.get_book_path() or "",
                "tmdb_configured": bool(tmdb_client.configured),
                "smtp_configured": bool(getattr(config, "get_mail_server_configured", lambda: False)()),
                "gdrive_enabled": bool(getattr(config, "config_use_google_drive", False)),
                "opds_url": "/opds",
                "companion_links": library_links(),
            },
        }
    )


@spa.route("/api/v2/settings", methods=["PUT"])
@user_login_required
def api_settings_update():
    payload = request.get_json(silent=True) or {}
    user = ub.session.get(ub.User, int(current_user.id))
    if user is None:
        abort(404)
    if "kindle_mail" in payload:
        user.kindle_mail = str(payload.get("kindle_mail") or "").strip()[:200]
    if "email" in payload:
        user.email = str(payload.get("email") or "").strip()[:200]
    new_pw = str(payload.get("new_password") or "")
    if new_pw:
        cur_pw = str(payload.get("current_password") or "")
        if not cur_pw or not check_password_hash(str(user.password), cur_pw):
            return jsonify({"ok": False, "error": "Current password is incorrect."}), 400
        if len(new_pw) < 6:
            return jsonify({"ok": False, "error": "New password must be at least 6 characters."}), 400
        user.password = generate_password_hash(new_pw)
    ub.session.commit()
    return jsonify({"ok": True, "message": "Settings saved."})


def _refresh_calibre_session() -> None:
    """Release any stale SQLite read snapshot so external calibredb writes appear immediately."""
    sess = getattr(calibre_db, "session", None)
    if sess is None:
        return
    try:
        has_pending = bool(
            getattr(sess, "new", None)
            or getattr(sess, "dirty", None)
            or getattr(sess, "deleted", None)
        )
        if not has_pending and hasattr(sess, "rollback"):
            sess.rollback()
        if hasattr(sess, "expire_all"):
            sess.expire_all()
    except Exception:
        pass


@spa.route("/api/v2/me", methods=["GET"])
@user_login_required
def api_me():
    _refresh_calibre_session()
    calibre_count = calibre_db.session.query(db.Books).count()
    personal_count = ub.session.query(ExternalBook).count()
    movies_count = ub.session.query(Movie).count()
    shows_count = ub.session.query(TvShow).count()
    wishlist_total = ub.session.query(MediaRequest).count()
    wishlist_open = ub.session.query(MediaRequest).filter(MediaRequest.status.in_(("pending", "approved"))).count()
    highlights_count = ub.session.query(BookHighlight).count()
    kindle_mail = (getattr(current_user, "kindle_mail", "") or "").strip()
    smtp_ready = bool(getattr(config, "get_mail_server_configured", lambda: False)())
    return jsonify(
        {
            "user": {
                "id": getattr(current_user, "id", None),
                "name": getattr(current_user, "name", "User"),
                "kindle_mail": kindle_mail,
                "email_configured": bool(kindle_mail and smtp_ready),
                "is_admin": bool(current_user.role_admin()),
                "can_edit": bool(current_user.role_edit() or current_user.role_admin()),
                "can_delete": bool(current_user.role_delete_books() or current_user.role_admin()),
                "can_upload": bool(current_user.role_upload() or current_user.role_admin()),
                "can_download": bool(current_user.role_download() or current_user.role_admin()),
            },
            "csrf_token": generate_csrf(),
            "counts": {
                "books": calibre_count + personal_count,
                "calibre_books": calibre_count,
                "personal_books": personal_count,
                "movies": movies_count,
                "shows": shows_count,
                "wishlist_total": wishlist_total,
                "wishlist_open": wishlist_open,
                "highlights": highlights_count,
            },
            "companion_links": library_links(),
        }
    )


@spa.route("/api/v2/home", methods=["GET"])
@user_login_required
def api_home():
    _refresh_calibre_session()
    statuses = _status_map()
    calibre_recent = (
        calibre_db.session.query(db.Books)
        .options(joinedload(db.Books.authors), joinedload(db.Books.data), joinedload(db.Books.ratings))
        .order_by(db.Books.timestamp.desc())
        .limit(18)
        .all()
    )
    personal_recent = ub.session.query(ExternalBook).order_by(ExternalBook.created_at.desc()).limit(18).all()
    movies_recent = ub.session.query(Movie).order_by(Movie.created_at.desc()).limit(18).all()
    shows_recent = ub.session.query(TvShow).order_by(TvShow.created_at.desc()).limit(12).all()

    books = [
        _serialize_calibre_card(b, statuses=statuses) for b in calibre_recent
    ] + [
        _serialize_personal_card(b, statuses=statuses) for b in personal_recent
    ]
    books.sort(key=lambda item: item.get("added_at") or "", reverse=True)
    grouped_books = group_book_editions(books)[:12]
    grouped_movies = group_movie_editions([_serialize_movie_card(m, statuses=statuses) for m in movies_recent])[:12]
    serialized_shows = [_serialize_tv_show(s) for s in shows_recent]

    # Query ALL currently-reading / currently-watching items directly so older books/movies/shows
    # outside the most recent 18 additions still appear on the Home page.
    reading_calibre_ids = [
        item_id for (kind, item_id), st in statuses.items() if kind == "calibre" and st.get("status") == "reading"
    ]
    reading_personal_ids = [
        item_id for (kind, item_id), st in statuses.items() if kind == "personal" and st.get("status") == "reading"
    ]
    watching_movie_ids = [
        item_id for (kind, item_id), st in statuses.items() if kind == "movie" and st.get("status") == "watching"
    ]

    in_progress_books: list[dict[str, Any]] = []
    if reading_calibre_ids:
        reading_calibre = (
            calibre_db.session.query(db.Books)
            .options(joinedload(db.Books.authors), joinedload(db.Books.data), joinedload(db.Books.ratings))
            .filter(db.Books.id.in_(reading_calibre_ids))
            .all()
        )
        in_progress_books.extend(_serialize_calibre_card(b, statuses=statuses) for b in reading_calibre)
    if reading_personal_ids:
        reading_personal = ub.session.query(ExternalBook).filter(ExternalBook.id.in_(reading_personal_ids)).all()
        in_progress_books.extend(_serialize_personal_card(b, statuses=statuses) for b in reading_personal)
    in_progress_books.sort(key=lambda item: (item.get("progress_pct") or 0, item.get("added_at") or ""), reverse=True)
    in_progress_books = in_progress_books[:8]

    in_progress_movies: list[dict[str, Any]] = []
    if watching_movie_ids:
        watching_movies = ub.session.query(Movie).filter(Movie.id.in_(watching_movie_ids)).all()
        in_progress_movies = [_serialize_movie_card(m, statuses=statuses) for m in watching_movies][:8]

    watching_shows = (
        ub.session.query(TvShow)
        .filter(TvShow.status == "watching")
        .order_by(TvShow.created_at.desc())
        .limit(8)
        .all()
    )
    in_progress_shows = [_serialize_tv_show(s) for s in watching_shows]

    return jsonify(
        {
            "recent_books": grouped_books,
            "recent_movies": grouped_movies,
            "recent_shows": serialized_shows,
            "in_progress_books": in_progress_books,
            "in_progress_movies": in_progress_movies,
            "in_progress_shows": in_progress_shows,
        }
    )


@spa.route("/api/v2/books", methods=["GET"])
@user_login_required
def api_books():
    _refresh_calibre_session()
    q = (request.args.get("q") or "").strip().lower()
    source = (request.args.get("source") or "all").strip().lower()
    sort = (request.args.get("sort") or "recent").strip().lower()
    status_filter = (request.args.get("status") or "").strip().lower()
    group = request.args.get("group", "1") != "0"

    statuses = _status_map()
    page_counts = _page_count_map()
    ratings = _rating_map()
    items: list[dict[str, Any]] = []
    if source in ("all", "calibre"):
        calibre_books = (
            calibre_db.session.query(db.Books)
            .options(joinedload(db.Books.authors), joinedload(db.Books.data), joinedload(db.Books.ratings))
            .order_by(db.Books.timestamp.desc())
            .all()
        )
        for b in calibre_books:
            card = _serialize_calibre_card(b, statuses=statuses, page_counts=page_counts, ratings=ratings)
            if status_filter and card["status"] != status_filter:
                continue
            if not q or q in card["title"].lower() or any(q in a.lower() for a in card["authors"]):
                items.append(card)

    if source in ("all", "personal"):
        personal_books = ub.session.query(ExternalBook).order_by(ExternalBook.created_at.desc()).all()
        for b in personal_books:
            card = _serialize_personal_card(b, statuses=statuses, page_counts=page_counts, ratings=ratings)
            if status_filter and card["status"] != status_filter:
                continue
            if not q or q in card["title"].lower() or any(q in a.lower() for a in card["authors"]):
                items.append(card)

    if group:
        items = group_book_editions(items)

    if sort == "title":
        items.sort(key=lambda x: (x.get("title") or "").lower())
    elif sort == "pages_asc":
        items.sort(key=lambda x: (x.get("page_count") is None, x.get("page_count") or 10**9, (x.get("title") or "").lower()))
    elif sort == "pages_desc":
        items.sort(key=lambda x: (x.get("page_count") is None, -(x.get("page_count") or 0), (x.get("title") or "").lower()))
    elif sort == "rating_desc":
        items.sort(key=lambda x: (x.get("rating") is None, -(x.get("rating") or 0.0), (x.get("title") or "").lower()))
    elif sort == "rating_asc":
        items.sort(key=lambda x: (x.get("rating") is None, x.get("rating") or 99.0, (x.get("title") or "").lower()))
    else:
        items.sort(key=lambda x: x.get("added_at") or "", reverse=True)

    missing_covers = calibre_db.session.query(db.Books).filter(db.Books.has_cover == 0).count()
    missing_pages = sum(1 for it in items if not it.get("page_count"))
    missing_ratings = sum(1 for it in items if it.get("rating") is None)
    return jsonify(
        {
            "books": items,
            "total": len(items),
            "missing_covers": missing_covers,
            "missing_pages": missing_pages,
            "missing_ratings": missing_ratings,
        }
    )


def _find_other_book_editions(title: str, authors: list[str], *, exclude_source: str, exclude_id: int) -> list[dict[str, Any]]:
    key = work_group_key(title, authors)
    others: list[dict[str, Any]] = []
    for b in calibre_db.session.query(db.Books).options(joinedload(db.Books.authors), joinedload(db.Books.data)).all():
        if exclude_source == "calibre" and int(b.id) == exclude_id:
            continue
        b_authors = [a.name.replace("|", ",") for a in (b.authors or [])]
        if work_group_key(b.title or "", b_authors) == key:
            others.append(
                {
                    "id": int(b.id),
                    "source": "calibre",
                    "title": b.title,
                    "formats": [str(d.format).upper() for d in (b.data or [])],
                    "location": "",
                }
            )
    for b in ub.session.query(ExternalBook).all():
        if exclude_source == "personal" and int(b.id) == exclude_id:
            continue
        if work_group_key(b.title or "", b.authors) == key:
            others.append(
                {
                    "id": int(b.id),
                    "source": "personal",
                    "title": b.title,
                    "formats": [b.media_type.replace("_", " ").title()],
                    "location": b.location or "",
                }
            )
    return others


@spa.route("/api/v2/books/calibre/<int:book_id>", methods=["GET"])
@user_login_required
def api_calibre_book_detail(book_id: int):
    _refresh_calibre_session()
    book = (
        calibre_db.session.query(db.Books)
        .options(
            joinedload(db.Books.authors),
            joinedload(db.Books.data),
            joinedload(db.Books.tags),
            joinedload(db.Books.publishers),
            joinedload(db.Books.comments),
            joinedload(db.Books.ratings),
            joinedload(db.Books.identifiers),
            joinedload(db.Books.series),
        )
        .filter(db.Books.id == book_id)
        .first()
    )
    if book is None:
        abort(404)

    formats = []
    for d in book.data or []:
        fmt = str(d.format).lower()
        formats.append(
            {
                "format": fmt.upper(),
                "size": d.uncompressed_size,
                "size_display": format_bytes(d.uncompressed_size),
                "download_url": f"/download/{book.id}/{fmt}/{book.id}.{fmt}",
                "read_url": f"/read/{book.id}/{fmt}" if fmt in ("epub", "pdf", "txt") else None,
            }
        )

    pubdate = ""
    if getattr(book, "pubdate", None) and getattr(book.pubdate, "year", 101) > 101:
        pubdate = book.pubdate.strftime("%Y-%m-%d")

    authors = [a.name.replace("|", ",") for a in (book.authors or [])]
    st = ub.session.query(MediaStatus).filter_by(media_kind="calibre", item_id=book_id).first()
    shelf_rows = (
        ub.session.query(ub.Shelf)
        .join(ub.BookShelf, ub.BookShelf.shelf == ub.Shelf.id)
        .filter(
            ub.BookShelf.book_id == book_id,
            (ub.Shelf.user_id == current_user.id) | (ub.Shelf.is_public == 1),
        )
        .order_by(ub.Shelf.name.asc())
        .all()
    )

    cached_rating = ub.session.query(BookRating).filter_by(media_kind="calibre", item_id=book_id).first()
    eff_rating = (
        round(float(cached_rating.rating), 1)
        if cached_rating and cached_rating.rating is not None
        else (round(book.ratings[0].rating / 2.0, 1) if (book.ratings and book.ratings[0].rating) else None)
    )
    return jsonify(
        {
            "id": int(book.id),
            "source": "calibre",
            "title": book.title,
            "authors": authors,
            "description": sanitize_description_html(book.comments[0].text) if book.comments else "",
            "publisher": book.publishers[0].name if book.publishers else "",
            "pubdate": pubdate,
            "tags": [t.name for t in (book.tags or [])],
            "shelves": [{"id": int(s.id), "name": s.name, "is_public": bool(s.is_public)} for s in shelf_rows],
            "series": book.series[0].name if book.series else "",
            "series_index": book.series_index if book.series else None,
            "rating": eff_rating,
            "ratings_count": int(cached_rating.ratings_count) if (cached_rating and cached_rating.ratings_count) else None,
            "rating_source": (cached_rating.source if cached_rating else ("calibre" if eff_rating is not None else "")),
            "page_count": _page_count_map().get(("calibre", int(book.id))),
            "identifiers": [{"type": i.type, "val": i.val} for i in (book.identifiers or [])],
            "formats": formats,
            "cover_url": _calibre_cover_url(book),
            "edit_url": f"/admin/book/{book.id}",
            "status": st.status if st else "unread",
            "progress_pct": st.progress_pct if st else 0,
            "finished_at": st.finished_at if st else "",
            "other_editions": _find_other_book_editions(book.title or "", authors, exclude_source="calibre", exclude_id=book_id),
            "worddumb": get_book_worddumb_status(book),
            "play_links": companion_deep_links(title=book.title or "", kind="book"),
        }
    )


@spa.route("/api/v2/books/calibre/<int:book_id>", methods=["PUT"])
@user_login_required
def api_calibre_book_update(book_id: int):
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    book = (
        calibre_db.session.query(db.Books)
        .options(joinedload(db.Books.comments), joinedload(db.Books.tags))
        .filter(db.Books.id == book_id)
        .first()
    )
    if book is None:
        abort(404)
    payload = request.get_json(silent=True) or {}
    if "title" in payload and str(payload["title"]).strip():
        book.title = str(payload["title"]).strip()[:300]
    if "description" in payload:
        clean_desc = sanitize_description_html(str(payload["description"] or ""))
        if book.comments:
            book.comments[0].text = clean_desc
        elif clean_desc:
            book.comments.append(db.Comments(text=clean_desc, book=book.id))
    calibre_db.session.commit()
    return jsonify({"ok": True, "id": book_id})


@spa.route("/api/v2/books/calibre/<int:book_id>", methods=["DELETE"])
@user_login_required
def api_calibre_book_delete(book_id: int):
    if not (current_user.role_delete_books() or current_user.role_admin()):
        abort(403)
    book = calibre_db.get_book(book_id)
    if book is None:
        abort(404)
    title = book.title or f"Book #{book_id}"
    try:
        from ..editbooks import delete_whole_book

        ok, error = helper.delete_book(book, config.get_book_path(), book_format="")
        if not ok:
            return jsonify({"ok": False, "error": error or "Failed to delete book files."}), 400
        delete_whole_book(book_id, book)
        calibre_db.session.commit()
    except Exception as exc:
        calibre_db.session.rollback()
        log.error_or_exception(exc)
        return jsonify({"ok": False, "error": str(exc)}), 400

    try:
        ub.session.query(MediaStatus).filter_by(media_kind="calibre", item_id=book_id).delete()
        ub.session.query(MediaReview).filter_by(media_kind="calibre", item_id=book_id).delete()
        ub.session.query(BookHighlight).filter_by(calibre_book_id=book_id).delete()
        ub.session.commit()
    except Exception:
        ub.session.rollback()

    return jsonify({"ok": True, "id": book_id, "message": f"Deleted '{title}' from library."})


@spa.route("/api/v2/books/calibre/<int:book_id>/metadata-candidates", methods=["GET"])
@user_login_required
def api_calibre_book_metadata_candidates(book_id: int):
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    book = (
        calibre_db.session.query(db.Books)
        .options(joinedload(db.Books.authors), joinedload(db.Books.identifiers))
        .filter(db.Books.id == book_id)
        .first()
    )
    if book is None:
        abort(404)
    query_override = (request.args.get("q") or "").strip()
    result = list_calibre_book_metadata_candidates(book, query_override=query_override)
    for cand in result["candidates"]:
        cand["description_preview"] = re.sub(r"<[^>]+>", " ", cand.get("description") or "").strip()[:260]
        raw_cover = str(cand.get("cover") or "").strip()
        if raw_cover.startswith(("http://", "https://")):
            cand["cover_proxy_url"] = f"/api/v2/cover-proxy?url={quote(raw_cover, safe='')}"
        else:
            cand["cover_proxy_url"] = ""
    return jsonify({"ok": True, **result})


_ALLOWED_COVER_HOST_SUFFIXES = (
    "media-amazon.com",
    "ssl-images-amazon.com",
    "images-amazon.com",
    "amazon.com",
    "books.google.com",
    "google.com",
    "googleusercontent.com",
    "googleapis.com",
    "openlibrary.org",
    "archive.org",
    "hardcover.app",
    "ibdb.dev",
    "isbndb.com",
    "gr-assets.com",
    "image.tmdb.org",
    "cloudfront.net",
)


def _is_allowed_cover_url(raw_url: str) -> bool:
    try:
        parsed = urlparse(raw_url)
    except Exception:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    return any(host == suffix or host.endswith(f".{suffix}") for suffix in _ALLOWED_COVER_HOST_SUFFIXES)


def _fetch_cover_bytes(url: str) -> tuple[bytes, str] | None:
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=6, allow_redirects=True)
    except Exception:
        return None
    if resp.status_code != 200 or not resp.content or len(resp.content) > 5 * 1024 * 1024:
        return None
    data = resp.content
    if data.startswith(b"\xff\xd8\xff"):
        return data, "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return data, "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return data, "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return data, "image/gif"
    return None


@spa.route("/api/v2/cover-proxy", methods=["GET"])
@user_login_required
def api_cover_proxy():
    raw_url = (request.args.get("url") or "").strip()
    if not _is_allowed_cover_url(raw_url):
        abort(400)
    clean_url = raw_url.replace("&edge=curl", "").replace("http://books.google.com/", "https://books.google.com/")
    result = _fetch_cover_bytes(clean_url)
    # Google Books often 404s when &fife=w800-h900 is appended; retry without fife parameter
    if result is None and "&fife=" in clean_url:
        fallback_url = re.sub(r"&fife=[^&]+", "", clean_url)
        result = _fetch_cover_bytes(fallback_url)
    if result is None:
        abort(404)
    data, mime = result
    return Response(data, mimetype=mime, headers={"Cache-Control": "public, max-age=3600"})


@spa.route("/api/v2/books/calibre/<int:book_id>/worddumb", methods=["POST"])
@user_login_required
def api_calibre_book_worddumb(book_id: int):
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    _refresh_calibre_session()
    book = (
        calibre_db.session.query(db.Books)
        .options(joinedload(db.Books.authors), joinedload(db.Books.data))
        .filter(db.Books.id == book_id)
        .first()
    )
    if book is None:
        abort(404)
    payload = request.get_json(silent=True) or {}
    create_ww = bool(payload.get("word_wise", True))
    create_xr = bool(payload.get("x_ray", True))
    title = book.title or f"Book #{book_id}"
    app_obj = current_app._get_current_object()

    def _task() -> dict[str, Any]:
        with app_obj.app_context():
            _refresh_calibre_session()
            fresh_book = (
                calibre_db.session.query(db.Books)
                .options(joinedload(db.Books.authors), joinedload(db.Books.data))
                .filter(db.Books.id == book_id)
                .first()
            )
            if fresh_book is None:
                raise RuntimeError("Book not found")
            res = generate_worddumb_for_book(
                fresh_book,
                create_word_wise=create_ww,
                create_x_ray=create_xr,
            )
            _refresh_calibre_session()
            parts = []
            if res.get("has_word_wise"):
                parts.append("Word Wise")
            if res.get("has_x_ray"):
                parts.append("X-Ray")
            res["message"] = f"Generated {' & '.join(parts) or 'sidecars'} for '{res['title']}'."
            return res

    job = kindle_jobs.submit(kind="worddumb", title=title, fn=_task, meta={"book_id": book_id})
    return jsonify({"ok": True, "job": job, "message": f"Queued Word Wise & X-Ray generation for '{title}'."}), 202


@spa.route("/api/v2/books/calibre/<int:book_id>/refresh-metadata", methods=["POST"])
@user_login_required
def api_calibre_book_refresh_metadata(book_id: int):
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    book = (
        calibre_db.session.query(db.Books)
        .options(joinedload(db.Books.authors), joinedload(db.Books.identifiers))
        .filter(db.Books.id == book_id)
        .first()
    )
    if book is None:
        abort(404)
    payload = request.get_json(silent=True) or {}
    candidate = payload.get("candidate") if isinstance(payload.get("candidate"), dict) else None
    try:
        result = refresh_calibre_book_metadata(book, candidate=candidate)
        _invalidate_legacy_cover_thumbnails(book_id)
        _refresh_calibre_session()
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True, **result})


@spa.route("/api/v2/books/calibre/fix-missing-covers", methods=["POST"])
@user_login_required
def api_calibre_fix_missing_covers():
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    missing = (
        calibre_db.session.query(db.Books)
        .options(joinedload(db.Books.authors), joinedload(db.Books.identifiers))
        .filter(db.Books.has_cover == 0)
        .all()
    )
    if not missing:
        return jsonify({"ok": True, "queued": 0, "message": "All books already have covers!"})

    app_obj = current_app._get_current_object()
    jobs = []
    for b in missing[:25]:
        bid = int(b.id)
        btitle = b.title or f"Book #{bid}"

        def _make_task(book_id_inner: int):
            def _run():
                with app_obj.app_context():
                    fresh = (
                        calibre_db.session.query(db.Books)
                        .options(joinedload(db.Books.authors), joinedload(db.Books.identifiers))
                        .filter(db.Books.id == book_id_inner)
                        .first()
                    )
                    if fresh is None:
                        raise RuntimeError("Book not found")
                    res = refresh_calibre_book_metadata(fresh)
                    calibre_db.session.expire_all()
                    return res
            return _run

        jobs.append(kindle_jobs.submit(kind="import", title=f"Refresh: {btitle}", fn=_make_task(bid)))

    return jsonify({"ok": True, "queued": len(jobs), "jobs": jobs, "message": f"Queued metadata/cover refresh for {len(jobs)} book(s)."}), 202


@spa.route("/api/v2/books/personal/<int:book_id>", methods=["GET"])
@user_login_required
def api_personal_book_detail(book_id: int):
    book = ub.session.get(ExternalBook, book_id)
    if book is None:
        abort(404)
    st = ub.session.query(MediaStatus).filter_by(media_kind="personal", item_id=book_id).first()
    return jsonify(
        {
            "id": int(book.id),
            "source": "personal",
            "title": book.title,
            "authors": book.authors,
            "media_type": book.media_type,
            "description": sanitize_description_html(book.description or ""),
            "publisher": book.publisher or "",
            "pubdate": book.published_date or "",
            "tags": book.tag_names,
            "series": book.series or "",
            "series_index": book.series_index or "",
            "rating": round(book.personal_rating / 2.0, 1) if book.personal_rating else None,
            "page_count": _page_count_map().get(("personal", int(book.id))),
            "location": book.location or "",
            "condition": book.condition or "",
            "notes": book.notes or "",
            "isbn_13": book.isbn_13 or "",
            "asin": book.asin or "",
            "cover_url": f"/books/personal/{book.id}/cover" if book.cover_filename else None,
            "edit_url": f"/books/personal/{book.id}/edit",
            "status": st.status if st else "unread",
            "progress_pct": st.progress_pct if st else 0,
            "finished_at": st.finished_at if st else "",
            "other_editions": _find_other_book_editions(book.title or "", book.authors, exclude_source="personal", exclude_id=book_id),
            "play_links": companion_deep_links(title=book.title or "", kind="book"),
        }
    )


@spa.route("/api/v2/books/personal/<int:book_id>", methods=["DELETE"])
@user_login_required
def api_personal_book_delete(book_id: int):
    if not (current_user.role_delete_books() or current_user.role_admin()):
        abort(403)
    book = ub.session.get(ExternalBook, book_id)
    if book is None:
        abort(404)
    title = book.title or f"Book #{book_id}"
    try:
        ub.session.query(MediaStatus).filter_by(media_kind="personal", item_id=book_id).delete()
        ub.session.query(MediaReview).filter_by(media_kind="personal", item_id=book_id).delete()
        ub.session.query(BookHighlight).filter_by(external_book_id=book_id).delete()
        ub.session.delete(book)
        ub.session.commit()
    except Exception as exc:
        ub.session.rollback()
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True, "id": book_id, "message": f"Deleted '{title}'."})


@spa.route("/api/v2/books/personal", methods=["POST"])
@user_login_required
def api_personal_book_create():
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    payload = request.get_json(silent=True) or {}
    title = str(payload.get("title") or "").strip()
    if not title:
        return jsonify({"ok": False, "error": "Title is required."}), 400
    media_type = str(payload.get("media_type") or "physical").strip()
    if media_type not in ("physical", "kindle", "other_digital", "audiobook"):
        media_type = "physical"

    authors_raw = payload.get("authors") or []
    authors = (
        [str(a).strip() for a in authors_raw if str(a).strip()]
        if isinstance(authors_raw, list)
        else [a.strip() for a in str(authors_raw).split(",") if a.strip()]
    )

    book = ExternalBook(
        title=title[:300],
        media_type=media_type,
        description=str(payload.get("description") or "").strip()[:20000],
        publisher=str(payload.get("publisher") or "").strip()[:300],
        published_date=str(payload.get("pubdate") or "").strip()[:10],
        series=str(payload.get("series") or "").strip()[:300],
        location=str(payload.get("location") or "").strip()[:200],
        condition=str(payload.get("condition") or "").strip()[:40],
        isbn_13=str(payload.get("isbn_13") or "").strip()[:20],
        asin=str(payload.get("asin") or "").strip()[:20],
        notes=str(payload.get("notes") or "").strip()[:10000],
    )
    book.authors = authors
    rating = payload.get("rating")
    if rating is not None and str(rating).strip() != "":
        try:
            book.personal_rating = max(0, min(10, int(round(float(rating) * 2))))
        except (TypeError, ValueError):
            pass

    ub.session.add(book)
    ub.session.flush()

    cover_url = str(payload.get("cover_url") or "").strip()
    if cover_url.startswith(("http://", "https://")) and _is_allowed_cover_url(cover_url):
        try:
            from ..media.artwork import ArtworkStore

            clean_url = cover_url.replace("&edge=curl", "").replace("http://books.google.com/", "https://books.google.com/")
            fetched = _fetch_cover_bytes(clean_url)
            if fetched is None and "&fife=" in clean_url:
                fetched = _fetch_cover_bytes(re.sub(r"&fife=[^&]+", "", clean_url))
            if fetched is not None:
                data, mime = fetched
                ext_map = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
                ext = ext_map.get(mime)
                if ext:
                    book.cover_filename = ArtworkStore(ub.app_DB_path, "external_book_covers").stage(
                        data, ext, f"book-{book.id}", max_bytes=8 * 1024 * 1024
                    )
        except Exception as exc:
            log.debug("Personal book cover download skipped: %s", exc)

    ub.session.commit()
    return jsonify({"ok": True, "id": int(book.id), "book": _serialize_personal_card(book)}), 201


@spa.route("/api/v2/books/personal/<int:book_id>", methods=["PUT"])
@user_login_required
def api_personal_book_update(book_id: int):
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    book = ub.session.get(ExternalBook, book_id)
    if book is None:
        abort(404)
    payload = request.get_json(silent=True) or {}
    for field, attr, limit in (
        ("title", "title", 300),
        ("description", "description", 20000),
        ("publisher", "publisher", 300),
        ("pubdate", "published_date", 10),
        ("series", "series", 300),
        ("location", "location", 200),
        ("condition", "condition", 40),
        ("isbn_13", "isbn_13", 20),
        ("asin", "asin", 20),
        ("notes", "notes", 10000),
    ):
        if field in payload:
            val = str(payload[field] or "").strip()[:limit]
            if field == "title" and not val:
                continue
            setattr(book, attr, val)
    if "media_type" in payload and payload["media_type"] in ("physical", "kindle", "other_digital", "audiobook"):
        book.media_type = payload["media_type"]
    if "authors" in payload:
        raw = payload["authors"]
        book.authors = (
            [str(a).strip() for a in raw if str(a).strip()]
            if isinstance(raw, list)
            else [a.strip() for a in str(raw or "").split(",") if a.strip()]
        )
    if "rating" in payload:
        try:
            book.personal_rating = max(0, min(10, int(round(float(payload["rating"]) * 2)))) if payload["rating"] else None
        except (TypeError, ValueError):
            pass
    ub.session.commit()
    return jsonify({"ok": True, "id": int(book.id)})


@spa.route("/api/v2/movies", methods=["GET"])
@user_login_required
def api_movies():
    q = (request.args.get("q") or "").strip().lower()
    fmt = (request.args.get("format") or "").strip()
    status_filter = (request.args.get("status") or "").strip().lower()
    sort = (request.args.get("sort") or "recent").strip().lower()
    group = request.args.get("group", "1") != "0"

    statuses = _status_map()
    rows = ub.session.query(Movie).order_by(Movie.created_at.desc()).all()
    items = []
    for m in rows:
        card = _serialize_movie_card(m, statuses=statuses)
        if fmt and card["media_format"] != fmt:
            continue
        if status_filter and card["status"] != status_filter:
            continue
        if q and q not in card["title"].lower() and q not in card["director"].lower():
            continue
        items.append(card)

    if group:
        items = group_movie_editions(items)

    if sort == "title":
        items.sort(key=lambda x: (x.get("title") or "").lower())
    elif sort == "release":
        items.sort(key=lambda x: x.get("release_date") or "", reverse=True)
    elif sort == "rating":
        items.sort(key=lambda x: x.get("rating") or 0, reverse=True)

    return jsonify({"movies": items, "total": len(items)})


@spa.route("/api/v2/movies/<int:movie_id>", methods=["GET"])
@user_login_required
def api_movie_detail(movie_id: int):
    movie = ub.session.get(Movie, movie_id)
    if movie is None:
        abort(404)
    st = ub.session.query(MediaStatus).filter_by(media_kind="movie", item_id=movie_id).first()
    same_title = [
        {"id": int(m.id), "media_format": m.media_format or "", "location": m.location or "", "edition": m.edition or ""}
        for m in ub.session.query(Movie).filter(Movie.id != movie_id).all()
        if normalize_key(m.title or "") == normalize_key(movie.title or "")
    ]
    return jsonify(
        {
            "id": int(movie.id),
            "title": movie.title,
            "tagline": getattr(movie, "tagline", "") or "",
            "overview": movie.overview or "",
            "release_date": movie.release_date or "",
            "runtime": movie.runtime,
            "director": movie.director or "",
            "cast_members": movie.cast_members or "",
            "genres": movie.genres or "",
            "content_rating": movie.content_rating or "",
            "media_format": movie.media_format or "",
            "location": movie.location or "",
            "edition": movie.edition or "",
            "condition": movie.condition or "",
            "notes": movie.notes or "",
            "personal_rating": round(movie.personal_rating / 2.0, 1) if movie.personal_rating else None,
            "tmdb_rating": movie.tmdb_rating,
            "tmdb_id": movie.tmdb_id,
            "trailer_url": getattr(movie, "trailer_url", "") or "",
            "poster_url": f"/movies/{movie.id}/poster" if movie.poster_filename else None,
            "backdrop_url": f"/movies/{movie.id}/backdrop" if getattr(movie, "backdrop_filename", "") else None,
            "edit_url": f"/movies/{movie.id}/edit",
            "status": st.status if st else "unwatched",
            "progress_pct": st.progress_pct if st else 0,
            "finished_at": st.finished_at if st else "",
            "other_editions": same_title,
            "play_links": companion_deep_links(title=movie.title or "", kind="movie"),
        }
    )


@spa.route("/api/v2/movies", methods=["POST"])
@user_login_required
def api_movie_create():
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    payload = request.get_json(silent=True) or {}
    title = str(payload.get("title") or "").strip()
    if not title:
        return jsonify({"ok": False, "error": "Title is required."}), 400
    media_format = str(payload.get("media_format") or "Blu-ray").strip()
    if media_format not in ("DVD", "Blu-ray", "4K UHD", "VHS", "LaserDisc", "Digital", "Other"):
        media_format = "Blu-ray"

    movie = Movie(
        title=title[:300],
        overview=str(payload.get("overview") or "").strip()[:20000],
        release_date=str(payload.get("release_date") or "").strip()[:10],
        director=str(payload.get("director") or "").strip()[:500],
        genres=str(payload.get("genres") or "").strip()[:500],
        media_format=media_format,
        location=str(payload.get("location") or "").strip()[:200],
        edition=str(payload.get("edition") or "").strip()[:200],
        condition=str(payload.get("condition") or "Good").strip()[:40],
        notes=str(payload.get("notes") or "").strip()[:10000],
    )
    ub.session.add(movie)
    ub.session.flush()

    tmdb_id = payload.get("tmdb_id")
    if tmdb_id:
        try:
            client = TMDBClient()
            details = client.details(int(tmdb_id))
            if details:
                for attr in (
                    "title", "original_title", "overview", "release_date", "runtime",
                    "director", "cast_members", "genres", "content_rating", "tmdb_rating",
                    "tmdb_id", "imdb_id", "tagline", "collection_name", "vote_count", "trailer_url",
                ):
                    if details.get(attr) not in (None, ""):
                        setattr(movie, attr, details[attr])
                from ..media.artwork import ArtworkStore

                if details.get("poster_url"):
                    poster_data, poster_ext = client.download_poster(details["poster_url"])
                    movie.poster_filename = ArtworkStore(ub.app_DB_path, "movie_covers").stage(
                        poster_data, poster_ext, f"movie-{movie.id}", max_bytes=8 * 1024 * 1024
                    )
                if details.get("backdrop_url"):
                    bd_data, bd_ext = client.download_backdrop(details["backdrop_url"])
                    movie.backdrop_filename = ArtworkStore(ub.app_DB_path, "movie_backdrops").stage(
                        bd_data, bd_ext, f"movie-backdrop-{movie.id}", max_bytes=12 * 1024 * 1024
                    )
        except Exception as exc:
            log.debug("TMDB enrichment on SPA movie create skipped: %s", exc)

    ub.session.commit()
    return jsonify({"ok": True, "id": int(movie.id), "movie": _serialize_movie_card(movie)}), 201


@spa.route("/api/v2/movies/<int:movie_id>", methods=["PUT"])
@user_login_required
def api_movie_update(movie_id: int):
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    movie = ub.session.get(Movie, movie_id)
    if movie is None:
        abort(404)
    payload = request.get_json(silent=True) or {}
    for field, limit in (
        ("title", 300), ("overview", 20000), ("release_date", 10), ("director", 500),
        ("genres", 500), ("media_format", 40), ("location", 200), ("edition", 200),
        ("condition", 40), ("notes", 10000),
    ):
        if field in payload:
            val = str(payload[field] or "").strip()[:limit]
            if field == "title" and not val:
                continue
            setattr(movie, field, val)
    if "personal_rating" in payload:
        try:
            movie.personal_rating = (
                max(0, min(10, int(round(float(payload["personal_rating"]) * 2))))
                if payload["personal_rating"]
                else None
            )
        except (TypeError, ValueError):
            pass
    ub.session.commit()
    return jsonify({"ok": True, "id": int(movie.id)})


@spa.route("/api/v2/movies/<int:movie_id>/refresh-metadata", methods=["POST"])
@user_login_required
def api_movie_refresh_metadata(movie_id: int):
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    movie = ub.session.get(Movie, movie_id)
    if movie is None:
        abort(404)
    client = TMDBClient()
    if not client.configured:
        return jsonify({"ok": False, "error": "TMDB is not configured in .env."}), 400
    try:
        tmdb_id = movie.tmdb_id
        if not tmdb_id:
            results = client.search(movie.title, (movie.release_date or "")[:4] or None)
            if not results:
                return jsonify({"ok": False, "error": "No TMDB match found."}), 404
            tmdb_id = results[0].get("tmdb_id")
        details = client.details(int(tmdb_id))
        if not details:
            return jsonify({"ok": False, "error": "Could not fetch TMDB details."}), 404
        for attr in (
            "title", "original_title", "overview", "release_date", "runtime",
            "director", "cast_members", "genres", "content_rating", "tmdb_rating",
            "tmdb_id", "imdb_id", "tagline", "collection_name", "vote_count", "trailer_url",
        ):
            if details.get(attr) not in (None, ""):
                setattr(movie, attr, details[attr])
        from ..media.artwork import ArtworkStore

        cover_store = ArtworkStore(ub.app_DB_path, "movie_covers")
        backdrop_store = ArtworkStore(ub.app_DB_path, "movie_backdrops")
        old_poster = movie.poster_filename
        old_backdrop = movie.backdrop_filename
        new_poster = None
        new_backdrop = None

        if details.get("poster_url"):
            poster_data, poster_ext = client.download_poster(details["poster_url"])
            new_poster = cover_store.stage(
                poster_data, poster_ext, f"movie-{movie.id}", max_bytes=8 * 1024 * 1024
            )
            movie.poster_filename = new_poster
        if details.get("backdrop_url"):
            bd_data, bd_ext = client.download_backdrop(details["backdrop_url"])
            new_backdrop = backdrop_store.stage(
                bd_data, bd_ext, f"movie-backdrop-{movie.id}", max_bytes=12 * 1024 * 1024
            )
            movie.backdrop_filename = new_backdrop
        ub.session.commit()
        if new_poster and old_poster and old_poster != new_poster:
            cover_store.delete(old_poster)
        if new_backdrop and old_backdrop and old_backdrop != new_backdrop:
            backdrop_store.delete(old_backdrop)
    except Exception as exc:
        ub.session.rollback()
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True, "message": f"Refreshed TMDB metadata & artwork for '{movie.title}'."})


@spa.route("/api/v2/movies/<int:movie_id>", methods=["DELETE"])
@user_login_required
def api_movie_delete(movie_id: int):
    if not (current_user.role_delete_books() or current_user.role_admin()):
        abort(403)
    movie = ub.session.get(Movie, movie_id)
    if movie is None:
        abort(404)
    title = movie.title or f"Movie #{movie_id}"
    try:
        ub.session.query(MediaStatus).filter_by(media_kind="movie", item_id=movie_id).delete()
        ub.session.query(MediaReview).filter_by(media_kind="movie", item_id=movie_id).delete()
        ub.session.delete(movie)
        ub.session.commit()
    except Exception as exc:
        ub.session.rollback()
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True, "id": movie_id, "message": f"Deleted '{title}'."})


@spa.route("/api/v2/status/<kind>/<int:item_id>", methods=["POST"])
@user_login_required
def api_set_media_status(kind: str, item_id: int):
    if kind not in ("calibre", "personal", "movie"):
        abort(404)
    payload = request.get_json(silent=True) or {}
    valid = MOVIE_STATUSES if kind == "movie" else BOOK_STATUSES
    status = str(payload.get("status") or valid[0]).strip().lower()
    if status not in valid:
        return jsonify({"ok": False, "error": f"Invalid status: {status}"}), 400

    try:
        progress = max(0, min(100, int(payload.get("progress_pct", 100 if status in ("finished", "watched") else 0))))
    except (TypeError, ValueError):
        progress = 0
    if status in ("finished", "watched"):
        progress = 100
    elif status in ("unread", "unwatched"):
        progress = 0

    rec = ub.session.query(MediaStatus).filter_by(media_kind=kind, item_id=item_id).first()
    if rec is None:
        rec = MediaStatus(media_kind=kind, item_id=item_id)
        ub.session.add(rec)
    rec.status = status
    rec.progress_pct = progress
    if status in ("finished", "watched") and not rec.finished_at:
        rec.finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    elif status in ("unread", "unwatched"):
        rec.finished_at = ""
    ub.session.commit()
    return jsonify({"ok": True, "status": rec.to_dict()})


@spa.route("/api/v2/search/books", methods=["GET"])
@user_login_required
def api_search_books_online():
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"results": []})
    from .. import search_metadata

    preferred_ids = ("amazon", "google", "openlibrary", "hardcover", "ibdb")
    providers_by_id = {getattr(p, "__id__", ""): p for p in search_metadata.cl}
    providers = [providers_by_id[pid] for pid in preferred_ids if pid in providers_by_id] or list(search_metadata.cl)[:4]
    results: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(providers), 5)) as pool:
        futures = [pool.submit(p.search, q, "", "en") for p in providers]
        done, _ = concurrent.futures.wait(futures, timeout=6.0)
        for fut in done:
            try:
                for rec in (fut.result() or [])[:5]:
                    idents = dict(getattr(rec, "identifiers", None) or {})
                    raw_cover = str(getattr(rec, "cover", "") or "").strip()
                    src = getattr(rec, "source", None)
                    results.append(
                        {
                            "title": getattr(rec, "title", "") or "",
                            "authors": list(getattr(rec, "authors", None) or []),
                            "publisher": getattr(rec, "publisher", "") or "",
                            "pubdate": getattr(rec, "publishedDate", "") or "",
                            "description": sanitize_description_html(getattr(rec, "description", "") or ""),
                            "cover_url": raw_cover,
                            "cover_proxy_url": f"/api/v2/cover-proxy?url={quote(raw_cover, safe='')}"
                            if raw_cover.startswith(("http://", "https://"))
                            else "",
                            "isbn_13": str(idents.get("isbn") or idents.get("isbn13") or ""),
                            "asin": str(idents.get("amazon") or idents.get("mobi-asin") or ""),
                            "identifiers": idents,
                            "url": str(getattr(rec, "url", "") or ""),
                            "source_id": str(getattr(src, "id", "") or ""),
                            "source": str(getattr(src, "description", "") or getattr(src, "id", "") or ""),
                        }
                    )
            except Exception:
                continue
    return jsonify({"results": results[:18]})


@spa.route("/api/v2/search/movies", methods=["GET"])
@user_login_required
def api_search_movies_online():
    q = (request.args.get("q") or "").strip()
    year = (request.args.get("year") or "").strip() or None
    if not q:
        return jsonify({"results": []})
    client = TMDBClient()
    if not client.configured:
        return jsonify({"results": [], "error": "TMDB API key/token not configured in .env."})
    try:
        results = client.search(q, year)[:12]
        for item in results:
            raw_poster = str(item.get("poster_url") or "").strip()
            item["poster_proxy_url"] = (
                f"/api/v2/cover-proxy?url={quote(raw_poster, safe='')}"
                if raw_poster.startswith(("http://", "https://"))
                else ""
            )
        return jsonify({"results": results})
    except Exception as exc:
        return jsonify({"results": [], "error": str(exc)})


@spa.route("/api/v2/search/global", methods=["GET"])
@user_login_required
def api_global_search():
    q = (request.args.get("q") or "").strip().lower()
    if not q:
        return jsonify({"books": [], "movies": [], "highlights": []})

    books = []
    for b in calibre_db.session.query(db.Books).options(joinedload(db.Books.authors)).all():
        authors = [a.name.replace("|", ",") for a in (b.authors or [])]
        if q in (b.title or "").lower() or any(q in a.lower() for a in authors):
            books.append({"id": int(b.id), "source": "calibre", "title": b.title, "subtitle": ", ".join(authors)})
            if len(books) >= 8:
                break
    if len(books) < 8:
        for b in ub.session.query(ExternalBook).all():
            if q in (b.title or "").lower() or any(q in a.lower() for a in b.authors):
                books.append({"id": int(b.id), "source": "personal", "title": b.title, "subtitle": ", ".join(b.authors)})
                if len(books) >= 8:
                    break

    movies = []
    for m in ub.session.query(Movie).all():
        if q in (m.title or "").lower() or q in (m.director or "").lower():
            movies.append({"id": int(m.id), "title": m.title, "subtitle": " · ".join(p for p in ((m.release_date or "")[:4], m.director) if p)})
            if len(movies) >= 8:
                break

    highlights = []
    for h in ub.session.query(BookHighlight).order_by(BookHighlight.created_at.desc()).limit(200).all():
        if q in (h.content or "").lower() or q in (h.book_title or "").lower() or q in (h.note or "").lower():
            highlights.append({"id": int(h.id), "book_title": h.book_title, "content": (h.content or "")[:140], "calibre_book_id": h.calibre_book_id, "external_book_id": h.external_book_id})
            if len(highlights) >= 6:
                break

    return jsonify({"books": books, "movies": movies, "highlights": highlights})


@spa.route("/api/v2/locations", methods=["GET"])
@user_login_required
def api_locations():
    grouped: dict[str, dict[str, Any]] = defaultdict(lambda: {"books": [], "movies": []})
    for b in ub.session.query(ExternalBook).order_by(ExternalBook.title.asc()).all():
        loc = (b.location or "").strip() or "Unassigned"
        grouped[loc]["books"].append(_serialize_personal_card(b))
    for m in ub.session.query(Movie).order_by(Movie.title.asc()).all():
        loc = (m.location or "").strip() or "Unassigned"
        grouped[loc]["movies"].append(_serialize_movie_card(m))

    locations = []
    for name, bucket in sorted(grouped.items(), key=lambda kv: (kv[0] == "Unassigned", kv[0].lower())):
        locations.append(
            {
                "name": name,
                "total": len(bucket["books"]) + len(bucket["movies"]),
                "books": bucket["books"],
                "movies": bucket["movies"],
            }
        )
    return jsonify({"locations": locations})


def _serialize_wishlist_item(r: MediaRequest) -> dict[str, Any]:
    authors = r.authors or []
    director = (r.director or "").strip()
    creator = director if r.content_type in ("movie", "tv") else ", ".join(authors)
    raw_cover = (r.cover_url or "").strip()
    idents = r.identifiers or {}
    return {
        "id": int(r.id),
        "title": r.title,
        "authors": authors,
        "director": director,
        "authors_or_director": creator,
        "content_type": r.content_type,
        "status": r.status,
        "note": r.note or "",
        "cover_url": raw_cover,
        "cover_proxy_url": f"/api/v2/cover-proxy?url={quote(raw_cover, safe='')}"
        if raw_cover.startswith(("http://", "https://"))
        else "",
        "identifiers": idents,
        "release_date": str(idents.get("release_date") or idents.get("pubdate") or ""),
        "overview": str(idents.get("overview") or ""),
        "publisher": str(idents.get("publisher") or ""),
        "streaming_service": str(idents.get("streaming_service") or ""),
        "metadata_provider": r.metadata_provider or "",
        "metadata_id": r.metadata_id or "",
        "metadata_url": r.metadata_url or "",
        "created_at": r.created_at.isoformat() if r.created_at else "",
    }


@spa.route("/api/v2/wishlist", methods=["GET"])
@user_login_required
def api_wishlist():
    rows = ub.session.query(MediaRequest).order_by(MediaRequest.created_at.desc()).limit(100).all()
    items = [_serialize_wishlist_item(r) for r in rows]
    return jsonify({"items": items, "total": len(items)})


@spa.route("/api/v2/wishlist", methods=["POST"])
@user_login_required
def api_wishlist_create():
    payload = request.get_json(silent=True) or {}
    title = str(payload.get("title") or "").strip()[:300]
    if not title:
        return jsonify({"ok": False, "error": "Title is required."}), 400
    content_type = str(payload.get("content_type") or "book").strip().lower()
    if content_type not in ("book", "audiobook", "movie", "tv"):
        content_type = "book"

    authors_raw = payload.get("authors")
    if isinstance(authors_raw, list):
        authors = [str(a).strip() for a in authors_raw if str(a).strip()]
    else:
        creator_str = str(payload.get("authors_or_director") or "").strip()
        authors = [a.strip() for a in creator_str.split(",") if a.strip()] if (creator_str and content_type not in ("movie", "tv")) else []

    director = str(payload.get("director") or "").strip()[:300]
    if not director and content_type in ("movie", "tv"):
        director = str(payload.get("authors_or_director") or "").strip()[:300]

    identifiers = dict(payload.get("identifiers") or {}) if isinstance(payload.get("identifiers"), dict) else {}
    cover_url = str(payload.get("cover_url") or "").strip()[:2000]
    metadata_provider = str(payload.get("metadata_provider") or "").strip()[:50]
    metadata_id = str(payload.get("metadata_id") or "").strip()[:255]
    metadata_url = str(payload.get("metadata_url") or "").strip()[:1000]
    note = str(payload.get("note") or payload.get("notes") or "").strip()[:2000]

    # Enrich movie or TV show from TMDB details if tmdb_id was chosen from online search
    tmdb_id = payload.get("tmdb_id") or identifiers.get("tmdb_id")
    if content_type == "movie" and tmdb_id:
        try:
            client = TMDBClient()
            if client.configured:
                details = client.details(int(tmdb_id))
                if details:
                    title = str(details.get("title") or title)[:300]
                    director = str(details.get("director") or director)[:300]
                    cover_url = str(details.get("poster_url") or cover_url)[:2000]
                    metadata_provider = "tmdb"
                    metadata_id = str(details.get("tmdb_id") or tmdb_id)
                    metadata_url = f"https://www.themoviedb.org/movie/{metadata_id}"
                    identifiers["tmdb_id"] = metadata_id
                    if details.get("imdb_id"):
                        identifiers["imdb_id"] = str(details["imdb_id"])
                    if details.get("release_date"):
                        identifiers["release_date"] = str(details["release_date"])
                    if details.get("overview"):
                        identifiers["overview"] = str(details["overview"])[:2000]
        except Exception as exc:
            log.debug("TMDB enrichment for wishlist item skipped: %s", exc)
    elif content_type == "tv" and tmdb_id:
        try:
            client = TMDBClient()
            if client.configured:
                details = client.tv_details(int(tmdb_id))
                if details:
                    title = str(details.get("title") or title)[:300]
                    director = str(details.get("creator") or director)[:300]
                    cover_url = str(details.get("poster_url") or cover_url)[:2000]
                    metadata_provider = "tmdb"
                    metadata_id = str(details.get("tmdb_id") or tmdb_id)
                    metadata_url = f"https://www.themoviedb.org/tv/{metadata_id}"
                    identifiers["tmdb_id"] = metadata_id
                    if details.get("first_air_date"):
                        identifiers["release_date"] = str(details["first_air_date"])
                    if details.get("overview"):
                        identifiers["overview"] = str(details["overview"])[:2000]
                    if details.get("streaming_service"):
                        identifiers["streaming_service"] = str(details["streaming_service"])
                    if details.get("seasons") is not None:
                        identifiers["seasons"] = str(details["seasons"])
        except Exception as exc:
            log.debug("TMDB TV enrichment for wishlist item skipped: %s", exc)

    if payload.get("overview") and "overview" not in identifiers:
        identifiers["overview"] = re.sub(r"<[^>]+>", " ", str(payload["overview"])).strip()[:2000]
    if payload.get("publisher") and "publisher" not in identifiers:
        identifiers["publisher"] = str(payload["publisher"]).strip()[:200]

    if payload.get("release_date") and "release_date" not in identifiers:
        identifiers["release_date"] = str(payload["release_date"]).strip()[:20]
    if payload.get("pubdate") and "pubdate" not in identifiers:
        identifiers["pubdate"] = str(payload["pubdate"]).strip()[:20]
    if payload.get("isbn_13") and "isbn" not in identifiers:
        identifiers["isbn"] = str(payload["isbn_13"]).strip()[:32]
    if payload.get("asin") and "amazon" not in identifiers:
        identifiers["amazon"] = str(payload["asin"]).strip()[:32]

    rec = MediaRequest(
        user_id=int(current_user.id),
        content_type=content_type,
        status="pending",
        title=title,
        director=director,
        metadata_provider=metadata_provider,
        metadata_id=metadata_id,
        metadata_url=metadata_url,
        cover_url=cover_url,
        note=note,
    )
    rec.authors = authors
    rec.identifiers = identifiers
    ub.session.add(rec)
    ub.session.commit()
    return jsonify({"ok": True, "id": int(rec.id), "item": _serialize_wishlist_item(rec)}), 201


@spa.route("/api/v2/wishlist/<int:item_id>", methods=["PUT"])
@user_login_required
def api_wishlist_update(item_id: int):
    rec = ub.session.get(MediaRequest, item_id)
    if rec is None:
        abort(404)
    payload = request.get_json(silent=True) or {}
    if "status" in payload:
        st = str(payload["status"] or "").strip().lower()
        if st in ("pending", "approved", "rejected", "fulfilled", "cancelled"):
            rec.status = st
    if "note" in payload or "notes" in payload:
        rec.note = str(payload.get("note") if "note" in payload else payload.get("notes") or "").strip()[:2000]
    ub.session.commit()
    return jsonify({"ok": True, "id": int(rec.id), "status": rec.status})


@spa.route("/api/v2/wishlist/<int:item_id>", methods=["DELETE"])
@user_login_required
def api_wishlist_delete(item_id: int):
    rec = ub.session.get(MediaRequest, item_id)
    if rec is None:
        abort(404)
    ub.session.delete(rec)
    ub.session.commit()
    return jsonify({"ok": True})


@spa.route("/api/v2/kindle/status", methods=["GET"])
@user_login_required
def api_kindle_status():
    client = KindleBridgeClient()
    health = client.health()
    if not health.get("reachable"):
        return jsonify({"connected": False, "bridge_reachable": False, "device": None})
    status = client.get_device()
    return jsonify(
        {
            "connected": bool(status.get("connected")),
            "bridge_reachable": True,
            "device": status.get("device"),
        }
    )


@spa.route("/movies/<int:movie_id>/poster", methods=["GET"])
@user_login_required
def api_serve_movie_poster(movie_id: int):
    from ..media.artwork import ArtworkStore, serve_artwork

    movie = ub.session.get(Movie, movie_id)
    return serve_artwork(ArtworkStore(ub.app_DB_path, "movie_covers"), movie.poster_filename if movie else None)


@spa.route("/movies/<int:movie_id>/backdrop", methods=["GET"])
@user_login_required
def api_serve_movie_backdrop(movie_id: int):
    from ..media.artwork import ArtworkStore, serve_artwork

    movie = ub.session.get(Movie, movie_id)
    return serve_artwork(ArtworkStore(ub.app_DB_path, "movie_backdrops"), movie.backdrop_filename if movie else None)


@spa.route("/books/personal/<int:book_id>/cover", methods=["GET"])
@spa.route("/external-books/<int:book_id>/cover", methods=["GET"])
@user_login_required
def api_serve_personal_book_cover(book_id: int):
    from ..media.artwork import ArtworkStore, serve_artwork

    book = ub.session.get(ExternalBook, book_id)
    return serve_artwork(
        ArtworkStore(ub.app_DB_path, "external_book_covers"),
        book.cover_filename if book else None,
    )


@spa.route("/api/v2/kindle", methods=["GET"])
@user_login_required
def api_kindle_overview():
    _refresh_calibre_session()
    force_refresh = (request.args.get("refresh") or "").strip().lower() in ("1", "true", "yes")
    client = KindleBridgeClient()
    health = client.health()
    status_snapshot = client.get_device(force=force_refresh) if health.get("reachable") else {}
    if status_snapshot.get("warning") and not health.get("warning"):
        health["warning"] = status_snapshot["warning"]

    books_state = (
        client.list_books(force=force_refresh)
        if (health.get("reachable") and status_snapshot.get("connected"))
        else {"connected": False, "device": None, "books": [], "error": health.get("error")}
    )

    all_calibre = (
        calibre_db.session.query(db.Books)
        .options(joinedload(db.Books.authors), joinedload(db.Books.data), joinedload(db.Books.identifiers))
        .order_by(db.Books.timestamp.desc())
        .all()
    )
    all_external = ub.session.query(ExternalBook).all()

    device_books, on_device_ids = annotate_library_and_device_books(
        books_state.get("books") or [],
        all_calibre,
        external_books=all_external,
    )

    device = books_state.get("device")
    storage = None
    if device and device.get("total_bytes"):
        total = device["total_bytes"]
        free = device.get("free_bytes") or 0
        used = max(total - free, 0)
        storage = {
            "total": format_bytes(total),
            "free": format_bytes(free),
            "used": format_bytes(used),
            "used_pct": min(max(int(round((used / total) * 100)), 0), 100) if total > 0 else 0,
        }

    return jsonify(
        {
            "bridge_configured": client.is_configured,
            "bridge_url": client.base_url,
            "health": health,
            "connected": bool(books_state.get("connected")),
            "device": device,
            "storage": storage,
            "device_books": device_books,
            "library_books": [_serialize_calibre_card(b, on_kindle=(b.id in on_device_ids)) for b in all_calibre[:100]],
            "send_formats": list(SEND_TARGET_FORMATS),
            "import_formats": list(IMPORT_TARGET_FORMATS),
            "jobs": kindle_jobs.list_jobs(),
        }
    )


@spa.route("/api/v2/kindle/jobs", methods=["GET"])
@user_login_required
def api_kindle_jobs():
    return jsonify({"jobs": kindle_jobs.list_jobs()})


def _queue_single_kindle_import(app_obj, *, device_path: str, title: str, authors: list[str], convert_to: str) -> dict[str, Any]:
    def _task() -> dict[str, Any]:
        with app_obj.app_context():
            res = import_kindle_book_to_library(
                device_path,
                convert_to=convert_to,
                title=title,
                authors=authors,
                client=KindleBridgeClient(),
                on_book_added=lambda _bid: _refresh_calibre_session(),
            )
            _refresh_calibre_session()
            extras = []
            if res.get("metadata_enriched"):
                extras.append("metadata")
            if res.get("has_cover"):
                extras.append("cover")
            extra_str = f" with {' & '.join(extras)}" if extras else ""
            res["message"] = f"Imported '{res.get('title') or title}' ({res.get('format')}){extra_str}."
            return res

    return kindle_jobs.submit(kind="import", title=title, fn=_task, meta={"path": device_path})


@spa.route("/api/v2/kindle/import", methods=["POST"])
@user_login_required
def api_kindle_async_import():
    if not (current_user.role_upload() or current_user.role_edit() or current_user.role_admin()):
        abort(403)
    payload = request.get_json(silent=True) or {}
    device_path = str(payload.get("path") or "").strip()
    if not device_path:
        return jsonify({"ok": False, "error": "path is required"}), 400
    title = str(payload.get("title") or "").strip() or Path(device_path).stem
    raw_authors = payload.get("authors") or []
    authors = [str(a).strip() for a in raw_authors if str(a).strip()] if isinstance(raw_authors, list) else []
    convert_to = str(payload.get("convert_to") or "original").strip()
    job = _queue_single_kindle_import(
        current_app._get_current_object(),
        device_path=device_path,
        title=title,
        authors=authors,
        convert_to=convert_to,
    )
    return jsonify({"ok": True, "job": job}), 202


@spa.route("/api/v2/kindle/import-bulk", methods=["POST"])
@user_login_required
def api_kindle_bulk_import():
    if not (current_user.role_upload() or current_user.role_edit() or current_user.role_admin()):
        abort(403)
    payload = request.get_json(silent=True) or {}
    books = payload.get("books")
    if not isinstance(books, list) or not books:
        return jsonify({"ok": False, "error": "books list is required"}), 400

    app_obj = current_app._get_current_object()
    queued = []
    for item in books[:50]:
        if not isinstance(item, dict):
            continue
        device_path = str(item.get("path") or "").strip()
        if not device_path:
            continue
        title = str(item.get("title") or "").strip() or Path(device_path).stem
        raw_authors = item.get("authors") or []
        authors = [str(a).strip() for a in raw_authors if str(a).strip()] if isinstance(raw_authors, list) else []
        convert_to = str(item.get("convert_to") or "original").strip()
        queued.append(
            _queue_single_kindle_import(
                app_obj,
                device_path=device_path,
                title=title,
                authors=authors,
                convert_to=convert_to,
            )
        )
    return jsonify({"ok": True, "queued": len(queued), "jobs": queued}), 202


@spa.route("/api/v2/kindle/send/<int:book_id>", methods=["POST"])
@user_login_required
def api_kindle_async_send(book_id: int):
    if not (current_user.role_download() or current_user.role_edit() or current_user.role_admin()):
        abort(403)
    book = (
        calibre_db.session.query(db.Books)
        .options(joinedload(db.Books.authors), joinedload(db.Books.data))
        .filter(db.Books.id == book_id)
        .first()
    )
    if book is None:
        abort(404)
    payload = request.get_json(silent=True) or {}
    target_format = str(payload.get("format") or "azw3").strip()
    title = book.title or f"Book #{book_id}"
    app_obj = current_app._get_current_object()

    def _task() -> dict[str, Any]:
        with app_obj.app_context():
            fresh_book = (
                calibre_db.session.query(db.Books)
                .options(joinedload(db.Books.authors), joinedload(db.Books.data))
                .filter(db.Books.id == book_id)
                .first()
            )
            if fresh_book is None:
                raise RuntimeError("Book not found")
            res = send_calibre_book_to_kindle(fresh_book, target_format=target_format, client=KindleBridgeClient())
            sidecar_count = len(res.get("sidecars_uploaded") or [])
            extra = f" + {sidecar_count} Word Wise/X-Ray file{'s' if sidecar_count != 1 else ''}" if sidecar_count else ""
            res["message"] = f"Sent '{res['title']}' ({res['format']}{extra}) to Kindle."
            return res

    job = kindle_jobs.submit(kind="send", title=title, fn=_task, meta={"book_id": book_id, "format": target_format})
    return jsonify({"ok": True, "job": job}), 202


@spa.route("/api/v2/kindle/send-email/<int:book_id>", methods=["POST"])
@user_login_required
def api_kindle_send_email(book_id: int):
    if not (current_user.role_download() or current_user.role_edit() or current_user.role_admin()):
        abort(403)
    payload = request.get_json(silent=True) or {}
    recipient = str(payload.get("email") or getattr(current_user, "kindle_mail", "") or "").strip()
    if not recipient or "@" not in recipient:
        return jsonify({"ok": False, "error": "Configure your @kindle.com email in your profile or enter an email address."}), 400

    book = calibre_db.session.query(db.Books).options(joinedload(db.Books.data)).filter(db.Books.id == book_id).first()
    if book is None:
        abort(404)
    if not book.data:
        return jsonify({"ok": False, "error": "This book has no attached file to email."}), 400

    preferred_fmt = str(payload.get("format") or "").lower().strip()
    available = [str(d.format).lower() for d in book.data]
    book_format = preferred_fmt if preferred_fmt in available else ("epub" if "epub" in available else available[0])

    result = helper.send_mail(book_id, book_format, 0, recipient, config.get_book_path(), current_user.name)
    if result is None:
        return jsonify({"ok": True, "message": f"Queued '{book.title}' ({book_format.upper()}) to {recipient}."})
    return jsonify({"ok": False, "error": str(result)}), 400


@spa.route("/api/v2/kindle/delete", methods=["POST"])
@user_login_required
def api_kindle_delete():
    if not (current_user.role_delete_books() or current_user.role_edit() or current_user.role_admin()):
        abort(403)
    payload = request.get_json(silent=True) or {}
    path = str(payload.get("path") or "").strip()
    if not path:
        return jsonify({"ok": False, "error": "path is required"}), 400
    try:
        KindleBridgeClient().delete_books([path])
    except KindleBridgeError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True, "message": "Removed book from Kindle."})


@spa.route("/api/v2/kindle/eject", methods=["POST"])
@user_login_required
def api_kindle_eject():
    if not (current_user.role_download() or current_user.role_edit() or current_user.role_admin()):
        abort(403)
    try:
        KindleBridgeClient().eject()
    except KindleBridgeError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True, "message": "Kindle ejected safely."})


@spa.route("/api/v2/highlights", methods=["GET"])
@user_login_required
def api_highlights_list():
    q = (request.args.get("q") or "").strip().lower()
    calibre_id = request.args.get("calibre_book_id", type=int)
    external_id = request.args.get("external_book_id", type=int)

    query = ub.session.query(BookHighlight).order_by(BookHighlight.created_at.desc(), BookHighlight.id.desc())
    if calibre_id is not None:
        query = query.filter(BookHighlight.calibre_book_id == calibre_id)
    if external_id is not None:
        query = query.filter(BookHighlight.external_book_id == external_id)

    rows = query.limit(500).all()
    items = []
    for row in rows:
        d = row.to_dict()
        if not q or q in d["content"].lower() or q in d["book_title"].lower() or q in d["book_author"].lower() or q in d["note"].lower():
            items.append(d)
    return jsonify({"highlights": items, "total": len(items)})


@spa.route("/api/v2/highlights", methods=["POST"])
@user_login_required
def api_highlights_create():
    if not (current_user.role_edit() or current_user.role_upload() or current_user.role_admin()):
        abort(403)
    payload = request.get_json(silent=True) or {}
    book_title = str(payload.get("book_title") or "").strip()
    content = str(payload.get("content") or "").strip()
    if not book_title or not content:
        return jsonify({"ok": False, "error": "book_title and content are required"}), 400
    book_author = str(payload.get("book_author") or "").strip()
    location = str(payload.get("location") or "").strip()
    note = str(payload.get("note") or "").strip()
    kind = str(payload.get("kind") or "highlight").strip()
    if kind not in ("highlight", "note", "bookmark"):
        kind = "highlight"
    h = _compute_hash(book_title, kind, location, content)
    existing = ub.session.query(BookHighlight).filter(BookHighlight.content_hash == h).first()
    if existing is not None:
        return jsonify({"ok": True, "highlight": existing.to_dict(), "duplicate": True})

    rec = BookHighlight(
        content_hash=h,
        book_title=book_title[:300],
        book_author=book_author[:300],
        calibre_book_id=payload.get("calibre_book_id"),
        external_book_id=payload.get("external_book_id"),
        kind=kind,
        location=location[:120],
        content=content,
        note=note,
        source="manual",
    )
    ub.session.add(rec)
    ub.session.commit()
    return jsonify({"ok": True, "highlight": rec.to_dict()}), 201


@spa.route("/api/v2/highlights/sync-kindle", methods=["POST"])
@user_login_required
def api_highlights_sync_kindle():
    if not (current_user.role_edit() or current_user.role_upload() or current_user.role_admin()):
        abort(403)
    try:
        stats = sync_clippings_from_kindle()
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify(
        {
            "ok": True,
            "stats": stats,
            "message": f"Synced {stats['imported']} new highlight(s) from Kindle ({stats['skipped']} already saved).",
        }
    )


@spa.route("/api/v2/highlights/upload", methods=["POST"])
@user_login_required
def api_highlights_upload():
    if not (current_user.role_edit() or current_user.role_upload() or current_user.role_admin()):
        abort(403)
    raw_text = ""
    if "file" in request.files:
        raw_text = request.files["file"].read().decode("utf-8", errors="replace")
    else:
        payload = request.get_json(silent=True) or {}
        raw_text = str(payload.get("text") or "")
    if not raw_text.strip():
        return jsonify({"ok": False, "error": "Provide a My Clippings.txt file or text."}), 400
    stats = import_clippings_text(raw_text, source="kindle_clippings")
    return jsonify(
        {
            "ok": True,
            "stats": stats,
            "message": f"Imported {stats['imported']} new highlight(s) ({stats['skipped']} duplicates skipped).",
        }
    )


@spa.route("/api/v2/highlights/<int:highlight_id>", methods=["DELETE"])
@user_login_required
def api_highlights_delete(highlight_id: int):
    if not (current_user.role_delete_books() or current_user.role_edit() or current_user.role_admin()):
        abort(403)
    rec = ub.session.get(BookHighlight, highlight_id)
    if rec is None:
        abort(404)
    ub.session.delete(rec)
    ub.session.commit()
    return jsonify({"ok": True})


@spa.route("/api/v2/highlights/export.md", methods=["GET"])
@user_login_required
def api_highlights_export():
    calibre_id = request.args.get("calibre_book_id", type=int)
    query = ub.session.query(BookHighlight).order_by(BookHighlight.book_title.asc(), BookHighlight.id.asc())
    if calibre_id is not None:
        query = query.filter(BookHighlight.calibre_book_id == calibre_id)
    md = export_highlights_markdown(query.all())
    return Response(
        md,
        mimetype="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="gholib-highlights.md"'},
    )


def _resolve_calibre_cover_path_threadsafe(book_id: int) -> Path | None:
    """Resolve a Calibre book's cover.jpg using a read-only sqlite3 query (thread-safe under concurrent image loads)."""
    book_root = config.get_book_path()
    if not book_root:
        return None
    meta_db = Path(book_root) / "metadata.db"
    if not meta_db.is_file():
        return None
    import sqlite3

    try:
        conn = sqlite3.connect(f"file:{meta_db}?mode=ro", uri=True, timeout=5.0)
        try:
            row = conn.execute("SELECT path, has_cover FROM books WHERE id = ?", (int(book_id),)).fetchone()
        finally:
            conn.close()
        if row and row[0] and row[1]:
            return Path(book_root) / row[0] / "cover.jpg"
    except Exception:
        pass
    return None


def _resolve_app_artwork_path_threadsafe(table: str, col: str, subdir: str, item_id: int) -> Path | None:
    """Resolve a Movie or ExternalBook artwork file using a read-only sqlite3 query (thread-safe)."""
    db_path = getattr(ub, "app_DB_path", None)
    if not db_path or not Path(db_path).is_file():
        return None
    import sqlite3

    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0)
        try:
            row = conn.execute(f"SELECT {col} FROM {table} WHERE id = ?", (int(item_id),)).fetchone()
        finally:
            conn.close()
        if row and row[0]:
            return Path(db_path).parent / subdir / row[0]
    except Exception:
        pass
    return None


@spa.route("/api/v2/cover/calibre/<int:book_id>", methods=["GET"])
@user_login_required
def serve_calibre_cover(book_id: int):
    """Serve the live full-resolution cover.jpg directly from the Calibre library (never stale legacy cache)."""
    source = _resolve_calibre_cover_path_threadsafe(book_id)
    if not source or not source.is_file():
        abort(404)
    try:
        raw = source.read_bytes()
    except OSError:
        abort(404)
    mime = "image/png" if raw.startswith(b"\x89PNG") else ("image/webp" if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP" else "image/jpeg")
    resp = Response(raw, mimetype=mime)
    resp.headers["Cache-Control"] = "private, max-age=3600"
    return resp


@spa.route("/api/v2/thumb/<kind>/<int:item_id>", methods=["GET"])
@user_login_required
def serve_thumb(kind: str, item_id: int):
    source: Path | None = None
    if kind == "calibre":
        source = _resolve_calibre_cover_path_threadsafe(item_id)
    elif kind == "personal":
        source = _resolve_app_artwork_path_threadsafe("external_book", "cover_filename", "external_book_covers", item_id)
    elif kind == "movie":
        source = _resolve_app_artwork_path_threadsafe("movie", "poster_filename", "movie_covers", item_id)
    else:
        abort(404)

    result = get_or_build_webp_thumbnail(source) if source else None
    if result is None:
        abort(404)
    data, mime = result
    resp = Response(data, mimetype=mime)
    resp.headers["Cache-Control"] = "private, max-age=3600"
    return resp


# ---------------------------------------------------------------------------
# Virtual Shelves / Collections (compatible with Calibre-Web ub.Shelf)
# ---------------------------------------------------------------------------


def _visible_shelves_query():
    return (
        ub.session.query(ub.Shelf)
        .filter((ub.Shelf.user_id == current_user.id) | (ub.Shelf.is_public == 1))
        .order_by(ub.Shelf.name.asc())
    )


def _can_modify_shelf(shelf: ub.Shelf) -> bool:
    if shelf.user_id == current_user.id:
        return True
    if shelf.is_public and (current_user.role_edit_shelfs() or current_user.role_admin()):
        return True
    return bool(current_user.role_admin())


@spa.route("/api/v2/shelves", methods=["GET"])
@user_login_required
def api_shelves_list():
    shelves = _visible_shelves_query().all()
    shelf_ids = [s.id for s in shelves]
    links_by_shelf: dict[int, list[int]] = defaultdict(list)
    if shelf_ids:
        rows = (
            ub.session.query(ub.BookShelf)
            .filter(ub.BookShelf.shelf.in_(shelf_ids))
            .order_by(ub.BookShelf.order.asc(), ub.BookShelf.date_added.desc())
            .all()
        )
        for r in rows:
            links_by_shelf[int(r.shelf)].append(int(r.book_id))

    all_preview_ids: set[int] = set()
    for bids in links_by_shelf.values():
        all_preview_ids.update(bids[:4])
    has_cover_ids: set[int] = set()
    if all_preview_ids:
        cover_rows = (
            calibre_db.session.query(db.Books.id, db.Books.has_cover)
            .filter(db.Books.id.in_(list(all_preview_ids)))
            .all()
        )
        has_cover_ids = {int(bid) for bid, hc in cover_rows if hc}

    items = []
    for s in shelves:
        bids = links_by_shelf.get(int(s.id), [])
        previews = [f"/api/v2/thumb/calibre/{bid}" for bid in bids[:4] if bid in has_cover_ids]
        items.append(
            {
                "id": int(s.id),
                "name": s.name,
                "is_public": bool(s.is_public),
                "is_owner": int(s.user_id) == int(current_user.id),
                "can_edit": _can_modify_shelf(s),
                "book_count": len(bids),
                "book_ids": bids,
                "preview_covers": previews,
            }
        )
    return jsonify({"shelves": items})


@spa.route("/api/v2/shelves", methods=["POST"])
@user_login_required
def api_shelves_create():
    payload = request.get_json(silent=True) or {}
    name = str(payload.get("name") or "").strip()[:120]
    if not name:
        return jsonify({"ok": False, "error": "Shelf name is required."}), 400
    is_public = 1 if (payload.get("is_public") and (current_user.role_edit_shelfs() or current_user.role_admin())) else 0
    existing = (
        ub.session.query(ub.Shelf)
        .filter(ub.Shelf.name == name, ub.Shelf.user_id == current_user.id)
        .first()
    )
    if existing:
        return jsonify({"ok": False, "error": f"You already have a shelf named '{name}'."}), 400
    shelf = ub.Shelf(name=name, is_public=is_public, user_id=current_user.id)
    ub.session.add(shelf)
    ub.session.commit()
    return jsonify(
        {
            "ok": True,
            "shelf": {
                "id": int(shelf.id),
                "name": shelf.name,
                "is_public": bool(shelf.is_public),
                "is_owner": True,
                "can_edit": True,
                "book_count": 0,
                "book_ids": [],
                "preview_covers": [],
            },
        }
    ), 201


@spa.route("/api/v2/shelves/<int:shelf_id>", methods=["GET"])
@user_login_required
def api_shelf_detail(shelf_id: int):
    shelf = ub.session.get(ub.Shelf, shelf_id)
    if shelf is None or (shelf.user_id != current_user.id and not shelf.is_public):
        abort(404)
    links = (
        ub.session.query(ub.BookShelf)
        .filter(ub.BookShelf.shelf == shelf_id)
        .order_by(ub.BookShelf.order.asc(), ub.BookShelf.date_added.desc())
        .all()
    )
    ordered_ids = [int(l.book_id) for l in links]
    books_by_id: dict[int, Any] = {}
    if ordered_ids:
        rows = (
            calibre_db.session.query(db.Books)
            .options(joinedload(db.Books.authors), joinedload(db.Books.data), joinedload(db.Books.ratings))
            .filter(db.Books.id.in_(ordered_ids))
            .all()
        )
        books_by_id = {int(b.id): b for b in rows}

    status_map = {
        int(r.item_id): r.status
        for r in ub.session.query(MediaStatus).filter(MediaStatus.media_kind == "calibre").all()
    }
    books = []
    for bid in ordered_ids:
        b = books_by_id.get(bid)
        if b is None:
            continue
        books.append(
            {
                "id": int(b.id),
                "source": "calibre",
                "title": b.title,
                "authors": [a.name.replace("|", ",") for a in (b.authors or [])],
                "cover_url": f"/api/v2/thumb/calibre/{b.id}" if b.has_cover else None,
                "formats": [str(d.format).upper() for d in (b.data or [])],
                "rating": round(b.ratings[0].rating / 2.0, 1) if (b.ratings and b.ratings[0].rating) else None,
                "status": status_map.get(int(b.id), "unread"),
            }
        )
    return jsonify(
        {
            "id": int(shelf.id),
            "name": shelf.name,
            "is_public": bool(shelf.is_public),
            "is_owner": int(shelf.user_id) == int(current_user.id),
            "can_edit": _can_modify_shelf(shelf),
            "books": books,
        }
    )


@spa.route("/api/v2/shelves/<int:shelf_id>", methods=["PUT"])
@user_login_required
def api_shelf_update(shelf_id: int):
    shelf = ub.session.get(ub.Shelf, shelf_id)
    if shelf is None:
        abort(404)
    if not _can_modify_shelf(shelf):
        abort(403)
    payload = request.get_json(silent=True) or {}
    if "name" in payload:
        new_name = str(payload.get("name") or "").strip()[:120]
        if not new_name:
            return jsonify({"ok": False, "error": "Shelf name cannot be empty."}), 400
        shelf.name = new_name
    if "is_public" in payload and (current_user.role_edit_shelfs() or current_user.role_admin()):
        shelf.is_public = 1 if payload.get("is_public") else 0
    ub.session.commit()
    return jsonify({"ok": True, "id": int(shelf.id), "name": shelf.name, "is_public": bool(shelf.is_public)})


@spa.route("/api/v2/shelves/<int:shelf_id>", methods=["DELETE"])
@user_login_required
def api_shelf_delete(shelf_id: int):
    shelf = ub.session.get(ub.Shelf, shelf_id)
    if shelf is None:
        abort(404)
    if not _can_modify_shelf(shelf):
        abort(403)
    name = shelf.name
    ub.session.query(ub.BookShelf).filter(ub.BookShelf.shelf == shelf_id).delete()
    ub.session.delete(shelf)
    ub.session.commit()
    return jsonify({"ok": True, "message": f"Deleted shelf '{name}'."})


@spa.route("/api/v2/shelves/<int:shelf_id>/books/<int:book_id>", methods=["POST"])
@user_login_required
def api_shelf_add_book(shelf_id: int, book_id: int):
    shelf = ub.session.get(ub.Shelf, shelf_id)
    if shelf is None:
        abort(404)
    if not _can_modify_shelf(shelf):
        abort(403)
    book = calibre_db.session.query(db.Books).filter(db.Books.id == book_id).first()
    if book is None:
        abort(404)
    exists = (
        ub.session.query(ub.BookShelf)
        .filter(ub.BookShelf.shelf == shelf_id, ub.BookShelf.book_id == book_id)
        .first()
    )
    if exists is None:
        max_order = (
            ub.session.query(ub.BookShelf.order)
            .filter(ub.BookShelf.shelf == shelf_id)
            .order_by(ub.BookShelf.order.desc())
            .first()
        )
        next_order = (int(max_order[0]) + 1) if (max_order and max_order[0] is not None) else 1
        ub.session.add(ub.BookShelf(shelf=shelf_id, book_id=book_id, order=next_order))
        ub.session.commit()
    return jsonify({"ok": True, "shelf_id": shelf_id, "book_id": book_id, "message": f"Added to '{shelf.name}'."})


@spa.route("/api/v2/shelves/<int:shelf_id>/books/<int:book_id>", methods=["DELETE"])
@user_login_required
def api_shelf_remove_book(shelf_id: int, book_id: int):
    shelf = ub.session.get(ub.Shelf, shelf_id)
    if shelf is None:
        abort(404)
    if not _can_modify_shelf(shelf):
        abort(403)
    ub.session.query(ub.BookShelf).filter(
        ub.BookShelf.shelf == shelf_id, ub.BookShelf.book_id == book_id
    ).delete()
    ub.session.commit()
    return jsonify({"ok": True, "shelf_id": shelf_id, "book_id": book_id, "message": f"Removed from '{shelf.name}'."})


# ---------------------------------------------------------------------------
# Companion Reviews (Spoiler-Free + Spoiler Versions for Books & Movies)
# ---------------------------------------------------------------------------


@spa.route("/api/v2/reviews/<kind>/<int:item_id>", methods=["GET"])
@user_login_required
def api_reviews_list(kind: str, item_id: int):
    if kind not in ("calibre", "personal", "movie", "tv"):
        abort(404)
    uid = int(current_user.id)
    rows = (
        ub.session.query(MediaReview)
        .filter_by(media_kind=kind, item_id=item_id)
        .order_by(MediaReview.updated_at.desc())
        .all()
    )
    serialized = [r.to_dict(current_user_id=uid) for r in rows]
    # Keep current user's review at the top
    serialized.sort(key=lambda item: (0 if item["is_mine"] else 1))
    my_review = next((r for r in serialized if r["is_mine"]), None)
    return jsonify({"reviews": serialized, "my_review": my_review})


@spa.route("/api/v2/reviews/<kind>/<int:item_id>", methods=["PUT"])
@user_login_required
def api_reviews_upsert(kind: str, item_id: int):
    if kind not in ("calibre", "personal", "movie", "tv"):
        abort(404)
    payload = request.get_json(silent=True) or {}
    spoiler_free = str(payload.get("spoiler_free") or "").strip()[:10000]
    spoiler_text = str(payload.get("spoiler_text") or "").strip()[:15000]
    verdict = str(payload.get("verdict") or "").strip()[:80]

    raw_rating = payload.get("rating")
    rating: float | None = None
    if raw_rating not in (None, ""):
        try:
            r_val = float(raw_rating)
            if 0.5 <= r_val <= 5.0:
                rating = round(r_val * 2.0) / 2.0
        except (TypeError, ValueError):
            rating = None

    if not spoiler_free and not spoiler_text and rating is None and not verdict:
        return jsonify({"ok": False, "error": "Please add a rating, verdict, or review text."}), 400

    uid = int(current_user.id)
    uname = str(getattr(current_user, "name", "") or "Reader").strip()[:120]
    rec = (
        ub.session.query(MediaReview)
        .filter_by(user_id=uid, media_kind=kind, item_id=item_id)
        .first()
    )
    if rec is None:
        rec = MediaReview(
            user_id=uid,
            user_name=uname,
            media_kind=kind,
            item_id=item_id,
        )
        ub.session.add(rec)
    rec.user_name = uname
    rec.rating = rating
    rec.verdict = verdict
    rec.spoiler_free = spoiler_free
    rec.spoiler_text = spoiler_text
    ub.session.commit()
    return jsonify({"ok": True, "review": rec.to_dict(current_user_id=uid)})


@spa.route("/api/v2/reviews/<kind>/<int:item_id>", methods=["DELETE"])
@user_login_required
def api_reviews_delete(kind: str, item_id: int):
    if kind not in ("calibre", "personal", "movie", "tv"):
        abort(404)
    uid = int(current_user.id)
    ub.session.query(MediaReview).filter_by(user_id=uid, media_kind=kind, item_id=item_id).delete()
    ub.session.commit()
    return jsonify({"ok": True})


def _review_external_links(kind: str, title: str, tmdb_id: int | None = None) -> list[dict[str, str]]:
    q = quote((title or "").strip())
    if not q:
        return []
    if kind == "movie":
        links = [{"name": "Letterboxd", "url": f"https://letterboxd.com/search/{q}/"}]
        if tmdb_id:
            links.append({"name": "TMDB Reviews", "url": f"https://www.themoviedb.org/movie/{tmdb_id}/reviews"})
        return links
    if kind == "tv":
        links = [{"name": "JustWatch", "url": f"https://www.justwatch.com/us/search?q={q}"}]
        if tmdb_id:
            links.append({"name": "TMDB Reviews", "url": f"https://www.themoviedb.org/tv/{tmdb_id}/reviews"})
        return links
    return [
        {"name": "Goodreads", "url": f"https://www.goodreads.com/search?q={q}"},
        {"name": "Hardcover", "url": f"https://hardcover.app/search?q={q}"},
    ]


def _resolve_item_title_and_tmdb(kind: str, item_id: int) -> tuple[str, list[str], int | None, str]:
    if kind == "movie":
        movie = ub.session.get(Movie, item_id)
        if movie is None:
            abort(404)
        return movie.title or "", [], movie.tmdb_id, (movie.release_date or "")[:4]
    if kind == "tv":
        show = ub.session.get(TvShow, item_id)
        if show is None:
            abort(404)
        return show.title or "", [], show.tmdb_id, (show.first_air_date or "")[:4]
    if kind == "calibre":
        book = (
            calibre_db.session.query(db.Books)
            .options(joinedload(db.Books.authors))
            .filter(db.Books.id == item_id)
            .first()
        )
        if book is None:
            abort(404)
        authors = [a.name.replace("|", ",") for a in (book.authors or [])]
        return book.title or "", authors, None, ""
    book = ub.session.get(ExternalBook, item_id)
    if book is None:
        abort(404)
    return book.title or "", list(book.authors or []), None, ""


@spa.route("/api/v2/reviews/<kind>/<int:item_id>/community", methods=["GET"])
@user_login_required
def api_community_reviews_list(kind: str, item_id: int):
    if kind not in ("calibre", "personal", "movie", "tv"):
        abort(404)
    title, _, tmdb_id, _ = _resolve_item_title_and_tmdb(kind, item_id)
    rows = (
        ub.session.query(CommunityReview)
        .filter_by(media_kind=kind, item_id=item_id)
        .order_by(CommunityReview.rating.desc().nullslast(), CommunityReview.id.asc())
        .all()
    )
    serialized = [r.to_dict() for r in rows]
    return jsonify(
        {
            "spoiler_free": [r for r in serialized if not r["is_spoiler"]],
            "spoilers": [r for r in serialized if r["is_spoiler"]],
            "total": len(serialized),
            "external_links": _review_external_links(kind, title, tmdb_id),
        }
    )


@spa.route("/api/v2/reviews/<kind>/<int:item_id>/fetch-community", methods=["POST"])
@user_login_required
def api_community_reviews_fetch(kind: str, item_id: int):
    if kind not in ("calibre", "personal", "movie", "tv"):
        abort(404)
    title, authors, tmdb_id, year = _resolve_item_title_and_tmdb(kind, item_id)
    raw_reviews: list[dict[str, Any]] = []

    if kind == "movie":
        client = TMDBClient()
        if not client.configured:
            return jsonify({"ok": False, "error": "TMDB is not configured in .env."}), 400
        try:
            if not tmdb_id:
                hits = client.search(title, year or None)
                if hits:
                    tmdb_id = hits[0].get("tmdb_id")
            if not tmdb_id:
                return jsonify({"ok": False, "error": "Could not find this movie on TMDB."}), 404
            raw_reviews = client.reviews(int(tmdb_id), max_pages=2)
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400
    elif kind == "tv":
        client = TMDBClient()
        if not client.configured:
            return jsonify({"ok": False, "error": "TMDB is not configured in .env."}), 400
        try:
            if not tmdb_id:
                hits, _ = client.search_tv_fuzzy(title)
                if hits:
                    tmdb_id = hits[0].get("tmdb_id")
            if not tmdb_id:
                return jsonify({"ok": False, "error": "Could not find this TV show on TMDB."}), 404
            raw_reviews = client.tv_reviews(int(tmdb_id), max_pages=2)
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400
    else:
        # For both Calibre eBooks and Physical/Personal books, pull editorial/community descriptions smoothly
        from ..kindle_usb.service import search_metadata_candidates

        asin_hint = ""
        fallback_desc = ""
        if kind == "personal":
            ext_book = ub.session.get(ExternalBook, item_id)
            if ext_book is not None:
                asin_hint = (ext_book.asin or "").strip()
                fallback_desc = html.unescape(re.sub(r"<[^>]+>", " ", ext_book.description or "")).strip()

        cands = search_metadata_candidates(title=title, authors=authors, asin=asin_hint, timeout=10, limit=12)
        if not cands and authors:
            # Retry with title-only query if author formatting prevented matches
            cands = search_metadata_candidates(title=title, authors=[], asin=asin_hint, timeout=10, limit=12)

        seen_snippets: set[str] = set()
        for idx, c in enumerate(cands):
            desc = html.unescape(re.sub(r"<[^>]+>", " ", str(c.get("description") or ""))).strip()
            desc = re.sub(r"\s+", " ", desc)
            if len(desc) < 40:
                continue
            sig = desc[:120].lower()
            if sig in seen_snippets:
                continue
            seen_snippets.add(sig)
            raw_reviews.append(
                {
                    "external_id": f"{c.get('source_id') or 'book'}-{idx}",
                    "source": c.get("source_name") or "Book Catalog",
                    "author": f"{c.get('source_name') or 'Catalog'} Editorial",
                    "rating": float(c["rating"]) if c.get("rating") else None,
                    "content": desc[:2500],
                    "url": str(c.get("url") or ""),
                    "published_at": str(c.get("publishedDate") or "")[:10],
                }
            )
        if not raw_reviews and len(fallback_desc) >= 40:
            raw_reviews.append(
                {
                    "external_id": "local-synopsis-0",
                    "source": "Book Synopsis",
                    "author": "Publisher Overview",
                    "rating": None,
                    "content": fallback_desc[:2500],
                    "url": "",
                    "published_at": "",
                }
            )

    sf_list, sp_list = select_best_community_reviews(raw_reviews, max_per_bucket=6)
    selected = sf_list + sp_list

    # Replace cached community reviews for this item
    ub.session.query(CommunityReview).filter_by(media_kind=kind, item_id=item_id).delete()
    for item in selected:
        ub.session.add(
            CommunityReview(
                media_kind=kind,
                item_id=item_id,
                source=str(item.get("source") or "Online")[:40],
                external_id=str(item.get("external_id") or "")[:120],
                author=str(item.get("author") or "Reviewer")[:160],
                rating=item.get("rating"),
                is_spoiler=1 if item.get("is_spoiler") else 0,
                content=str(item.get("content") or "")[:8000],
                url=str(item.get("url") or "")[:1000],
                published_at=str(item.get("published_at") or "")[:32],
            )
        )
    ub.session.commit()

    rows = (
        ub.session.query(CommunityReview)
        .filter_by(media_kind=kind, item_id=item_id)
        .order_by(CommunityReview.rating.desc().nullslast(), CommunityReview.id.asc())
        .all()
    )
    serialized = [r.to_dict() for r in rows]
    sf_out = [r for r in serialized if not r["is_spoiler"]]
    sp_out = [r for r in serialized if r["is_spoiler"]]
    msg = (
        f"Downloaded {len(sf_out)} spoiler-free and {len(sp_out)} spoiler review(s)."
        if serialized
        else "No community reviews available online for this title yet."
    )
    return jsonify(
        {
            "ok": True,
            "message": msg,
            "spoiler_free": sf_out,
            "spoilers": sp_out,
            "total": len(serialized),
            "external_links": _review_external_links(kind, title, tmdb_id),
        }
    )


# ---------------------------------------------------------------------------
# Global Streaming / Netflix Availability Explorer (TMDB + JustWatch Data)
# ---------------------------------------------------------------------------


@spa.route("/api/v2/streaming/search", methods=["GET"])
@user_login_required
def api_streaming_search():
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"results": []})
    client = TMDBClient()
    if not client.configured:
        return jsonify({"results": [], "error": "TMDB API key/token not configured in .env."}), 400
    try:
        results, fuzzy = client.search_multi_fuzzy(q)
        for item in results:
            raw_poster = str(item.get("poster_url") or "").strip()
            item["poster_proxy_url"] = (
                f"/api/v2/cover-proxy?url={quote(raw_poster, safe='')}"
                if raw_poster.startswith(("http://", "https://"))
                else ""
            )
        return jsonify({"results": results, "fuzzy": fuzzy})
    except Exception as exc:
        return jsonify({"results": [], "error": str(exc)}), 400


@spa.route("/api/v2/streaming/availability/<media_type>/<int:tmdb_id>", methods=["GET"])
@user_login_required
def api_streaming_availability(media_type: str, tmdb_id: int):
    if media_type not in ("movie", "tv"):
        abort(404)
    title = (request.args.get("title") or "").strip()
    home_region = (request.args.get("region") or "US").strip().upper()[:2] or "US"
    client = TMDBClient()
    if not client.configured:
        return jsonify({"ok": False, "error": "TMDB API key/token not configured in .env."}), 400
    try:
        raw = client.watch_providers(media_type, tmdb_id)
        summary = summarize_global_streaming(raw, title=title, home_region=home_region)
        return jsonify({"ok": True, "media_type": media_type, "tmdb_id": tmdb_id, "title": title, **summary})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


# ---------------------------------------------------------------------------
# Book Page Count (Calibre #pages + Local EPUB/PDF/TXT + Open Library)
# ---------------------------------------------------------------------------


@spa.route("/api/v2/books/<kind>/<int:book_id>/page-count", methods=["PUT"])
@user_login_required
def api_book_set_page_count(kind: str, book_id: int):
    if kind not in ("calibre", "personal"):
        abort(404)
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    payload = request.get_json(silent=True) or {}
    raw = payload.get("page_count")
    if raw in (None, ""):
        ub.session.query(BookPageCount).filter_by(media_kind=kind, item_id=book_id).delete()
        ub.session.commit()
        return jsonify({"ok": True, "page_count": None})
    try:
        pages = int(raw)
        if pages < 1 or pages > 20000:
            raise ValueError("out of range")
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Enter a valid page count (1–20000)."}), 400
    rec = ub.session.query(BookPageCount).filter_by(media_kind=kind, item_id=book_id).first()
    if rec is None:
        rec = BookPageCount(media_kind=kind, item_id=book_id, page_count=pages, source="manual")
        ub.session.add(rec)
    else:
        rec.page_count = pages
        rec.source = "manual"
    ub.session.commit()
    return jsonify({"ok": True, "page_count": pages})


@spa.route("/api/v2/books/fetch-page-counts", methods=["POST"])
@user_login_required
def api_books_fetch_page_counts():
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    payload = request.get_json(silent=True) or {}
    algorithm = str(payload.get("algorithm") or "apnx").strip().lower()
    if algorithm not in ("apnx", "ade"):
        algorithm = "apnx"
    existing = _page_count_map()
    book_root = Path(config.get_book_path()) if config.get_book_path() else None

    targets: list[dict[str, Any]] = []
    calibre_books = (
        calibre_db.session.query(db.Books)
        .options(joinedload(db.Books.authors), joinedload(db.Books.data), joinedload(db.Books.identifiers))
        .all()
    )
    for b in calibre_books:
        if ("calibre", int(b.id)) in existing:
            continue
        file_candidates: list[Path] = []
        if book_root and b.path:
            for d in b.data or []:
                ext = str(d.format).lower()
                if ext in ("epub", "cbz", "pdf", "txt"):
                    file_candidates.append(book_root / b.path / f"{d.name}.{ext}")
        isbn = ""
        for ident in b.identifiers or []:
            if str(ident.type).lower() in ("isbn", "isbn13", "isbn10"):
                isbn = str(ident.val or "")
                break
        targets.append(
            {
                "kind": "calibre",
                "id": int(b.id),
                "title": b.title or "",
                "authors": [a.name.replace("|", ",") for a in (b.authors or [])],
                "isbn": isbn,
                "files": file_candidates,
            }
        )

    for b in ub.session.query(ExternalBook).all():
        if ("personal", int(b.id)) in existing:
            continue
        targets.append(
            {
                "kind": "personal",
                "id": int(b.id),
                "title": b.title or "",
                "authors": list(b.authors or []),
                "isbn": b.isbn_13 or "",
                "files": [],
            }
        )

    if not targets:
        return jsonify({"ok": True, "updated": 0, "message": "All books already have page counts!"})

    def _resolve_one(t: dict[str, Any]) -> tuple[str, int, int | None, str]:
        for fp in t["files"]:
            pages, src = estimate_pages_from_ebook_file(fp, algorithm=algorithm)
            if pages:
                return t["kind"], t["id"], pages, src
        pages, src = fetch_online_page_count(t["title"], t["authors"], t["isbn"])
        return t["kind"], t["id"], pages, src

    updated = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_resolve_one, targets[:40]))

    for kind, bid, pages, src in results:
        if not pages:
            continue
        rec = ub.session.query(BookPageCount).filter_by(media_kind=kind, item_id=bid).first()
        if rec is None:
            ub.session.add(BookPageCount(media_kind=kind, item_id=bid, page_count=pages, source=src or "estimated"))
        else:
            rec.page_count = pages
            rec.source = src or "estimated"
        updated += 1
    ub.session.commit()
    return jsonify(
        {
            "ok": True,
            "updated": updated,
            "checked": len(results),
            "message": f"Updated page counts for {updated} of {len(results)} book(s).",
        }
    )


# ---------------------------------------------------------------------------
# Book Ratings (Inspired by Calibre Ratings / Goodreads Plugins)
# ---------------------------------------------------------------------------


@spa.route("/api/v2/books/<kind>/<int:book_id>/rating", methods=["PUT"])
@user_login_required
def api_book_set_rating(kind: str, book_id: int):
    if kind not in ("calibre", "personal"):
        abort(404)
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    payload = request.get_json(silent=True) or {}
    raw = payload.get("rating")
    if raw in (None, ""):
        ub.session.query(BookRating).filter_by(media_kind=kind, item_id=book_id).delete()
        ub.session.commit()
        return jsonify({"ok": True, "rating": None})
    try:
        val = float(raw)
        if val < 0.5 or val > 5.0:
            raise ValueError("out of range")
        val = round(val * 2.0) / 2.0
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Enter a valid rating between 0.5 and 5.0."}), 400
    rec = ub.session.query(BookRating).filter_by(media_kind=kind, item_id=book_id).first()
    if rec is None:
        rec = BookRating(media_kind=kind, item_id=book_id, rating=val, ratings_count=None, source="manual")
        ub.session.add(rec)
    else:
        rec.rating = val
        rec.source = "manual"
    ub.session.commit()
    return jsonify({"ok": True, "rating": val})


@spa.route("/api/v2/books/fetch-ratings", methods=["POST"])
@user_login_required
def api_books_fetch_ratings():
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    existing = _rating_map()
    targets: list[dict[str, Any]] = []

    calibre_books = (
        calibre_db.session.query(db.Books)
        .options(joinedload(db.Books.authors), joinedload(db.Books.ratings), joinedload(db.Books.identifiers))
        .all()
    )
    for b in calibre_books:
        has_calibre_rating = bool(b.ratings and b.ratings[0].rating)
        if ("calibre", int(b.id)) in existing or has_calibre_rating:
            continue
        isbn = ""
        for ident in b.identifiers or []:
            if str(ident.type).lower() in ("isbn", "isbn13", "isbn10"):
                isbn = str(ident.val or "")
                break
        targets.append(
            {
                "kind": "calibre",
                "id": int(b.id),
                "title": b.title or "",
                "authors": [a.name.replace("|", ",") for a in (b.authors or [])],
                "isbn": isbn,
            }
        )

    for b in ub.session.query(ExternalBook).all():
        if ("personal", int(b.id)) in existing or b.personal_rating:
            continue
        targets.append(
            {
                "kind": "personal",
                "id": int(b.id),
                "title": b.title or "",
                "authors": list(b.authors or []),
                "isbn": b.isbn_13 or "",
            }
        )

    if not targets:
        return jsonify({"ok": True, "updated": 0, "message": "All books already have ratings!"})

    def _resolve_one(t: dict[str, Any]) -> tuple[str, int, float | None, int | None, str]:
        rating, cnt, src = fetch_online_book_rating(t["title"], t["authors"], t["isbn"])
        return t["kind"], t["id"], rating, cnt, src

    updated = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_resolve_one, targets[:40]))

    for kind, bid, rating, cnt, src in results:
        if rating is None:
            continue
        rec = ub.session.query(BookRating).filter_by(media_kind=kind, item_id=bid).first()
        if rec is None:
            ub.session.add(
                BookRating(media_kind=kind, item_id=bid, rating=rating, ratings_count=cnt, source=src or "openlibrary")
            )
        else:
            rec.rating = rating
            rec.ratings_count = cnt
            rec.source = src or "openlibrary"
        updated += 1
    ub.session.commit()
    return jsonify(
        {
            "ok": True,
            "updated": updated,
            "checked": len(results),
            "message": f"Fetched ratings for {updated} of {len(results)} book(s).",
        }
    )


# ---------------------------------------------------------------------------
# TV Shows / Series Library (Streaming Service as Primary Option)
# ---------------------------------------------------------------------------


def _serialize_tv_show(show: TvShow) -> dict[str, Any]:
    data = show.to_dict()
    raw_poster = str(data.get("poster_url") or "").strip()
    raw_backdrop = str(data.get("backdrop_url") or "").strip()
    data["poster_proxy_url"] = (
        f"/api/v2/cover-proxy?url={quote(raw_poster, safe='')}"
        if raw_poster.startswith(("http://", "https://"))
        else ""
    )
    data["backdrop_proxy_url"] = (
        f"/api/v2/cover-proxy?url={quote(raw_backdrop, safe='')}"
        if raw_backdrop.startswith(("http://", "https://"))
        else ""
    )
    data["rating"] = data["personal_rating"] if data["personal_rating"] is not None else (
        round(data["tmdb_rating"] / 2.0, 1) if data["tmdb_rating"] is not None else None
    )
    return data


def _normalize_tv_service(raw: Any) -> str:
    val = str(raw or "").strip()
    if val in TV_STREAMING_SERVICES:
        return val
    low = val.lower()
    if "hbo" in low or low == "max":
        return "HBO / Max"
    if "netflix" in low:
        return "Netflix"
    if "prime" in low or "amazon" in low:
        return "Amazon Prime"
    if "apple" in low:
        return "Apple TV+"
    if "disney" in low:
        return "Disney+"
    if "hulu" in low:
        return "Hulu"
    if "paramount" in low:
        return "Paramount+"
    if "peacock" in low:
        return "Peacock"
    return "Other"


@spa.route("/api/v2/shows", methods=["GET"])
@user_login_required
def api_shows_list():
    q = (request.args.get("q") or "").strip().lower()
    service_filter = (request.args.get("service") or "").strip()
    status_filter = (request.args.get("status") or "").strip().lower()
    sort = (request.args.get("sort") or "recent").strip().lower()

    rows = ub.session.query(TvShow).order_by(TvShow.created_at.desc()).all()
    items = []
    for row in rows:
        card = _serialize_tv_show(row)
        if service_filter and card["streaming_service"] != service_filter:
            continue
        if status_filter and card["status"] != status_filter:
            continue
        if q and q not in card["title"].lower() and q not in card["creator"].lower() and q not in card["streaming_service"].lower():
            continue
        items.append(card)

    if sort == "title":
        items.sort(key=lambda x: (x.get("title") or "").lower())
    elif sort == "release":
        items.sort(key=lambda x: x.get("first_air_date") or "", reverse=True)
    elif sort == "rating":
        items.sort(key=lambda x: x.get("rating") or 0, reverse=True)

    return jsonify({"shows": items, "total": len(items), "services": list(TV_STREAMING_SERVICES)})


@spa.route("/api/v2/shows", methods=["POST"])
@user_login_required
def api_shows_create():
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    payload = request.get_json(silent=True) or {}
    title = str(payload.get("title") or "").strip()
    if not title:
        return jsonify({"ok": False, "error": "Title is required."}), 400

    streaming_service = _normalize_tv_service(payload.get("streaming_service") or "HBO / Max")
    status = str(payload.get("status") or "unwatched").strip().lower()
    if status not in MOVIE_STATUSES:
        status = "unwatched"

    def _opt_int(val):
        try:
            return int(val) if val not in (None, "") else None
        except (TypeError, ValueError):
            return None

    def _opt_float(val):
        try:
            return float(val) if val not in (None, "") else None
        except (TypeError, ValueError):
            return None

    show = TvShow(
        title=title[:300],
        tagline=str(payload.get("tagline") or "")[:500],
        overview=str(payload.get("overview") or "")[:4000],
        first_air_date=str(payload.get("first_air_date") or "")[:10],
        seasons=_opt_int(payload.get("seasons")),
        episodes=_opt_int(payload.get("episodes")),
        creator=str(payload.get("creator") or "")[:300],
        cast_members=str(payload.get("cast_members") or "")[:2000],
        genres=str(payload.get("genres") or "")[:300],
        tmdb_id=_opt_int(payload.get("tmdb_id")),
        tmdb_rating=_opt_float(payload.get("tmdb_rating")),
        personal_rating=_opt_float(payload.get("personal_rating")),
        streaming_service=streaming_service,
        status=status,
        poster_url=str(payload.get("poster_url") or "")[:500],
        backdrop_url=str(payload.get("backdrop_url") or "")[:500],
        trailer_url=str(payload.get("trailer_url") or "")[:300],
        notes=str(payload.get("notes") or "")[:4000],
    )
    ub.session.add(show)
    ub.session.commit()
    return jsonify({"ok": True, "show": _serialize_tv_show(show)}), 201


@spa.route("/api/v2/shows/<int:show_id>/refresh-metadata", methods=["POST"])
@user_login_required
def api_shows_refresh_metadata(show_id: int):
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    show = ub.session.get(TvShow, show_id)
    if show is None:
        abort(404)
    client = TMDBClient()
    if not client.configured:
        return jsonify({"ok": False, "error": "TMDB API key/token not configured in .env."}), 400
    try:
        tmdb_id = show.tmdb_id
        if not tmdb_id:
            hits, _ = client.search_tv_fuzzy(show.title or "")
            if hits:
                tmdb_id = hits[0].get("tmdb_id")
        if not tmdb_id:
            return jsonify({"ok": False, "error": "Could not find this TV show on TMDB."}), 404
        detail = client.tv_details(int(tmdb_id))
        show.tmdb_id = int(detail.get("tmdb_id") or tmdb_id)
        if detail.get("tagline"):
            show.tagline = str(detail["tagline"])[:500]
        if detail.get("overview"):
            show.overview = str(detail["overview"])[:4000]
        if detail.get("first_air_date"):
            show.first_air_date = str(detail["first_air_date"])[:10]
        if detail.get("seasons") is not None:
            show.seasons = detail["seasons"]
        if detail.get("episodes") is not None:
            show.episodes = detail["episodes"]
        if detail.get("creator"):
            show.creator = str(detail["creator"])[:300]
        if detail.get("cast_members"):
            show.cast_members = str(detail["cast_members"])[:2000]
        if detail.get("genres"):
            show.genres = str(detail["genres"])[:300]
        if detail.get("tmdb_rating") is not None:
            show.tmdb_rating = float(detail["tmdb_rating"])
        if detail.get("poster_url"):
            show.poster_url = str(detail["poster_url"])[:500]
        if detail.get("backdrop_url"):
            show.backdrop_url = str(detail["backdrop_url"])[:500]
        if detail.get("trailer_url"):
            show.trailer_url = str(detail["trailer_url"])[:300]
        if (not show.streaming_service or show.streaming_service == "Other") and detail.get("streaming_service"):
            show.streaming_service = _normalize_tv_service(detail["streaming_service"])
        ub.session.commit()
        return jsonify({"ok": True, "message": "Refreshed TMDB metadata & backdrop banner.", "show": _serialize_tv_show(show)})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@spa.route("/api/v2/shows/<int:show_id>", methods=["GET"])
@user_login_required
def api_shows_detail(show_id: int):
    show = ub.session.get(TvShow, show_id)
    if show is None:
        abort(404)
    return jsonify({"ok": True, "show": _serialize_tv_show(show)})


@spa.route("/api/v2/shows/<int:show_id>", methods=["PUT"])
@user_login_required
def api_shows_update(show_id: int):
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    show = ub.session.get(TvShow, show_id)
    if show is None:
        abort(404)
    payload = request.get_json(silent=True) or {}
    if "title" in payload:
        t = str(payload.get("title") or "").strip()
        if not t:
            return jsonify({"ok": False, "error": "Title cannot be empty."}), 400
        show.title = t[:300]
    if "streaming_service" in payload:
        show.streaming_service = _normalize_tv_service(payload.get("streaming_service"))
    if "status" in payload:
        st = str(payload.get("status") or "").strip().lower()
        if st in MOVIE_STATUSES:
            show.status = st
    if "overview" in payload:
        show.overview = str(payload.get("overview") or "")[:4000]
    if "first_air_date" in payload:
        show.first_air_date = str(payload.get("first_air_date") or "")[:10]
    if "creator" in payload:
        show.creator = str(payload.get("creator") or "")[:300]
    if "genres" in payload:
        show.genres = str(payload.get("genres") or "")[:300]
    if "poster_url" in payload:
        show.poster_url = str(payload.get("poster_url") or "")[:500]
    if "notes" in payload:
        show.notes = str(payload.get("notes") or "")[:4000]
    if "seasons" in payload:
        try:
            show.seasons = int(payload["seasons"]) if payload["seasons"] not in (None, "") else None
        except (TypeError, ValueError):
            pass
    if "episodes" in payload:
        try:
            show.episodes = int(payload["episodes"]) if payload["episodes"] not in (None, "") else None
        except (TypeError, ValueError):
            pass
    if "current_season" in payload:
        try:
            cs = int(payload["current_season"]) if payload["current_season"] not in (None, "") else None
            show.current_season = max(1, min(99, cs)) if cs is not None else None
        except (TypeError, ValueError):
            pass
    if "current_episode" in payload:
        try:
            ce = int(payload["current_episode"]) if payload["current_episode"] not in (None, "") else None
            show.current_episode = max(1, min(999, ce)) if ce is not None else None
        except (TypeError, ValueError):
            pass
    if "personal_rating" in payload:
        raw_r = payload["personal_rating"]
        if raw_r in (None, ""):
            show.personal_rating = None
        else:
            try:
                val = float(raw_r)
                show.personal_rating = max(0.5, min(5.0, round(val * 2.0) / 2.0))
            except (TypeError, ValueError):
                pass
    ub.session.commit()
    return jsonify({"ok": True, "show": _serialize_tv_show(show)})


@spa.route("/api/v2/shows/<int:show_id>", methods=["DELETE"])
@user_login_required
def api_shows_delete(show_id: int):
    if not (current_user.role_delete_books() or current_user.role_admin() or current_user.role_edit()):
        abort(403)
    show = ub.session.get(TvShow, show_id)
    if show is None:
        abort(404)
    ub.session.delete(show)
    ub.session.commit()
    return jsonify({"ok": True})


@spa.route("/api/v2/shows/lookup", methods=["GET"])
@user_login_required
def api_shows_lookup():
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"results": [], "fuzzy": False})
    client = TMDBClient()
    if not client.configured:
        return jsonify({"results": [], "error": "TMDB API key/token not configured in .env."}), 400
    try:
        results, fuzzy = client.search_tv_fuzzy(q)
        for item in results:
            raw_poster = str(item.get("poster_url") or "").strip()
            item["poster_proxy_url"] = (
                f"/api/v2/cover-proxy?url={quote(raw_poster, safe='')}"
                if raw_poster.startswith(("http://", "https://"))
                else ""
            )
        return jsonify({"results": results, "fuzzy": fuzzy})
    except Exception as exc:
        return jsonify({"results": [], "error": str(exc)}), 400


@spa.route("/api/v2/shows/lookup/<int:tmdb_id>", methods=["GET"])
@user_login_required
def api_shows_lookup_details(tmdb_id: int):
    client = TMDBClient()
    if not client.configured:
        return jsonify({"ok": False, "error": "TMDB API key/token not configured in .env."}), 400
    try:
        detail = client.tv_details(tmdb_id)
        raw_poster = str(detail.get("poster_url") or "").strip()
        detail["poster_proxy_url"] = (
            f"/api/v2/cover-proxy?url={quote(raw_poster, safe='')}"
            if raw_poster.startswith(("http://", "https://"))
            else ""
        )
        return jsonify({"ok": True, "show": detail})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


# ---------------------------------------------------------------------------
# Library Tools: Find Duplicates, Extract ISBN, Quality Check
# ---------------------------------------------------------------------------


def _collect_library_audit_records() -> list[dict[str, Any]]:
    """Collect unified book records (Calibre + Personal) for Find Duplicates & Quality Check."""
    page_counts = _page_count_map()
    ratings = _rating_map()
    book_root = Path(config.get_book_path()) if config.get_book_path() else None
    records: list[dict[str, Any]] = []

    calibre_books = (
        calibre_db.session.query(db.Books)
        .options(
            joinedload(db.Books.authors),
            joinedload(db.Books.data),
            joinedload(db.Books.comments),
            joinedload(db.Books.ratings),
            joinedload(db.Books.identifiers),
        )
        .order_by(db.Books.timestamp.desc())
        .all()
    )
    for b in calibre_books:
        authors = [a.name.replace("|", ",") for a in (b.authors or [])]
        formats = [str(d.format).upper() for d in (b.data or []) if d.format]
        isbn = ""
        for ident in b.identifiers or []:
            if str(ident.type).lower() in ("isbn", "isbn13", "isbn10") and ident.val:
                isbn = str(ident.val).strip()
                break
        cached_r = ratings.get(("calibre", int(b.id)))
        rating = cached_r["rating"] if cached_r else (
            round(b.ratings[0].rating / 2.0, 1) if (b.ratings and b.ratings[0].rating) else None
        )
        file_ok = True
        if book_root and b.path and b.data:
            file_ok = any(
                (book_root / b.path / f"{d.name}.{str(d.format).lower()}").is_file()
                and (book_root / b.path / f"{d.name}.{str(d.format).lower()}").stat().st_size > 0
                for d in b.data
                if d.format and d.name
            )
        elif not b.data:
            file_ok = False
        records.append(
            {
                "id": int(b.id),
                "source": "calibre",
                "title": b.title or "Untitled",
                "authors": authors,
                "formats": formats,
                "isbn": isbn,
                "description": (b.comments[0].text if b.comments else "") or "",
                "has_cover": bool(b.has_cover),
                "cover_url": _calibre_thumb_url(b),
                "page_count": page_counts.get(("calibre", int(b.id))),
                "rating": rating,
                "file_ok": file_ok,
                "location": "",
                "added_at": b.timestamp.isoformat() if b.timestamp else "",
            }
        )

    for b in ub.session.query(ExternalBook).order_by(ExternalBook.created_at.desc()).all():
        cached_r = ratings.get(("personal", int(b.id)))
        rating = cached_r["rating"] if cached_r else (
            round(b.personal_rating / 2.0, 1) if b.personal_rating else None
        )
        records.append(
            {
                "id": int(b.id),
                "source": "personal",
                "title": b.title or "Untitled",
                "authors": list(b.authors or []),
                "formats": [(b.media_type or "physical").replace("_", " ").title()],
                "isbn": (b.isbn_13 or "").strip(),
                "description": (b.description or "").strip(),
                "has_cover": bool(b.cover_filename),
                "cover_url": url_for("spa.serve_thumb", kind="personal", item_id=b.id) if b.cover_filename else None,
                "page_count": page_counts.get(("personal", int(b.id))),
                "rating": rating,
                "file_ok": True,
                "location": b.location or "",
                "added_at": b.created_at.isoformat() if b.created_at else "",
            }
        )

    return records


@spa.route("/api/v2/tools/duplicates", methods=["GET"])
@user_login_required
def api_tools_duplicates():
    _refresh_calibre_session()
    mode = (request.args.get("mode") or "all").strip().lower()
    if mode not in ("all", "isbn", "title"):
        mode = "all"
    records = _collect_library_audit_records()
    groups = find_duplicate_books(records, mode=mode)
    return jsonify({"groups": groups, "total_groups": len(groups), "total_books": len(records)})


@spa.route("/api/v2/tools/duplicates/merge", methods=["POST"])
@user_login_required
def api_tools_duplicates_merge():
    """Merge ebook formats (e.g. MOBI + EPUB) from duplicate Calibre book records into one kept book."""
    if not (
        (current_user.role_edit() or current_user.role_admin())
        and (current_user.role_delete_books() or current_user.role_admin())
    ):
        abort(403)

    from ..kindle_usb.service import resolve_calibre_binary, run_calibredb

    payload = request.get_json(silent=True) or {}
    try:
        target_id = int(payload.get("target_id"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "target_id is required."}), 400

    raw_sources = payload.get("source_ids")
    if not isinstance(raw_sources, list) or not raw_sources:
        return jsonify({"ok": False, "error": "source_ids list is required."}), 400
    source_ids: list[int] = []
    for raw_sid in raw_sources:
        try:
            sid = int(raw_sid)
        except (TypeError, ValueError):
            continue
        if sid != target_id and sid not in source_ids:
            source_ids.append(sid)
    if not source_ids:
        return jsonify({"ok": False, "error": "Select at least one other book to merge."}), 400

    calibredb_bin = resolve_calibre_binary("calibredb")
    lib_dir = Path(config.get_book_path()) if config.get_book_path() else None
    if not calibredb_bin or not lib_dir or not lib_dir.is_dir():
        return jsonify({"ok": False, "error": "Calibre library or calibredb CLI is not available."}), 500

    _refresh_calibre_session()
    target_book = (
        calibre_db.session.query(db.Books)
        .options(joinedload(db.Books.data))
        .filter(db.Books.id == target_id)
        .first()
    )
    if target_book is None:
        return jsonify({"ok": False, "error": f"Target book #{target_id} not found."}), 404

    existing_formats = {str(d.format).lower() for d in (target_book.data or []) if getattr(d, "format", None)}
    target_has_cover = bool(target_book.has_cover and target_book.path and (lib_dir / target_book.path / "cover.jpg").is_file())
    added_formats: list[str] = []
    merged_ids: list[int] = []

    for sid in source_ids:
        src_book = (
            calibre_db.session.query(db.Books)
            .options(joinedload(db.Books.data))
            .filter(db.Books.id == sid)
            .first()
        )
        if src_book is None:
            continue

        # 1. Copy any ebook formats that the target book doesn't already have
        for d in (src_book.data or []):
            fmt = str(getattr(d, "format", "") or "").lower()
            name = str(getattr(d, "name", "") or "")
            if not fmt or not name or fmt in existing_formats:
                continue
            src_file = lib_dir / src_book.path / f"{name}.{fmt}"
            if not src_file.is_file():
                continue
            proc = run_calibredb(
                [calibredb_bin, "add_format", "--dont-replace", str(target_id), str(src_file), f"--library-path={lib_dir}"],
                timeout=120,
                retries=1,
            )
            if proc.returncode != 0:
                detail = (proc.stderr or proc.stdout or "Failed to copy format").strip()
                return jsonify({"ok": False, "error": f"Could not merge {fmt.upper()} into target book: {detail[:240]}"}), 500
            existing_formats.add(fmt)
            added_formats.append(fmt.upper())

        # 2. Copy cover if target is missing one and source has cover.jpg
        if not target_has_cover and src_book.path:
            src_cover = lib_dir / src_book.path / "cover.jpg"
            if src_cover.is_file():
                cov_proc = run_calibredb(
                    [calibredb_bin, "set_metadata", str(target_id), "--field", f"cover:{src_cover}", f"--library-path={lib_dir}"],
                    timeout=60,
                    retries=1,
                )
                if cov_proc.returncode == 0:
                    target_has_cover = True
                    _invalidate_legacy_cover_thumbnails(target_id)

        # 3. Remove the now-merged duplicate Calibre record
        rm_proc = run_calibredb(
            [calibredb_bin, "remove", str(sid), f"--library-path={lib_dir}"],
            timeout=120,
            retries=1,
        )
        if rm_proc.returncode != 0:
            detail = (rm_proc.stderr or rm_proc.stdout or "Failed to remove merged duplicate").strip()
            return jsonify({"ok": False, "error": f"Formats merged, but could not remove duplicate #{sid}: {detail[:240]}"}), 500

        # 4. Re-point companion app.db records (shelves, highlights) to target_id and clean up orphaned metadata rows
        try:
            existing_shelves = {
                int(r.shelf)
                for r in ub.session.query(ub.BookShelf).filter(ub.BookShelf.book_id == target_id).all()
            }
            for bs in ub.session.query(ub.BookShelf).filter(ub.BookShelf.book_id == sid).all():
                if int(bs.shelf) not in existing_shelves:
                    bs.book_id = target_id
                    existing_shelves.add(int(bs.shelf))
                else:
                    ub.session.delete(bs)
            ub.session.query(BookHighlight).filter(BookHighlight.calibre_book_id == sid).update(
                {"calibre_book_id": target_id}
            )
            ub.session.query(MediaStatus).filter_by(media_kind="calibre", item_id=sid).delete()
            ub.session.query(BookPageCount).filter_by(media_kind="calibre", item_id=sid).delete()
            ub.session.query(BookRating).filter_by(media_kind="calibre", item_id=sid).delete()
            ub.session.commit()
        except Exception:
            ub.session.rollback()
        _invalidate_legacy_cover_thumbnails(sid)
        merged_ids.append(sid)

    _refresh_calibre_session()
    fmt_note = f" ({', '.join(added_formats)} added)" if added_formats else ""
    return jsonify(
        {
            "ok": True,
            "target_id": target_id,
            "merged_ids": merged_ids,
            "added_formats": added_formats,
            "message": f"Merged {len(merged_ids)} duplicate{'s' if len(merged_ids) != 1 else ''} into '{target_book.title}'{fmt_note}.",
        }
    )


@spa.route("/api/v2/tools/extract-isbn", methods=["GET"])
@user_login_required
def api_tools_extract_isbn_list():
    records = _collect_library_audit_records()
    missing = [
        {
            "id": r["id"],
            "source": r["source"],
            "title": r["title"],
            "authors": r["authors"],
            "formats": r["formats"],
            "cover_url": r["cover_url"],
        }
        for r in records
        if not (r.get("isbn") or "").strip()
    ]
    return jsonify({"missing": missing, "total_missing": len(missing), "total_books": len(records)})


@spa.route("/api/v2/tools/extract-isbn", methods=["POST"])
@user_login_required
def api_tools_extract_isbn_run():
    if not (current_user.role_edit() or current_user.role_admin()):
        abort(403)
    payload = request.get_json(silent=True) or {}
    allow_online = bool(payload.get("allow_online", True))
    book_root = Path(config.get_book_path()) if config.get_book_path() else None

    targets: list[dict[str, Any]] = []
    calibre_books = (
        calibre_db.session.query(db.Books)
        .options(joinedload(db.Books.authors), joinedload(db.Books.data), joinedload(db.Books.identifiers))
        .all()
    )
    for b in calibre_books:
        has_isbn = any(
            str(ident.type).lower() in ("isbn", "isbn13", "isbn10") and (ident.val or "").strip()
            for ident in (b.identifiers or [])
        )
        if has_isbn:
            continue
        files: list[Path] = []
        if book_root and b.path:
            for d in b.data or []:
                ext = str(d.format).lower()
                if ext in ("epub", "pdf", "txt"):
                    files.append(book_root / b.path / f"{d.name}.{ext}")
        targets.append(
            {
                "kind": "calibre",
                "id": int(b.id),
                "title": b.title or "",
                "authors": [a.name.replace("|", ",") for a in (b.authors or [])],
                "files": files,
            }
        )

    for b in ub.session.query(ExternalBook).all():
        if (b.isbn_13 or "").strip():
            continue
        targets.append(
            {
                "kind": "personal",
                "id": int(b.id),
                "title": b.title or "",
                "authors": list(b.authors or []),
                "files": [],
            }
        )

    if not targets:
        return jsonify({"ok": True, "updated": 0, "found": [], "message": "All books already have an ISBN!"})

    def _scan_one(t: dict[str, Any]) -> tuple[str, int, str, str, str]:
        for fp in t["files"]:
            isbn, src = extract_isbn_from_ebook_file(fp)
            if isbn:
                return t["kind"], t["id"], t["title"], isbn, src
        if allow_online:
            isbn, src = fetch_online_isbn(t["title"], t["authors"])
            if isbn:
                return t["kind"], t["id"], t["title"], isbn, src
        return t["kind"], t["id"], t["title"], "", ""

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_scan_one, targets[:40]))

    found_list: list[dict[str, Any]] = []
    calibre_changed = False
    personal_changed = False
    for kind, bid, title, isbn, src in results:
        if not isbn:
            continue
        if kind == "calibre":
            existing_ident = (
                calibre_db.session.query(db.Identifiers)
                .filter(db.Identifiers.book == bid, db.Identifiers.type == "isbn")
                .first()
            )
            if existing_ident is not None:
                existing_ident.val = isbn
            else:
                calibre_db.session.add(db.Identifiers(isbn, "isbn", bid))
            calibre_changed = True
        else:
            rec = ub.session.get(ExternalBook, bid)
            if rec is not None:
                rec.isbn_13 = isbn
                personal_changed = True
        found_list.append({"source": kind, "id": bid, "title": title, "isbn": isbn, "via": src})

    try:
        if calibre_changed:
            calibre_db.session.commit()
    except Exception as exc:
        calibre_db.session.rollback()
        log.error("Failed saving extracted Calibre ISBNs: %s", exc)
        return jsonify({"ok": False, "error": f"Could not save extracted ISBNs: {exc}"}), 400
    try:
        if personal_changed:
            ub.session.commit()
    except Exception as exc:
        ub.session.rollback()
        log.error("Failed saving extracted personal ISBNs: %s", exc)
        return jsonify({"ok": False, "error": f"Could not save extracted ISBNs: {exc}"}), 400

    return jsonify(
        {
            "ok": True,
            "updated": len(found_list),
            "checked": len(results),
            "found": found_list,
            "message": f"Extracted ISBN for {len(found_list)} of {len(results)} book(s).",
        }
    )


@spa.route("/api/v2/tools/quality-check", methods=["GET"])
@user_login_required
def api_tools_quality_check():
    records = _collect_library_audit_records()
    report = run_quality_check(records)
    return jsonify(report)


# ---------------------------------------------------------------------------
# Accredited Similar Titles / Recommendations (TMDB & Open Library)
# ---------------------------------------------------------------------------


@spa.route("/api/v2/recommendations/<kind>/<int:item_id>", methods=["GET"])
@user_login_required
def api_recommendations(kind: str, item_id: int):
    if kind not in ("calibre", "personal", "movie", "tv"):
        abort(404)
    title, authors, tmdb_id, year = _resolve_item_title_and_tmdb(kind, item_id)
    items: list[dict[str, Any]] = []

    if kind in ("movie", "tv"):
        client = TMDBClient()
        if not client.configured:
            return jsonify({"items": [], "source": "TMDB", "error": "TMDB is not configured in .env."})
        try:
            if not tmdb_id:
                if kind == "movie":
                    hits = client.search(title, year or None)
                else:
                    hits, _ = client.search_tv_fuzzy(title)
                if hits:
                    tmdb_id = hits[0].get("tmdb_id")
            if tmdb_id:
                items = client.recommendations(kind, int(tmdb_id), limit=10)
        except Exception as exc:
            return jsonify({"items": [], "source": "TMDB", "error": str(exc)})
        source_label = "TMDB"
    else:
        isbn = ""
        if kind == "calibre":
            book = (
                calibre_db.session.query(db.Books)
                .options(joinedload(db.Books.identifiers))
                .filter(db.Books.id == item_id)
                .first()
            )
            if book:
                for ident in book.identifiers or []:
                    if str(ident.type).lower() in ("isbn", "isbn13", "isbn10") and ident.val:
                        isbn = str(ident.val).strip()
                        break
        else:
            ext = ub.session.get(ExternalBook, item_id)
            if ext:
                isbn = (ext.isbn_13 or "").strip()
        items = fetch_book_recommendations(title, authors, isbn=isbn, limit=10)
        source_label = "Open Library"

    for item in items:
        raw_poster = str(item.get("poster_url") or "").strip()
        item["poster_proxy_url"] = (
            f"/api/v2/cover-proxy?url={quote(raw_poster, safe='')}"
            if raw_poster.startswith(("http://", "https://"))
            else ""
        )

    return jsonify({"items": items, "source": source_label})


# ---------------------------------------------------------------------------
# One-Click Encrypted Library Backup / Export
# ---------------------------------------------------------------------------


@spa.route("/api/v2/backup/export", methods=["POST"])
@user_login_required
def api_backup_export():
    payload = request.get_json(silent=True) or {}
    passphrase = str(payload.get("passphrase") or "")

    calibre_books = (
        calibre_db.session.query(db.Books)
        .options(
            joinedload(db.Books.authors),
            joinedload(db.Books.data),
            joinedload(db.Books.tags),
            joinedload(db.Books.publishers),
            joinedload(db.Books.ratings),
            joinedload(db.Books.identifiers),
        )
        .all()
    )
    books_calibre = [
        {
            "id": int(b.id),
            "title": b.title or "",
            "authors": [a.name.replace("|", ",") for a in (b.authors or [])],
            "formats": [str(d.format).upper() for d in (b.data or []) if d.format],
            "tags": [t.name for t in (b.tags or [])],
            "publisher": b.publishers[0].name if b.publishers else "",
            "identifiers": {str(i.type): str(i.val) for i in (b.identifiers or []) if i.type and i.val},
            "added_at": b.timestamp.isoformat() if b.timestamp else "",
        }
        for b in calibre_books
    ]
    books_personal = [
        {
            "id": int(b.id),
            "title": b.title or "",
            "authors": list(b.authors or []),
            "media_type": b.media_type or "physical",
            "isbn_13": b.isbn_13 or "",
            "asin": b.asin or "",
            "publisher": b.publisher or "",
            "location": b.location or "",
            "notes": b.notes or "",
            "added_at": b.created_at.isoformat() if b.created_at else "",
        }
        for b in ub.session.query(ExternalBook).all()
    ]
    movies_out = [
        {
            "id": int(m.id),
            "title": m.title or "",
            "release_date": m.release_date or "",
            "director": m.director or "",
            "media_format": m.media_format or "",
            "tmdb_id": m.tmdb_id,
            "tmdb_rating": m.tmdb_rating,
            "personal_rating": m.personal_rating,
            "location": m.location or "",
            "notes": m.notes or "",
            "added_at": m.created_at.isoformat() if m.created_at else "",
        }
        for m in ub.session.query(Movie).all()
    ]
    shows_out = [s.to_dict() for s in ub.session.query(TvShow).all()]
    wishlist_out = [_serialize_wishlist_item(r) for r in ub.session.query(MediaRequest).all()]
    reviews_out = [r.to_dict() for r in ub.session.query(MediaReview).all()]
    highlights_out = [h.to_dict() for h in ub.session.query(BookHighlight).all()]
    statuses_out = [st.to_dict() for st in ub.session.query(MediaStatus).all()]
    page_counts_out = [
        {"media_kind": p.media_kind, "item_id": int(p.item_id), "page_count": int(p.page_count), "source": p.source}
        for p in ub.session.query(BookPageCount).all()
    ]
    ratings_out = [
        {
            "media_kind": r.media_kind,
            "item_id": int(r.item_id),
            "rating": float(r.rating),
            "ratings_count": int(r.ratings_count) if r.ratings_count else None,
            "source": r.source,
        }
        for r in ub.session.query(BookRating).all()
    ]

    snapshot = {
        "books_calibre": books_calibre,
        "books_personal": books_personal,
        "movies": movies_out,
        "tv_shows": shows_out,
        "wishlist": wishlist_out,
        "reviews": reviews_out,
        "highlights": highlights_out,
        "statuses": statuses_out,
        "page_counts": page_counts_out,
        "ratings": ratings_out,
    }

    zip_bytes = build_library_backup_zip(snapshot)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    if passphrase:
        data = encrypt_backup_bytes(zip_bytes, passphrase)
        filename = f"gholib-backup-{stamp}.zip.enc"
        mime = "application/octet-stream"
    else:
        data = zip_bytes
        filename = f"gholib-backup-{stamp}.zip"
        mime = "application/zip"

    return Response(
        data,
        mimetype=mime,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# Direct Browser eBook Upload (.epub, .pdf, .azw3, .mobi, .cbz, .txt)
# ---------------------------------------------------------------------------

ALLOWED_EBOOK_UPLOAD_EXTS = frozenset({".epub", ".pdf", ".azw3", ".mobi", ".cbz", ".cbr", ".txt", ".fb2", ".djvu", ".kfx"})


@spa.route("/api/v2/books/upload", methods=["POST"])
@user_login_required
def api_books_upload():
    if not (current_user.role_upload() or current_user.role_edit() or current_user.role_admin()):
        abort(403)

    import subprocess
    import tempfile
    from werkzeug.utils import secure_filename
    from ..kindle_usb.service import _parse_calibredb_added_id, resolve_calibre_binary, run_calibredb

    files = request.files.getlist("files") or request.files.getlist("file")
    files = [f for f in files if f and f.filename]
    if not files:
        return jsonify({"ok": False, "error": "Select at least one eBook file to upload."}), 400

    calibredb_bin = resolve_calibre_binary("calibredb")
    lib_dir = Path(config.get_book_path()) if config.get_book_path() else None
    if not calibredb_bin or not lib_dir or not lib_dir.is_dir():
        return jsonify({"ok": False, "error": "Calibre library or calibredb CLI is not available."}), 500

    imported: list[dict[str, Any]] = []
    errors: list[str] = []

    with tempfile.TemporaryDirectory(prefix="gholib-upload-") as tmpdir:
        tmp_root = Path(tmpdir)
        for storage in files[:20]:
            raw_name = storage.filename or "book.epub"
            safe_name = secure_filename(raw_name) or "book.epub"
            ext = Path(safe_name).suffix.lower()
            if ext not in ALLOWED_EBOOK_UPLOAD_EXTS:
                errors.append(f"{raw_name}: unsupported format ({ext or 'none'}).")
                continue
            dest = tmp_root / safe_name
            storage.save(str(dest))
            add_cmd = [
                calibredb_bin,
                "add",
                str(dest),
                "--automerge",
                "new_record",
                f"--library-path={lib_dir}",
            ]
            try:
                proc = run_calibredb(add_cmd, timeout=120, retries=1)
            except (subprocess.TimeoutExpired, OSError) as exc:
                errors.append(f"{raw_name}: import failed ({exc}).")
                continue
            book_id = _parse_calibredb_added_id(proc.stdout + "\n" + proc.stderr)
            if proc.returncode != 0 and book_id is None:
                detail = (proc.stderr or proc.stdout or "Unknown calibredb error").strip()
                errors.append(f"{raw_name}: {detail[:200]}")
                continue
            imported.append({"filename": raw_name, "book_id": book_id})

    if imported:
        _refresh_calibre_session()

    if not imported and errors:
        return jsonify({"ok": False, "error": errors[0], "errors": errors}), 400

    msg = f"Imported {len(imported)} eBook{'s' if len(imported) != 1 else ''} into your library."
    if errors:
        msg += f" ({len(errors)} skipped)"
    return jsonify({"ok": True, "imported": imported, "errors": errors, "message": msg}), 201
