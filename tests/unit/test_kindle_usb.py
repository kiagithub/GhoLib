# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

import pytest
import requests
from flask import Flask, g

from cps import usermanagement
from cps.kindle_usb import routes as kindle_routes
from cps.kindle_usb.client import KindleBridgeClient
from cps.kindle_usb.service import (
    annotate_library_and_device_books,
    import_kindle_book_to_library,
    send_calibre_book_to_kindle,
)
from tools.kindle_bridge.bridge import handle_bridge_request
from tools.kindle_bridge.drivers import KindleDriverError, MockKindleDriver, validate_device_path


class FakeUser:
    id = 1
    is_authenticated = True
    is_anonymous = False
    locale = "en"
    name = "Test user"
    kindle_mail = ""

    def __init__(self, download=True, upload=True, edit=True, delete=True, admin=False):
        self._download = download
        self._upload = upload
        self._edit = edit
        self._delete = delete
        self._admin = admin

    def role_download(self):
        return self._download

    def role_upload(self):
        return self._upload

    def role_edit(self):
        return self._edit

    def role_delete_books(self):
        return self._delete

    def role_admin(self):
        return self._admin


class _InProcessResponse:
    def __init__(self, status_code: int, headers: dict[str, str], content: bytes):
        self.status_code = status_code
        self.headers = headers
        self.content = content

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.content.decode("utf-8"))


@pytest.fixture
def live_bridge(tmp_path, monkeypatch):
    """Route KindleBridgeClient HTTP requests in-process into handle_bridge_request + MockKindleDriver."""
    mock_dir = tmp_path / "mock-kindle"
    driver = MockKindleDriver(mock_dir)
    token = "test-bridge-secret"
    url = "http://bridge.local:8084"

    def fake_request(method, target_url, json=None, headers=None, timeout=None):
        parsed = urlparse(target_url)
        raw_body = b"" if json is None else json_module.dumps(json).encode("utf-8")
        status, resp_headers, body = handle_bridge_request(
            driver=driver,
            method=method,
            raw_path=parsed.path,
            headers=headers or {},
            raw_body=raw_body,
            token=token,
        )
        return _InProcessResponse(int(status), resp_headers, body)

    json_module = json
    monkeypatch.setattr(requests, "request", fake_request)
    return url, token, driver, mock_dir


@pytest.mark.unit
def test_bridge_auth_and_end_to_end_lifecycle(live_bridge):
    url, token, _driver, _mock_dir = live_bridge

    # Unauthenticated client gets rejected
    bad_client = KindleBridgeClient(base_url=url, token="wrong-token")
    health_bad = bad_client.health()
    assert health_bad["reachable"] is False
    assert "auth token" in (health_bad["error"] or "").lower()

    # Valid client sees connected mock 2024 MTP Kindle
    client = KindleBridgeClient(base_url=url, token=token)
    health = client.health()
    assert health["reachable"] is True
    assert health["ok"] is True
    assert health["mtp_ready_2024"] is True

    dev = client.get_device()
    assert dev["connected"] is True
    assert dev["device"]["transport"] == "mtp"

    # Upload a book
    up = client.upload_book(
        data=b"AZW3-BINARY-DATA",
        filename="Dune.azw3",
        title="Dune",
        authors=["Frank Herbert"],
        uuid="1111-2222",
        cover_bytes=b"\xff\xd8\xffcover",
    )
    assert up["uploaded"] == ["documents/Dune.azw3"]

    # List books on Kindle
    listed = client.list_books()
    assert len(listed["books"]) == 1
    assert listed["books"][0]["title"] == "Dune"
    assert listed["books"][0]["uuid"] == "1111-2222"

    # Download book back
    filename, content = client.download_book("documents/Dune.azw3")
    assert filename == "Dune.azw3"
    assert content == b"AZW3-BINARY-DATA"

    # Delete book
    deleted = client.delete_books(["documents/Dune.azw3"])
    assert deleted["deleted"] == ["documents/Dune.azw3"]
    assert client.list_books()["books"] == []

    # Eject
    ej = client.eject()
    assert ej["ejected"] is True
    assert client.get_device()["connected"] is False


