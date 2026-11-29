# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

"""TMDB metadata access. No network request is made without a configured key."""

import os
from datetime import datetime
from urllib.parse import urlparse

import requests

from ..media.images import (
    ImageDownloadError,
    ImageRedirectError,
    ImageTooLargeError,
    InvalidImageError,
    download_image,
    image_type,  # Compatibility export for existing callers/tests.
)

API_ROOT = "https://api.themoviedb.org/3"
POSTER_ROOT = "https://image.tmdb.org/t/p/w500"
BACKDROP_ROOT = "https://image.tmdb.org/t/p/w1280"
MAX_POSTER_BYTES = 8 * 1024 * 1024
MAX_BACKDROP_BYTES = 12 * 1024 * 1024
PLACEHOLDER_CREDENTIALS = {
    "your_tmdb_read_access_token_here", "your_tmdb_api_key_here",
    "your_token_here", "your_v3_key_here",
}


class MovieMetadataError(Exception):
    """A safe, user-presentable metadata or poster retrieval error."""


def _text(value, default=""):
    return str(value).strip() if value is not None else default


def _poster_url(path):
    path = _text(path)
    if path.startswith("/") and ".." not in path and "\\" not in path:
        return POSTER_ROOT + path
    return ""


def _backdrop_url(path):
    path = _text(path)
    if path.startswith("/") and ".." not in path and "\\" not in path:
        return BACKDROP_ROOT + path
    return ""


def _credential(value):
    value = value.strip()
    return "" if value in PLACEHOLDER_CREDENTIALS else value


