import {
  ArrowLeft,
  Check,
  Edit3,
  ExternalLink,
  Loader2,
  RefreshCw,
  Star,
  Trash2,
  Tv,
  X,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { apiDelete, apiGet, apiPost, apiPut, type MeResponse, type TvShowItem } from "../api";
import { CompanionReviews } from "../components/CompanionReviews";
import { SimilarTitlesSection } from "../components/SimilarTitlesSection";
import { useCoverAccent } from "../hooks/useCoverAccent";

const SHOW_STATUS_OPTS = [
  { id: "unwatched", label: "Unwatched" },
  { id: "watching", label: "Watching" },
  { id: "watched", label: "Watched" },
] as const;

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

const SERVICE_BADGE: Record<string, string> = {
  "HBO / Max": "bg-violet-500/25 text-violet-200 border-violet-400/45",
  Netflix: "bg-rose-500/25 text-rose-200 border-rose-400/45",
  "Amazon Prime": "bg-sky-500/25 text-sky-200 border-sky-400/45",
  "Apple TV+": "bg-slate-200/20 text-white border-slate-300/45",
  "Disney+": "bg-blue-500/25 text-blue-200 border-blue-400/45",
  Hulu: "bg-emerald-500/25 text-emerald-200 border-emerald-400/45",
  "Paramount+": "bg-indigo-500/25 text-indigo-200 border-indigo-400/45",
  Peacock: "bg-amber-500/25 text-amber-200 border-amber-400/45",
  Other: "bg-slate-700/60 text-slate-200 border-slate-500/45",
};

export function ShowDetailPage({ me, onUpdated }: { me: MeResponse | null; onUpdated: () => void }) {
  const { id } = useParams();
  const navigate = useNavigate();
  const [show, setShow] = useState<TvShowItem | null>(null);
  const [editOpen, setEditOpen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [msg, setMsg] = useState("");

  // Edit modal fields
  const [streamingService, setStreamingService] = useState("HBO / Max");
  const [statusDraft, setStatusDraft] = useState<"unwatched" | "watching" | "watched">("unwatched");
  const [personalRating, setPersonalRating] = useState("");
  const [seasonsDraft, setSeasonsDraft] = useState("");
  const [episodesDraft, setEpisodesDraft] = useState("");
  const [notesDraft, setNotesDraft] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);

  const load = useCallback(() => {
    if (!id) return;
    apiGet<{ ok: boolean; show: TvShowItem }>(`/api/v2/shows/${id}`).then((res) => {
      if (res.show) {
        setShow(res.show);
        setStreamingService(res.show.streaming_service || "HBO / Max");
        setStatusDraft(res.show.status || "unwatched");
        setPersonalRating(res.show.personal_rating != null ? String(res.show.personal_rating) : "");
        setSeasonsDraft(res.show.seasons != null ? String(res.show.seasons) : "");
        setEpisodesDraft(res.show.episodes != null ? String(res.show.episodes) : "");
        setNotesDraft(res.show.notes || "");
      }
    });
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  const accent = useCoverAccent(show?.poster_proxy_url || null);

  const handleStatusChange = async (newStatus: "unwatched" | "watching" | "watched") => {
    if (!show) return;
    const payload: Record<string, unknown> = { status: newStatus };
    if (newStatus === "watching" && show.current_season == null && show.current_episode == null) {
      payload.current_season = 1;
      payload.current_episode = 1;
    }
    const res = await apiPut<{ ok: boolean; show?: TvShowItem }>(`/api/v2/shows/${show.id}`, payload);
    if (res.show) setShow(res.show);
    else setShow((prev) => (prev ? { ...prev, status: newStatus } : prev));
    onUpdated();
  };

  const handleEpisodeProgress = async (nextSeason: number, nextEpisode: number) => {
    if (!show) return;
    const s = Math.max(1, Math.min(99, nextSeason));
    const e = Math.max(1, Math.min(999, nextEpisode));
    const nextStatus = show.status === "unwatched" ? "watching" : show.status;
    const res = await apiPut<{ ok: boolean; show?: TvShowItem }>(`/api/v2/shows/${show.id}`, {
      current_season: s,
      current_episode: e,
      status: nextStatus,
    });
    if (res.show) setShow(res.show);
    onUpdated();
  };

  const handleRefreshTMDB = async () => {
    if (!show) return;
    setRefreshing(true);
    setMsg("Refreshing TMDB metadata & backdrop banner...");
    try {
      const res = await apiPost<{ message: string; show?: TvShowItem }>(`/api/v2/shows/${show.id}/refresh-metadata`);
      setMsg(res.message);
      if (res.show) setShow(res.show);
      else load();
      onUpdated();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Refresh failed");
    } finally {
      setRefreshing(false);
    }
  };

  const handleSaveEdit = async () => {
    if (!show) return;
    setSavingEdit(true);
    try {
      const res = await apiPut<{ ok: boolean; show: TvShowItem }>(`/api/v2/shows/${show.id}`, {
        streaming_service: streamingService,
        status: statusDraft,
        personal_rating: personalRating ? Number(personalRating) : null,
        seasons: seasonsDraft ? Number(seasonsDraft) : null,
        episodes: episodesDraft ? Number(episodesDraft) : null,
        notes: notesDraft,
      });
      if (res.show) setShow(res.show);
      setEditOpen(false);
      setMsg("Saved TV show details.");
      onUpdated();
    } finally {
      setSavingEdit(false);
    }
  };

  const handleDeleteShow = async () => {
    if (!show) return;
    if (!window.confirm(`Delete "${show.title}"?\n\nThis will permanently remove this TV show from your library.`)) {
      return;
    }
    setDeleting(true);
    setMsg("Deleting TV show...");
    try {
      await apiDelete(`/api/v2/shows/${show.id}`);
      onUpdated();
      navigate("/shows");
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Delete failed");
      setDeleting(false);
    }
  };

  if (!show) {
    return <div className="p-6 text-xs text-slate-400">Loading TV show...</div>;
  }

  const bannerUrl = show.backdrop_proxy_url || "";

  return (
    <div className="space-y-4 max-w-5xl">
      <Link
        to="/shows"
        className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-300 hover:text-white"
      >
        <ArrowLeft className="w-3.5 h-3.5" /> Back to TV Shows
      </Link>

      {/* Hero Card with Top Backdrop Banner (mirrors MovieDetailPage) */}
      <div
        className="rounded-2xl border overflow-hidden shadow-xl shadow-black/30 transition-all duration-500"
        style={{
          backgroundColor: "#162133",
          backgroundImage: `radial-gradient(ellipse 85% 65% at 15% 20%, rgba(${accent}, 0.32), transparent 72%)`,
          borderColor: `rgba(${accent}, 0.38)`,
        }}
      >
        {bannerUrl ? (
          <div className="h-52 md:h-72 w-full relative overflow-hidden bg-[#101928]">
            <img src={bannerUrl} alt="" className="w-full h-full object-cover opacity-75" />
            <div
              className="absolute inset-0"
              style={{
                background:
                  "linear-gradient(180deg, rgba(15, 23, 38, 0.1) 0%, rgba(22, 33, 51, 0.72) 72%, rgba(22, 33, 51, 1) 100%)",
              }}
            />
          </div>
        ) : (
          <div
            className="h-32 md:h-40 w-full relative overflow-hidden"
            style={{
              background: `linear-gradient(135deg, rgba(${accent}, 0.45) 0%, rgba(15, 23, 38, 0.9) 65%, rgba(22, 33, 51, 1) 100%)`,
            }}
          />
        )}

        <div className="p-5 md:p-7 flex flex-col md:flex-row gap-6 -mt-20 relative z-10">
          <div className="w-44 md:w-52 shrink-0 mx-auto md:mx-0">
            <div className="aspect-[2/3] rounded-xl overflow-hidden bg-[#101928] border border-slate-600/70 shadow-2xl">
              {show.poster_proxy_url ? (
                <img src={show.poster_proxy_url} alt={show.title} className="w-full h-full object-cover" />
              ) : (
                <div className="w-full h-full flex items-center justify-center text-slate-500">
                  <Tv className="w-12 h-12" />
                </div>
              )}
            </div>
          </div>

          <div className="flex-1 min-w-0 space-y-4 md:pt-8">
            <div>
              <h1 className="text-2xl md:text-3xl font-bold text-white leading-tight">{show.title}</h1>
              {show.tagline && <p className="text-sm italic text-slate-300 mt-1">{show.tagline}</p>}
            </div>

            {/* Watch status + Episode Progress Tracker */}
            <div className="flex flex-wrap items-center gap-2.5">
              <div className="inline-flex items-center rounded-lg bg-[#0f1726]/85 border border-slate-700/70 p-0.5 text-xs">
                {SHOW_STATUS_OPTS.map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => handleStatusChange(opt.id)}
                    className={`inline-flex items-center justify-center h-7 px-3 rounded-md leading-none whitespace-nowrap transition-colors ${
                      show.status === opt.id
                        ? "bg-violet-400 text-slate-950 font-semibold"
                        : "text-slate-300 hover:text-white"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>

              <div className="inline-flex items-center gap-1.5 rounded-lg bg-[#0f1726]/90 border border-violet-400/35 px-2.5 h-8 text-xs">
                <span className="text-[11px] font-bold text-violet-300">S</span>
                <input
                  type="number"
                  min={1}
                  max={99}
                  value={show.current_season ?? 1}
                  onChange={(e) => handleEpisodeProgress(Number(e.target.value) || 1, show.current_episode ?? 1)}
                  title="Current season"
                  className="w-10 h-6 px-1 rounded bg-[#162133] border border-slate-700 text-center text-white font-semibold tabular-nums text-xs"
                />
                <span className="text-[11px] font-bold text-violet-300">E</span>
                <input
                  type="number"
                  min={1}
                  max={999}
                  value={show.current_episode ?? 1}
                  onChange={(e) => handleEpisodeProgress(show.current_season ?? 1, Number(e.target.value) || 1)}
                  title="Current episode"
                  className="w-11 h-6 px-1 rounded bg-[#162133] border border-slate-700 text-center text-white font-semibold tabular-nums text-xs"
                />
                <button
                  type="button"
                  onClick={() => handleEpisodeProgress(show.current_season ?? 1, (show.current_episode ?? 0) + 1)}
                  title="Advance to next episode"
                  className="h-6 px-2 rounded bg-violet-400/20 hover:bg-violet-400/35 text-violet-200 font-semibold text-[11px] transition-colors"
                >
                  +1 Ep
                </button>
                <button
                  type="button"
                  onClick={() => handleEpisodeProgress((show.current_season ?? 1) + 1, 1)}
                  title="Start next season (Episode 1)"
                  className="h-6 px-2 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 font-medium text-[11px] transition-colors"
                >
                  Next S
                </button>
              </div>
            </div>

            {/* Primary Streaming Service + Metadata Badges */}
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-200">
              <span
                className={`inline-flex items-center px-2.5 py-1 rounded-md font-semibold leading-none border ${
                  SERVICE_BADGE[show.streaming_service] || SERVICE_BADGE.Other
                }`}
              >
                {show.streaming_service}
              </span>
              {show.first_air_date && (
                <span className="inline-flex items-center px-2.5 py-1 rounded-md bg-[#0f1726]/80 leading-none border border-slate-700/60">
                  {show.first_air_date}
                </span>
              )}
              {show.seasons != null && (
                <span className="inline-flex items-center px-2.5 py-1 rounded-md bg-[#0f1726]/80 leading-none border border-slate-700/60">
                  {show.seasons} {show.seasons === 1 ? "Season" : "Seasons"}
                  {show.episodes ? ` · ${show.episodes} eps` : ""}
                </span>
              )}
              {show.rating != null && (
                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-[#0f1726]/80 text-amber-300 font-semibold leading-none border border-slate-700/60">
                  <Star className="w-3.5 h-3.5 fill-amber-300 shrink-0" />
                  {show.rating.toFixed(1)}
                </span>
              )}
            </div>

            {/* Action Buttons */}
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setEditOpen(true)}
                className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-[#0f1726]/85 hover:bg-slate-800 text-slate-100 text-xs font-medium leading-none whitespace-nowrap border border-slate-600/70 shrink-0"
              >
                <Edit3 className="w-3.5 h-3.5 shrink-0" /> Edit
              </button>
              {(me?.user.can_delete || me?.user.can_edit) && (
                <button
                  type="button"
                  disabled={deleting}
                  onClick={handleDeleteShow}
                  className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 text-xs font-medium leading-none whitespace-nowrap border border-rose-500/40 shrink-0 disabled:opacity-60"
                >
                  {deleting ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                  ) : (
                    <Trash2 className="w-3.5 h-3.5 shrink-0" />
                  )}
                  Delete
                </button>
              )}
              <button
                type="button"
                disabled={refreshing}
                onClick={handleRefreshTMDB}
                className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-[#0f1726]/85 hover:bg-slate-800 text-violet-300 text-xs font-medium leading-none whitespace-nowrap border border-violet-400/35 shrink-0"
              >
                {refreshing ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                ) : (
                  <RefreshCw className="w-3.5 h-3.5 shrink-0" />
                )}
                Refresh TMDB
              </button>
              {show.trailer_url && (
                <a
                  href={show.trailer_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-violet-400 hover:bg-violet-300 text-slate-950 font-semibold text-xs leading-none whitespace-nowrap shrink-0"
                >
                  <ExternalLink className="w-3.5 h-3.5 shrink-0" /> Watch Trailer
                </a>
              )}
            </div>

            {msg && <div className="text-xs text-violet-300 font-medium">{msg}</div>}

            {show.overview && (
              <p className="text-sm text-slate-200 leading-relaxed pt-1">{show.overview}</p>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs pt-2 border-t border-slate-700/50">
              {show.creator && (
                <div>
                  <span className="text-slate-400 block">Creator</span>
                  <span className="text-slate-100 font-medium">{show.creator}</span>
                </div>
              )}
              {show.genres && (
                <div>
                  <span className="text-slate-400 block">Genres</span>
                  <span className="text-slate-100 font-medium">{show.genres}</span>
                </div>
              )}
              {show.cast_members && (
                <div className="sm:col-span-2">
                  <span className="text-slate-400 block">Cast</span>
                  <span className="text-slate-200">{show.cast_members}</span>
                </div>
              )}
              {show.notes && (
                <div className="sm:col-span-2">
                  <span className="text-slate-400 block">My Notes</span>
                  <span className="text-slate-200 whitespace-pre-line">{show.notes}</span>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Companion Reviews (Spoiler-Free + Spoiler Blur + Download Online Reviews from TMDB) */}
      <CompanionReviews kind="tv" itemId={show.id} title={show.title} />

      <SimilarTitlesSection kind="tv" itemId={show.id} onWishlistUpdated={onUpdated} />

      {/* Edit Modal */}
      {editOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setEditOpen(false)}
        >
          <div
            className="w-full max-w-lg rounded-2xl bg-[#162133] border border-slate-700/70 shadow-2xl p-5 space-y-4"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <h2 className="text-base font-bold text-white">Edit {show.title}</h2>
              <button type="button" onClick={() => setEditOpen(false)} className="text-slate-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>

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
                        ? "bg-violet-400 text-slate-950 border-violet-300 font-semibold"
                        : "bg-[#0f1726] text-slate-300 border-slate-700 hover:text-white"
                    }`}
                  >
                    {svc}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              <div>
                <label className="text-xs text-slate-300 block mb-1">Status</label>
                <select
                  value={statusDraft}
                  onChange={(e) => setStatusDraft(e.target.value as "unwatched" | "watching" | "watched")}
                  className="w-full h-9 px-2 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-white"
                >
                  <option value="unwatched">Unwatched</option>
                  <option value="watching">Watching</option>
                  <option value="watched">Watched</option>
                </select>
              </div>
              <div>
                <label className="text-xs text-slate-300 block mb-1">My Rating</label>
                <input
                  type="number"
                  min={0.5}
                  max={5}
                  step={0.5}
                  value={personalRating}
                  onChange={(e) => setPersonalRating(e.target.value)}
                  placeholder="4.5"
                  className="w-full h-9 px-2.5 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-white"
                />
              </div>
              <div>
                <label className="text-xs text-slate-300 block mb-1">Seasons</label>
                <input
                  type="number"
                  min={1}
                  value={seasonsDraft}
                  onChange={(e) => setSeasonsDraft(e.target.value)}
                  className="w-full h-9 px-2.5 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-white"
                />
              </div>
              <div>
                <label className="text-xs text-slate-300 block mb-1">Episodes</label>
                <input
                  type="number"
                  min={1}
                  value={episodesDraft}
                  onChange={(e) => setEpisodesDraft(e.target.value)}
                  className="w-full h-9 px-2.5 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-white"
                />
              </div>
            </div>

            <div>
              <label className="text-xs text-slate-300 block mb-1">Notes</label>
              <textarea
                rows={3}
                value={notesDraft}
                onChange={(e) => setNotesDraft(e.target.value)}
                className="w-full p-2.5 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-white"
              />
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-slate-700/60">
              <button
                type="button"
                onClick={() => setEditOpen(false)}
                className="h-9 px-4 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={savingEdit}
                onClick={handleSaveEdit}
                className="inline-flex items-center gap-1.5 h-9 px-5 rounded-lg bg-violet-400 hover:bg-violet-300 text-slate-950 font-semibold text-xs disabled:opacity-60"
              >
                {savingEdit ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
                Save Changes
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