@pytest.mark.unit
def test_validate_device_path_blocks_traversal():
    assert validate_device_path("documents/Book.azw3") == "documents/Book.azw3"
    with pytest.raises(KindleDriverError):
        validate_device_path("../etc/passwd")
    with pytest.raises(KindleDriverError):
        validate_device_path("documents/\x00evil.azw3")


@pytest.mark.unit
def test_annotate_library_and_device_books_matches_uuid_and_title():
    calibre_books = [
        SimpleNamespace(id=10, title="Dune", uuid="uuid-dune", authors=[SimpleNamespace(name="Frank Herbert")]),
        SimpleNamespace(id=20, title="Arrival", uuid="uuid-arrival", authors=[SimpleNamespace(name="Ted Chiang")]),
    ]
    device_books = [
        {"title": "Dune (Kindle)", "authors": [], "uuid": "uuid-dune", "lpath": "documents/Dune.azw3", "size": 2048},
        {"title": "Arrival", "authors": ["Ted Chiang"], "uuid": "", "lpath": "documents/Arrival.azw3", "size": 1024},
        {"title": "Unmatched Book", "authors": ["Someone"], "uuid": "", "lpath": "documents/Other.mobi", "size": 512},
    ]

    annotated, on_device_ids = annotate_library_and_device_books(device_books, calibre_books)
    assert on_device_ids == {10, 20}
    assert annotated[0]["in_library"] is True
    assert annotated[0]["library_book_id"] == 10
    assert annotated[1]["in_library"] is True
    assert annotated[1]["library_book_id"] == 20
    assert annotated[2]["in_library"] is False
    assert annotated[2]["library_book_id"] is None


@pytest.mark.unit
def test_send_and_import_with_conversion(live_bridge, tmp_path, monkeypatch):
    url, token, _driver, _mock_dir = live_bridge
    client = KindleBridgeClient(base_url=url, token=token)

    # Create a fake Calibre library book with an EPUB + cover.jpg
    lib_root = tmp_path / "calibre-library"
    book_dir = lib_root / "Frank Herbert" / "Dune (1)"
    book_dir.mkdir(parents=True)
    (book_dir / "Dune - Frank Herbert.epub").write_bytes(b"EPUB-CONTENT")
    (book_dir / "cover.jpg").write_bytes(b"\xff\xd8\xffJPEG")

    book = SimpleNamespace(
        id=1,
        title="Dune",
        uuid="uuid-dune-1",
        path="Frank Herbert/Dune (1)",
        has_cover=True,
        authors=[SimpleNamespace(name="Frank Herbert")],
        data=[SimpleNamespace(format="EPUB", name="Dune - Frank Herbert")],
    )

    seen_convert_kwargs = {}

    def fake_convert(
        source_path,
        target_format,
        dest_dir,
        converter_path=None,
        timeout=180,
        cover_path=None,
        title=None,
        authors=None,
    ):
        seen_convert_kwargs.update({"cover_path": cover_path, "title": title, "authors": authors})
        out = Path(dest_dir) / f"{source_path.stem}.{target_format}"
        out.write_bytes(f"CONVERTED:{target_format}:".encode() + source_path.read_bytes())
        return out

    monkeypatch.setattr("cps.kindle_usb.service.convert_ebook_file", fake_convert)

    sent = send_calibre_book_to_kindle(book, target_format="azw3", client=client, library_root=lib_root)
    assert sent["converted"] is True
    assert sent["format"] == "AZW3"
    assert sent["filename"].endswith(".azw3")
    assert seen_convert_kwargs["cover_path"] == book_dir / "cover.jpg"
    assert seen_convert_kwargs["title"] == "Dune"
    assert seen_convert_kwargs["authors"] == ["Frank Herbert"]

    # Verify it landed on the mock Kindle
    listed = client.list_books()
    assert len(listed["books"]) == 1
    lpath = listed["books"][0]["lpath"]

    # Import back from Kindle and convert to EPUB into an ingest folder (fallback when calibredb absent)
    monkeypatch.setattr("cps.kindle_usb.service.resolve_calibre_binary", lambda name, explicit=None: None)
    ingest_dir = tmp_path / "ingest"
    imported = import_kindle_book_to_library(lpath, convert_to="epub", client=client, ingest_dir=ingest_dir)
    assert imported["converted"] is True
    assert imported["format"] == "EPUB"
    ingested_file = Path(imported["ingest_path"])
    assert ingested_file.is_file()
    assert ingested_file.read_bytes().startswith(b"CONVERTED:epub:CONVERTED:azw3:")


