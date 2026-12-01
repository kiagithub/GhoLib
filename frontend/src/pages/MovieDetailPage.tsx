import {
  ArrowLeft,
  Clock,
  Edit3,
  ExternalLink,
  Film,
  Layers,
  Loader2,
  RefreshCw,
  Star,
  Trash2,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { apiDelete, apiGet, apiPost, type MeResponse } from "../api";
import { AddEditMovieModal } from "../components/AddEditMovieModal";
import { CompanionReviews } from "../components/CompanionReviews";
import { SimilarTitlesSection } from "../components/SimilarTitlesSection";
import { useCoverAccent } from "../hooks/useCoverAccent";

interface MovieDetail {
  id: number;
  title: string;
  tagline: string;
  overview: string;
  release_date: string;
  runtime: number | null;
  director: string;
  cast_members: string;
  genres: string;
  content_rating: string;
  media_format: string;
  location: string;
  edition: string;
  condition: string;
  notes: string;
  personal_rating: number | null;
  tmdb_rating: number | null;
  trailer_url: string;
  poster_url: string | null;
  backdrop_url: string | null;
  edit_url: string;
  status: string;
  progress_pct: number;
  other_editions?: { id: number; media_format: string; location: string; edition: string }[];
  play_links?: { name: string; url: string }[];
}

const MOVIE_STATUS_OPTS = [
  { id: "unwatched", label: "Unwatched" },
  { id: "watching", label: "Watching" },
  { id: "watched", label: "Watched" },
];

export function MovieDetailPage({ me, onUpdated }: { me: MeResponse | null; onUpdated: () => void }) {
  const { id } = useParams();
  const navigate = useNavigate();
  const [movie, setMovie] = useState<MovieDetail | null>(null);
  const [editOpen, setEditOpen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [msg, setMsg] = useState("");

  const load = useCallback(() => {
    if (!id) return;
    apiGet<MovieDetail>(`/api/v2/movies/${id}`).then(setMovie);
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  const accent = useCoverAccent(movie?.poster_url);

  const handleStatusChange = async (newStatus: string) => {
    if (!movie) return;
    const pct = newStatus === "watched" ? 100 : newStatus === "watching" ? 50 : 0;
    setMovie((prev) => (prev ? { ...prev, status: newStatus, progress_pct: pct } : prev));
    await apiPost(`/api/v2/status/movie/${movie.id}`, { status: newStatus, progress_pct: pct });
  };

  const handleRefreshTMDB = async () => {
    if (!movie) return;
    setRefreshing(true);
    setMsg("Refreshing TMDB metadata & artwork...");
    try {
      const res = await apiPost<{ message: string }>(`/api/v2/movies/${movie.id}/refresh-metadata`);
      setMsg(res.message);
      load();
      onUpdated();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Refresh failed");
    } finally {
      setRefreshing(false);
    }
  };

  const handleDeleteMovie = async () => {
    if (!movie) return;
    if (!window.confirm(`Delete "${movie.title}"?\n\nThis will permanently remove this movie from your library.`)) {
      return;
    }
    setDeleting(true);
    setMsg("Deleting movie...");
    try {
      await apiDelete<{ ok: boolean; message: string }>(`/api/v2/movies/${movie.id}`);
      onUpdated();
      navigate("/movies");
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Delete failed");
      setDeleting(false);
    }
  };

  if (!movie) {
    return <div className="p-6 text-xs text-slate-400">Loading movie...</div>;
  }

  return (
    <div className="space-y-4 max-w-5xl">
      <Link
        to="/movies"
        className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-300 hover:text-white"
      >
        <ArrowLeft className="w-3.5 h-3.5" /> Back to Movies
      </Link>

      <div
        className="rounded-2xl border overflow-hidden shadow-xl shadow-black/30 transition-all duration-500"
        style={{
          backgroundColor: "#162133",
          backgroundImage: `radial-gradient(ellipse 85% 65% at 15% 20%, rgba(${accent}, 0.32), transparent 72%)`,
          borderColor: `rgba(${accent}, 0.38)`,
        }}
      >
        {movie.backdrop_url && (
          <div className="h-52 md:h-72 w-full relative overflow-hidden bg-[#101928]">
            <img src={movie.backdrop_url} alt="" className="w-full h-full object-cover opacity-75" />
            <div
              className="absolute inset-0"
              style={{
                background:
                  "linear-gradient(180deg, rgba(15, 23, 38, 0.1) 0%, rgba(22, 33, 51, 0.72) 72%, rgba(22, 33, 51, 1) 100%)",
              }}
            />
          </div>
        )}

        <div className={`p-5 md:p-7 flex flex-col md:flex-row gap-6 ${movie.backdrop_url ? "-mt-20 relative z-10" : ""}`}>
          <div className="w-44 md:w-52 shrink-0 mx-auto md:mx-0">
            <div className="aspect-[2/3] rounded-xl overflow-hidden bg-[#101928] border border-slate-600/70 shadow-2xl">
              {movie.poster_url ? (
                <img src={movie.poster_url} alt={movie.title} className="w-full h-full object-cover" />
              ) : (
                <div className="w-full h-full flex items-center justify-center text-slate-500">
                  <Film className="w-12 h-12" />
                </div>
              )}
            </div>
          </div>

          <div className="flex-1 min-w-0 space-y-4 md:pt-8">
            <div>
              <h1 className="text-2xl md:text-3xl font-bold text-white leading-tight">{movie.title}</h1>
              {movie.tagline && <p className="text-sm italic text-slate-300 mt-1">{movie.tagline}</p>}
            </div>

            {/* Watch status */}
            <div className="inline-flex items-center rounded-lg bg-[#0f1726]/85 border border-slate-700/70 p-0.5 text-xs">
              {MOVIE_STATUS_OPTS.map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => handleStatusChange(opt.id)}
                  className={`inline-flex items-center justify-center h-7 px-3 rounded-md leading-none whitespace-nowrap transition-colors ${
                    movie.status === opt.id
                      ? "bg-teal-400 text-slate-950 font-semibold"
                      : "text-slate-300 hover:text-white"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>

            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-200">
              {movie.media_format && (
                <span className="inline-flex items-center px-2.5 py-1 rounded-md bg-teal-400/20 text-teal-200 font-semibold leading-none border border-teal-400/35">
                  {movie.media_format}
                </span>
              )}
              {movie.release_date && (
                <span className="inline-flex items-center px-2.5 py-1 rounded-md bg-[#0f1726]/80 leading-none border border-slate-700/60">
                  {movie.release_date}
                </span>
              )}
              {movie.runtime && (
                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-[#0f1726]/80 leading-none border border-slate-700/60">
                  <Clock className="w-3.5 h-3.5 shrink-0" /> {movie.runtime}m
                </span>
              )}
              {(movie.personal_rating || movie.tmdb_rating) && (
                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-[#0f1726]/80 text-amber-300 font-semibold leading-none border border-slate-700/60">
                  <Star className="w-3.5 h-3.5 fill-amber-300 shrink-0" />
                  {movie.personal_rating ? movie.personal_rating.toFixed(1) : (Number(movie.tmdb_rating) / 2).toFixed(1)}
                </span>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setEditOpen(true)}
                className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-[#0f1726]/85 hover:bg-slate-800 text-slate-100 text-xs font-medium leading-none whitespace-nowrap border border-slate-600/70 shrink-0"
              >
                <Edit3 className="w-3.5 h-3.5 shrink-0" /> Edit
              </button>
              {me?.user.can_delete && (
                <button
                  type="button"
                  disabled={deleting}
                  onClick={handleDeleteMovie}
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
                className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-[#0f1726]/85 hover:bg-slate-800 text-teal-300 text-xs font-medium leading-none whitespace-nowrap border border-teal-400/35 shrink-0"
              >
                {refreshing ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                ) : (
                  <RefreshCw className="w-3.5 h-3.5 shrink-0" />
                )}
                Refresh TMDB
              </button>
              {movie.trailer_url && (
                <a
                  href={movie.trailer_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-teal-400 hover:bg-teal-300 text-slate-950 font-semibold text-xs leading-none whitespace-nowrap shrink-0"
                >
                  <ExternalLink className="w-3.5 h-3.5 shrink-0" /> Trailer
                </a>
              )}
              {movie.play_links?.map((pl) => (
                <a
                  key={pl.name}
                  href={pl.url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-amber-400/20 hover:bg-amber-400/30 text-amber-200 text-xs font-semibold leading-none whitespace-nowrap border border-amber-400/35 shrink-0"
                >
                  <ExternalLink className="w-3.5 h-3.5 shrink-0" /> Play in {pl.name}
                </a>
              ))}
            </div>

            {msg && <div className="text-xs text-teal-300">{msg}</div>}

            {movie.other_editions && movie.other_editions.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="inline-flex items-center gap-1 text-slate-400 font-medium">
                  <Layers className="w-3.5 h-3.5" /> Other Owned Copies:
                </span>
                {movie.other_editions.map((ed) => (
                  <Link
                    key={ed.id}
                    to={`/movies/${ed.id}`}
                    className="inline-flex items-center px-2.5 py-1 rounded-md bg-[#0f1726]/85 hover:bg-slate-800 text-teal-300 border border-slate-700/70 leading-none"
                  >
                    {ed.media_format}
                    {ed.edition ? ` (${ed.edition})` : ""}
                    {ed.location ? ` · ${ed.location}` : ""}
                  </Link>
                ))}
              </div>
            )}

            {movie.overview && <p className="text-sm leading-relaxed text-slate-200">{movie.overview}</p>}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-3 border-t border-slate-700/60 text-xs text-slate-400">
              {movie.director && (
                <div>
                  <span className="text-slate-400">Director:</span>{" "}
                  <span className="text-slate-100 font-medium">{movie.director}</span>
                </div>
              )}
              {movie.genres && (
                <div>
                  <span className="text-slate-400">Genres:</span>{" "}
                  <span className="text-slate-100 font-medium">{movie.genres}</span>
                </div>
              )}
              {movie.location && (
                <div>
                  <span className="text-slate-400">Shelf / Location:</span>{" "}
                  <span className="text-slate-100 font-medium">{movie.location}</span>
                </div>
              )}
              {movie.edition && (
                <div>
                  <span className="text-slate-400">Edition:</span>{" "}
                  <span className="text-slate-100 font-medium">{movie.edition}</span>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      <CompanionReviews kind="movie" itemId={movie.id} title={movie.title} />

      <SimilarTitlesSection kind="movie" itemId={movie.id} onWishlistUpdated={onUpdated} />

      {editOpen && (
        <AddEditMovieModal
          open={editOpen}
          initial={movie}
          onClose={() => setEditOpen(false)}
          onSaved={() => {
            load();
            onUpdated();
          }}
        />
      )}
    </div>
  );
}
