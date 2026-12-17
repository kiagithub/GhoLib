# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

"""Kindle USB/MTP device drivers for the macOS host bridge."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

WORKER_SCRIPT = Path(__file__).resolve().parent / "calibre_mtp_worker.py"
DEFAULT_CALIBRE_DEBUG_PATHS = (
    "/Applications/calibre.app/Contents/MacOS/calibre-debug",
    "/usr/local/bin/calibre-debug",
    "/opt/homebrew/bin/calibre-debug",
    "/usr/bin/calibre-debug",
)
SUPPORTED_EBOOK_EXTS = {".azw3", ".azw", ".mobi", ".kfx", ".pdf", ".epub", ".txt", ".prc"}
USBMS_SUPPORTED_FORMATS = ["azw", "mobi", "azw3", "prc", "azw1", "tpz", "azw4", "kfx", "pobi", "pdf", "txt"]


def find_usbms_kindle_mount(volumes_root: Path = Path("/Volumes")) -> Path | None:
    """Return the mounted macOS USB Mass Storage Kindle volume path if present."""
    try:
        if not volumes_root.is_dir():
            return None
        candidates = sorted(volumes_root.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return None

    for vol in candidates:
        try:
            if not vol.is_dir() or vol.is_symlink():
                continue
            docs_dir = vol / "documents"
            if not docs_dir.is_dir():
                continue
            name_lower = vol.name.lower()
            has_system = (vol / "system").is_dir()
            has_version = (vol / "system" / "version.txt").is_file()
            driveinfo = vol / "driveinfo.calibre"
            has_kindle_driveinfo = False
            if driveinfo.is_file():
                try:
                    has_kindle_driveinfo = "kindle" in driveinfo.read_text(encoding="utf-8", errors="ignore").lower()
                except OSError:
                    pass
            if ("kindle" in name_lower and has_system) or has_version or has_kindle_driveinfo:
                return vol
        except OSError:
            continue
    return None


def _read_usbms_kindle_summary(mount_path: Path, calibre_version: str | None = None) -> dict[str, Any]:
    """Read Kindle volume metadata & disk usage in milliseconds without spawning calibre-debug."""
    name = "Amazon Kindle"
    serial = ""
    detected_calibre_ver = calibre_version
    driveinfo = mount_path / "driveinfo.calibre"
    if driveinfo.is_file():
        try:
            info = json.loads(driveinfo.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(info, dict):
                if info.get("device_name"):
                    name = str(info["device_name"])
                if info.get("device_store_uuid"):
                    serial = str(info["device_store_uuid"])
                if not detected_calibre_ver and info.get("calibre_version"):
                    detected_calibre_ver = str(info["calibre_version"])
        except Exception:
            pass
    try:
        usage = shutil.disk_usage(mount_path)
        total_bytes = int(usage.total) if usage.total > 0 else None
        free_bytes = int(usage.free) if usage.free >= 0 else None
    except OSError:
        total_bytes = None
        free_bytes = None
    return {
        "name": name,
        "model": name,
        "serial": serial,
        "transport": "usbms",
        "total_bytes": total_bytes,
        "free_bytes": free_bytes,
        "supported_formats": list(USBMS_SUPPORTED_FORMATS),
        "calibre_version": detected_calibre_ver,
        "mtp_ready_2024": True,
    }


def _scan_usbms_kindle_books(mount_path: Path) -> list[dict[str, Any]]:
    """Scan a mounted USBMS Kindle's documents folder directly in Python (<25ms)."""
    meta_by_lpath: dict[str, dict[str, Any]] = {}
    meta_file = mount_path / "metadata.calibre"
    if meta_file.is_file():
        try:
            raw_meta = json.loads(meta_file.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(raw_meta, list):
                for entry in raw_meta:
                    if isinstance(entry, dict) and entry.get("lpath"):
                        norm_lpath = str(entry["lpath"]).replace("\\", "/").lstrip("/")
                        meta_by_lpath[norm_lpath] = entry
        except Exception:
            pass

    docs_dir = mount_path / "documents"
    if not docs_dir.is_dir():
        return []

    books: list[dict[str, Any]] = []
    for root, dirs, files in os.walk(docs_dir):
        # Skip hidden dirs and Kindle sidecar (.sdr) directories for speed.
        dirs[:] = [d for d in dirs if not d.startswith(".") and not d.lower().endswith(".sdr")]
        root_path = Path(root)
        for fname in files:
            if fname.startswith("."):
                continue
            fpath = root_path / fname
            ext = fpath.suffix.lower()
            if ext not in SUPPORTED_EBOOK_EXTS:
                continue
            try:
                stat = fpath.stat()
            except OSError:
                continue
            lpath = fpath.relative_to(mount_path).as_posix()
            info = meta_by_lpath.get(lpath, {})
            raw_authors = info.get("authors")
            if isinstance(raw_authors, list):
                authors = [str(a) for a in raw_authors if a]
            elif isinstance(raw_authors, str) and raw_authors.strip():
                authors = [raw_authors.strip()]
            else:
                authors = []
            title = str(info.get("title") or "").strip() or fpath.stem
            books.append(
                {
                    "path": str(fpath),
                    "lpath": lpath,
                    "title": title,
                    "authors": authors,
                    "format": ext.lstrip("."),
                    "size": int(stat.st_size),
                    "uuid": str(info.get("uuid") or ""),
                    "modified": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                }
            )
    return books


class KindleDriverError(RuntimeError):
    """Raised when communicating with the Kindle device fails."""


def sanitize_filename(name: str) -> str:
    """Strip directory components and unsafe characters from a book filename."""
    base = os.path.basename((name or "").replace("\\", "/")).strip()
    if not base or base in (".", "..") or "\x00" in base:
        raise KindleDriverError("Invalid filename.")
    cleaned = "".join(ch if ch.isalnum() or ch in " .-_()" else "_" for ch in base).strip()
    if not cleaned:
        raise KindleDriverError("Invalid filename.")
    return cleaned


def validate_device_path(path: str) -> str:
    """Reject traversal or null bytes in device-relative paths."""
    if not path or "\x00" in path:
        raise KindleDriverError("Invalid device path.")
    normalized = path.replace("\\", "/")
    parts = [p for p in normalized.split("/") if p]
    if ".." in parts:
        raise KindleDriverError("Device path cannot contain parent directory traversal.")
    return normalized


class KindleDriver(ABC):
    """Abstract interface for Kindle device operations."""

    driver_name = "abstract"

    @abstractmethod
    def health(self) -> dict[str, Any]:
        """Return driver availability and version info."""

    @abstractmethod
    def probe(self, force: bool = False) -> dict[str, Any]:
        """Check whether a Kindle is currently connected."""

    @abstractmethod
    def list_books(self, force: bool = False) -> dict[str, Any]:
        """List books stored on the connected Kindle."""

    @abstractmethod
    def upload_book(
        self,
        data: bytes,
        filename: str,
        title: str = "",
        authors: list[str] | None = None,
        uuid: str = "",
        cover_bytes: bytes | None = None,
        sidecars: list[tuple[str, bytes]] | None = None,
    ) -> dict[str, Any]:
        """Upload an ebook (and optional cover + Word Wise/X-Ray sidecars) to the Kindle."""

    @abstractmethod
    def download_book(self, device_path: str) -> tuple[str, bytes]:
        """Download an ebook from the Kindle, returning (filename, bytes)."""

    @abstractmethod
    def delete_books(self, paths: list[str]) -> dict[str, Any]:
        """Delete one or more ebooks from the Kindle."""

    @abstractmethod
    def eject(self) -> dict[str, Any]:
        """Safely eject the connected Kindle."""


class CalibreDeviceDriver(KindleDriver):
    """Uses Calibre's native MTP + USBMS drivers via ``calibre-debug``."""

    driver_name = "calibre-mtp"

    def __init__(
        self,
        calibre_debug_path: str | None = None,
        timeout: int = 120,
        probe_cache_ttl: float = 6.0,
        background_poll: bool = True,
        volumes_root: Path | None = None,
    ):
        self.calibre_debug_path = self._resolve_binary(calibre_debug_path)
        self.timeout = timeout
        self.probe_cache_ttl = probe_cache_ttl
        self.volumes_root = volumes_root if volumes_root is not None else Path("/Volumes")
        self._lock = threading.Lock()
        self._health_cache: dict[str, Any] | None = None
        self._probe_cache: dict[str, Any] = {
            "connected": False,
            "device": None,
            "calibre_version": None,
            "mtp_ready_2024": True,
            "warning": None,
        }
        self._probe_cache_at: float = 0.0
        self._books_cache: dict[str, Any] | None = None
        self._books_cache_at: float = 0.0
        self._books_cache_ttl: float = 30.0
        self._stop_event = threading.Event()
        if background_poll and self.calibre_debug_path:
            t = threading.Thread(target=self._poll_loop, name="kindle-probe-poller", daemon=True)
            t.start()

    def _poll_loop(self) -> None:
        """Refresh USB/MTP device status in the background so /device responds in <1ms."""
        while not self._stop_event.is_set():
            # Fast-path USBMS check doesn't need the calibre-debug lock at all.
            mount = find_usbms_kindle_mount(self.volumes_root)
            if mount is not None:
                try:
                    self._refresh_probe_usbms(mount)
                except Exception:
                    pass
            elif self._lock.acquire(blocking=False):
                self._lock.release()
                try:
                    self._refresh_probe_sync()
                except Exception:
                    pass
            self._stop_event.wait(self.probe_cache_ttl)

    def _refresh_probe_usbms(self, mount: Path) -> dict[str, Any]:
        cal_ver = (self._health_cache or {}).get("calibre_version")
        summary = _read_usbms_kindle_summary(mount, calibre_version=cal_ver)
        result = {
            "connected": True,
            "device": summary,
            "calibre_version": summary.get("calibre_version"),
            "mtp_ready_2024": True,
            "warning": None,
        }
        self._probe_cache = result
        self._probe_cache_at = time.monotonic()
        return dict(result)

    def _refresh_probe_sync(self) -> dict[str, Any]:
        mount = find_usbms_kindle_mount(self.volumes_root)
        if mount is not None:
            return self._refresh_probe_usbms(mount)
        res = self._run_worker("probe")
        result = {
            "connected": bool(res.get("connected")),
            "device": res.get("device"),
            "calibre_version": res.get("calibre_version"),
            "mtp_ready_2024": res.get("mtp_ready_2024"),
            "warning": res.get("warning"),
        }
        self._probe_cache = result
        self._probe_cache_at = time.monotonic()
        return dict(result)

    @staticmethod
    def _resolve_binary(explicit: str | None) -> str | None:
        if explicit and os.path.isfile(explicit):
            return explicit
        env_path = os.environ.get("CALIBRE_DEBUG_PATH", "").strip()
        if env_path and os.path.isfile(env_path):
            return env_path
        found = shutil.which("calibre-debug")
        if found:
            return found
        for candidate in DEFAULT_CALIBRE_DEBUG_PATHS:
            if os.path.isfile(candidate):
                return candidate
        return None

    def _run_worker(self, *args: str) -> dict[str, Any]:
        if not self.calibre_debug_path:
            raise KindleDriverError(
                "calibre-debug was not found. Install Calibre 7.20+ (e.g. `brew install --cask calibre`) "
                "or set CALIBRE_DEBUG_PATH."
            )
        cmd = [self.calibre_debug_path, "-e", str(WORKER_SCRIPT), "--", *args]
        with self._lock:
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise KindleDriverError(f"Kindle operation timed out after {self.timeout}s.") from exc
            except OSError as exc:
                raise KindleDriverError(f"Could not launch calibre-debug: {exc}") from exc

        stdout = (proc.stdout or "").strip()
        if not stdout:
            err = (proc.stderr or "").strip() or f"calibre-debug exited with code {proc.returncode}"
            raise KindleDriverError(err)

        # Parse the last non-empty JSON line in case anything leaked to stdout.
        last_line = stdout.splitlines()[-1]
        try:
            payload = json.loads(last_line)
        except json.JSONDecodeError as exc:
            raise KindleDriverError(f"Invalid response from calibre-debug: {stdout[:300]}") from exc

        if not payload.get("ok"):
            raise KindleDriverError(payload.get("error") or "Unknown Calibre device error.")
        return payload

    def health(self) -> dict[str, Any]:
        if self._health_cache is not None:
            return dict(self._health_cache)
        if not self.calibre_debug_path:
            return {
                "ok": False,
                "driver": self.driver_name,
                "calibre_debug": None,
                "calibre_version": None,
                "mtp_ready_2024": False,
                "warning": "Install Calibre 7.20+ on this Mac to enable 2024+ Kindle MTP support.",
            }
        info = self._run_worker("version")
        warning = None
        if not info.get("mtp_ready_2024"):
            warning = (
                f"Calibre {info.get('calibre_version')} detected. "
                "2024+ MTP Kindles (Paperwhite 12th gen, Colorsoft, Scribe) require Calibre 7.20+ "
                "(run `brew install --cask --force calibre`)."
            )
        result = {
            "ok": True,
            "driver": self.driver_name,
            "calibre_debug": self.calibre_debug_path,
            "calibre_version": info.get("calibre_version"),
            "mtp_ready_2024": bool(info.get("mtp_ready_2024")),
            "warning": warning,
        }
        self._health_cache = result
        return dict(result)

    def probe(self, force: bool = False) -> dict[str, Any]:
        # Always check for a mounted USBMS Kindle first (<2ms, zero subprocesses).
        mount = find_usbms_kindle_mount(self.volumes_root)
        if mount is not None:
            return self._refresh_probe_usbms(mount)
        if not force and self._probe_cache_at > 0 and self._probe_cache is not None:
            # If the cached snapshot was USBMS and the volume disappeared, don't stay stale.
            cached_transport = ((self._probe_cache.get("device") or {}).get("transport") or "").lower()
            if cached_transport != "usbms":
                return dict(self._probe_cache)
        return self._refresh_probe_sync()

    def list_books(self, force: bool = False) -> dict[str, Any]:
        # Fast path for mounted USB Mass Storage Kindles (/Volumes/Kindle):
        # scans in ~15ms without spawning calibre-debug or blocking on MTP locks.
        mount = find_usbms_kindle_mount(self.volumes_root)
        if mount is not None:
            now = time.monotonic()
            if (
                not force
                and self._books_cache is not None
                and ((self._books_cache.get("device") or {}).get("transport") == "usbms")
                and (now - self._books_cache_at) < 3.0
            ):
                return dict(self._books_cache)
            probe_res = self._refresh_probe_usbms(mount)
            books = _scan_usbms_kindle_books(mount)
            result = {
                "connected": True,
                "device": probe_res["device"],
                "books": books,
            }
            self._books_cache = result
            self._books_cache_at = time.monotonic()
            return dict(result)

        now = time.monotonic()
        if not force and self._books_cache is not None and (now - self._books_cache_at) < self._books_cache_ttl:
            return dict(self._books_cache)
        res = self._run_worker("books")
        self._probe_cache = {
            "connected": bool(res.get("connected")),
            "device": res.get("device"),
            "calibre_version": (self._health_cache or {}).get("calibre_version"),
            "mtp_ready_2024": (self._health_cache or {}).get("mtp_ready_2024"),
            "warning": res.get("warning"),
        }
        self._probe_cache_at = time.monotonic()
        result = {
            "connected": bool(res.get("connected")),
            "device": res.get("device"),
            "books": res.get("books") or [],
        }
        self._books_cache = result
        self._books_cache_at = self._probe_cache_at
        return dict(result)

    def upload_book(
        self,
        data: bytes,
        filename: str,
        title: str = "",
        authors: list[str] | None = None,
        uuid: str = "",
        cover_bytes: bytes | None = None,
        sidecars: list[tuple[str, bytes]] | None = None,
    ) -> dict[str, Any]:
        safe_name = sanitize_filename(filename)
        with tempfile.TemporaryDirectory(prefix="kindle-upload-") as tmpdir:
            tmp = Path(tmpdir)
            book_path = tmp / safe_name
            book_path.write_bytes(data)
            cover_path = None
            if cover_bytes:
                cover_file = tmp / "cover.jpg"
                cover_file.write_bytes(cover_bytes)
                cover_path = str(cover_file)
            sidecar_paths: list[str] = []
            if sidecars:
                sc_dir = tmp / "sidecars"
                sc_dir.mkdir(exist_ok=True)
                for sc_name, sc_bytes in sidecars:
                    safe_sc = sanitize_filename(sc_name)
                    sc_file = sc_dir / safe_sc
                    sc_file.write_bytes(sc_bytes)
                    sidecar_paths.append(str(sc_file))
            meta_file = tmp / "payload.json"
            meta_file.write_text(
                json.dumps(
                    {
                        "file_path": str(book_path),
                        "filename": safe_name,
                        "title": title,
                        "authors": authors or [],
                        "uuid": uuid,
                        "cover_path": cover_path,
                        "sidecar_paths": sidecar_paths,
                    }
                ),
                encoding="utf-8",
            )
            res = self._run_worker("upload", str(meta_file))
        self._books_cache = None
        self._books_cache_at = 0.0
        return {
            "connected": bool(res.get("connected")),
            "device": res.get("device"),
            "uploaded": res.get("uploaded") or [],
            "sidecars_uploaded": res.get("sidecars_uploaded") or [],
        }

    def download_book(self, device_path: str) -> tuple[str, bytes]:
        safe_dev_path = validate_device_path(device_path)
        filename = sanitize_filename(os.path.basename(safe_dev_path))
        # Fast path for USB Mass Storage Kindles mounted under /Volumes/:
        # read directly in milliseconds instead of spawning calibre-debug.
        if safe_dev_path.startswith("/Volumes/") and os.path.isfile(safe_dev_path):
            resolved = os.path.realpath(safe_dev_path)
            if resolved.startswith("/Volumes/") and os.path.isfile(resolved):
                return filename, Path(resolved).read_bytes()
        with tempfile.TemporaryDirectory(prefix="kindle-download-") as tmpdir:
            dest = Path(tmpdir) / filename
            self._run_worker("download", safe_dev_path, str(dest))
            if not dest.is_file():
                raise KindleDriverError("Downloaded file was not created by Kindle driver.")
            return filename, dest.read_bytes()

    def delete_books(self, paths: list[str]) -> dict[str, Any]:
        cleaned = [validate_device_path(p) for p in paths]
        if not cleaned:
            raise KindleDriverError("No book paths provided.")
        with tempfile.TemporaryDirectory(prefix="kindle-delete-") as tmpdir:
            payload_file = Path(tmpdir) / "delete.json"
            payload_file.write_text(json.dumps({"paths": cleaned}), encoding="utf-8")
            res = self._run_worker("delete", str(payload_file))
        self._books_cache = None
        self._books_cache_at = 0.0
        return {"connected": bool(res.get("connected")), "deleted": res.get("deleted") or cleaned}

    def eject(self) -> dict[str, Any]:
        res = self._run_worker("eject")
        self._probe_cache = None
        self._probe_cache_at = 0.0
        self._books_cache = None
        self._books_cache_at = 0.0
        return {"connected": False, "ejected": bool(res.get("ejected", True))}


class MockKindleDriver(KindleDriver):
    """Directory-backed simulated 2024 Kindle MTP device for testing without hardware."""

    driver_name = "mock-mtp"

    def __init__(self, root_dir: str | Path, device_name: str = "Kindle Paperwhite (2024 Simulated)"):
        self.root = Path(root_dir).resolve()
        self.docs_dir = self.root / "documents"
        self.docs_dir.mkdir(parents=True, exist_ok=True)
        self.meta_file = self.root / "metadata.json"
        self.device_name = device_name
        self._ejected = False
        self._lock = threading.Lock()

    def _load_meta(self) -> dict[str, dict[str, Any]]:
        if not self.meta_file.is_file():
            return {}
        try:
            return json.loads(self.meta_file.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_meta(self, meta: dict[str, dict[str, Any]]) -> None:
        self.meta_file.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    def _summary(self) -> dict[str, Any]:
        usage = shutil.disk_usage(self.root)
        return {
            "name": self.device_name,
            "model": "Kindle Paperwhite 12th Gen (MTP)",
            "serial": "MOCK-KINDLE-2024",
            "transport": "mtp",
            "total_bytes": min(usage.total, 16 * 1024**3),
            "free_bytes": min(usage.free, 14 * 1024**3),
            "supported_formats": ["azw3", "mobi", "kfx", "pdf", "txt"],
            "calibre_version": "mock-8.0",
            "mtp_ready_2024": True,
        }

    def health(self) -> dict[str, Any]:
        return {
            "ok": True,
            "driver": self.driver_name,
            "calibre_debug": None,
            "calibre_version": "mock-8.0",
            "mtp_ready_2024": True,
            "warning": None,
        }

    def probe(self, force: bool = False) -> dict[str, Any]:
        if self._ejected:
            return {"connected": False, "device": None, "calibre_version": "mock-8.0", "mtp_ready_2024": True}
        return {"connected": True, "device": self._summary(), "calibre_version": "mock-8.0", "mtp_ready_2024": True}

    def list_books(self, force: bool = False) -> dict[str, Any]:
        if self._ejected:
            return {"connected": False, "device": None, "books": []}
        with self._lock:
            meta = self._load_meta()
            books = []
            for path in sorted(self.docs_dir.rglob("*")):
                if not path.is_file():
                    continue
                if path.suffix.lower() not in SUPPORTED_EBOOK_EXTS:
                    continue
                rel = path.relative_to(self.root).as_posix()
                info = meta.get(rel, {})
                stat = path.stat()
                books.append(
                    {
                        "path": rel,
                        "lpath": rel,
                        "title": info.get("title") or path.stem,
                        "authors": info.get("authors") or [],
                        "format": path.suffix.lstrip(".").lower(),
                        "size": stat.st_size,
                        "uuid": info.get("uuid") or "",
                        "modified": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                    }
                )
            return {"connected": True, "device": self._summary(), "books": books}

    def upload_book(
        self,
        data: bytes,
        filename: str,
        title: str = "",
        authors: list[str] | None = None,
        uuid: str = "",
        cover_bytes: bytes | None = None,
        sidecars: list[tuple[str, bytes]] | None = None,
    ) -> dict[str, Any]:
        if self._ejected:
            raise KindleDriverError("No Kindle is currently connected.")
        safe_name = sanitize_filename(filename)
        sidecars_uploaded: list[str] = []
        with self._lock:
            dest = self.docs_dir / safe_name
            dest.write_bytes(data)
            if sidecars:
                sdr_dir = dest.with_suffix(".sdr")
                sdr_dir.mkdir(parents=True, exist_ok=True)
                for sc_name, sc_bytes in sidecars:
                    safe_sc = sanitize_filename(sc_name)
                    sc_dest = sdr_dir / safe_sc
                    sc_dest.write_bytes(sc_bytes)
                    sidecars_uploaded.append(sc_dest.relative_to(self.root).as_posix())
            rel = dest.relative_to(self.root).as_posix()
            meta = self._load_meta()
            meta[rel] = {
                "title": title or dest.stem,
                "authors": authors or [],
                "uuid": uuid or "",
                "has_cover": bool(cover_bytes),
                "sidecars": sidecars_uploaded,
            }
            self._save_meta(meta)
        return {
            "connected": True,
            "device": self._summary(),
            "uploaded": [rel],
            "sidecars_uploaded": sidecars_uploaded,
        }

    def download_book(self, device_path: str) -> tuple[str, bytes]:
        if self._ejected:
            raise KindleDriverError("No Kindle is currently connected.")
        safe_rel = validate_device_path(device_path).lstrip("/")
        target = (self.root / safe_rel).resolve()
        if not str(target).startswith(str(self.root) + os.sep) or not target.is_file():
            raise KindleDriverError(f"Book not found on Kindle: {device_path}")
        return target.name, target.read_bytes()

    def delete_books(self, paths: list[str]) -> dict[str, Any]:
        if self._ejected:
            raise KindleDriverError("No Kindle is currently connected.")
        deleted = []
        with self._lock:
            meta = self._load_meta()
            for raw_path in paths:
                safe_rel = validate_device_path(raw_path).lstrip("/")
                target = (self.root / safe_rel).resolve()
                if str(target).startswith(str(self.root) + os.sep) and target.is_file():
                    target.unlink()
                    meta.pop(safe_rel, None)
                    deleted.append(safe_rel)
            self._save_meta(meta)
        return {"connected": True, "deleted": deleted}

    def eject(self) -> dict[str, Any]:
        self._ejected = True
        return {"connected": False, "ejected": True}