@pytest.mark.unit
def test_import_kindle_kfx_adds_file_metadata_and_cover_to_calibre(live_bridge, tmp_path, monkeypatch):
    import subprocess

    url, token, _driver, _mock_dir = live_bridge
    client = KindleBridgeClient(base_url=url, token=token)
    client.upload_book(
        data=b"KFX-RAW-BYTES",
        filename="Five Decembers_B08THH7R49.kfx",
        title="Five Decembers",
        authors=["James Kestrel"],
    )

    lib_dir = tmp_path / "calibre-library"
    lib_dir.mkdir()
    fake_bin = tmp_path / "calibredb"
    fake_bin.write_text("#!/bin/sh\n")

    calls = []

    def fake_run(cmd, capture_output=True, text=True, timeout=None, check=False, env=None, **_kwargs):
        calls.append(cmd)
        if "add" in cmd:
            return SimpleNamespace(returncode=0, stdout="Added book ids: 7\n", stderr="")
        if "set_metadata" in cmd:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(returncode=1, stdout="", stderr="unexpected")

    def fake_fetch(*, title, authors=None, asin="", dest_dir, fetcher_path=None, timeout=8):
        opf = Path(dest_dir) / "fetched_metadata.opf"
        cov = Path(dest_dir) / "fetched_cover.jpg"
        opf.write_text("<package/>")
        cov.write_bytes(b"\xff\xd8\xffCOVER")
        return opf, cov, "Five Decembers"

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr("cps.kindle_usb.service.fetch_online_metadata_and_cover", fake_fetch)

    result = import_kindle_book_to_library(
        "documents/Five Decembers_B08THH7R49.kfx",
        title="Five Decembers",
        authors=["James Kestrel"],
        client=client,
        library_root=lib_dir,
        calibredb_path=str(fake_bin),
    )

    assert result["mode"] == "calibre"
    assert result["book_id"] == 7
    assert result["format"] == "KFX"
    assert result["asin"] == "B08THH7R49"
    assert result["metadata_enriched"] is True
    assert result["has_cover"] is True
    assert any("add" in c and "--identifier" in c and "amazon:B08THH7R49" in c for c in calls)
    # OPF metadata and cover are applied in a single calibredb set_metadata call
    assert any(
        "set_metadata" in c
        and "7" in c
        and any("fetched_metadata.opf" in arg for arg in c)
        and "--field" in c
        and any(arg.startswith("cover:") for arg in c)
        for c in calls
    )


