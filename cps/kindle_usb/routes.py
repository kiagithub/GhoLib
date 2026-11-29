# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

"""Flask blueprint for USB/MTP Kindle device management."""

from __future__ import annotations

import os
import time

from flask import Blueprint, abort, flash, jsonify, redirect, request, url_for
from sqlalchemy.orm import joinedload

from .. import calibre_db, db, logger, ub
from ..cw_login import current_user
from ..external_books.models import ExternalBook
from ..render_template import render_title_template
from ..usermanagement import user_login_required
from .client import KindleBridgeClient, KindleBridgeError
from .service import (
    IMPORT_TARGET_FORMATS,
    KFX_CATALOG_ONLY_FORMATS,
    SEND_TARGET_FORMATS,
    KindleServiceError,
    annotate_library_and_device_books,
    catalog_kindle_book_as_external,
    format_bytes,
    import_kindle_book_to_library,
    send_calibre_book_to_kindle,
)

kindle_usb = Blueprint("kindle_usb", __name__, url_prefix="/kindle")
log = logger.create()


def _client() -> KindleBridgeClient:
    return KindleBridgeClient()


def _wants_json() -> bool:
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return True
    accept = request.headers.get("Accept", "")
    return "application/json" in accept and "text/html" not in accept


def _can_send_to_kindle() -> bool:
    return bool(
        current_user.is_authenticated
        and (current_user.role_download() or current_user.role_edit() or current_user.role_admin())
    )


def _can_import_from_kindle() -> bool:
    return bool(
        current_user.is_authenticated
        and (current_user.role_upload() or current_user.role_edit() or current_user.role_admin())
    )


def _can_delete_from_kindle() -> bool:
    return bool(
        current_user.is_authenticated
        and (current_user.role_delete_books() or current_user.role_edit() or current_user.role_admin())
    )


@kindle_usb.route("/", methods=["GET"])
@user_login_required
def index():
    client = _client()
    health = client.health()
    status_snapshot = client.get_device() if health.get("reachable") else {}
    if status_snapshot.get("warning") and not health.get("warning"):
        health["warning"] = status_snapshot["warning"]
    books_state = client.list_books() if (health.get("reachable") and status_snapshot.get("connected")) else {
        "configured": health.get("configured", False),
        "bridge_reachable": bool(health.get("reachable")),
        "connected": False,
        "device": None,
        "books": [],
        "error": health.get("error"),
    }

    query = (request.args.get("q") or "").strip()
    calibre_query = (
        calibre_db.session.query(db.Books)
        .options(
            joinedload(db.Books.authors),
            joinedload(db.Books.data),
            joinedload(db.Books.identifiers),
        )
        .order_by(db.Books.timestamp.desc())
    )
    all_calibre_books = calibre_query.all()
    all_external_books = ub.session.query(ExternalBook).all()

    device_books, on_device_ids = annotate_library_and_device_books(
        books_state.get("books") or [],
        all_calibre_books,
        external_books=all_external_books,
    )

    if query:
        q_lower = query.lower()
        filtered_library = [
            b for b in all_calibre_books
            if q_lower in (b.title or "").lower()
            or any(q_lower in (a.name or "").lower() for a in (b.authors or []))
        ]
    else:
        filtered_library = all_calibre_books[:100]

    device = books_state.get("device")
    storage_info = None
    if device and device.get("total_bytes"):
        total = device["total_bytes"]
        free = device.get("free_bytes") or 0
        used = max(total - free, 0)
        pct = min(max(int(round((used / total) * 100)), 0), 100) if total > 0 else 0
        storage_info = {
            "total": format_bytes(total),
            "free": format_bytes(free),
            "used": format_bytes(used),
            "used_pct": pct,
        }

    return render_title_template(
        "kindle_usb/index.html",
        title="Kindle USB",
        page="kindle_usb",
        bridge_url=client.base_url,
        bridge_configured=client.is_configured,
        health=health,
        connected=bool(books_state.get("connected")),
        device=device,
        storage_info=storage_info,
        device_books=device_books,
        library_books=filtered_library,
        on_device_ids=on_device_ids,
        search_query=query,
        send_formats=SEND_TARGET_FORMATS,
        import_formats=IMPORT_TARGET_FORMATS,
        can_send=_can_send_to_kindle(),
        can_import=_can_import_from_kindle(),
        can_delete=_can_delete_from_kindle(),
        error_message=books_state.get("error"),
    )


_STATUS_CACHE: dict[str, object] = {"url": "", "at": 0.0, "data": None}
_STATUS_CACHE_TTL = 5.0


@kindle_usb.route("/api/status", methods=["GET"])
@user_login_required
def api_status():
    client = _client()
    now = time.monotonic()
    if (
        _STATUS_CACHE["data"] is not None
        and _STATUS_CACHE["url"] == client.base_url
        and (now - float(_STATUS_CACHE["at"])) < _STATUS_CACHE_TTL
    ):
        return jsonify(_STATUS_CACHE["data"])
    status = client.get_device()
    _STATUS_CACHE["url"] = client.base_url
    _STATUS_CACHE["at"] = now
    _STATUS_CACHE["data"] = status
    return jsonify(status)


