# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

"""Calibre-debug worker for talking to USB/MTP Kindles (including 2024+ MTP models).

Invoked by the macOS host bridge via:
    calibre-debug -e calibre_mtp_worker.py -- <command> [args...]

All structured output is emitted as a single JSON object on the real stdout,
while Calibre's own diagnostic output is redirected to stderr.
"""

from __future__ import annotations

import json
import os
import sys
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
import shutil


def _calibre_version_tuple():
    try:
        from calibre.constants import numeric_version
        return tuple(numeric_version)
    except Exception:
        return (0, 0, 0)


def _calibre_version_str():
    try:
        from calibre.constants import __version__
        return str(__version__)
    except Exception:
        return "unknown"


AMAZON_USB_VENDOR_ID = 0x1949


def _is_kindle_device(name: str, dev_info=None) -> bool:
    vendor_id = getattr(dev_info, "idVendor", None)
    if vendor_id is None and isinstance(dev_info, (list, tuple)) and len(dev_info) > 0:
        vendor_id = dev_info[0]
    if vendor_id == AMAZON_USB_VENDOR_ID:
        return True
    manufacturer = getattr(dev_info, "manufacturer", "") or ""
    product = getattr(dev_info, "product", "") or ""
    combined = f"{name or ''} {manufacturer} {product}".lower()
    return "kindle" in combined or "amazon" in combined


def _open_kindle_device():
    """Detect and open a connected Kindle via Calibre's MTP or USBMS drivers.

    Returns ``(device, transport, error_message)``.
    """
    from calibre.devices.scanner import DeviceScanner

    scanner = DeviceScanner()
    scanner.scan()
    open_error = None

    # 1) Try MTP first (2024+ Kindles: 12th-gen Paperwhite, Colorsoft, Scribe 2024+)
    # MTP_DEVICE uses MANAGES_DEVICE_PRESENCE=True and detect_managed_devices(scanner.devices).
    try:
        from calibre.devices.mtp.driver import MTP_DEVICE

        mtp = MTP_DEVICE(None)
        mtp.startup()
        try:
            dev_info = mtp.detect_managed_devices(scanner.devices)
            if dev_info is not None:
                try:
                    mtp.reset(detected_device=dev_info)
                except Exception:
                    pass
                mtp.open(dev_info, None)
                name = mtp.get_gui_name() or "Kindle (MTP)"
                if _is_kindle_device(name, dev_info):
                    return mtp, "mtp", None
                mtp.eject()
        except Exception as exc:
            open_error = f"Detected MTP device but could not open it ({exc}). Close Calibre desktop app or any MTP app if open."
            try:
                mtp.shutdown()
            except Exception:
                pass
        else:
            try:
                mtp.shutdown()
            except Exception:
                pass
    except Exception as exc:
        open_error = str(exc)

    # 2) Fallback to legacy USB Mass Storage Kindles (pre-2024)
    try:
        from calibre.devices.kindle.driver import KINDLE, KINDLE2, KINDLE_DX, KINDLE_FIRE

        for driver_cls in (KINDLE2, KINDLE_DX, KINDLE_FIRE, KINDLE):
            drv = driver_cls(None)
            drv.startup()
            try:
                detected = scanner.is_device_connected(drv)
                if isinstance(detected, tuple) and len(detected) >= 2 and detected[0]:
                    drv.reset(detected_device=detected[1])
                    drv.open(detected[1], None)
                    return drv, "usbms", None
            except Exception as exc:
                open_error = open_error or str(exc)
            try:
                drv.shutdown()
            except Exception:
                pass
    except Exception:
        pass

    return None, None, open_error


