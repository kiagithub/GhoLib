import { Loader2, Search, X } from "lucide-react";
import { useState } from "react";
import { apiGet, apiPost, apiPut } from "../api";

interface TMDBResult {
  tmdb_id: number;
  title: string;
  release_date: string;
  overview: string;
  poster_url?: string;
}

export interface MovieModalInitial {
  id?: number;
  title?: string;
  director?: string;
  release_date?: string;
  genres?: string;
  media_format?: string;
  location?: string;
  edition?: string;
  condition?: string;
  personal_rating?: number | null;
  overview?: string;
  notes?: string;
}

export function AddEditMovieModal({
  open,
  initial,
  onClose,
  onSaved,
}: {
  open: boolean;
  initial?: MovieModalInitial | null;
  onClose: () => void;
  onSaved: (id?: number) => void;
}) {
  const isEdit = Boolean(initial?.id);
  const [searchQ, setSearchQ] = useState("");
  const [searching, setSearching] = useState(false);
  const [results, setResults] = useState<TMDBResult[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const [tmdbId, setTmdbId] = useState<number | null>(null);
  const [title, setTitle] = useState(initial?.title || "");
  const [director, setDirector] = useState(initial?.director || "");
  const [releaseDate, setReleaseDate] = useState(initial?.release_date || "");
  const [genres, setGenres] = useState(initial?.genres || "");
  const [mediaFormat, setMediaFormat] = useState(initial?.media_format || "4K UHD");
  const [location, setLocation] = useState(initial?.location || "");
  const [edition, setEdition] = useState(initial?.edition || "");
  const [condition, setCondition] = useState(initial?.condition || "Good");
  const [rating, setRating] = useState(initial?.personal_rating ? String(initial.personal_rating) : "");
  const [overview, setOverview] = useState(initial?.overview || "");
  const [notes, setNotes] = useState(initial?.notes || "");

  if (!open) return null;

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!searchQ.trim()) return;
    setSearching(true);
    setError("");
    try {
      const res = await apiGet<{ results: TMDBResult[]; error?: string }>(
        `/api/v2/search/movies?q=${encodeURIComponent(searchQ.trim())}`
      );
      if (res.error) setError(res.error);
      setResults(res.results || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "TMDB search failed");
    } finally {
      setSearching(false);
    }
  };

  const applyResult = (r: TMDBResult) => {
    setTmdbId(r.tmdb_id);
    setTitle(r.title);
    setReleaseDate(r.release_date || "");
    setOverview(r.overview || "");
    setResults([]);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) {
      setError("Title is required.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      const payload = {
        tmdb_id: tmdbId,
        title: title.trim(),
        director,
        release_date: releaseDate,
        genres,
        media_format: mediaFormat,
        location,
        edition,
        condition,
        personal_rating: rating ? Number(rating) : null,
        overview,
        notes,
      };
      if (isEdit && initial?.id) {
        await apiPut(`/api/v2/movies/${initial.id}`, payload);
        onSaved(initial.id);
      } else {
        const res = await apiPost<{ id: number }>("/api/v2/movies", payload);
        onSaved(res.id);
      }
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save movie");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div className="fixed inset-0 bg-black/60" onClick={onClose} />
      <div className="relative z-10 w-full max-w-lg h-full bg-[#131d2e] border-l border-slate-700/70 flex flex-col shadow-2xl">
        <div className="h-14 px-5 flex items-center justify-between border-b border-slate-700/70 shrink-0">
          <h2 className="text-base font-bold text-white">{isEdit ? "Edit Movie" : "Add Movie"}</h2>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex items-center justify-center w-8 h-8 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-4 text-xs">
          {!isEdit && (
            <form onSubmit={handleSearch} className="space-y-2">
              <label className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Search TMDB (Auto-fetches Poster, Backdrop, Cast & Trailer)
              </label>
              <div className="flex gap-2">
                <input
                  value={searchQ}
                  onChange={(e) => setSearchQ(e.target.value)}
                  placeholder="Movie title..."
                  className="flex-1 h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                />
                <button
                  type="submit"
                  disabled={searching}
                  className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-teal-400 hover:bg-teal-300 text-slate-950 font-semibold leading-none whitespace-nowrap"
                >
                  {searching ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Search className="w-3.5 h-3.5" />}
                  Search
                </button>
              </div>
              {results.length > 0 && (
                <div className="max-h-48 overflow-y-auto rounded-lg bg-[#0f1726] border border-slate-700/70 divide-y divide-slate-800">
                  {results.map((r) => (
                    <button
                      key={r.tmdb_id}
                      type="button"
                      onClick={() => applyResult(r)}
                      className="w-full p-2.5 flex items-center gap-3 hover:bg-slate-800/70 text-left"
                    >
                      {r.poster_url && (
                        <img src={r.poster_url} alt="" className="w-8 h-12 object-cover rounded shrink-0" />
                      )}
                      <div className="min-w-0">
                        <div className="font-semibold text-white truncate">{r.title}</div>
                        <div className="text-[11px] text-slate-400">{(r.release_date || "").slice(0, 4)}</div>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </form>
          )}

          {error && (
            <div className="p-2.5 rounded-lg bg-rose-500/15 border border-rose-500/35 text-rose-200">{error}</div>
          )}

          <form id="gholib-movie-form" onSubmit={handleSubmit} className="space-y-3">
            <div>
              <label className="block text-slate-400 mb-1">Title *</label>
              <input
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
              />
            </div>

            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="block text-slate-400 mb-1">Format</label>
                <select
                  value={mediaFormat}
                  onChange={(e) => setMediaFormat(e.target.value)}
                  className="w-full h-9 px-2.5 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                >
                  <option value="4K UHD">4K UHD</option>
                  <option value="Blu-ray">Blu-ray</option>
                  <option value="DVD">DVD</option>
                  <option value="Digital">Digital</option>
                  <option value="VHS">VHS</option>
                  <option value="LaserDisc">LaserDisc</option>
                  <option value="Other">Other</option>
                </select>
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Shelf / Room Location</label>
                <input
                  value={location}
                  onChange={(e) => setLocation(e.target.value)}
                  placeholder="e.g. Media Rack 1"
                  className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                />
              </div>
            </div>

            <div className="grid grid-cols-3 gap-2.5">
              <div>
                <label className="block text-slate-400 mb-1">Edition</label>
                <input
                  value={edition}
                  onChange={(e) => setEdition(e.target.value)}
                  placeholder="Steelbook, Criterion..."
                  className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Condition</label>
                <select
                  value={condition}
                  onChange={(e) => setCondition(e.target.value)}
                  className="w-full h-9 px-2 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                >
                  <option value="New">New</option>
                  <option value="Like new">Like new</option>
                  <option value="Good">Good</option>
                  <option value="Fair">Fair</option>
                  <option value="Poor">Poor</option>
                </select>
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Rating (0–5)</label>
                <input
                  type="number"
                  step="0.5"
                  min="0"
                  max="5"
                  value={rating}
                  onChange={(e) => setRating(e.target.value)}
                  className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="block text-slate-400 mb-1">Director</label>
                <input
                  value={director}
                  onChange={(e) => setDirector(e.target.value)}
                  className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Release Date</label>
                <input
                  value={releaseDate}
                  onChange={(e) => setReleaseDate(e.target.value)}
                  placeholder="YYYY-MM-DD"
                  className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                />
              </div>
            </div>

            <div>
              <label className="block text-slate-400 mb-1">Overview</label>
              <textarea
                rows={3}
                value={overview}
                onChange={(e) => setOverview(e.target.value)}
                className="w-full p-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
              />
            </div>

            <div>
              <label className="block text-slate-400 mb-1">Notes</label>
              <textarea
                rows={2}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                className="w-full p-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
              />
            </div>
          </form>
        </div>

        <div className="h-14 px-5 border-t border-slate-700/70 flex items-center justify-end gap-2 shrink-0">
          <button
            type="button"
            onClick={onClose}
            className="inline-flex items-center justify-center h-9 px-4 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-medium leading-none"
          >
            Cancel
          </button>
          <button
            type="submit"
            form="gholib-movie-form"
            disabled={saving}
            className="inline-flex items-center justify-center gap-1.5 h-9 px-4 rounded-lg bg-teal-400 hover:bg-teal-300 text-slate-950 font-semibold text-xs leading-none"
          >
            {saving && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
            {isEdit ? "Save Changes" : "Add Movie"}
          </button>
        </div>
      </div>
    </div>
  );
}
