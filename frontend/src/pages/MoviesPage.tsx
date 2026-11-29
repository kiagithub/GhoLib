import { Film, Layers, Plus, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { apiGet, type MovieCard } from "../api";
import { MoviePosterCard } from "../components/MediaCards";

const FORMATS = ["", "4K UHD", "Blu-ray", "DVD", "Digital", "VHS", "LaserDisc", "Other"];

export function MoviesPage({ onOpenAddMovie }: { onOpenAddMovie: () => void }) {
  const [allMovies, setAllMovies] = useState<MovieCard[]>([]);
  const [loading, setLoading] = useState(true);
  const [q, setQ] = useState("");
  const [format, setFormat] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [sort, setSort] = useState("recent");
  const [groupEditions, setGroupEditions] = useState(true);

  useEffect(() => {
    setLoading(true);
    const params = new URLSearchParams({ sort, group: groupEditions ? "1" : "0" });
    if (statusFilter) params.set("status", statusFilter);
    apiGet<{ movies: MovieCard[] }>(`/api/v2/movies?${params.toString()}`)
      .then((res) => setAllMovies(res.movies))
      .finally(() => setLoading(false));
  }, [sort, statusFilter, groupEditions]);

  const formatCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const m of allMovies) {
      if (m.media_format) {
        counts[m.media_format] = (counts[m.media_format] || 0) + 1;
      }
    }
    return Object.entries(counts).sort((a, b) => b[1] - a[1]);
  }, [allMovies]);

  const filtered = useMemo(() => {
    const term = q.trim().toLowerCase();
    return allMovies.filter((m) => {
      if (format && m.media_format !== format && !(m.all_formats || []).includes(format)) return false;
      if (term && !m.title.toLowerCase().includes(term) && !m.director.toLowerCase().includes(term)) {
        return false;
      }
      return true;
    });
  }, [allMovies, format, q]);

  return (
    <div className="space-y-5">
      <div className="rounded-2xl bg-[#162133]/90 border border-slate-700/60 p-4 md:p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex items-center gap-2.5">
            <Film className="w-5 h-5 text-teal-400 shrink-0" />
            <h1 className="text-xl font-bold text-white">Movies</h1>
            <span className="inline-flex items-center justify-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-[#1c2a40] text-slate-200 border border-slate-700/60">
              {filtered.length}
            </span>
          </div>
          {formatCounts.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => setFormat("")}
                className={`inline-flex items-center justify-center h-6 px-2.5 rounded-full text-[11px] font-medium leading-none whitespace-nowrap border transition-colors ${
                  format === ""
                    ? "bg-teal-400 text-slate-950 border-teal-400 font-semibold"
                    : "bg-[#101928] text-slate-300 border-slate-700/70 hover:text-white"
                }`}
              >
                All ({allMovies.length})
              </button>
              {formatCounts.map(([fmt, count]) => (
                <button
                  key={fmt}
                  type="button"
                  onClick={() => setFormat(format === fmt ? "" : fmt)}
                  className={`inline-flex items-center justify-center h-6 px-2.5 rounded-full text-[11px] font-medium leading-none whitespace-nowrap border transition-colors ${
                    format === fmt
                      ? "bg-teal-400 text-slate-950 border-teal-400 font-semibold"
                      : "bg-[#101928] text-slate-300 border-slate-700/70 hover:text-white"
                  }`}
                >
                  {fmt} ({count})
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
              placeholder="Filter movies..."
              className="h-9 pl-9 pr-3 rounded-lg bg-[#101928] border border-slate-700/70 text-xs text-slate-100 focus:outline-none focus:border-teal-400/70 w-44 sm:w-52"
            />
          </div>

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
            value={format}
            onChange={(e) => setFormat(e.target.value)}
            className="h-9 px-2.5 rounded-lg bg-[#101928] border border-slate-700/70 text-xs text-slate-200"
          >
            {FORMATS.map((f) => (
              <option key={f || "all"} value={f}>
                {f || "All formats"}
              </option>
            ))}
          </select>

          <select
            value={sort}
            onChange={(e) => setSort(e.target.value)}
            className="h-9 px-2.5 rounded-lg bg-[#101928] border border-slate-700/70 text-xs text-slate-200"
          >
            <option value="recent">Recent</option>
            <option value="title">Title A–Z</option>
            <option value="release">Release Date</option>
            <option value="rating">Rating</option>
          </select>

          <button
            type="button"
            onClick={() => setGroupEditions((v) => !v)}
            className={`inline-flex items-center justify-center gap-1.5 h-9 px-3 rounded-lg text-xs font-medium leading-none whitespace-nowrap border ${
              groupEditions
                ? "bg-teal-400/15 text-teal-200 border-teal-400/35"
                : "bg-[#101928] text-slate-400 border-slate-700/70"
            }`}
          >
            <Layers className="w-3.5 h-3.5 shrink-0" /> Group
          </button>

          <button
            type="button"
            onClick={onOpenAddMovie}
            className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-teal-400 hover:bg-teal-300 text-slate-950 font-semibold text-xs leading-none whitespace-nowrap shrink-0"
          >
            <Plus className="w-3.5 h-3.5 shrink-0" /> Add Movie
          </button>
        </div>
      </div>

      {loading ? (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-5">
          {Array.from({ length: 12 }).map((_, i) => (
            <div key={i} className="aspect-[2/3] rounded-xl bg-[#162133] animate-pulse" />
          ))}
        </div>
      ) : filtered.length > 0 ? (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-5">
          {filtered.map((movie) => (
            <MoviePosterCard key={movie.id} movie={movie} />
          ))}
        </div>
      ) : (
        <div className="p-8 text-center rounded-xl bg-[#162133]/60 border border-slate-700/50 text-xs text-slate-400">
          No movies match your filter.
        </div>
      )}
    </div>
  );
}
