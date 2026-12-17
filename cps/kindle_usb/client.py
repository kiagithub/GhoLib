# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

"""HTTP client for the native host Kindle USB/MTP bridge."""

from __future__ import annotations

import base64
import os
from typing import Any

import requests


class KindleBridgeError(RuntimeError):
    """Raised when the Kindle host bridge cannot complete a request."""


class KindleBridgeClient:
    """Talks to the macOS/host Kindle USB bridge over HTTP."""

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        connect_timeout: float = 2.0,
        status_timeout: float = 15.0,
        transfer_timeout: float = 120.0,
    ):
        raw_url = os.environ.get("KINDLE_BRIDGE_URL", "") if base_url is None else base_url
        self.base_url = raw_url.strip().rstrip("/")
        raw_token = os.environ.get("KINDLE_BRIDGE_TOKEN", "") if token is None else token
        self.token = raw_token.strip()
        self.connect_timeout = connect_timeout
        self.status_timeout = status_timeout
        self.transfer_timeout = transfer_timeout

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url)

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> requests.Response:
        if not self.is_configured:
            raise KindleBridgeError("KINDLE_BRIDGE_URL is not configured.")
        url = f"{self.base_url}{path}"
        try:
            read_timeout = timeout or self.status_timeout
            resp = requests.request(
                method,
                url,
                json=json_body,
                headers=self._headers(),
                timeout=(self.connect_timeout, read_timeout),
            )
        except requests.RequestException as exc:
            raise KindleBridgeError(f"Kindle host bridge is unreachable at {self.base_url}: {exc}") from exc

        if resp.status_code == 401:
            raise KindleBridgeError("Kindle host bridge rejected the auth token (check KINDLE_BRIDGE_TOKEN).")
        if resp.status_code >= 400:
            detail = ""
            try:
                detail = resp.json().get("error") or ""
            except Exception:
                detail = resp.text[:200]
            raise KindleBridgeError(detail or f"Kindle host bridge returned HTTP {resp.status_code}.")
        return resp

    def health(self) -> dict[str, Any]:
        if not self.is_configured:
            return {
                "configured": False,
                "reachable": False,
                "ok": False,
                "driver": None,
                "calibre_version": None,
                "mtp_ready_2024": False,
                "warning": None,
                "error": None,
            }
        try:
            data = self._request("GET", "/health", timeout=self.status_timeout).json()
            return {
                "configured": True,
                "reachable": True,
                "ok": bool(data.get("ok")),
                "driver": data.get("driver"),
                "calibre_version": data.get("calibre_version"),
                "mtp_ready_2024": bool(data.get("mtp_ready_2024")),
                "warning": data.get("warning"),
                "error": None,
            }
        except KindleBridgeError as exc:
            return {
                "configured": True,
                "reachable": False,
                "ok": False,
                "driver": None,
                "calibre_version": None,
                "mtp_ready_2024": False,
                "warning": None,
                "error": str(exc),
            }

    def get_device(self, force: bool = False) -> dict[str, Any]:
        if not self.is_configured:
            return {
                "configured": False,
                "bridge_reachable": False,
                "connected": False,
                "device": None,
                "warning": None,
                "error": None,
            }
        try:
            endpoint = "/device?refresh=1" if force else "/device"
            data = self._request("GET", endpoint, timeout=min(self.status_timeout, 5.0 if force else 2.5)).json()
            warning = data.get("warning")
            if not warning and data.get("calibre_version") and data.get("mtp_ready_2024") is False:
                warning = (
                    f"Host Calibre {data['calibre_version']} detected. "
                    "2024+ MTP Kindles require Calibre 7.20+ on your Mac."
                )
            return {
                "configured": True,
                "bridge_reachable": True,
                "connected": bool(data.get("connected")),
                "device": data.get("device"),
                "warning": warning,
                "error": None,
            }
        except KindleBridgeError as exc:
            return {
                "configured": True,
                "bridge_reachable": False,
                "connected": False,
                "device": None,
                "warning": None,
                "error": str(exc),
            }

    def list_books(self, force: bool = False) -> dict[str, Any]:
        if not self.is_configured:
            return {
                "configured": False,
                "bridge_reachable": False,
                "connected": False,
                "device": None,
                "books": [],
                "error": None,
            }
        try:
            endpoint = "/device/books?refresh=1" if force else "/device/books"
            data = self._request("GET", endpoint, timeout=max(self.status_timeout, 30.0)).json()
            return {
                "configured": True,
                "bridge_reachable": True,
                "connected": bool(data.get("connected")),
                "device": data.get("device"),
                "books": data.get("books") or [],
                "error": None,
            }
        except KindleBridgeError as exc:
            return {
                "configured": True,
                "bridge_reachable": False,
                "connected": False,
                "device": None,
                "books": [],
                "error": str(exc),
            }

    def upload_book(
        self,
        *,
        data: bytes,
        filename: str,
        title: str = "",
        authors: list[str] | None = None,
        uuid: str = "",
        cover_bytes: bytes | None = None,
        sidecars: list[tuple[str, bytes]] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "filename": filename,
            "data_base64": base64.b64encode(data).decode("ascii"),
            "title": title,
            "authors": authors or [],
            "uuid": uuid,
        }
        if cover_bytes:
            payload["cover_base64"] = base64.b64encode(cover_bytes).decode("ascii")
        if sidecars:
            payload["sidecars"] = [
                {"filename": sc_name, "data_base64": base64.b64encode(sc_bytes).decode("ascii")}
                for sc_name, sc_bytes in sidecars
                if sc_name and sc_bytes
            ]
        resp = self._request("POST", "/device/upload", json_body=payload, timeout=self.transfer_timeout)
        return resp.json()

    def download_book(self, device_path: str) -> tuple[str, bytes]:
        resp = self._request(
            "POST",
            "/device/download",
            json_body={"path": device_path},
            timeout=self.transfer_timeout,
        )
        filename = resp.headers.get("X-Filename") or os.path.basename(device_path) or "kindle_book.azw3"
        return filename, resp.content

    def delete_books(self, paths: list[str]) -> dict[str, Any]:
        resp = self._request(
            "POST",
            "/device/delete",
            json_body={"paths": paths},
            timeout=self.transfer_timeout,
        )
        return resp.json()

    def eject(self) -> dict[str, Any]:
        resp = self._request("POST", "/device/eject", json_body={}, timeout=15.0)
        return resp.json()
