# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

import time

import pytest
from PIL import Image

from cps.spa.jobs import AsyncJobQueue
from cps.spa.thumbnails import get_or_build_webp_thumbnail


@pytest.mark.unit
def test_async_job_queue_runs_and_records_completion():
    queue = AsyncJobQueue(max_workers=1)
    job = queue.submit(
        kind="import",
        title="Dune",
        fn=lambda: {"book_id": 42, "message": "Imported Dune"},
    )
    assert job["kind"] == "import"
    assert job["title"] == "Dune"

    deadline = time.monotonic() + 3.0
    final = None
    while time.monotonic() < deadline:
        final = queue.get_job(job["id"])
        if final and final["status"] in ("done", "error"):
            break
        time.sleep(0.02)

    assert final is not None
    assert final["status"] == "done"
    assert final["result"]["book_id"] == 42
    assert final["message"] == "Imported Dune"


@pytest.mark.unit
def test_webp_thumbnail_cache_creates_and_reuses_webp(tmp_path, monkeypatch):
    from cps import ub

    monkeypatch.setattr(ub, "app_DB_path", str(tmp_path / "app.db"))
    src = tmp_path / "cover.jpg"
    img = Image.new("RGB", (600, 900), color=(30, 80, 140))
    img.save(src, format="JPEG")

    first = get_or_build_webp_thumbnail(src)
    assert first is not None
    data1, mime1 = first
    assert mime1 == "image/webp"
    assert data1[:4] == b"RIFF" and data1[8:12] == b"WEBP"

    # Second call hits cached file
    second = get_or_build_webp_thumbnail(src)
    assert second == first


@pytest.mark.unit
def test_sanitize_description_html_strips_xss():
    from cps.spa.routes import sanitize_description_html

    dirty = '<p>Great book!</p><script>alert(1)</script><img src=x onerror=alert(2)><a href="javascript:evil()">click</a><a href="https://example.com">safe</a>'
    cleaned = sanitize_description_html(dirty)
    assert "<script>" not in cleaned
    assert "onerror" not in cleaned
    assert "javascript:" not in cleaned
    assert "<p>Great book!</p>" in cleaned
    assert 'href="https://example.com"' in cleaned


@pytest.mark.unit
def test_edition_grouping_books_and_movies():
    from cps.spa.service import group_book_editions, group_movie_editions

    books = [
        {"id": 1, "source": "calibre", "media_type": "ebook", "title": "Dune", "authors": ["Frank Herbert"], "formats": ["EPUB"], "has_cover": True, "on_kindle": False, "rating": 4.5, "location": ""},
        {"id": 2, "source": "personal", "media_type": "physical", "title": "Dune: Deluxe Edition", "authors": ["Frank Herbert"], "formats": ["Physical"], "has_cover": False, "on_kindle": False, "rating": None, "location": "Shelf A"},
        {"id": 3, "source": "personal", "media_type": "kindle", "title": "Dune", "authors": ["Frank Herbert"], "formats": ["Kindle"], "has_cover": False, "on_kindle": True, "rating": None, "location": ""},
    ]
    grouped = group_book_editions(books)
    assert len(grouped) == 1
    assert grouped[0]["edition_count"] == 3
    assert grouped[0]["formats"] == ["EPUB", "Physical", "Kindle"]
    assert grouped[0]["on_kindle"] is True

    movies = [
        {"id": 1, "title": "Arrival", "release_year": "2016", "media_format": "Blu-ray", "has_poster": True, "location": "Rack 1"},
        {"id": 2, "title": "Arrival", "release_year": "2016", "media_format": "4K UHD", "has_poster": True, "location": "Rack 2"},
    ]
    m_grouped = group_movie_editions(movies)
    assert len(m_grouped) == 1
    assert m_grouped[0]["edition_count"] == 2
    assert set(m_grouped[0]["all_formats"]) == {"Blu-ray", "4K UHD"}


