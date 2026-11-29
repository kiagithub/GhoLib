# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

"""Fast on-disk WebP thumbnail cache for book covers and movie posters."""

from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path

from .. import ub

THUMB_SIZE = (260, 390)
THUMB_QUALITY = 82


def _cache_dir() -> Path:
    base = Path(ub.app_DB_path).parent if getattr(ub, "app_DB_path", None) else Path("/tmp")
    d = base / ".thumb_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_or_build_webp_thumbnail(source_path: Path) -> tuple[bytes, str] | None:
    """Return ``(image_bytes, mimetype)`` as a cached WebP thumbnail, or original bytes if Pillow unavailable."""
    if not source_path or not source_path.is_file():
        return None
    try:
        stat = source_path.stat()
    except OSError:
        return None

    key = hashlib.sha256(f"{source_path}:{stat.st_mtime_ns}:{stat.st_size}".encode("utf-8")).hexdigest()[:24]
    cached = _cache_dir() / f"{key}.webp"
    if cached.is_file():
        try:
            return cached.read_bytes(), "image/webp"
        except OSError:
            pass

    try:
        from PIL import Image, ImageOps

        with Image.open(source_path) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            img.thumbnail(THUMB_SIZE, Image.Resampling.LANCZOS)
            tmp = cached.with_name(f".{cached.name}.{uuid.uuid4().hex[:8]}.tmp")
            try:
                img.save(tmp, format="WEBP", quality=THUMB_QUALITY, method=4)
                os.replace(tmp, cached)
            finally:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
        return cached.read_bytes(), "image/webp"
    except Exception:
        try:
            raw = source_path.read_bytes()
            mime = "image/png" if raw.startswith(b"\x89PNG") else "image/jpeg"
            return raw, mime
        except OSError:
            return None