@pytest.mark.unit
def test_search_core_title_and_opf_generation():
    from cps.kindle_usb.service import build_opf_from_record, normalize_pubdate, search_core_title

    assert search_core_title(
        "The Name of the Rose: The Beloved Internationally Bestselling Medieval Mystery"
    ) == "The Name of the Rose"
    assert search_core_title(
        "Founding Brothers_ The Revolutionary Generation (Pulitzer Prize Winner)_B000FBJF32"
    ) == "Founding Brothers"
    assert search_core_title(
        "Founding Brothers  The Revolutionary Generation (Pulitzer Prize Winner) B000FBJF32"
    ) == "Founding Brothers"
    assert normalize_pubdate("1996") == "1996-01-01"
    assert normalize_pubdate("1996-5") == "1996-05-01"
    assert normalize_pubdate("1983-06-01") == "1983-06-01"

    # Verify ASIN + core-title matching keeps Kindle & Calibre synced even after title cleanup
    calibre_books = [
        SimpleNamespace(
            id=7,
            title="Skunk Works",
            uuid="",
            authors=[SimpleNamespace(name="Ben R. Rich")],
            identifiers=[SimpleNamespace(type="amazon", val="B00A2DIW3C")],
        ),
    ]
    device_books = [
        {
            "path": "/Volumes/Kindle/documents/Skunk Works_ A Personal Memoir_B00A2DIW3C.kfx",
            "title": "Skunk Works: A Personal Memoir of My Years at Lockheed",
            "authors": ["Ben R. Rich"],
            "uuid": "",
            "size": 356978,
        }
    ]
    annotated, on_dev = annotate_library_and_device_books(device_books, calibre_books)
    assert on_dev == {7}
    assert annotated[0]["in_library"] is True
    assert annotated[0]["library_book_id"] == 7

    rec = SimpleNamespace(
        title="The Name of the Rose",
        authors=["Umberto Eco"],
        description="A historical murder mystery set in an Italian monastery.",
        publisher="Harcourt",
        publishedDate="1983-06-01",
        tags=["Historical Fiction", "Mystery"],
        languages=["en"],
        identifiers={"isbn": "9780151446476"},
    )
    opf = build_opf_from_record(rec, fallback_title="The Name of the Rose", fallback_authors=[], asin="B000FC1K9M")
    assert "<dc:title>The Name of the Rose</dc:title>" in opf
    assert "<dc:date>1983-06-01</dc:date>" in opf
    assert "<dc:publisher>Harcourt</dc:publisher>" in opf
    assert "<dc:subject>Historical Fiction</dc:subject>" in opf
    assert "<dc:subject>Mystery</dc:subject>" in opf
    assert 'opf:scheme="amazon">B000FC1K9M</dc:identifier>' in opf


@pytest.mark.unit
def test_kindle_routes_status_actions_and_permissions(live_bridge, tmp_path, monkeypatch):
    url, token, _driver, _mock_dir = live_bridge
    monkeypatch.setenv("KINDLE_BRIDGE_URL", url)
    monkeypatch.setenv("KINDLE_BRIDGE_TOKEN", token)
    monkeypatch.setenv("CWA_INGEST_DIR", str(tmp_path / "ingest"))

    app = Flask("cps")
    app.config.update(SECRET_KEY="test", TESTING=True)
    app.register_blueprint(kindle_routes.kindle_usb)
    user = FakeUser()
    app.config["TEST_USER"] = user

    @app.before_request
    def authenticate():
        g.flask_httpauth_user = app.config["TEST_USER"]

    monkeypatch.setattr(usermanagement.config, "config_allow_reverse_proxy_header_login", False, raising=False)
    monkeypatch.setattr(usermanagement.config, "config_anonbrowse", 0, raising=False)

    client_http = app.test_client()

    # Status endpoint reports connected Kindle
    resp = client_http.get("/kindle/api/status")
    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload["connected"] is True
    assert payload["device"]["transport"] == "mtp"

    # Upload a book via bridge so we can test /kindle/import and /kindle/delete routes
    monkeypatch.setattr("cps.kindle_usb.service.resolve_calibre_binary", lambda name, explicit=None: None)
    bridge_client = KindleBridgeClient(base_url=url, token=token)
    bridge_client.upload_book(data=b"KINDLE-BOOK", filename="Sample.azw3", title="Sample")

    # Import route drops into ingest
    imp_resp = client_http.post(
        "/kindle/import",
        json={"path": "documents/Sample.azw3", "convert_to": "original"},
        headers={"Accept": "application/json"},
    )
    assert imp_resp.status_code == 200
    assert imp_resp.get_json()["ok"] is True
    assert (tmp_path / "ingest" / "Sample.azw3").is_file()

    # Delete route removes from Kindle
    del_resp = client_http.post(
        "/kindle/delete",
        json={"path": "documents/Sample.azw3"},
        headers={"Accept": "application/json"},
    )
    assert del_resp.status_code == 200
    assert del_resp.get_json()["ok"] is True

    # Read-only user gets 403 on write endpoints
    app.config["TEST_USER"] = FakeUser(download=False, upload=False, edit=False, delete=False, admin=False)
    assert client_http.post("/kindle/import", json={"path": "documents/Sample.azw3"}).status_code == 403
    assert client_http.post("/kindle/delete", json={"path": "documents/Sample.azw3"}).status_code == 403
    assert client_http.post("/kindle/eject").status_code == 403


