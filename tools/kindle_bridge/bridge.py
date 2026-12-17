# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

"""Lightweight macOS host HTTP bridge for USB/MTP Kindles.

Runs natively on macOS so Dockerized Home Library can detect, browse, send to,
import from, delete from, and eject 2024+ MTP Kindles (and older USB Kindles).
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hmac
import json
import os
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import parse_qs, urlsplit

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from drivers import CalibreDeviceDriver, KindleDriver, KindleDriverError, MockKindleDriver
else:
    from .drivers import CalibreDeviceDriver, KindleDriver, KindleDriverError, MockKindleDriver

MAX_UPLOAD_BYTES = 150 * 1024 * 1024  # 150 MiB


def _json_response(status: int, payload: dict[str, Any]) -> tuple[int, dict[str, str], bytes]:
    body = json.dumps(payload).encode("utf-8")
    return status, {"Content-Type": "application/json; charset=utf-8"}, body


def _is_authorized(headers: Mapping[str, str], token: str) -> bool:
    if not token:
        return True
    lowered = {k.lower(): v for k, v in headers.items()}
    auth = lowered.get("authorization", "")
    candidate = ""
    if auth.startswith("Bearer "):
        candidate = auth[7:].strip()
    elif lowered.get("x-kindle-bridge-token"):
        candidate = lowered.get("x-kindle-bridge-token", "").strip()
    return bool(candidate) and hmac.compare_digest(candidate, token)


def handle_bridge_request(
    driver: KindleDriver,
    method: str,
    raw_path: str,
    headers: Mapping[str, str],
    raw_body: bytes = b"",
    token: str = "",
) -> tuple[int, dict[str, str], bytes]:
    """Pure HTTP request dispatcher for the Kindle bridge (unit-testable without sockets)."""
    if not _is_authorized(headers, token):
        return _json_response(HTTPStatus.UNAUTHORIZED, {"error": "Unauthorized"})

    parsed = urlsplit(raw_path)
    path = parsed.path
    query = parse_qs(parsed.query)
    force_refresh = any(v.lower() in ("1", "true", "yes") for v in query.get("refresh", []))
    verb = method.upper()

    try:
        if verb == "GET":
            if path == "/health":
                return _json_response(HTTPStatus.OK, driver.health())
            if path == "/device":
                return _json_response(HTTPStatus.OK, driver.probe(force=force_refresh) if force_refresh else driver.probe())
            if path == "/device/books":
                return _json_response(
                    HTTPStatus.OK,
                    driver.list_books(force=force_refresh) if force_refresh else driver.list_books(),
                )
            return _json_response(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        if verb == "POST":
            if len(raw_body) > int(MAX_UPLOAD_BYTES * 1.4):
                return _json_response(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Payload too large"})
            try:
                body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
            except (UnicodeDecodeError, json.JSONDecodeError):
                return _json_response(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON body"})
            if not isinstance(body, dict):
                return _json_response(HTTPStatus.BAD_REQUEST, {"error": "JSON body must be an object"})

            if path == "/device/upload":
                filename = str(body.get("filename") or "")
                b64_data = body.get("data_base64")
                if not filename or not isinstance(b64_data, str):
                    return _json_response(
                        HTTPStatus.BAD_REQUEST, {"error": "filename and data_base64 are required"}
                    )
                try:
                    raw_bytes = base64.b64decode(b64_data, validate=True)
                except (binascii.Error, ValueError):
                    return _json_response(HTTPStatus.BAD_REQUEST, {"error": "Invalid base64 book payload"})
                if len(raw_bytes) > MAX_UPLOAD_BYTES:
                    return _json_response(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Book file exceeds limit"})
                cover_bytes = None
                if body.get("cover_base64"):
                    try:
                        cover_bytes = base64.b64decode(str(body["cover_base64"]), validate=True)
                    except (binascii.Error, ValueError):
                        cover_bytes = None
                authors = body.get("authors")
                if isinstance(authors, str):
                    authors = [a.strip() for a in authors.split(",") if a.strip()]
                elif not isinstance(authors, list):
                    authors = []
                parsed_sidecars: list[tuple[str, bytes]] = []
                raw_sidecars = body.get("sidecars")
                if isinstance(raw_sidecars, list):
                    for sc in raw_sidecars[:12]:
                        if not isinstance(sc, dict):
                            continue
                        sc_name = str(sc.get("filename") or "").strip()
                        sc_b64 = sc.get("data_base64")
                        if not sc_name or not isinstance(sc_b64, str):
                            continue
                        try:
                            sc_bytes = base64.b64decode(sc_b64, validate=True)
                        except (binascii.Error, ValueError):
                            continue
                        if len(sc_bytes) <= MAX_UPLOAD_BYTES:
                            parsed_sidecars.append((sc_name, sc_bytes))
                res = driver.upload_book(
                    data=raw_bytes,
                    filename=filename,
                    title=str(body.get("title") or ""),
                    authors=[str(a) for a in authors],
                    uuid=str(body.get("uuid") or ""),
                    cover_bytes=cover_bytes,
                    sidecars=parsed_sidecars or None,
                )
                return _json_response(HTTPStatus.OK, res)

            if path == "/device/download":
                dev_path = str(body.get("path") or "")
                if not dev_path:
                    return _json_response(HTTPStatus.BAD_REQUEST, {"error": "path is required"})
                filename, data = driver.download_book(dev_path)
                return (
                    HTTPStatus.OK,
                    {"Content-Type": "application/octet-stream", "X-Filename": filename},
                    data,
                )

            if path == "/device/delete":
                paths = body.get("paths")
                if not isinstance(paths, list) or not paths:
                    return _json_response(HTTPStatus.BAD_REQUEST, {"error": "paths list is required"})
                res = driver.delete_books([str(p) for p in paths])
                return _json_response(HTTPStatus.OK, res)

            if path == "/device/eject":
                res = driver.eject()
                return _json_response(HTTPStatus.OK, res)

            return _json_response(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        return _json_response(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "Method not allowed"})
    except KindleDriverError as exc:
        return _json_response(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
    except Exception as exc:
        return _json_response(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})


def create_bridge_server(
    driver: KindleDriver,
    host: str = "127.0.0.1",
    port: int = 8084,
    token: str = "",
) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer bound to ``host:port``."""

    class KindleBridgeHandler(BaseHTTPRequestHandler):
        server_version = "HomeLibraryKindleBridge/1.0"

        def log_message(self, format: str, *args: Any) -> None:
            if os.environ.get("KINDLE_BRIDGE_QUIET") == "1":
                return
            super().log_message(format, *args)

        def _dispatch(self, method: str) -> None:
            raw_body = b""
            if method == "POST":
                raw_len = self.headers.get("Content-Length", "0")
                try:
                    length = int(raw_len)
                except ValueError:
                    status, resp_headers, body = _json_response(
                        HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length"}
                    )
                    self._write_response(status, resp_headers, body)
                    return
                if length < 0 or length > int(MAX_UPLOAD_BYTES * 1.4):
                    status, resp_headers, body = _json_response(
                        HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Payload too large"}
                    )
                    self._write_response(status, resp_headers, body)
                    return
                raw_body = self.rfile.read(length) if length else b""

            status, resp_headers, body = handle_bridge_request(
                driver=driver,
                method=method,
                raw_path=self.path,
                headers=self.headers,
                raw_body=raw_body,
                token=token,
            )
            self._write_response(status, resp_headers, body)

        def _write_response(self, status: int, resp_headers: dict[str, str], body: bytes) -> None:
            self.send_response(status)
            for key, value in resp_headers.items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            self._dispatch("GET")

        def do_POST(self) -> None:
            self._dispatch("POST")

    ThreadingHTTPServer.allow_reuse_address = True
    return ThreadingHTTPServer((host, port), KindleBridgeHandler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Home Library Kindle USB/MTP Host Bridge")
    parser.add_argument("--host", default=os.environ.get("KINDLE_BRIDGE_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("KINDLE_BRIDGE_PORT", "8084")))
    parser.add_argument("--token", default=os.environ.get("KINDLE_BRIDGE_TOKEN", ""))
    parser.add_argument("--calibre-debug", default=os.environ.get("CALIBRE_DEBUG_PATH", ""))
    parser.add_argument(
        "--mock-dir",
        default=os.environ.get("KINDLE_BRIDGE_MOCK_DIR", ""),
        help="Simulate a 2024 MTP Kindle using a local folder instead of real USB hardware.",
    )
    args = parser.parse_args(argv)

    if args.mock_dir:
        driver: KindleDriver = MockKindleDriver(args.mock_dir)
    else:
        driver = CalibreDeviceDriver(calibre_debug_path=args.calibre_debug or None)

    health = driver.health()
    print(f"[kindle-bridge] Starting on http://{args.host}:{args.port} (driver={health.get('driver')})")
    if health.get("calibre_version"):
        print(f"[kindle-bridge] Calibre version: {health['calibre_version']}")
    if health.get("warning"):
        print(f"[kindle-bridge] WARNING: {health['warning']}", file=sys.stderr)
    if args.token:
        print("[kindle-bridge] Bearer token authentication enabled.")
    else:
        print("[kindle-bridge] Note: KINDLE_BRIDGE_TOKEN is unset (localhost-only unauthenticated mode).")

    server = create_bridge_server(driver=driver, host=args.host, port=args.port, token=args.token)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[kindle-bridge] Shutting down.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