class TMDBClient:
    def __init__(self, api_key=None, read_access_token=None, session=None, language=None):
        self.api_key = _credential(api_key if api_key is not None else os.getenv("TMDB_API_KEY", ""))
        self.read_access_token = _credential(
            read_access_token if read_access_token is not None
            else os.getenv("TMDB_READ_ACCESS_TOKEN", "")
        )
        self.language = language or os.getenv("TMDB_LANGUAGE", "en-US")
        self.http = session or requests.Session()
        self.http.headers.update({
            "Accept": "application/json",
            "User-Agent": "HomeLibrary/1.0 (Calibre-Web-Automated)",
        })

    @property
    def configured(self):
        return bool(self.api_key or self.read_access_token)

    def _get(self, path, params=None):
        if not self.configured:
            raise MovieMetadataError(
                "TMDB is not configured. Add TMDB_API_KEY or TMDB_READ_ACCESS_TOKEN to enable online lookup."
            )
        params = dict(params or {})
        headers = {}
        if self.read_access_token:
            headers["Authorization"] = f"Bearer {self.read_access_token}"
        else:
            params["api_key"] = self.api_key
        params.setdefault("language", self.language)
        try:
            response = self.http.get(
                f"{API_ROOT}/{path.lstrip('/')}", params=params, headers=headers, timeout=(5, 15)
            )
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise MovieMetadataError("TMDB could not complete the request. Check the API credentials and network.") from exc
        if not isinstance(payload, dict):
            raise MovieMetadataError("TMDB returned an unexpected response.")
        return payload

    def search(self, query, year=None):
        query = _text(query)
        if not query:
            raise MovieMetadataError("Enter a movie title to search.")
        if len(query) > 200:
            raise MovieMetadataError("The movie title is too long.")
        params = {"query": query, "include_adult": "false", "page": 1}
        if year:
            try:
                year = int(year)
            except (TypeError, ValueError) as exc:
                raise MovieMetadataError("Enter a valid release year.") from exc
            if not 1870 <= year <= datetime.now().year + 5:
                raise MovieMetadataError("Enter a valid release year.")
            params["year"] = year
        payload = self._get("search/movie", params)
        results = payload.get("results", [])
        if not isinstance(results, list):
            return []
        return [self._summary(item) for item in results[:12] if isinstance(item, dict) and item.get("id")]

    @staticmethod
    def _summary(item):
        rating = item.get("vote_average")
        return {
            "tmdb_id": int(item["id"]),
            "title": _text(item.get("title"), "Untitled"),
            "original_title": _text(item.get("original_title")),
            "release_date": _text(item.get("release_date")),
            "year": _text(item.get("release_date"))[:4],
            "overview": _text(item.get("overview")),
            "poster_url": _poster_url(item.get("poster_path")),
            "tmdb_rating": round(float(rating), 1) if isinstance(rating, (int, float)) else None,
        }

    def reviews(self, tmdb_id, max_pages=2):
        """Fetch community reviews from TMDB's official /movie/{id}/reviews endpoint."""
        try:
            tmdb_id = int(tmdb_id)
        except (TypeError, ValueError) as exc:
            raise MovieMetadataError("Select a valid TMDB result.") from exc
        if tmdb_id <= 0:
            raise MovieMetadataError("Select a valid TMDB result.")
        collected = []
        for page in range(1, max_pages + 1):
            payload = self._get(f"movie/{tmdb_id}/reviews", {"page": page})
            results = payload.get("results", [])
            if not isinstance(results, list) or not results:
                break
            for item in results:
                if not isinstance(item, dict):
                    continue
                content = _text(item.get("content"))
                if not content:
                    continue
                author_details = item.get("author_details") if isinstance(item.get("author_details"), dict) else {}
                raw_rating = author_details.get("rating")
                rating_5 = None
                if isinstance(raw_rating, (int, float)) and raw_rating > 0:
                    rating_5 = round(min(5.0, max(0.5, float(raw_rating) / 2.0)) * 2.0) / 2.0
                collected.append(
                    {
                        "external_id": _text(item.get("id")) or f"tmdb-{len(collected)}",
                        "source": "TMDB",
                        "author": _text(item.get("author") or author_details.get("username"), "TMDB Reviewer"),
                        "rating": rating_5,
                        "content": content,
                        "url": _text(item.get("url")),
                        "published_at": _text(item.get("created_at"))[:10],
                    }
                )
            total_pages = payload.get("total_pages", 1)
            if not isinstance(total_pages, int) or page >= total_pages:
                break
        return collected

    def search_multi(self, query):
        """Search both movies and TV shows via TMDB /search/multi."""
        query = _text(query)
        if not query:
            raise MovieMetadataError("Enter a movie or TV show title to search.")
        if len(query) > 200:
            raise MovieMetadataError("Search query is too long.")
        payload = self._get("search/multi", {"query": query, "include_adult": "false", "page": 1})
        results = payload.get("results", [])
        if not isinstance(results, list):
            return []
        out = []
        for item in results:
            if not isinstance(item, dict):
                continue
            mtype = item.get("media_type")
            if mtype not in ("movie", "tv") or not item.get("id"):
                continue
            rating = item.get("vote_average")
            title = _text(item.get("title") if mtype == "movie" else item.get("name"), "Untitled")
            rel = _text(item.get("release_date") if mtype == "movie" else item.get("first_air_date"))
            out.append(
                {
                    "tmdb_id": int(item["id"]),
                    "media_type": mtype,
                    "title": title,
                    "release_date": rel,
                    "year": rel[:4],
                    "overview": _text(item.get("overview")),
                    "poster_url": _poster_url(item.get("poster_path")),
                    "tmdb_rating": round(float(rating), 1) if isinstance(rating, (int, float)) else None,
                }
            )
            if len(out) >= 15:
                break
        return out

    def watch_providers(self, media_type, tmdb_id):
        """Fetch global per-country streaming availability (powered by JustWatch via TMDB)."""
        if media_type not in ("movie", "tv"):
            raise MovieMetadataError("Media type must be 'movie' or 'tv'.")
        try:
            tmdb_id = int(tmdb_id)
        except (TypeError, ValueError) as exc:
            raise MovieMetadataError("Invalid TMDB ID.") from exc
        if tmdb_id <= 0:
            raise MovieMetadataError("Invalid TMDB ID.")
        payload = self._get(f"{media_type}/{tmdb_id}/watch/providers", {})
        results = payload.get("results", {})
        return results if isinstance(results, dict) else {}

    def details(self, tmdb_id):
        try:
            tmdb_id = int(tmdb_id)
        except (TypeError, ValueError) as exc:
            raise MovieMetadataError("Select a valid TMDB result.") from exc
        if tmdb_id <= 0:
            raise MovieMetadataError("Select a valid TMDB result.")
        item = self._get(f"movie/{tmdb_id}", {"append_to_response": "credits,release_dates,videos"})
        summary = self._summary(item)
        credits = item.get("credits") if isinstance(item.get("credits"), dict) else {}
        crew = credits.get("crew", []) if isinstance(credits.get("crew", []), list) else []
        cast = credits.get("cast", []) if isinstance(credits.get("cast", []), list) else []
        genres = item.get("genres", []) if isinstance(item.get("genres", []), list) else []
        runtime = item.get("runtime")
        collection = item.get("belongs_to_collection")
        collection_name = _text(collection.get("name")) if isinstance(collection, dict) else ""
        vote_count = item.get("vote_count")
        summary.update({
            "overview": _text(item.get("overview")),
            "tagline": _text(item.get("tagline")),
            "collection_name": collection_name,
            "vote_count": int(vote_count) if isinstance(vote_count, int) and vote_count >= 0 else 0,
            "trailer_url": self._trailer_url(item.get("videos")),
            "backdrop_url": _backdrop_url(item.get("backdrop_path")),
            "director": ", ".join(
                _text(person.get("name")) for person in crew
                if isinstance(person, dict) and person.get("job") == "Director" and person.get("name")
            ),
            "cast_members": ", ".join(
                _text(person.get("name")) for person in cast[:10]
                if isinstance(person, dict) and person.get("name")
            ),
            "genres": ", ".join(
                _text(genre.get("name")) for genre in genres
                if isinstance(genre, dict) and genre.get("name")
            ),
            "runtime": runtime if isinstance(runtime, int) and runtime > 0 else None,
            "imdb_id": _text(item.get("imdb_id")),
            "content_rating": self._content_rating(item.get("release_dates")),
        })
        return summary

    @staticmethod
    def _trailer_url(videos):
        if not isinstance(videos, dict):
            return ""
        results = videos.get("results", [])
        if not isinstance(results, list):
            return ""
        candidates = []
        for vid in results:
            if not isinstance(vid, dict):
                continue
            site = _text(vid.get("site")).lower()
            key = _text(vid.get("key"))
            if site != "youtube" or not key:
                continue
            vtype = _text(vid.get("type")).lower()
            official = bool(vid.get("official"))
            score = 0
            if vtype == "trailer":
                score = 4 if official else 3
            elif vtype == "teaser":
                score = 2 if official else 1
            candidates.append((score, key))
        if not candidates:
            return ""
        candidates.sort(key=lambda c: c[0], reverse=True)
        return f"https://www.youtube.com/watch?v={candidates[0][1]}"

    @staticmethod
    def _content_rating(release_dates):
        if not isinstance(release_dates, dict):
            return ""
        countries = release_dates.get("results", [])
        if not isinstance(countries, list):
            return ""
        for country in countries:
            if not isinstance(country, dict) or country.get("iso_3166_1") != "US":
                continue
            releases = country.get("release_dates", [])
            for release in releases if isinstance(releases, list) else []:
                if isinstance(release, dict) and release.get("type") == 3:
                    return _text(release.get("certification"))
        return ""

    def download_poster(self, url):
        """Download a TMDB poster with host, size, and image-format checks."""
        if not self._trusted_poster_url(url):
            raise MovieMetadataError("The poster URL is not a trusted TMDB image URL.")
        if not self.configured:
            raise MovieMetadataError("TMDB is not configured.")
        try:
            downloaded = download_image(
                url, max_bytes=MAX_POSTER_BYTES, session=self.http, timeout=(5, 20),
                url_validator=self._trusted_poster_url,
            )
            return downloaded.data, downloaded.extension
        except ImageRedirectError as exc:
            raise MovieMetadataError("TMDB poster redirects are not followed.") from exc
        except ImageTooLargeError as exc:
            raise MovieMetadataError("The poster exceeds the 8 MB size limit.") from exc
        except InvalidImageError as exc:
            raise MovieMetadataError("TMDB returned an unsupported poster image.") from exc
        except ImageDownloadError as exc:
            raise MovieMetadataError(
                "The movie metadata was saved, but its poster could not be downloaded."
            ) from exc

    def download_backdrop(self, url):
        """Download a TMDB backdrop with host, size, and image-format checks."""
        if not self._trusted_poster_url(url):
            raise MovieMetadataError("The backdrop URL is not a trusted TMDB image URL.")
        if not self.configured:
            raise MovieMetadataError("TMDB is not configured.")
        try:
            downloaded = download_image(
                url, max_bytes=MAX_BACKDROP_BYTES, session=self.http, timeout=(5, 20),
                url_validator=self._trusted_poster_url,
            )
            return downloaded.data, downloaded.extension
        except ImageRedirectError as exc:
            raise MovieMetadataError("TMDB backdrop redirects are not followed.") from exc
        except ImageTooLargeError as exc:
            raise MovieMetadataError("The backdrop exceeds the 12 MB size limit.") from exc
        except InvalidImageError as exc:
            raise MovieMetadataError("TMDB returned an unsupported backdrop image.") from exc
        except ImageDownloadError as exc:
            raise MovieMetadataError(
                "The movie metadata was saved, but its backdrop could not be downloaded."
            ) from exc

    @staticmethod
    def _trusted_poster_url(url):
        parsed = urlparse(_text(url))
        return (parsed.scheme == "https" and parsed.hostname == "image.tmdb.org"
                and parsed.path.startswith("/t/p/"))
