# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

"""TMDB metadata access. No network request is made without a configured key."""

import os
import re
from datetime import datetime
from difflib import SequenceMatcher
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

    @staticmethod
    def _parse_multi_results(results):
        out = []
        if not isinstance(results, list):
            return out
        for item in results:
            if not isinstance(item, dict):
                continue
            mtype = item.get("media_type")
            if mtype not in ("movie", "tv") or not item.get("id"):
                continue
            rating = item.get("vote_average")
            pop = item.get("popularity")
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
                    "_popularity": float(pop) if isinstance(pop, (int, float)) else 0.0,
                }
            )
        return out

    @staticmethod
    def _fuzzy_candidate_queries(query):
        """Generate forgiving fallback queries for typos, punctuation, extra words, or joined words."""
        stop = {
            "the", "a", "an", "of", "in", "on", "to", "for", "and", "or", "with", "at", "by",
            "us", "uk", "tv", "show", "series", "movie", "film", "season",
        }
        seen = {query.lower().strip()}
        candidates = []

        def _add(cand):
            c = re.sub(r"\s+", " ", (cand or "").strip())
            if len(c) < 3:
                return
            key = c.lower()
            if key not in seen:
                seen.add(key)
                candidates.append(c)

        # 1. Strip trailing year like "(2014)" or "2014" and normalize punctuation
        no_year = re.sub(r"\s*\(?\b(19|20)\d{2}\b\)?\s*$", "", query).strip()
        cleaned = re.sub(r"[&]", " and ", no_year)
        cleaned = re.sub(r"[^a-zA-Z0-9\s]", " ", cleaned)
        _add(no_year)
        _add(cleaned)

        words = [w for w in re.findall(r"[a-zA-Z0-9]+", cleaned) if w]
        sig_words = [w for w in words if w.lower() not in stop]

        # 2. Multi-word reductions (handles extra words like "the office us" or typo in last word)
        if len(words) >= 2:
            _add(" ".join(words[:-1]))
            _add(" ".join(words[1:]))
        if sig_words and len(sig_words) < len(words):
            _add(" ".join(sig_words))

        # 3. Longest distinctive tokens & prefix truncations (handles typos like "interstelar" -> "interst")
        ranked_tokens = sorted(sig_words or words, key=len, reverse=True)
        for tok in ranked_tokens[:2]:
            if len(tok) >= 4:
                _add(tok)
            if len(tok) >= 6:
                _add(tok[: max(4, int(len(tok) * 0.65))])
            if len(tok) >= 5:
                _add(tok[:4])

        return candidates[:5]

    @staticmethod
    def _fuzzy_rank_multi_results(query, items):
        """Rank candidate TMDB results by fuzzy similarity to the user's query."""
        norm_q = re.sub(r"[^a-z0-9]+", " ", query.lower()).strip()
        compact_q = norm_q.replace(" ", "")
        q_tokens = [t for t in norm_q.split() if len(t) >= 2]

        def _score(item):
            norm_t = re.sub(r"[^a-z0-9]+", " ", (item.get("title") or "").lower()).strip()
            compact_t = norm_t.replace(" ", "")
            seq = SequenceMatcher(None, norm_q, norm_t).ratio()
            compact_seq = SequenceMatcher(None, compact_q, compact_t).ratio()
            tok_hits = 0.0
            if q_tokens:
                t_tokens = norm_t.split()
                for qt in q_tokens:
                    best = max((SequenceMatcher(None, qt, tt).ratio() for tt in t_tokens), default=0.0)
                    if qt in norm_t:
                        best = max(best, 0.95)
                    tok_hits += best
                tok_hits /= len(q_tokens)
            pop_bonus = min(float(item.get("_popularity") or 0.0), 100.0) / 1000.0
            return max(seq, compact_seq) * 0.65 + tok_hits * 0.35 + pop_bonus

        ranked = sorted(items, key=_score, reverse=True)
        out = []
        for item in ranked[:15]:
            clean_item = dict(item)
            clean_item.pop("_popularity", None)
            out.append(clean_item)
        return out

    def search_multi_fuzzy(self, query):
        """Search movies & TV shows via TMDB /search/multi with automatic fuzzy fallback on 0 hits."""
        query = _text(query)
        if not query:
            raise MovieMetadataError("Enter a movie or TV show title to search.")
        if len(query) > 200:
            raise MovieMetadataError("Search query is too long.")

        # Fast path: direct TMDB search
        payload = self._get("search/multi", {"query": query, "include_adult": "false", "page": 1})
        direct = self._parse_multi_results(payload.get("results", []))
        if direct:
            cleaned = []
            for item in direct[:15]:
                c = dict(item)
                c.pop("_popularity", None)
                cleaned.append(c)
            return cleaned, False

        # Fuzzy fallback: try cleaned, reduced, and prefix-truncated candidate queries
        merged = {}
        for cand in self._fuzzy_candidate_queries(query):
            try:
                cand_payload = self._get("search/multi", {"query": cand, "include_adult": "false", "page": 1})
            except MovieMetadataError:
                continue
            for item in self._parse_multi_results(cand_payload.get("results", [])):
                key = (item["media_type"], item["tmdb_id"])
                if key not in merged:
                    merged[key] = item

        if not merged:
            return [], False
        return self._fuzzy_rank_multi_results(query, list(merged.values())), True

    def search_multi(self, query):
        """Search both movies and TV shows via TMDB /search/multi (with fuzzy fallback)."""
        results, _fuzzy = self.search_multi_fuzzy(query)
        return results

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

    @staticmethod
    def _infer_tv_streaming_service(provider_names):
        """Map TMDB watch provider or network names to a canonical GhoLib streaming service label."""
        for raw in provider_names or []:
            low = (raw or "").strip().lower()
            if not low:
                continue
            if "hbo" in low or low == "max" or low.startswith("max ") or (" max" in low and "cinemax" not in low):
                return "HBO / Max"
            if "netflix" in low:
                return "Netflix"
            if "amazon prime" in low or "prime video" in low or low == "amazon":
                return "Amazon Prime"
            if "apple tv" in low:
                return "Apple TV+"
            if "disney" in low:
                return "Disney+"
            if "hulu" in low:
                return "Hulu"
            if "paramount" in low:
                return "Paramount+"
            if "peacock" in low:
                return "Peacock"
        return ""

    def search_tv_fuzzy(self, query):
        """Search TV shows via TMDB /search/tv with automatic fuzzy fallback."""
        query = _text(query)
        if not query:
            raise MovieMetadataError("Enter a TV show title to search.")
        if len(query) > 200:
            raise MovieMetadataError("Search query is too long.")

        def _parse_tv(rows):
            tagged = []
            for row in rows or []:
                if isinstance(row, dict):
                    copy = dict(row)
                    copy["media_type"] = "tv"
                    tagged.append(copy)
            return self._parse_multi_results(tagged)

        payload = self._get("search/tv", {"query": query, "include_adult": "false", "page": 1})
        direct = _parse_tv(payload.get("results", []))
        if direct:
            cleaned = []
            for item in direct[:15]:
                c = dict(item)
                c.pop("_popularity", None)
                cleaned.append(c)
            return cleaned, False

        merged = {}
        for cand in self._fuzzy_candidate_queries(query):
            try:
                cand_payload = self._get("search/tv", {"query": cand, "include_adult": "false", "page": 1})
            except MovieMetadataError:
                continue
            for item in _parse_tv(cand_payload.get("results", [])):
                key = ("tv", item["tmdb_id"])
                if key not in merged:
                    merged[key] = item

        if not merged:
            return [], False
        return self._fuzzy_rank_multi_results(query, list(merged.values())), True

    def tv_details(self, tmdb_id):
        """Fetch TMDB TV show details + infer primary streaming service from networks & watch providers."""
        try:
            tmdb_id = int(tmdb_id)
        except (TypeError, ValueError) as exc:
            raise MovieMetadataError("Select a valid TMDB TV show.") from exc
        if tmdb_id <= 0:
            raise MovieMetadataError("Select a valid TMDB TV show.")

        item = self._get(f"tv/{tmdb_id}", {"append_to_response": "watch/providers,credits,videos"})
        genres = item.get("genres", []) if isinstance(item.get("genres"), list) else []
        creators = item.get("created_by", []) if isinstance(item.get("created_by"), list) else []
        networks = item.get("networks", []) if isinstance(item.get("networks"), list) else []
        credits = item.get("credits") if isinstance(item.get("credits"), dict) else {}
        cast = credits.get("cast", []) if isinstance(credits.get("cast", []), list) else []
        rating = item.get("vote_average")

        # Prefer US flatrate watch providers, then fall back to original networks
        provider_names = []
        wp = item.get("watch/providers")
        if isinstance(wp, dict):
            results = wp.get("results")
            if isinstance(results, dict):
                us_entry = results.get("US")
                if isinstance(us_entry, dict):
                    for prov in us_entry.get("flatrate") or []:
                        if isinstance(prov, dict) and prov.get("provider_name"):
                            provider_names.append(_text(prov.get("provider_name")))
        for net in networks:
            if isinstance(net, dict) and net.get("name"):
                provider_names.append(_text(net.get("name")))

        inferred_service = self._infer_tv_streaming_service(provider_names) or "Other"
        first_air = _text(item.get("first_air_date"))

        return {
            "tmdb_id": int(item.get("id") or tmdb_id),
            "title": _text(item.get("name"), "Untitled"),
            "tagline": _text(item.get("tagline")),
            "overview": _text(item.get("overview")),
            "first_air_date": first_air,
            "release_year": first_air[:4],
            "seasons": int(item["number_of_seasons"]) if isinstance(item.get("number_of_seasons"), int) else None,
            "episodes": int(item["number_of_episodes"]) if isinstance(item.get("number_of_episodes"), int) else None,
            "creator": ", ".join(
                _text(c.get("name")) for c in creators if isinstance(c, dict) and c.get("name")
            ),
            "cast_members": ", ".join(
                _text(person.get("name")) for person in cast[:10]
                if isinstance(person, dict) and person.get("name")
            ),
            "genres": ", ".join(
                _text(g.get("name")) for g in genres if isinstance(g, dict) and g.get("name")
            ),
            "tmdb_rating": round(float(rating), 1) if isinstance(rating, (int, float)) else None,
            "poster_url": _poster_url(item.get("poster_path")),
            "backdrop_url": _backdrop_url(item.get("backdrop_path")),
            "trailer_url": self._trailer_url(item.get("videos")),
            "streaming_service": inferred_service,
        }

    def tv_reviews(self, tmdb_id, max_pages=2):
        """Fetch user reviews from TMDB for a TV series."""
        try:
            tmdb_id = int(tmdb_id)
        except (TypeError, ValueError) as exc:
            raise MovieMetadataError("Select a valid TMDB TV show.") from exc
        if tmdb_id <= 0:
            raise MovieMetadataError("Select a valid TMDB TV show.")
        collected = []
        for page in range(1, max_pages + 1):
            payload = self._get(f"tv/{tmdb_id}/reviews", {"page": page})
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
                        "external_id": _text(item.get("id")) or f"tmdb-tv-{len(collected)}",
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

    def recommendations(self, media_type, tmdb_id, limit=10):
        """Fetch accredited recommendations from TMDB /{media_type}/{id}/recommendations (fallback: /similar)."""
        if media_type not in ("movie", "tv"):
            raise MovieMetadataError("Media type must be 'movie' or 'tv'.")
        try:
            tmdb_id = int(tmdb_id)
        except (TypeError, ValueError) as exc:
            raise MovieMetadataError("Invalid TMDB ID.") from exc
        if tmdb_id <= 0:
            raise MovieMetadataError("Invalid TMDB ID.")

        rows = []
        for path in (f"{media_type}/{tmdb_id}/recommendations", f"{media_type}/{tmdb_id}/similar"):
            payload = self._get(path, {"page": 1})
            cand = payload.get("results", [])
            if isinstance(cand, list) and cand:
                rows = cand
                break

        out = []
        seen = {tmdb_id}
        for item in rows:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            cid = int(item["id"])
            if cid in seen:
                continue
            seen.add(cid)
            rating = item.get("vote_average")
            title = _text(item.get("title") if media_type == "movie" else item.get("name"), "Untitled")
            rel = _text(item.get("release_date") if media_type == "movie" else item.get("first_air_date"))
            out.append(
                {
                    "tmdb_id": cid,
                    "media_type": media_type,
                    "title": title,
                    "release_date": rel,
                    "year": rel[:4],
                    "overview": _text(item.get("overview")),
                    "poster_url": _poster_url(item.get("poster_path")),
                    "rating": round(float(rating) / 2.0, 1) if isinstance(rating, (int, float)) and rating > 0 else None,
                    "source": "TMDB",
                    "reason": "TMDB Recommendations",
                    "url": f"https://www.themoviedb.org/{media_type}/{cid}",
                }
            )
            if len(out) >= limit:
                break
        return out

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
