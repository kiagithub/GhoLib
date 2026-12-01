import {
  Check,
  Loader2,
  Plus,
  Search,
  Star,
  Trash2,
  Tv,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { apiDelete, apiGet, apiPost, apiPut, type TvShowItem } from "../api";
import { GhoLibEmoji } from "../components/GhoLibMascot";

const STREAMING_SERVICES = [
  "HBO / Max",
  "Netflix",
  "Amazon Prime",
  "Apple TV+",
  "Disney+",
  "Hulu",
  "Paramount+",
  "Peacock",
  "Other",
] as const;

const SERVICE_STYLE: Record<string, { badge: string; activePill: string }> = {
  "HBO / Max": {
    badge: "bg-violet-600/90 text-white border border-violet-400/50",
    activePill: "bg-violet-500 text-white border-violet-400",
  },
  Netflix: {
    badge: "bg-rose-600/90 text-white border border-rose-400/50",
    activePill: "bg-rose-500 text-white border-rose-400",
  },
  "Amazon Prime": {
    badge: "bg-sky-600/90 text-white border border-sky-400/50",
    activePill: "bg-sky-500 text-white border-sky-400",
  },
  "Apple TV+": {
    badge: "bg-slate-200/95 text-slate-950 border border-white/60",
    activePill: "bg-slate-200 text-slate-950 border-white",
  },
  "Disney+": {
    badge: "bg-blue-600/90 text-white border border-blue-400/50",
    activePill: "bg-blue-500 text-white border-blue-400",
  },
  Hulu: {
    badge: "bg-emerald-600/90 text-white border border-emerald-400/50",
    activePill: "bg-emerald-500 text-slate-950 border-emerald-400",
  },
  "Paramount+": {
    badge: "bg-indigo-600/90 text-white border border-indigo-400/50",
    activePill: "bg-indigo-500 text-white border-indigo-400",
  },
  Peacock: {
    badge: "bg-amber-500/90 text-slate-950 border border-amber-300/60",
    activePill: "bg-amber-400 text-slate-950 border-amber-300",
  },
  Other: {
    badge: "bg-slate-700/90 text-slate-100 border border-slate-500/50",
    activePill: "bg-slate-600 text-white border-slate-500",
  },
};

function serviceStyle(name: string) {
  return SERVICE_STYLE[name] || SERVICE_STYLE.Other;
}

interface TmdbTvHit {
  tmdb_id: number;
  title: string;
  release_date: string;
  year: string;
  overview: string;
  poster_url: string;
  poster_proxy_url: string;
  tmdb_rating: number | null;
}

export function ShowsPage({ onUpdated }: { onUpdated?: () => void }) {
  const [shows, setShows] = useState<TvShowItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [q, setQ] = useState("");
  const [serviceFilter, setServiceFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [sort, setSort] = useState("recent");
  const [addOpen, setAddOpen] = useState(false);
  const [selectedShow, setSelectedShow] = useState<TvShowItem | null>(null);
  const [failedImgs, setFailedImgs] = useState<Record<number, boolean>>({});

  const loadShows = useCallback(() => {
    setLoading(true);
    const params = new URLSearchParams({ sort });
    if (statusFilter) params.set("status", statusFilter);
    apiGet<{ shows: TvShowItem[] }>(`/api/v2/shows?${params.toString()}`)
      .then((res) => setShows(res.shows || []))
      .finally(() => setLoading(false));
  }, [sort, statusFilter]);

  useEffect(() => {
    loadShows();
  }, [loadShows]);

  const serviceCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const s of shows) {
      const svc = s.streaming_service || "Other";
      counts[svc] = (counts[svc] || 0) + 1;
    }
    return Object.entries(counts).sort((a, b) => b[1] - a[1]);
  }, [shows]);

  const filtered = useMemo(() => {
    const term = q.trim().toLowerCase();
    return shows.filter((s) => {
      if (serviceFilter && s.streaming_service !== serviceFilter) return false;
      if (
        term &&
        !s.title.toLowerCase().includes(term) &&
        !s.creator.toLowerCase().includes(term) &&
        !s.streaming_service.toLowerCase().includes(term)
      ) {
        return false;
      }
      return true;
    });
  }, [shows, serviceFilter, q]);

  const handleSaved = () => {
    loadShows();
    onUpdated?.();
  };

  return (
    <div className="space-y-5">
      {/* Header + Streaming Service Pills */}
      <div className="rounded-2xl bg-[#162133]/90 border border-slate-700/60 p-4 md:p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex items-center gap-2.5">
            <Tv className="w-5 h-5 text-violet-400 shrink-0" />
            <h1 className="text-xl font-bold text-white">TV Shows</h1>
            <span className="inline-flex items-center justify-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-[#1c2a40] text-slate-200 border border-slate-700/60">
              {filtered.length}
            </span>
          </div>
          {serviceCounts.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => setServiceFilter("")}
                className={`inline-flex items-center justify-center h-6 px-2.5 rounded-full text-[11px] font-medium leading-none whitespace-nowrap border transition-colors ${
                  serviceFilter === ""
                    ? "bg-violet-400 text-slate-950 border-violet-400 font-semibold"
                    : "bg-[#101928] text-slate-300 border-slate-700/70 hover:text-white"
                }`}
              >
                All ({shows.length})
              </button>
              {serviceCounts.map(([svc, count]) => (
                <button
                  key={svc}
                  type="button"
                  onClick={() => setServiceFilter(serviceFilter === svc ? "" : svc)}
                  className={`inline-flex items-center justify-center h-6 px-2.5 rounded-full text-[11px] font-medium leading-none whitespace-nowrap border transition-colors ${
                    serviceFilter === svc
                      ? `${serviceStyle(svc).activePill} font-semibold`
                      : "bg-[#101928] text-slate-300 border-slate-700/70 hover:text-white"
                  }`}
                >
                  {svc} ({count})
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="search"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Filter TV shows..."
              className="h-9 pl-9 pr-3 rounded-lg bg-[#101928] border border-slate-700/70 text-xs text-slate-100 focus:outline-none focus:border-violet-400/70 w-44 sm:w-52"
            />
          </div>

          <select
            value={serviceFilter}
            onChange={(e) => setServiceFilter(e.target.value)}
            className="h-9 px-2.5 rounded-lg bg-[#101928] border border-slate-700/70 text-xs text-slate-200"
          >
            <option value="">All Streaming Services</option>
            {STREAMING_SERVICES.map((svc) => (
              <option key={svc} value={svc}>
                {svc}
              </option>
            ))}
          </select>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="h-9 px-2.5 rounded-lg bg-[#101928] border border-slate-700/70 text-xs text-slate-200"
          >
            <option value="">All Statuses</option>
            <option value="unwatched">Unwatched</option>
            <option value="watching">Watching</option>
            <option value="watched">Watched</option>
          </select>

          <select
            value={sort}
            onChange={(e) => setSort(e.target.value)}
            className="h-9 px-2.5 rounded-lg bg-[#101928] border border-slate-700/70 text-xs text-slate-200"
          >
            <option value="recent">Recent</option>
            <option value="title">Title A–Z</option>
            <option value="release">First Aired</option>
            <option value="rating">Rating</option>
          </select>

          <button
            type="button"
            onClick={() => setAddOpen(true)}
            className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-violet-400 hover:bg-violet-300 text-slate-950 font-semibold text-xs leading-none whitespace-nowrap shrink-0"
          >
            <Plus className="w-3.5 h-3.5 shrink-0" /> Add TV Show
          </button>
        </div>
      </div>

      {/* Poster Grid */}
      {loading ? (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-5">
          {Array.from({ length: 12 }).map((_, i) => (
            <div key={i} className="aspect-[2/3] rounded-xl bg-[#162133] animate-pulse" />
          ))}
        </div>
      ) : filtered.length > 0 ? (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-5">
          {filtered.map((show) => (
            <button
              key={show.id}
              type="button"
              onClick={() => setSelectedShow(show)}
              className="group text-left space-y-2 focus:outline-none"
            >
              <div className="relative aspect-[2/3] rounded-xl overflow-hidden bg-[#162133] border border-slate-700/60 group-hover:border-violet-400/70 transition-all shadow-md group-hover:-translate-y-0.5">
                {show.poster_proxy_url && !failedImgs[show.id] ? (
                  <img
                    src={show.poster_proxy_url}
                    alt={show.title}
                    loading="lazy"
                    className="w-full h-full object-cover"
                    onError={() => setFailedImgs((p) => ({ ...p, [show.id]: true }))}
                  />
                ) : (
                  <div className="w-full h-full flex flex-col items-center justify-center gap-2 p-3 text-center bg-gradient-to-br from-[#162133] to-[#0f1726]">
                    <Tv className="w-8 h-8 text-violet-400/60" />
                    <span className="text-xs font-semibold text-slate-300 line-clamp-3">{show.title}</span>
                  </div>
                )}

                {/* Primary Streaming Service Badge */}
                <div className="absolute top-2 left-2">
                  <span
                    className={`inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-bold shadow-sm backdrop-blur-sm ${
                      serviceStyle(show.streaming_service).badge
                    }`}
                  >
                    {show.streaming_service}
                  </span>
                </div>

                {/* Rating Badge */}
                {show.rating != null && (
                  <div className="absolute top-2 right-2">
                    <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-md text-[10px] font-bold bg-slate-950/80 text-amber-300 border border-amber-400/30">
                      <Star className="w-2.5 h-2.5 fill-amber-300" /> {show.rating.toFixed(1)}
                    </span>
                  </div>
                )}

                {/* Status Badge */}
                {show.status !== "unwatched" && (
                  <div className="absolute bottom-2 left-2">
                    <span
                      className={`px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase ${
                        show.status === "watched"
                          ? "bg-emerald-500/85 text-slate-950"
                          : "bg-amber-400/90 text-slate-950"
                      }`}
                    >
                      {show.status}
                    </span>
                  </div>
                )}
              </div>

              <div className="space-y-0.5 px-0.5">
                <div className="text-xs font-semibold text-slate-100 truncate group-hover:text-violet-300 transition-colors">
                  {show.title}
                </div>
                <div className="text-[11px] text-slate-400 truncate">
                  {[
                    show.release_year,
                    show.seasons ? `${show.seasons} ${show.seasons === 1 ? "season" : "seasons"}` : "",
                  ]
                    .filter(Boolean)
                    .join(" · ") || show.streaming_service}
                </div>
              </div>
            </button>
          ))}
        </div>
      ) : (
        <div className="p-10 text-center rounded-2xl bg-[#162133]/70 border border-slate-700/50 space-y-3">
          <GhoLibEmoji name="excited" className="w-16 h-16 mx-auto" />
          <div className="text-sm font-semibold text-white">
            {shows.length === 0 ? "No TV shows in your collection yet" : "No TV shows match your filter"}
          </div>
          <p className="text-xs text-slate-400 max-w-md mx-auto">
            Track series you love — like <em>Tokyo Vice</em> on <strong>HBO / Max</strong> or <em>Severance</em> on{" "}
            <strong>Apple TV+</strong> — organized by streaming service.
          </p>
          <button
            type="button"
            onClick={() => setAddOpen(true)}
            className="inline-flex items-center gap-1.5 h-9 px-4 rounded-lg bg-violet-400 hover:bg-violet-300 text-slate-950 font-semibold text-xs"
          >
            <Plus className="w-3.5 h-3.5" /> Add Your First TV Show
          </button>
        </div>
      )}

      {/* Add TV Show Modal */}
      {addOpen && (
        <AddShowModal
          onClose={() => setAddOpen(false)}
          onSaved={() => {
            setAddOpen(false);
            handleSaved();
          }}
        />
      )}

      {/* Show Detail / Edit Modal */}
      {selectedShow && (
        <ShowDetailModal
          show={selectedShow}
          onClose={() => setSelectedShow(null)}
          onSaved={() => {
            setSelectedShow(null);
            handleSaved();
          }}
        />
      )}
    </div>
  );
}

function AddShowModal({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const [searchQ, setSearchQ] = useState("");
  const [searching, setSearching] = useState(false);
  const [hits, setHits] = useState<TmdbTvHit[]>([]);
  const [fuzzy, setFuzzy] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const [title, setTitle] = useState("");
  const [streamingService, setStreamingService] = useState<string>("HBO / Max");
  const [status, setStatus] = useState<"unwatched" | "watching" | "watched">("watching");
  const [firstAirDate, setFirstAirDate] = useState("");
  const [seasons, setSeasons] = useState("");
  const [episodes, setEpisodes] = useState("");
  const [creator, setCreator] = useState("");
  const [genres, setGenres] = useState("");
  const [overview, setOverview] = useState("");
  const [posterUrl, setPosterUrl] = useState("");
  const [tmdbId, setTmdbId] = useState<number | null>(null);
  const [tmdbRating, setTmdbRating] = useState<number | null>(null);
  const [personalRating, setPersonalRating] = useState("");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const handleLookup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!searchQ.trim()) return;
    setSearching(true);
    setError("");
    try {
      const res = await apiGet<{ results: TmdbTvHit[]; fuzzy?: boolean; error?: string }>(
        `/api/v2/shows/lookup?q=${encodeURIComponent(searchQ.trim())}`
      );
      if (res.error) setError(res.error);
      setHits(res.results || []);
      setFuzzy(Boolean(res.fuzzy));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Lookup failed");
    } finally {
      setSearching(false);
    }
  };

  const selectHit = async (hit: TmdbTvHit) => {
    setLoadingDetail(true);
    setError("");
    setTitle(hit.title);
    setFirstAirDate(hit.release_date || "");
    setOverview(hit.overview || "");
    setPosterUrl(hit.poster_url || "");
    setTmdbId(hit.tmdb_id);
    setTmdbRating(hit.tmdb_rating);
    try {
      const res = await apiGet<{ ok: boolean; show: TvShowItem }>(`/api/v2/shows/lookup/${hit.tmdb_id}`);
      if (res.ok && res.show) {
        setTitle(res.show.title || hit.title);
        setFirstAirDate(res.show.first_air_date || hit.release_date || "");
        setSeasons(res.show.seasons != null ? String(res.show.seasons) : "");
        setEpisodes(res.show.episodes != null ? String(res.show.episodes) : "");
        setCreator(res.show.creator || "");
        setGenres(res.show.genres || "");
        setOverview(res.show.overview || hit.overview || "");
        setPosterUrl(res.show.poster_url || hit.poster_url || "");
        setTmdbRating(res.show.tmdb_rating ?? hit.tmdb_rating);
        if (res.show.streaming_service) {
          setStreamingService(res.show.streaming_service);
        }
      }
    } catch {
      // Basic hit fields already populated
    } finally {
      setLoadingDetail(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) {
      setError("Title is required.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      await apiPost("/api/v2/shows", {
        title: title.trim(),
        streaming_service: streamingService,
        status,
        first_air_date: firstAirDate,
        seasons: seasons ? Number(seasons) : null,
        episodes: episodes ? Number(episodes) : null,
        creator,
        genres,
        overview,
        poster_url: posterUrl,
        tmdb_id: tmdbId,
        tmdb_rating: tmdbRating,
        personal_rating: personalRating ? Number(personalRating) : null,
        notes,
      });
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save TV show");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-2xl bg-[#162133] border border-slate-700/70 shadow-2xl">
        <div className="sticky top-0 z-10 px-5 py-4 bg-[#162133] border-b border-slate-700/60 flex items-center justify-between">
          <h2 className="text-base font-bold text-white flex items-center gap-2">
            <Tv className="w-4 h-4 text-violet-400" /> Add TV Show
          </h2>
          <button type="button" onClick={onClose} className="text-slate-400 hover:text-white">
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-5 space-y-5">
          {/* Online TMDB TV Lookup */}
          <form onSubmit={handleLookup} className="space-y-2">
            <label className="text-xs font-semibold text-slate-300 block">
              Search TMDB to Auto-Fill (with Streaming Service Detection)
            </label>
            <div className="flex gap-2">
              <input
                type="text"
                value={searchQ}
                onChange={(e) => setSearchQ(e.target.value)}
                placeholder="e.g. Tokyo Vice, Severance, The White Lotus, Shogun..."
                className="flex-1 h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-white focus:outline-none focus:border-violet-400"
              />
              <button
                type="submit"
                disabled={searching}
                className="inline-flex items-center gap-1.5 h-9 px-4 rounded-lg bg-violet-500 hover:bg-violet-400 text-white font-semibold text-xs disabled:opacity-60"
              >
                {searching ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Search className="w-3.5 h-3.5" />}
                Search
              </button>
            </div>
            {hits.length > 0 && (
              <div className="rounded-xl bg-[#0f1726] border border-slate-700/70 divide-y divide-slate-800 max-h-48 overflow-y-auto">
                {fuzzy && (
                  <div className="px-3 py-1.5 text-[10px] font-semibold text-amber-300 bg-amber-500/10">
                    Showing closest fuzzy matches
                  </div>
                )}
                {hits.map((h) => (
                  <button
                    key={h.tmdb_id}
                    type="button"
                    onClick={() => selectHit(h)}
                    className="w-full text-left p-2.5 flex items-center gap-3 hover:bg-slate-800/70 transition-colors"
                  >
                    <div className="w-8 h-12 rounded bg-slate-800 overflow-hidden shrink-0 flex items-center justify-center">
                      {h.poster_proxy_url ? (
                        <img src={h.poster_proxy_url} alt={h.title} className="w-full h-full object-cover" />
                      ) : (
                        <Tv className="w-3.5 h-3.5 text-slate-500" />
                      )}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="text-xs font-semibold text-white truncate">{h.title}</div>
                      <div className="text-[11px] text-slate-400">
                        {h.year || "Unknown year"}
                        {h.tmdb_rating ? ` · ★ ${(h.tmdb_rating / 2).toFixed(1)}` : ""}
                      </div>
                    </div>
                    <span className="text-[11px] font-semibold text-violet-300 shrink-0">Use</span>
                  </button>
                ))}
              </div>
            )}
          </form>

          {loadingDetail && (
            <div className="flex items-center gap-2 text-xs text-violet-300">
              <Loader2 className="w-3.5 h-3.5 animate-spin" /> Loading show details &amp; detecting streaming service...
            </div>
          )}

          {error && (
            <div className="rounded-lg bg-rose-500/15 border border-rose-500/40 px-3 py-2 text-xs text-rose-200">
              {error}
            </div>
          )}

          {/* Main Form — Streaming Service is Primary */}
          <form onSubmit={handleSave} className="space-y-4">
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-slate-200 block">
                Streaming Service <span className="text-violet-300">(Primary)</span>
              </label>
              <div className="flex flex-wrap gap-1.5">
                {STREAMING_SERVICES.map((svc) => (
                  <button
                    key={svc}
                    type="button"
                    onClick={() => setStreamingService(svc)}
                    className={`h-7 px-2.5 rounded-lg text-xs font-medium border transition-colors ${
                      streamingService === svc
                        ? `${serviceStyle(svc).activePill} font-semibold`
                        : "bg-[#0f1726] text-slate-300 border-slate-700 hover:text-white"
                    }`}
                  >
                    {svc}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="text-xs text-slate-300 block mb-1">Title *</label>
                <input
                  type="text"
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Tokyo Vice"
                  className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-white"
                />
              </div>
              <div>
                <label className="text-xs text-slate-300 block mb-1">Watch Status</label>
                <select
                  value={status}
                  onChange={(e) => setStatus(e.target.value as "unwatched" | "watching" | "watched")}
                  className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-white"
                >
                  <option value="unwatched">Unwatched</option>
                  <option value="watching">Watching</option>
                  <option value="watched">Watched</option>
                </select>
              </div>
              <div>
                <label className="text-xs text-slate-300 block mb-1">First Aired</label>
                <input
                  type="text"
                  value={firstAirDate}
                  onChange={(e) => setFirstAirDate(e.target.value)}
                  placeholder="2022-04-07"
                  className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-white"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="text-xs text-slate-300 block mb-1">Seasons</label>
                  <input
                    type="number"
                    min={1}
                    value={seasons}
                    onChange={(e) => setSeasons(e.target.value)}
                    placeholder="2"
                    className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-white"
                  />
                </div>
                <div>
                  <label className="text-xs text-slate-300 block mb-1">My Rating (0–5)</label>
                  <input
                    type="number"
                    min={0.5}
                    max={5}
                    step={0.5}
                    value={personalRating}
                    onChange={(e) => setPersonalRating(e.target.value)}
                    placeholder="4.5"
                    className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-white"
                  />
                </div>
              </div>
            </div>

            <div>
              <label className="text-xs text-slate-300 block mb-1">Notes</label>
              <textarea
                rows={2}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="What you like about this series..."
                className="w-full p-2.5 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-white"
              />
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-slate-700/60">
              <button
                type="button"
                onClick={onClose}
                className="h-9 px-4 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-1.5 h-9 px-5 rounded-lg bg-violet-400 hover:bg-violet-300 text-slate-950 font-semibold text-xs disabled:opacity-60"
              >
                {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
                Save TV Show
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}

function ShowDetailModal({
  show,
  onClose,
  onSaved,
}: {
  show: TvShowItem;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [streamingService, setStreamingService] = useState(show.streaming_service || "HBO / Max");
  const [status, setStatus] = useState<"unwatched" | "watching" | "watched">(show.status || "unwatched");
  const [personalRating, setPersonalRating] = useState(
    show.personal_rating != null ? String(show.personal_rating) : ""
  );
  const [seasons, setSeasons] = useState(show.seasons != null ? String(show.seasons) : "");
  const [notes, setNotes] = useState(show.notes || "");
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const handleSave = async () => {
    setSaving(true);
    try {
      await apiPut(`/api/v2/shows/${show.id}`, {
        streaming_service: streamingService,
        status,
        personal_rating: personalRating ? Number(personalRating) : null,
        seasons: seasons ? Number(seasons) : null,
        notes,
      });
      onSaved();
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!window.confirm(`Remove "${show.title}" from your TV Shows?`)) return;
    setDeleting(true);
    try {
      await apiDelete(`/api/v2/shows/${show.id}`);
      onSaved();
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-xl max-h-[90vh] overflow-y-auto rounded-2xl bg-[#162133] border border-slate-700/70 shadow-2xl">
        <div className="p-5 flex gap-4 border-b border-slate-700/60">
          <div className="w-24 h-36 rounded-xl bg-[#0f1726] border border-slate-700 overflow-hidden shrink-0 flex items-center justify-center">
            {show.poster_proxy_url ? (
              <img src={show.poster_proxy_url} alt={show.title} className="w-full h-full object-cover" />
            ) : (
              <Tv className="w-7 h-7 text-violet-400/60" />
            )}
          </div>
          <div className="flex-1 min-w-0 space-y-1.5">
            <div className="flex items-start justify-between gap-2">
              <h2 className="text-lg font-bold text-white leading-tight">{show.title}</h2>
              <button type="button" onClick={onClose} className="text-slate-400 hover:text-white shrink-0">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="flex flex-wrap items-center gap-1.5 text-xs text-slate-400">
              <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${serviceStyle(streamingService).badge}`}>
                {streamingService}
              </span>
              {show.release_year && <span>{show.release_year}</span>}
              {show.seasons && <span>· {show.seasons} seasons</span>}
              {show.episodes && <span>· {show.episodes} eps</span>}
            </div>
            {show.creator && <div className="text-xs text-slate-400">Creator: {show.creator}</div>}
            {show.overview && <p className="text-xs text-slate-300 leading-relaxed line-clamp-4">{show.overview}</p>}
          </div>
        </div>

        <div className="p-5 space-y-4">
          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-slate-200 block">Streaming Service</label>
            <div className="flex flex-wrap gap-1.5">
              {STREAMING_SERVICES.map((svc) => (
                <button
                  key={svc}
                  type="button"
                  onClick={() => setStreamingService(svc)}
                  className={`h-7 px-2.5 rounded-lg text-xs font-medium border transition-colors ${
                    streamingService === svc
                      ? `${serviceStyle(svc).activePill} font-semibold`
                      : "bg-[#0f1726] text-slate-300 border-slate-700 hover:text-white"
                  }`}
                >
                  {svc}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="text-xs text-slate-300 block mb-1">Status</label>
              <select
                value={status}
                onChange={(e) => setStatus(e.target.value as "unwatched" | "watching" | "watched")}
                className="w-full h-9 px-2.5 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-white"
              >
                <option value="unwatched">Unwatched</option>
                <option value="watching">Watching</option>
                <option value="watched">Watched</option>
              </select>
            </div>
            <div>
              <label className="text-xs text-slate-300 block mb-1">My Rating (0–5)</label>
              <input
                type="number"
                min={0.5}
                max={5}
                step={0.5}
                value={personalRating}
                onChange={(e) => setPersonalRating(e.target.value)}
                className="w-full h-9 px-2.5 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-white"
              />
            </div>
            <div>
              <label className="text-xs text-slate-300 block mb-1">Seasons</label>
              <input
                type="number"
                min={1}
                value={seasons}
                onChange={(e) => setSeasons(e.target.value)}
                className="w-full h-9 px-2.5 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-white"
              />
            </div>
          </div>

          <div>
            <label className="text-xs text-slate-300 block mb-1">Notes</label>
            <textarea
              rows={3}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              className="w-full p-2.5 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-white"
            />
          </div>

          <div className="flex items-center justify-between pt-2 border-t border-slate-700/60">
            <button
              type="button"
              disabled={deleting}
              onClick={handleDelete}
              className="inline-flex items-center gap-1.5 h-9 px-3 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 border border-rose-500/35 text-xs font-medium"
            >
              <Trash2 className="w-3.5 h-3.5" /> Remove
            </button>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={onClose}
                className="h-9 px-4 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={handleSave}
                className="inline-flex items-center gap-1.5 h-9 px-5 rounded-lg bg-violet-400 hover:bg-violet-300 text-slate-950 font-semibold text-xs disabled:opacity-60"
              >
                {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
                Save Changes
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