@pytest.mark.unit
def test_kfx_import_catalogs_as_personal_kindle_book(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from cps import ub
    from cps.external_books.models import ExternalBook
    from cps.kindle_usb.service import catalog_kindle_book_as_external, extract_asin_from_filename

    assert extract_asin_from_filename("/Volumes/Kindle/documents/Five Decembers_B08THH7R49.kfx") == "B08THH7R49"

    engine = create_engine(
        "sqlite+pysqlite:///:memory:", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    ub.Base.metadata.create_all(engine)
    sess = sessionmaker(bind=engine)()
    monkeypatch.setattr(ub, "session", sess)

    try:
        res1 = catalog_kindle_book_as_external(
            device_path="/Volumes/Kindle/documents/Five Decembers_B08THH7R49.kfx",
            title="Five Decembers",
            authors=["James Kestrel"],
            session=sess,
        )
        assert res1["created"] is True
        assert res1["asin"] == "B08THH7R49"

        # Second import of same ASIN reuses existing record instead of duplicating
        res2 = catalog_kindle_book_as_external(
            device_path="/Volumes/Kindle/documents/Five Decembers_B08THH7R49.kfx",
            title="Five Decembers",
            authors=["James Kestrel"],
            session=sess,
        )
        assert res2["created"] is False
        assert res2["external_book_id"] == res1["external_book_id"]

        ext_books = sess.query(ExternalBook).all()
        assert len(ext_books) == 1
        assert ext_books[0].media_type == "kindle"

        annotated, _ = annotate_library_and_device_books(
            [{"path": "/Volumes/Kindle/documents/Five Decembers_B08THH7R49.kfx", "title": "Five Decembers", "format": "kfx", "size": 620039}],
            [],
            external_books=ext_books,
        )
        assert annotated[0]["in_library"] is True
        assert annotated[0]["library_source"] == "personal"
        assert annotated[0]["is_kfx"] is True
    finally:
        sess.close()
        engine.dispose()


@pytest.mark.unit
def test_usbms_kindle_fast_path_scans_without_calibre_debug(tmp_path):
    from tools.kindle_bridge.drivers import CalibreDeviceDriver, find_usbms_kindle_mount

    volumes = tmp_path / "Volumes"
    kindle = volumes / "Kindle"
    (kindle / "system").mkdir(parents=True)
    docs = kindle / "documents" / "Downloads" / "Items01"
    docs.mkdir(parents=True)
    (docs / "Shadow & Claw_B008S0E77Q.kfx").write_bytes(b"kfx-data")
    # Hidden AppleDouble file and .sdr sidecar must be ignored
    (docs / "._Shadow & Claw_B008S0E77Q.kfx").write_bytes(b"appledouble")
    sdr = docs / "Shadow & Claw_B008S0E77Q.sdr"
    sdr.mkdir()
    (sdr / "note.txt").write_text("sidecar", encoding="utf-8")

    (kindle / "driveinfo.calibre").write_text(
        json.dumps({"device_name": "Amazon Kindle", "device_store_uuid": "uuid-123", "calibre_version": "9.19.0"}),
        encoding="utf-8",
    )
    (kindle / "metadata.calibre").write_text(
        json.dumps(
            [
                {
                    "lpath": "documents/Downloads/Items01/Shadow & Claw_B008S0E77Q.kfx",
                    "title": "Shadow & Claw",
                    "authors": ["Gene Wolfe"],
                    "uuid": "book-uuid-1",
                }
            ]
        ),
        encoding="utf-8",
    )

    assert find_usbms_kindle_mount(volumes) == kindle

    # Even with no calibre-debug binary, USBMS fast path probes & lists books immediately
    driver = CalibreDeviceDriver(calibre_debug_path="/nonexistent/calibre-debug", background_poll=False, volumes_root=volumes)
    driver.calibre_debug_path = None

    probe_res = driver.probe()
    assert probe_res["connected"] is True
    assert probe_res["device"]["transport"] == "usbms"
    assert probe_res["device"]["name"] == "Amazon Kindle"

    books_res = driver.list_books(force=True)
    assert books_res["connected"] is True
    assert len(books_res["books"]) == 1
    book = books_res["books"][0]
    assert book["title"] == "Shadow & Claw"
    assert book["authors"] == ["Gene Wolfe"]
    assert book["format"] == "kfx"
    assert book["uuid"] == "book-uuid-1"

    # Also verify ?refresh=1 query param routes cleanly through handle_bridge_request
    status, _headers, body = handle_bridge_request(
        driver=driver,
        method="GET",
        raw_path="/device/books?refresh=1",
        headers={},
    )
    assert int(status) == 200
    payload = json.loads(body.decode("utf-8"))
    assert payload["connected"] is True
    assert len(payload["books"]) == 1


@pytest.mark.unit
def test_run_calibredb_serializes_strips_pythonpath_and_retries_transient_crash(monkeypatch):
    import subprocess
    from cps.kindle_usb import service as kindle_service

    monkeypatch.setenv("PYTHONPATH", "/app/gholib:/app/gholib/scripts")
    calls = []

    def fake_run(cmd, capture_output=True, text=True, timeout=None, check=False, env=None):
        calls.append({"cmd": cmd, "env": dict(env or {})})
        if len(calls) == 1:
            return subprocess.CompletedProcess(
                cmd, returncode=-6, stdout="", stderr="munmap_chunk(): invalid pointer\n"
            )
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="Added book ids: 42\n", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(kindle_service.time, "sleep", lambda _s: None)

    proc = kindle_service.run_calibredb(["/usr/bin/calibredb", "add", "/tmp/a.kfx"], retries=1)
    assert proc.returncode == 0
    assert len(calls) == 2
    assert "PYTHONPATH" not in calls[0]["env"]
    assert calls[0]["env"].get("QT_QPA_PLATFORM") == "offscreen"
    assert calls[0]["env"].get("CALIBRE_CONFIG_DIR")

    # If calibredb add already emitted an Added book id before crashing on exit, do NOT retry (no duplicate!)
    calls.clear()

    def fake_run_post_commit_crash(cmd, capture_output=True, text=True, timeout=None, check=False, env=None):
        calls.append(cmd)
        return subprocess.CompletedProcess(
            cmd, returncode=-6, stdout="Added book ids: 99\n", stderr="munmap_chunk(): invalid pointer\n"
        )

    monkeypatch.setattr(subprocess, "run", fake_run_post_commit_crash)
    proc2 = kindle_service.run_calibredb(["/usr/bin/calibredb", "add", "/tmp/b.kfx"], retries=1)
    assert len(calls) == 1
    assert kindle_service._parse_calibredb_added_id(proc2.stdout + "\n" + proc2.stderr) == 99


@pytest.mark.unit
def test_convert_ebook_file_embeds_cover_and_worker_builds_thumbnail(tmp_path, monkeypatch):
    import subprocess
    from cps.kindle_usb.service import convert_ebook_file
    from tools.kindle_bridge.calibre_mtp_worker import _build_kindle_thumbnail

    src = tmp_path / "book.epub"
    src.write_bytes(b"EPUB")
    cov = tmp_path / "cover.jpg"
    cov.write_bytes(b"\xff\xd8\xffJPEG")
    fake_conv = tmp_path / "ebook-convert"
    fake_conv.write_text("#!/bin/sh\n")

    captured = []

    def fake_run(cmd, capture_output=True, text=True, timeout=None, check=False, env=None):
        captured.append(cmd)
        Path(cmd[2]).write_bytes(b"AZW3-WITH-COVER")
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    out = convert_ebook_file(
        src,
        "azw3",
        tmp_path,
        converter_path=str(fake_conv),
        cover_path=cov,
        title="The Prince",
        authors=["Niccolo Machiavelli"],
    )
    assert out.is_file()
    cmd = captured[0]
    assert "--cover" in cmd and str(cov) in cmd
    assert "--title" in cmd and "The Prince" in cmd
    assert "--authors" in cmd and "Niccolo Machiavelli" in cmd

    # Fallback thumbnail tuple preserves cover bytes even outside Calibre's Python runtime
    w, h, data = _build_kindle_thumbnail(b"\xff\xd8\xffJPEG", SimpleNamespace(THUMBNAIL_HEIGHT=500))
    assert isinstance(w, int) and isinstance(h, int)
    assert data == b"\xff\xd8\xffJPEG"


@pytest.mark.unit
def test_worddumb_sidecar_generation_and_kindle_sdr_upload(live_bridge, tmp_path, monkeypatch):
    import subprocess
    from cps.kindle_usb.service import (
        find_worddumb_sidecars,
        generate_worddumb_for_book,
        get_book_worddumb_status,
    )

    url, token, _driver, mock_dir = live_bridge
    client = KindleBridgeClient(base_url=url, token=token)

    lib_root = tmp_path / "calibre-library"
    book_dir = lib_root / "Niccolo Machiavelli" / "The Prince (27)"
    book_dir.mkdir(parents=True)
    (book_dir / "The Prince.azw3").write_bytes(b"AZW3-DATA")
    (book_dir / "cover.jpg").write_bytes(b"\xff\xd8\xffJPEG")

    book = SimpleNamespace(
        id=27,
        title="The Prince",
        uuid="uuid-prince-27",
        path="Niccolo Machiavelli/The Prince (27)",
        has_cover=True,
        authors=[SimpleNamespace(name="Niccolo Machiavelli")],
        data=[SimpleNamespace(format="AZW3", name="The Prince")],
    )

    fake_debug = tmp_path / "calibre-debug"
    fake_debug.write_text("#!/bin/sh\n")

    def fake_run(cmd, capture_output=True, text=True, timeout=None, check=False, env=None):
        assert "-r" in cmd and "WordDumb" in cmd
        assert "-w" in cmd and "-x" in cmd
        (book_dir / "LanguageLayer.en.B00TEST123.kll").write_bytes(b"KLL-DATA")
        (book_dir / "XRAY.entities.B00TEST123.asc").write_bytes(b"XRAY-DATA")
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="Done\n", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    gen = generate_worddumb_for_book(book, library_root=lib_root, calibre_debug_path=str(fake_debug))
    assert gen["has_word_wise"] is True
    assert gen["has_x_ray"] is True
    assert len(find_worddumb_sidecars(book_dir)) == 2

    status = get_book_worddumb_status(book, library_root=lib_root)
    assert status["has_word_wise"] is True
    assert status["has_x_ray"] is True

    # Sending the book via USB automatically uploads the .kll and .asc into the Kindle .sdr folder!
    sent = send_calibre_book_to_kindle(book, target_format="azw3", client=client, library_root=lib_root)
    assert len(sent["sidecars_uploaded"]) == 2
    sdr_dir = mock_dir / "documents" / "The Prince - Niccolo Machiavelli.sdr"
    assert (sdr_dir / "LanguageLayer.en.B00TEST123.kll").read_bytes() == b"KLL-DATA"
    assert (sdr_dir / "XRAY.entities.B00TEST123.asc").read_bytes() == b"XRAY-DATA"


@pytest.mark.unit
def test_optimize_word_wise_kll_prunes_common_words_and_promotes_literary_words(tmp_path):
    import sqlite3
    from cps.kindle_usb.service import optimize_word_wise_kll, score_word_wise_lemma

    # Fake Zipf map matching real wordfreq scores
    zipf_scores = {
        "abnormal": 3.71,
        "hostile": 4.07,
        "more": 6.5,
        "than": 6.2,
        "feign": 2.58,
        "levity": 2.60,
        "supercilious": 1.94,
        "incredulous": 2.81,
        "contiguous": 3.17,
    }
    fake_zipf = lambda w, _lang="en": zipf_scores.get(w.lower(), 4.5)

    assert score_word_wise_lemma("abnormal", zipf_fn=fake_zipf) is None
    assert score_word_wise_lemma("more than", zipf_fn=fake_zipf) is None
    assert score_word_wise_lemma("supercilious", zipf_fn=fake_zipf) == 1
    assert score_word_wise_lemma("feign", zipf_fn=fake_zipf) == 2
    assert score_word_wise_lemma("levity", zipf_fn=fake_zipf) == 2
    assert score_word_wise_lemma("incredulous", zipf_fn=fake_zipf) == 3
    assert score_word_wise_lemma("contiguous", zipf_fn=fake_zipf) == 4

    kdb_path = tmp_path / "kindle_en_en_v1.db"
    kdb = sqlite3.connect(str(kdb_path))
    kdb.execute("CREATE TABLE senses (id INTEGER PRIMARY KEY, lemma TEXT)")
    kdb.executemany(
        "INSERT INTO senses VALUES (?, ?)",
        [
            (1, "abnormal"),
            (2, "hostile"),
            (3, "more than"),
            (4, "feign"),
            (5, "levity"),
            (6, "supercilious"),
            (7, "incredulous"),
        ],
    )
    kdb.commit()
    kdb.close()

    kll_path = tmp_path / "LanguageLayer.en.TEST.kll"
    ll = sqlite3.connect(str(kll_path))
    ll.execute("CREATE TABLE glosses (start INTEGER PRIMARY KEY, end INTEGER, difficulty INTEGER, sense_id INTEGER, low_confidence BOOLEAN)")
    ll.executemany(
        "INSERT INTO glosses VALUES (?, ?, ?, ?, 0)",
        [
            (100, None, 4, 1),  # abnormal -> should be pruned
            (200, None, 5, 2),  # hostile -> should be pruned
            (300, 309, 5, 3),   # more than -> should be pruned
            (400, None, 4, 4),  # feign -> promoted to 2
            (500, None, 4, 5),  # levity -> promoted to 2
            (600, None, 4, 6),  # supercilious -> promoted to 1
            (700, None, 5, 7),  # incredulous -> promoted to 3
        ],
    )
    ll.commit()
    ll.close()

    res = optimize_word_wise_kll(kll_path, kindle_db_path=kdb_path, zipf_fn=fake_zipf)
    assert res["optimized"] is True
    assert res["total_before"] == 7
    assert res["pruned"] == 3
    assert res["kept"] == 4

    ll = sqlite3.connect(str(kll_path))
    remaining = dict(ll.execute("SELECT sense_id, difficulty FROM glosses").fetchall())
    ll.close()
    assert remaining == {4: 2, 5: 2, 6: 1, 7: 3}