def _device_summary(dev, transport: str) -> dict:
    total_bytes = None
    free_bytes = None
    try:
        total = dev.total_space()
        if isinstance(total, (list, tuple)) and total:
            total_bytes = int(total[0]) if total[0] and total[0] > 0 else None
    except Exception:
        pass
    try:
        free = dev.free_space()
        if isinstance(free, (list, tuple)) and free:
            free_bytes = int(free[0]) if free[0] and free[0] >= 0 else None
    except Exception:
        pass

    info = None
    try:
        info = dev.get_device_information()
    except Exception:
        info = None

    name = ""
    model = ""
    serial = ""
    if isinstance(info, (list, tuple)):
        if len(info) > 0 and info[0]:
            name = str(info[0])
        if len(info) > 1 and info[1]:
            model = str(info[1])
        if len(info) > 4 and isinstance(info[4], dict):
            serial = str(info[4].get("device_store_uuid") or "")

    if not name:
        try:
            name = str(dev.get_gui_name() or "Kindle")
        except Exception:
            name = "Kindle"

    formats = []
    try:
        formats = [str(f).lower() for f in (getattr(dev, "FORMATS", None) or [])]
    except Exception:
        formats = ["azw3", "mobi", "pdf", "txt"]

    ver_tuple = _calibre_version_tuple()
    return {
        "name": name,
        "model": model or name,
        "serial": serial,
        "transport": transport,
        "total_bytes": total_bytes,
        "free_bytes": free_bytes,
        "supported_formats": formats or ["azw3", "mobi", "pdf"],
        "calibre_version": _calibre_version_str(),
        "mtp_ready_2024": ver_tuple >= (7, 20, 0),
    }


def _serialize_book(book) -> dict:
    lpath = str(getattr(book, "lpath", "") or getattr(book, "path", "") or "")
    path = str(getattr(book, "path", "") or lpath)
    title = str(getattr(book, "title", "") or os.path.splitext(os.path.basename(lpath))[0])
    authors = getattr(book, "authors", None) or []
    if isinstance(authors, str):
        authors = [authors]
    else:
        authors = [str(a) for a in authors if a]

    ext = os.path.splitext(lpath or path)[1].lstrip(".").lower()
    size = getattr(book, "size", None)
    try:
        size = int(size) if size is not None else 0
    except Exception:
        size = 0

    dt = getattr(book, "datetime", None)
    modified = ""
    if isinstance(dt, datetime):
        modified = dt.isoformat()
    elif isinstance(dt, tuple) and len(dt) >= 6:
        try:
            modified = datetime(*dt[:6]).isoformat()
        except Exception:
            modified = ""

    return {
        "path": path,
        "lpath": lpath or path,
        "title": title,
        "authors": authors,
        "format": ext,
        "size": size,
        "uuid": str(getattr(book, "uuid", "") or ""),
        "modified": modified,
    }


def _resolve_usbms_path(dev, dev_path: str) -> str:
    """Resolve a relative lpath against a USBMS device's main mount prefix if needed."""
    prefix = getattr(dev, "_main_prefix", None)
    if prefix and dev_path and not os.path.isabs(dev_path):
        candidate = os.path.join(prefix, dev_path.lstrip("/"))
        if os.path.exists(candidate):
            return candidate
    return dev_path


def _close_device(dev):
    if dev is None:
        return
    try:
        dev.shutdown()
    except Exception:
        pass


def _extract_embedded_cover_bytes(file_path: str) -> bytes | None:
    """Extract cover image bytes embedded inside an ebook file as a fallback when no cover_path was sent."""
    ext = os.path.splitext(file_path)[1].lstrip(".").lower()
    if not ext or not os.path.isfile(file_path):
        return None
    try:
        from calibre.ebooks.metadata.meta import get_metadata

        with open(file_path, "rb") as fh:
            book_mi = get_metadata(fh, ext)
        cover_data = getattr(book_mi, "cover_data", None)
        if isinstance(cover_data, (list, tuple)) and len(cover_data) >= 2 and cover_data[1]:
            return bytes(cover_data[1])
    except Exception:
        pass
    return None