@pytest.mark.unit
def test_companion_deep_links_for_movies_and_books(monkeypatch):
    from cps.spa.service import companion_deep_links

    monkeypatch.setenv("PLEX_URL", "http://plex.local:32400")
    monkeypatch.setenv("JELLYFIN_URL", "https://jelly.example.com")
    monkeypatch.setenv("AUDIOBOOKSHELF_URL", "http://abs.local:13378")

    movie_links = companion_deep_links(title="Dune Part Two", kind="movie")
    assert [l["name"] for l in movie_links] == ["Plex", "Jellyfin"]
    assert "Dune%20Part%20Two" in movie_links[0]["url"]

    book_links = companion_deep_links(title="Project Hail Mary", kind="book")
    assert [l["name"] for l in book_links] == ["Audiobookshelf"]
    assert "Project%20Hail%20Mary" in book_links[0]["url"]


@pytest.mark.unit
def test_media_status_model_roundtrip():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from cps import ub
    from cps.spa.models import MediaStatus

    engine = create_engine(
        "sqlite+pysqlite:///:memory:", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    ub.Base.metadata.create_all(engine)
    sess = sessionmaker(bind=engine)()
    try:
        rec = MediaStatus(media_kind="calibre", item_id=10, status="reading", progress_pct=45)
        sess.add(rec)
        sess.commit()
        fetched = sess.query(MediaStatus).filter_by(media_kind="calibre", item_id=10).first()
        assert fetched is not None
        assert fetched.to_dict()["status"] == "reading"
        assert fetched.to_dict()["progress_pct"] == 45
    finally:
        sess.close()
        engine.dispose()


def test_kindle_metadata_prioritization_and_candidate_opf(tmp_path):
    from types import SimpleNamespace
    from cps.kindle_usb.service import (
        _score_metadata_record,
        build_opf_and_cover_from_candidate,
    )

    amazon_first = SimpleNamespace(
        title="Founding Brothers",
        authors=["Joseph J. Ellis"],
        source=SimpleNamespace(id="amazon", description="Amazon Books"),
        identifiers={"amazon": "B000FBJF32"},
        cover="https://example.com/amazon.jpg",
        publishedDate="",
        tags=[],
        description="Pulitzer Prize winner.",
        publisher="",
        url="https://www.amazon.com/dp/B000FBJF32",
    )
    google_match = SimpleNamespace(
        title="Founding Brothers",
        authors=["Joseph J. Ellis"],
        source=SimpleNamespace(id="google", description="Google Books"),
        identifiers={"isbn": "9780375705243"},
        cover="https://example.com/google.jpg",
        publishedDate="2002-02-05",
        tags=["History"],
        description="Pulitzer Prize winner.",
        publisher="Vintage",
        url="https://books.google.com/books?id=123",
    )

    s_amazon = _score_metadata_record(amazon_first, "Founding Brothers", ["Joseph J. Ellis"], provider_rank=0)
    s_google = _score_metadata_record(google_match, "Founding Brothers", ["Joseph J. Ellis"], provider_rank=0)
    assert s_amazon > s_google

    s_amazon_asin = _score_metadata_record(
        amazon_first, "Founding Brothers", ["Joseph J. Ellis"], asin="B000FBJF32", provider_rank=0
    )
    assert s_amazon_asin > s_amazon + 100

    opf_path, cover_path, resolved_title = build_opf_and_cover_from_candidate(
        {
            "title": "Founding Brothers (Vintage Edition)",
            "authors": ["Joseph J. Ellis"],
            "publisher": "Vintage",
            "publishedDate": "2002-02-05",
            "description": "A vivid portrait of the founding generation.",
            "tags": ["History", "Biography"],
            "identifiers": {"amazon": "B000FBJF32"},
            "cover": "",
        },
        fallback_title="Founding Brothers",
        fallback_authors=["Joseph J. Ellis"],
        asin="B000FBJF32",
        dest_dir=tmp_path,
    )
    assert opf_path.is_file()
    assert cover_path is None
    assert resolved_title == "Founding Brothers (Vintage Edition)"
    opf_text = opf_path.read_text(encoding="utf-8")
    assert "Founding Brothers (Vintage Edition)" in opf_text
    assert "B000FBJF32" in opf_text


def test_unrelated_book_title_is_rejected_for_house_of_government():
    from types import SimpleNamespace
    from cps.kindle_usb.service import (
        _score_metadata_record,
        _short_meaningful_query,
        _title_similarity,
    )

    want = "The House of Government A Saga of the Russian Revolution"
    assert _short_meaningful_query(want) == "The House of Government A Saga"

    unrelated_mao = SimpleNamespace(
        title="Mao",
        authors=["Jung Chang"],
        source=SimpleNamespace(id="amazon", description="Amazon Books"),
        identifiers={"amazon": "B999999999"},
        cover="https://example.com/mao.jpg",
        publishedDate="2005-01-01",
        tags=["History"],
        description="Biography of Mao.",
        publisher="Knopf",
        url="https://www.amazon.com/dp/B999999999",
    )
    real_match = SimpleNamespace(
        title="The House of Government: A Saga of the Russian Revolution",
        authors=["Yuri Slezkine"],
        source=SimpleNamespace(id="google", description="Google Books"),
        identifiers={"isbn": "9780691176949"},
        cover="https://example.com/house.jpg",
        publishedDate="2017-08-07",
        tags=["History"],
        description="A saga of the Russian Revolution.",
        publisher="Princeton University Press",
        url="https://books.google.com/books?id=house",
    )

    assert _title_similarity(want, "Mao") == 0.0
    assert _score_metadata_record(unrelated_mao, want, ["Yuri Slezkine"], provider_rank=0) < 0
    assert _score_metadata_record(real_match, want, ["Yuri Slezkine"], provider_rank=0) > 60


def test_cover_proxy_allowlist_blocks_ssrf():
    from cps.spa.routes import _is_allowed_cover_url

    assert _is_allowed_cover_url("https://m.media-amazon.com/images/I/51abc.jpg")
    assert _is_allowed_cover_url("http://books.google.com/books/content?id=123")
    assert _is_allowed_cover_url("https://covers.openlibrary.org/b/isbn/9780691176949-L.jpg")
    assert not _is_allowed_cover_url("http://127.0.0.1:8083/admin")
    assert not _is_allowed_cover_url("http://169.254.169.254/latest/meta-data/")
    assert not _is_allowed_cover_url("file:///etc/passwd")
    assert not _is_allowed_cover_url("https://evil-media-amazon.com/steal.jpg")


def test_media_review_model_roundtrip(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from cps.spa.models import MediaReview

    engine = create_engine(f"sqlite:///{tmp_path / 'reviews.db'}")
    MediaReview.__table__.create(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        rev = MediaReview(
            user_id=1,
            user_name="kia",
            media_kind="movie",
            item_id=7,
            rating=4.5,
            verdict="Masterpiece",
            spoiler_free="Atmospheric sci-fi with incredible sound design.",
            spoiler_text="The final twist completely reframes Act 1.",
        )
        session.add(rev)
        session.commit()

        loaded = session.query(MediaReview).filter_by(media_kind="movie", item_id=7).first()
        assert loaded is not None
        d = loaded.to_dict(current_user_id=1)
        assert d["is_mine"] is True
        assert d["rating"] == 4.5
        assert d["verdict"] == "Masterpiece"
        assert d["has_spoilers"] is True
        assert "incredible sound design" in d["spoiler_free"]
        assert "final twist" in d["spoiler_text"]
    finally:
        session.close()
        engine.dispose()


def test_community_review_spoiler_classification_and_ranking():
    from cps.spa.service import classify_review_spoiler, select_best_community_reviews

    assert not classify_review_spoiler("Gorgeous cinematography and a stellar score throughout.")
    assert classify_review_spoiler("Warning: major plot twist in the third act completely changes the ending.")

    sf, sp = select_best_community_reviews(
        [
            {
                "external_id": "1",
                "author": "Alice",
                "rating": 4.5,
                "content": "A brilliantly paced sci-fi drama with unforgettable visuals and acting from start to finish.",
            },
            {
                "external_id": "2",
                "author": "Bob",
                "rating": 5.0,
                "content": "Spoilers ahead: when the protagonist dies at the end, the entire story clicks into place.",
            },
            {
                "external_id": "3",
                "author": "Short",
                "rating": None,
                "content": "Good.",
            },
        ]
    )
    assert len(sf) == 1 and sf[0]["author"] == "Alice"
    assert len(sp) == 1 and sp[0]["author"] == "Bob"


def test_global_streaming_netflix_non_us_summary():
    from cps.spa.service import country_code_to_flag, summarize_global_streaming

    assert country_code_to_flag("GB") == "🇬🇧"
    assert country_code_to_flag("JP") == "🇯🇵"

    raw = {
        "US": {
            "link": "https://www.themoviedb.org/movie/129/watch?locale=US",
            "flatrate": [{"provider_id": 1899, "provider_name": "Max"}],
        },
        "GB": {
            "link": "https://www.themoviedb.org/movie/129/watch?locale=GB",
            "flatrate": [
                {"provider_id": 8, "provider_name": "Netflix"},
                {"provider_id": 9, "provider_name": "Amazon Prime Video"},
            ],
        },
        "JP": {
            "link": "https://www.themoviedb.org/movie/129/watch?locale=JP",
            "flatrate": [
                {"provider_id": 8, "provider_name": "Netflix"},
                {"provider_id": 384, "provider_name": "HBO Max"},
            ],
        },
        "DE": {
            "link": "https://www.themoviedb.org/movie/129/watch?locale=DE",
            "flatrate": [
                {"provider_id": 1796, "provider_name": "Netflix Standard with Ads"},
                {"provider_id": 119, "provider_name": "Amazon Prime Video"},
            ],
        },
    }
    summary = summarize_global_streaming(raw, title="Spirited Away", home_region="US")
    assert summary["netflix_in_home"] is False
    assert summary["home_providers"] == ["Max"]
    codes = [c["code"] for c in summary["netflix_non_home_countries"]]
    assert codes == ["GB", "DE", "JP"]
    assert summary["netflix_total_countries"] == 3

    # Multi-service summary checks (Netflix, HBO / Max, Amazon Prime)
    services = summary["services"]
    assert services["netflix"]["in_home"] is False
    assert services["netflix"]["total_countries"] == 3
    assert services["hbo"]["in_home"] is True
    assert [c["code"] for c in services["hbo"]["non_home_countries"]] == ["JP"]
    assert services["hbo"]["total_countries"] == 2
    assert services["prime"]["in_home"] is False
    assert [c["code"] for c in services["prime"]["non_home_countries"]] == ["GB", "DE"]
    assert services["prime"]["total_countries"] == 2

    gb_entry = next(c for c in summary["all_countries"] if c["code"] == "GB")
    assert gb_entry["has_netflix"] is True
    assert gb_entry["has_prime"] is True
    assert gb_entry["has_hbo"] is False
    assert set(gb_entry["services"]) == {"netflix", "prime"}

    tracker_names = [t["name"] for t in summary["external_trackers"]]
    assert tracker_names == ["JustWatch", "uNoGS", "Flixtrackr", "AroundTheStream"]


def test_estimate_pages_from_epub_and_txt(tmp_path):
    import zipfile
    from cps.spa.service import estimate_pages_from_ebook_file

    epub = tmp_path / "sample.epub"
    with zipfile.ZipFile(epub, "w") as zf:
        # 2750 words -> ~10 pages
        body = "<html><body><p>" + ("word " * 2750) + "</p></body></html>"
        zf.writestr("OEBPS/ch1.xhtml", body)
    pages, src = estimate_pages_from_ebook_file(epub)
    assert src == "epub"
    assert pages == 10

    txt = tmp_path / "short.txt"
    txt.write_text("hello " * 550, encoding="utf-8")
    pages2, src2 = estimate_pages_from_ebook_file(txt)
    assert src2 == "txt"
    assert pages2 == 2


def test_tmdb_search_multi_fuzzy_fallback_recovers_from_typos(monkeypatch):
    from cps.movie_library.metadata import TMDBClient

    client = TMDBClient(api_key="test-key")

    def fake_get(endpoint, params=None):
        q = (params or {}).get("query", "").lower()
        if q == "interstelar":
            return {"results": []}
        if q.startswith("inter"):
            return {
                "results": [
                    {
                        "id": 999,
                        "media_type": "movie",
                        "title": "Internal Affairs",
                        "release_date": "1990-01-12",
                        "vote_average": 6.4,
                        "popularity": 12.0,
                    },
                    {
                        "id": 157336,
                        "media_type": "movie",
                        "title": "Interstellar",
                        "release_date": "2014-11-05",
                        "vote_average": 8.4,
                        "popularity": 95.0,
                    },
                ]
            }
        if q == "the office us":
            return {"results": []}
        if q in ("the office", "office"):
            return {
                "results": [
                    {
                        "id": 2316,
                        "media_type": "tv",
                        "name": "The Office",
                        "first_air_date": "2005-03-24",
                        "vote_average": 8.6,
                        "popularity": 80.0,
                    }
                ]
            }
        return {"results": []}

    monkeypatch.setattr(client, "_get", fake_get)

    results, fuzzy = client.search_multi_fuzzy("interstelar")
    assert fuzzy is True
    assert results[0]["title"] == "Interstellar"

    results2, fuzzy2 = client.search_multi_fuzzy("the office us")
    assert fuzzy2 is True
    assert results2[0]["title"] == "The Office"
    assert results2[0]["media_type"] == "tv"


def test_tv_show_model_and_tmdb_service_inference(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from cps.movie_library.metadata import TMDBClient
    from cps.spa.models import TvShow

    engine = create_engine("sqlite:///:memory:")
    TvShow.__table__.create(engine)
    Session = sessionmaker(bind=engine)
    sess = Session()
    show = TvShow(
        title="Tokyo Vice",
        first_air_date="2022-04-07",
        seasons=2,
        episodes=18,
        streaming_service="HBO / Max",
        status="watching",
        personal_rating=4.5,
    )
    sess.add(show)
    sess.commit()
    d = show.to_dict()
    assert d["title"] == "Tokyo Vice"
    assert d["streaming_service"] == "HBO / Max"
    assert d["release_year"] == "2022"
    assert d["seasons"] == 2
    assert d["personal_rating"] == 4.5
    sess.close()

    client = TMDBClient(api_key="test-key")
    monkeypatch.setattr(
        client,
        "_get",
        lambda endpoint, params=None: {
            "id": 90282,
            "name": "Tokyo Vice",
            "first_air_date": "2022-04-07",
            "number_of_seasons": 2,
            "number_of_episodes": 18,
            "created_by": [{"name": "J.T. Rogers"}],
            "genres": [{"name": "Crime"}, {"name": "Drama"}],
            "vote_average": 8.0,
            "poster_path": "/tokyo.jpg",
            "networks": [{"name": "HBO Max"}],
            "watch/providers": {"results": {"US": {"flatrate": [{"provider_name": "Max"}]}}},
        },
    )
    detail = client.tv_details(90282)
    assert detail["title"] == "Tokyo Vice"
    assert detail["streaming_service"] == "HBO / Max"
    assert detail["seasons"] == 2
    assert detail["creator"] == "J.T. Rogers"


def test_count_pages_ade_cbz_and_book_rating_model(tmp_path, monkeypatch):
    import zipfile
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from cps.spa.models import BookRating
    from cps.spa.service import estimate_pages_from_ebook_file, fetch_online_book_rating

    # ADE algorithm on EPUB
    epub = tmp_path / "ade_sample.epub"
    with zipfile.ZipFile(epub, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("OEBPS/ch1.xhtml", "<html><body>" + ("hello world " * 400) + "</body></html>")
        zf.writestr("OEBPS/ch2.xhtml", "<html><body>" + ("another chapter " * 400) + "</body></html>")
    ade_pages, ade_src = estimate_pages_from_ebook_file(epub, algorithm="ade")
    assert ade_src == "ade"
    assert ade_pages and ade_pages >= 2

    # CBZ comic page count
    cbz = tmp_path / "comic.cbz"
    with zipfile.ZipFile(cbz, "w") as zf:
        for i in range(1, 6):
            zf.writestr(f"page_{i:02d}.jpg", b"\xff\xd8\xff\xe0")
        zf.writestr("ComicInfo.xml", "<ComicInfo/>")
    cbz_pages, cbz_src = estimate_pages_from_ebook_file(cbz)
    assert cbz_src == "cbz"
    assert cbz_pages == 5

    # BookRating SQLite roundtrip
    engine = create_engine("sqlite:///:memory:")
    BookRating.__table__.create(engine)
    Session = sessionmaker(bind=engine)
    sess = Session()
    rec = BookRating(media_kind="calibre", item_id=42, rating=4.4, ratings_count=1280, source="openlibrary")
    sess.add(rec)
    sess.commit()
    fetched = sess.query(BookRating).filter_by(media_kind="calibre", item_id=42).first()
    assert fetched is not None
    assert fetched.rating == 4.4
    assert fetched.ratings_count == 1280
    sess.close()

    # Online rating fetcher (Open Library)
    class FakeResp:
        status_code = 200

        def json(self):
            return {"docs": [{"title": "Dune", "ratings_average": 4.32, "ratings_count": 5120}]}

    import requests

    monkeypatch.setattr(requests, "get", lambda *a, **kw: FakeResp())
    rating, cnt, src = fetch_online_book_rating("Dune", ["Frank Herbert"])
    assert rating == 4.3
    assert cnt == 5120
    assert src == "openlibrary"


def test_find_duplicates_extract_isbn_and_quality_check(tmp_path):
    import zipfile
    from cps.spa.service import extract_isbn_from_ebook_file, find_duplicate_books, run_quality_check

    # 1. Find Duplicates (ISBN-10 vs ISBN-13 + fuzzy title)
    records = [
        {"id": 1, "source": "calibre", "title": "Dune", "authors": ["Frank Herbert"], "isbn": "0441172717"},
        {"id": 2, "source": "personal", "title": "Dune (Deluxe)", "authors": ["Frank Herbert"], "isbn": "978-0-441-17271-9"},
        {"id": 3, "source": "calibre", "title": "The Hitchhiker's Guide to the Galaxy", "authors": ["Douglas Adams"], "isbn": ""},
        {"id": 4, "source": "personal", "title": "Hitchhikers Guide to the Galaxy", "authors": ["Douglas Adams"], "isbn": ""},
        {"id": 5, "source": "calibre", "title": "Project Hail Mary", "authors": ["Andy Weir"], "isbn": "9780593135204"},
    ]
    groups = find_duplicate_books(records, mode="all")
    reasons = {g["reason"] for g in groups}
    assert "isbn" in reasons
    assert len(groups) >= 2

    # 2. Extract ISBN from EPUB copyright page (rejects invalid check-digit, extracts valid ISBN-13)
    epub = tmp_path / "isbn_book.epub"
    with zipfile.ZipFile(epub, "w") as zf:
        zf.writestr(
            "OEBPS/copyright.xhtml",
            "<html><body><p>Bad: 978-0-441-17271-0</p><p>ISBN 978-0-441-17271-9</p></body></html>",
        )
    isbn, src = extract_isbn_from_ebook_file(epub)
    assert isbn == "9780441172719"
    assert src == "epub_text"

    # 3. Quality Check audit
    audit_records = [
        {
            "id": 1,
            "source": "calibre",
            "title": "Complete Book",
            "authors": ["Author A"],
            "formats": ["EPUB"],
            "isbn": "9780441172719",
            "description": "Great book",
            "has_cover": True,
            "page_count": 320,
            "rating": 4.5,
            "file_ok": True,
        },
        {
            "id": 2,
            "source": "calibre",
            "title": "Incomplete Book",
            "authors": ["Unknown"],
            "formats": ["EPUB"],
            "isbn": "",
            "description": "",
            "has_cover": False,
            "page_count": None,
            "rating": None,
            "file_ok": False,
        },
    ]
    report = run_quality_check(audit_records)
    assert report["total_books"] == 2
    assert report["health_score"] == 50
    assert report["counts"]["missing_cover"] == 1
    assert report["counts"]["missing_isbn"] == 1
    assert report["counts"]["missing_file"] == 1


def test_recommendations_episode_progress_and_encrypted_backup(monkeypatch):
    import io
    import json
    import zipfile
    import pytest
    from cps.movie_library.metadata import TMDBClient
    from cps.spa.models import TvShow
    from cps.spa.service import build_library_backup_zip, decrypt_backup_bytes, encrypt_backup_bytes

    # 1. TMDB Recommendations
    client = TMDBClient(api_key="test-key")
    monkeypatch.setattr(
        client,
        "_get",
        lambda endpoint, params=None: {
            "results": [
                {"id": 100, "title": "Arrival", "release_date": "2016-11-10", "vote_average": 7.6, "poster_path": "/a.jpg"}
            ]
        },
    )
    recs = client.recommendations("movie", 157336)
    assert len(recs) == 1
    assert recs[0]["title"] == "Arrival"
    assert recs[0]["source"] == "TMDB"

    # 2. TV Show Episode Progress formatting
    show = TvShow(title="Tokyo Vice", streaming_service="HBO / Max", status="watching", current_season=2, current_episode=5)
    d = show.to_dict()
    assert d["episode_progress"] == "S02 E05"

    # 3. Encrypted Backup ZIP + AES-256-GCM roundtrip
    raw_zip = build_library_backup_zip({"tv_shows": [d], "movies": []})
    enc = encrypt_backup_bytes(raw_zip, "super-secret-passphrase")
    assert enc != raw_zip
    dec = decrypt_backup_bytes(enc, "super-secret-passphrase")
    assert dec == raw_zip

    with zipfile.ZipFile(io.BytesIO(dec), "r") as zf:
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest["counts"]["tv_shows"] == 1

    with pytest.raises(Exception):
        decrypt_backup_bytes(enc, "wrong-passphrase")


@pytest.mark.unit
def test_duplicate_detection_matches_article_and_novel_suffix_variants():
    from cps.spa.service import canonical_work_title, find_duplicate_books, group_book_editions, work_group_key

    assert canonical_work_title("The Assassini A Novel") == "assassini"
    assert canonical_work_title("Assassini") == "assassini"
    assert canonical_work_title("Assassini, The") == "assassini"
    assert work_group_key("The Assassini A Novel", ["Thomas Gifford"]) == work_group_key("Assassini", ["Thomas Gifford"])
    # Series entries must remain distinct
    assert work_group_key("Dune", ["Frank Herbert"]) != work_group_key("Dune Messiah", ["Frank Herbert"])

    records = [
        {"id": 4, "source": "calibre", "title": "The Assassini A Novel", "authors": ["Thomas Gifford"], "formats": ["EPUB"], "isbn": "", "has_cover": True},
        {"id": 31, "source": "calibre", "title": "Assassini", "authors": ["Thomas Gifford"], "formats": ["MOBI"], "isbn": "", "has_cover": True},
        {"id": 10, "source": "calibre", "title": "Dune", "authors": ["Frank Herbert"], "formats": ["EPUB"], "isbn": "", "has_cover": True},
        {"id": 11, "source": "calibre", "title": "Dune Messiah", "authors": ["Frank Herbert"], "formats": ["EPUB"], "isbn": "", "has_cover": True},
    ]
    groups = find_duplicate_books(records, mode="all")
    assert len(groups) == 1
    assert groups[0]["confidence"] == "high"
    assert sorted(it["id"] for it in groups[0]["items"]) == [4, 31]

    grouped = group_book_editions(
        [
            {"id": 4, "source": "calibre", "media_type": "ebook", "title": "The Assassini A Novel", "authors": ["Thomas Gifford"], "formats": ["EPUB"], "has_cover": True, "rating": None},
            {"id": 31, "source": "calibre", "media_type": "ebook", "title": "Assassini", "authors": ["Thomas Gifford"], "formats": ["MOBI"], "has_cover": True, "rating": None},
        ]
    )
    assert len(grouped) == 1
    assert set(grouped[0]["formats"]) == {"EPUB", "MOBI"}
    assert grouped[0]["edition_count"] == 2