@kindle_usb.route("/send/<int:book_id>", methods=["POST"])
@user_login_required
def send_book(book_id: int):
    if not _can_send_to_kindle():
        abort(403)

    book = (
        calibre_db.session.query(db.Books)
        .options(joinedload(db.Books.authors), joinedload(db.Books.data))
        .filter(db.Books.id == book_id)
        .first()
    )
    if book is None:
        abort(404)

    target_format = (
        (request.form.get("format") if request.form else None)
        or (request.get_json(silent=True) or {}).get("format")
        or "azw3"
    )

    try:
        result = send_calibre_book_to_kindle(book, target_format=target_format, client=_client())
    except KindleServiceError as exc:
        log.warning("Kindle USB send failed for book %s: %s", book_id, exc)
        if _wants_json():
            return jsonify({"ok": False, "error": str(exc)}), 400
        flash(str(exc), "error")
        return redirect(request.referrer or url_for("kindle_usb.index"))

    msg = f"Sent '{result['title']}' ({result['format']}) to Kindle."
    if result["converted"]:
        msg = f"Converted and sent '{result['title']}' as {result['format']} to Kindle."
    if _wants_json():
        return jsonify({"ok": True, "message": msg, "result": result})
    flash(msg, "success")
    return redirect(request.referrer or url_for("kindle_usb.index"))


@kindle_usb.route("/import", methods=["POST"])
@user_login_required
def import_book():
    if not _can_import_from_kindle():
        abort(403)

    payload = request.get_json(silent=True) or {}
    device_path = (request.form.get("path") or payload.get("path") or "").strip()
    convert_to = (request.form.get("convert_to") or payload.get("convert_to") or "original").strip()
    title = (request.form.get("title") or payload.get("title") or "").strip()
    raw_authors = request.form.get("authors") if request.form else payload.get("authors")
    if isinstance(raw_authors, list):
        authors = [str(a).strip() for a in raw_authors if str(a).strip()]
    else:
        authors = [a.strip() for a in str(raw_authors or "").split(",") if a.strip()]

    if not device_path:
        if _wants_json():
            return jsonify({"ok": False, "error": "Device path is required."}), 400
        flash("Select a book on your Kindle to import.", "error")
        return redirect(url_for("kindle_usb.index"))

    try:
        result = import_kindle_book_to_library(
            device_path,
            convert_to=convert_to,
            title=title,
            authors=authors,
            client=_client(),
        )
    except KindleServiceError as exc:
        log.warning("Kindle USB import failed for %s: %s", device_path, exc)
        if _wants_json():
            return jsonify({"ok": False, "error": str(exc)}), 400
        flash(str(exc), "error")
        return redirect(url_for("kindle_usb.index"))

    if result.get("mode") == "calibre" and result.get("book_id") is not None:
        try:
            calibre_db.session.expire_all()
        except Exception:
            pass
        try:
            book_url = url_for("web.show_book", book_id=result["book_id"])
        except Exception:
            book_url = f"/book/{result['book_id']}"
        extras = []
        if result.get("metadata_enriched"):
            extras.append("metadata")
        if result.get("has_cover"):
            extras.append("cover")
        extra_str = f" with {' & '.join(extras)}" if extras else ""
        msg = f"Imported '{result['title']}' ({result['format']}){extra_str} into your library."
        if _wants_json():
            return jsonify({"ok": True, "message": msg, "result": result, "book_url": book_url})
        flash(msg, "success")
        return redirect(url_for("kindle_usb.index"))

    msg = f"Downloaded '{result['filename']}' into Home Library ingest queue."
    if result["converted"]:
        msg = f"Converted and imported '{result['filename']}' ({result['format']}) into Home Library ingest queue."
    if _wants_json():
        try:
            books_url = url_for("catalog.index")
        except Exception:
            books_url = "/books/"
        return jsonify({"ok": True, "message": msg, "result": result, "book_url": books_url})
    flash(msg, "success")
    return redirect(url_for("kindle_usb.index"))


@kindle_usb.route("/delete", methods=["POST"])
@user_login_required
def delete_book():
    if not _can_delete_from_kindle():
        abort(403)

    payload = request.get_json(silent=True) or {}
    device_path = (request.form.get("path") or payload.get("path") or "").strip()
    if not device_path:
        if _wants_json():
            return jsonify({"ok": False, "error": "Device path is required."}), 400
        flash("Select a book on your Kindle to remove.", "error")
        return redirect(url_for("kindle_usb.index"))

    try:
        _client().delete_books([device_path])
    except KindleBridgeError as exc:
        log.warning("Kindle USB delete failed for %s: %s", device_path, exc)
        if _wants_json():
            return jsonify({"ok": False, "error": str(exc)}), 400
        flash(str(exc), "error")
        return redirect(url_for("kindle_usb.index"))

    msg = "Removed book from Kindle."
    if _wants_json():
        return jsonify({"ok": True, "message": msg})
    flash(msg, "success")
    return redirect(url_for("kindle_usb.index"))


@kindle_usb.route("/eject", methods=["POST"])
@user_login_required
def eject_device():
    if not _can_send_to_kindle():
        abort(403)

    try:
        _client().eject()
    except KindleBridgeError as exc:
        log.warning("Kindle USB eject failed: %s", exc)
        if _wants_json():
            return jsonify({"ok": False, "error": str(exc)}), 400
        flash(str(exc), "error")
        return redirect(url_for("kindle_usb.index"))

    _STATUS_CACHE["data"] = None
    _STATUS_CACHE["at"] = 0.0

    msg = "Kindle ejected. You can now safely unplug the USB cable."
    if _wants_json():
        return jsonify({"ok": True, "message": msg})
    flash(msg, "success")
    return redirect(url_for("kindle_usb.index"))