def _build_kindle_thumbnail(raw_cover: bytes, dev) -> tuple[int, int, bytes]:
    """Scale cover bytes to Calibre's expected ``(width, height, jpeg_bytes)`` Kindle thumbnail tuple."""
    thumb_h = int(getattr(dev, "THUMBNAIL_HEIGHT", None) or 500)
    thumb_w = int(getattr(dev, "THUMBNAIL_WIDTH", None) or round(thumb_h * 0.7))
    try:
        from calibre.utils.img import scale_image

        w, h, jpeg_bytes = scale_image(raw_cover, width=thumb_w, height=thumb_h, compression_quality=80)
        return int(w), int(h), bytes(jpeg_bytes)
    except Exception:
        return 0, 0, bytes(raw_cover)


def _upload_sidecars_to_kindle(dev, transport: str, uploaded_paths: list, sidecar_paths: list[str]) -> list[str]:
    """Copy Word Wise (.kll) and X-Ray (.asc) sidecars into the uploaded book's .sdr folder."""
    if not uploaded_paths or not sidecar_paths:
        return []
    valid_sidecars = [Path(p) for p in sidecar_paths if p and os.path.isfile(p)]
    if not valid_sidecars:
        return []

    first = uploaded_paths[0]
    uploaded_names: list[str] = []

    if transport == "mtp":
        # On Calibre MTP_DEVICE, upload_books returns [(mtp_file, storage_idx), ...]
        mtp_file = first[0] if isinstance(first, (list, tuple)) and first else first
        rel_parts = getattr(mtp_file, "mtp_relpath", None)
        if not rel_parts:
            return []
        rel_path = Path(*rel_parts)
        sdr_rel = rel_path.with_suffix(".sdr")
        storage = dev.filesystem_cache.storage(dev._main_id)
        if storage is None:
            return []
        for sc in valid_sidecars:
            dest_path = sdr_rel / sc.name
            try:
                parent = dev.ensure_parent(storage, dest_path.parts)
                with sc.open("rb") as fh:
                    dev.put_file(parent, sc.name, fh, sc.stat().st_size, replace=True)
                uploaded_names.append(dest_path.as_posix())
            except Exception:
                pass
        return uploaded_names

    # USBMS (KINDLE2): uploaded_paths contains absolute or _main_prefix-relative paths
    book_rel = str(first[0] if isinstance(first, (list, tuple)) and first else first)
    prefix = getattr(dev, "_main_prefix", None)
    if prefix and not os.path.isabs(book_rel):
        book_abs = Path(prefix) / book_rel.lstrip("/")
    else:
        book_abs = Path(book_rel)
    sdr_dir = book_abs.with_suffix(".sdr")
    try:
        sdr_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return []
    for sc in valid_sidecars:
        dest = sdr_dir / sc.name
        try:
            shutil.copy2(sc, dest)
            uploaded_names.append(str(dest))
        except OSError:
            pass
    return uploaded_names


def _run_command(argv: list[str]) -> dict:
    if not argv:
        return {"ok": False, "error": "Missing command"}

    cmd = argv[0]
    ver_tuple = _calibre_version_tuple()

    if cmd == "version":
        return {
            "ok": True,
            "calibre_version": _calibre_version_str(),
            "mtp_ready_2024": ver_tuple >= (7, 20, 0),
        }

    dev, transport, open_error = _open_kindle_device()
    if dev is None:
        return {
            "ok": True,
            "connected": False,
            "device": None,
            "calibre_version": _calibre_version_str(),
            "mtp_ready_2024": ver_tuple >= (7, 20, 0),
            "warning": open_error,
        }

    try:
        summary = _device_summary(dev, transport)

        if cmd == "probe":
            return {"ok": True, "connected": True, "device": summary}

        if cmd == "books":
            booklist = dev.books(oncard=None)
            items = [_serialize_book(b) for b in (booklist or [])]
            return {"ok": True, "connected": True, "device": summary, "books": items}

        if cmd == "upload":
            if len(argv) < 2:
                return {"ok": False, "error": "Missing upload payload path"}
            with open(argv[1], "r", encoding="utf-8") as fh:
                payload = json.load(fh)

            from calibre.ebooks.metadata.book.base import Metadata

            file_path = payload["file_path"]
            filename = payload.get("filename") or os.path.basename(file_path)
            title = payload.get("title") or os.path.splitext(filename)[0]
            authors = payload.get("authors") or ["Unknown"]
            if isinstance(authors, str):
                authors = [a.strip() for a in authors.split(",") if a.strip()] or ["Unknown"]

            mi = Metadata(title, authors)
            if payload.get("uuid"):
                mi.uuid = str(payload["uuid"])
            raw_cover = None
            cover_path = payload.get("cover_path")
            if cover_path and os.path.isfile(cover_path):
                with open(cover_path, "rb") as cf:
                    raw_cover = cf.read()
                mi.cover = cover_path
            if not raw_cover:
                raw_cover = _extract_embedded_cover_bytes(file_path)
            if raw_cover:
                mi.cover_data = ("jpg", raw_cover)
                # Calibre's KINDLE2 & MTP_DEVICE upload_kindle_thumbnail() read mi.thumbnail
                # (a 3-tuple of (width, height, jpeg_bytes)) to write system/thumbnails/ & amazon-cover-bug/.
                mi.thumbnail = _build_kindle_thumbnail(raw_cover, dev)

            booklist = dev.books(oncard=None)
            paths = dev.upload_books([file_path], [filename], on_card=None, metadata=[mi])
            sidecars_uploaded = _upload_sidecars_to_kindle(
                dev,
                transport,
                list(paths or []),
                list(payload.get("sidecar_paths") or []),
            )
            try:
                dev.add_books_to_metadata(paths, [mi], [booklist, None, None])
                dev.sync_booklists([booklist, None, None])
            except Exception:
                pass
            if hasattr(dev, "sync_cover_thumbnails"):
                try:
                    dev.sync_cover_thumbnails()
                except Exception:
                    pass
            return {
                "ok": True,
                "connected": True,
                "device": summary,
                "uploaded": [str(p) for p in (paths or [])],
                "cover_uploaded": bool(raw_cover),
                "sidecars_uploaded": sidecars_uploaded,
            }

        if cmd == "download":
            if len(argv) < 3:
                return {"ok": False, "error": "Usage: download <device_path> <dest_path>"}
            dev_path = _resolve_usbms_path(dev, argv[1])
            dest_path = argv[2]
            with open(dest_path, "wb") as out_fh:
                dev.get_file(dev_path, out_fh)
            return {
                "ok": True,
                "connected": True,
                "dest_path": dest_path,
                "size": os.path.getsize(dest_path),
            }

        if cmd == "delete":
            if len(argv) < 2:
                return {"ok": False, "error": "Missing delete payload path"}
            with open(argv[1], "r", encoding="utf-8") as fh:
                payload = json.load(fh)
            paths = [_resolve_usbms_path(dev, p) for p in (payload.get("paths") or [])]
            if not paths:
                return {"ok": False, "error": "No paths specified"}
            booklist = dev.books(oncard=None)
            dev.delete_books(paths)
            try:
                dev.remove_books_from_metadata(paths, [booklist, None, None])
                dev.sync_booklists([booklist, None, None])
            except Exception:
                pass
            return {"ok": True, "connected": True, "deleted": paths}

        if cmd == "eject":
            dev.eject()
            return {"ok": True, "connected": False, "ejected": True}

        return {"ok": False, "error": f"Unknown command: {cmd}"}
    finally:
        _close_device(dev)


def main():
    real_stdout = sys.stdout
    try:
        with redirect_stdout(sys.stderr):
            result = _run_command(sys.argv[1:])
    except Exception as exc:
        result = {"ok": False, "error": str(exc)}
    real_stdout.write(json.dumps(result) + "\n")
    real_stdout.flush()


if __name__ == "__main__":
    main()
