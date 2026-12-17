import { ArrowRight, BookOpen, Film, Plus, Star, Tablet, Tv } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiGet, type BookCard, type MeResponse, type MovieCard, type TvShowItem } from "../api";
import { GhoLibEmoji, GhoLibMascot } from "../components/GhoLibMascot";
import { BookCoverCard, MoviePosterCard } from "../components/MediaCards";

interface HomeData {
  recent_books: BookCard[];
  recent_movies: MovieCard[];
  recent_shows?: TvShowItem[];
  in_progress_books?: BookCard[];
  in_progress_movies?: MovieCard[];
  in_progress_shows?: TvShowItem[];
}

const SHOW_SERVICE_BADGE: Record<string, string> = {
  "HBO / Max": "bg-violet-600/90 text-white border border-violet-400/50",
  Netflix: "bg-rose-600/90 text-white border border-rose-400/50",
  "Amazon Prime": "bg-sky-600/90 text-white border border-sky-400/50",
  "Apple TV+": "bg-slate-200/95 text-slate-950 border border-white/60",
  "Disney+": "bg-blue-600/90 text-white border border-blue-400/50",
  Hulu: "bg-emerald-600/90 text-white border border-emerald-400/50",
  "Paramount+": "bg-indigo-600/90 text-white border border-indigo-400/50",
  Peacock: "bg-amber-500/90 text-slate-950 border border-amber-300/60",
  Other: "bg-slate-700/90 text-slate-100 border border-slate-500/50",
};

function HomeShowCard({ show }: { show: TvShowItem }) {
  const [imgFailed, setImgFailed] = useState(false);
  return (
    <Link to={`/shows/${show.id}`} className="group block space-y-2">
      <div className="relative aspect-[2/3] rounded-xl overflow-hidden bg-[#162133] border border-slate-700/60 group-hover:border-violet-400/70 transition-all shadow-md group-hover:-translate-y-0.5">
        {show.poster_proxy_url && !imgFailed ? (
          <img
            src={show.poster_proxy_url}
            alt={show.title}
            loading="lazy"
            className="w-full h-full object-cover"
            onError={() => setImgFailed(true)}
          />
        ) : (
          <div className="w-full h-full flex flex-col items-center justify-center gap-2 p-3 text-center bg-gradient-to-br from-[#162133] to-[#0f1726]">
            <Tv className="w-8 h-8 text-violet-400/60" />
            <span className="text-xs font-semibold text-slate-300 line-clamp-3">{show.title}</span>
          </div>
        )}
        <div className="absolute top-2 left-2">
          <span
            className={`inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-bold shadow-sm backdrop-blur-sm ${
              SHOW_SERVICE_BADGE[show.streaming_service] || SHOW_SERVICE_BADGE.Other
            }`}
          >
            {show.streaming_service}
          </span>
        </div>
        {show.rating != null && (
          <div className="absolute top-2 right-2">
            <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-md text-[10px] font-bold bg-slate-950/80 text-amber-300 border border-amber-400/30">
              <Star className="w-2.5 h-2.5 fill-amber-300" /> {show.rating.toFixed(1)}
            </span>
          </div>
        )}
        {show.episode_progress && show.status !== "watched" && (
          <div className="absolute bottom-2 left-2">
            <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-amber-400/95 text-slate-950 tabular-nums">
              {show.episode_progress}
            </span>
          </div>
        )}
      </div>
      <div className="space-y-0.5 px-0.5">
        <div className="text-xs font-semibold text-slate-100 truncate group-hover:text-violet-300 transition-colors">
          {show.title}
        </div>
        <div className="text-[11px] text-slate-400 truncate">
          {[show.release_year, show.seasons ? `${show.seasons} ${show.seasons === 1 ? "season" : "seasons"}` : ""]
            .filter(Boolean)
            .join(" · ") || show.streaming_service}
        </div>
      </div>
    </Link>
  );
}

export function HomePage({
  refreshTick = 0,
  me,
  kindleConnected,
  onOpenAddBook,
  onOpenAddMovie,
}: {
  refreshTick?: number;
  me: MeResponse | null;
  kindleConnected: boolean;
  onOpenAddBook: () => void;
  onOpenAddMovie: () => void;
}) {
  const [data, setData] = useState<HomeData | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiGet<HomeData>("/api/v2/home")
      .then(setData)
      .finally(() => setLoading(false));
  }, [refreshTick]);

  const hasInProgress =
    (data?.in_progress_books?.length ?? 0) > 0 ||
    (data?.in_progress_movies?.length ?? 0) > 0 ||
    (data?.in_progress_shows?.length ?? 0) > 0;

  return (
    <div className="space-y-6">
      {/* Useful GhoLib Overview Header */}
      <div className="rounded-2xl bg-[#162133]/90 border border-slate-700/60 p-5 flex flex-wrap items-center justify-between gap-4 shadow-lg shadow-black/20">
        <div className="flex items-center gap-3.5 min-w-0">
          <GhoLibMascot className="w-12 h-12 rounded-2xl" />
          <div className="min-w-0">
            <h1 className="text-xl font-bold text-white tracking-tight leading-tight">
              Welcome back{me?.user.name ? `, ${me.user.name}` : ""}
            </h1>
            <p className="text-xs text-slate-300 mt-1">
              <strong>{me?.counts.books ?? 0}</strong> books ({me?.counts.calibre_books ?? 0} ebooks ·{" "}
              {me?.counts.personal_books ?? 0} personal) · <strong>{me?.counts.movies ?? 0}</strong> movies ·{" "}
              <strong>{me?.counts.shows ?? 0}</strong> TV shows ·{" "}
              <strong>{me?.counts.wishlist_total ?? me?.counts.wishlist_open ?? 0}</strong> wishlist{" "}
              {(me?.counts.wishlist_total ?? me?.counts.wishlist_open) === 1 ? "item" : "items"}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <Link
            to="/kindle"
            className={`inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg text-xs font-semibold leading-none whitespace-nowrap border shrink-0 ${
              kindleConnected
                ? "bg-emerald-400/20 text-emerald-200 border-emerald-400/40 hover:bg-emerald-400/30"
                : "bg-[#101928] text-slate-300 border-slate-700/70 hover:text-white"
            }`}
          >
            <Tablet className="w-3.5 h-3.5 shrink-0" />
            {kindleConnected ? "Kindle Connected" : "Kindle Hub"}
          </Link>
          <button
            type="button"
            onClick={onOpenAddBook}
            className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-semibold text-xs leading-none whitespace-nowrap shrink-0"
          >
            <Plus className="w-3.5 h-3.5 shrink-0" /> Add Book
          </button>
          <button
            type="button"
            onClick={onOpenAddMovie}
            className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-teal-400 hover:bg-teal-300 text-slate-950 font-semibold text-xs leading-none whitespace-nowrap shrink-0"
          >
            <Plus className="w-3.5 h-3.5 shrink-0" /> Add Movie
          </button>
          <Link
            to="/shows"
            className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-violet-400 hover:bg-violet-300 text-slate-950 font-semibold text-xs leading-none whitespace-nowrap shrink-0"
          >
            <Tv className="w-3.5 h-3.5 shrink-0" /> TV Shows
          </Link>
        </div>
      </div>

      {/* Compact Stats Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
        <Link
          to="/books"
          className="p-3.5 rounded-xl bg-[#162133]/85 border border-slate-700/50 hover:border-amber-400/50 flex items-center justify-between transition-colors"
        >
          <div>
            <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">Books</div>
            <div className="text-2xl font-bold text-white mt-0.5">{me?.counts.books ?? "—"}</div>
          </div>
          <BookOpen className="w-5 h-5 text-amber-400/90 shrink-0" />
        </Link>
        <Link
          to="/movies"
          className="p-3.5 rounded-xl bg-[#162133]/85 border border-slate-700/50 hover:border-teal-400/50 flex items-center justify-between transition-colors"
        >
          <div>
            <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">Movies</div>
            <div className="text-2xl font-bold text-white mt-0.5">{me?.counts.movies ?? "—"}</div>
          </div>
          <Film className="w-5 h-5 text-teal-400/90 shrink-0" />
        </Link>
        <Link
          to="/shows"
          className="p-3.5 rounded-xl bg-[#162133]/85 border border-slate-700/50 hover:border-violet-400/50 flex items-center justify-between transition-colors"
        >
          <div>
            <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">TV Shows</div>
            <div className="text-2xl font-bold text-white mt-0.5">{me?.counts.shows ?? 0}</div>
          </div>
          <Tv className="w-5 h-5 text-violet-400/90 shrink-0" />
        </Link>
        <Link
          to="/kindle"
          className="p-3.5 rounded-xl bg-[#162133]/85 border border-slate-700/50 hover:border-emerald-400/50 flex items-center justify-between transition-colors"
        >
          <div>
            <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">Kindle Hub</div>
            <div className={`text-sm font-bold mt-1.5 ${kindleConnected ? "text-emerald-400" : "text-slate-400"}`}>
              {kindleConnected ? "Connected" : "Standby"}
            </div>
          </div>
          <Tablet className={`w-5 h-5 shrink-0 ${kindleConnected ? "text-emerald-400" : "text-slate-500"}`} />
        </Link>
        <Link
          to="/wishlist"
          className="p-3.5 rounded-xl bg-[#162133]/85 border border-slate-700/50 hover:border-amber-400/50 flex items-center justify-between transition-colors"
        >
          <div>
            <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">Wishlist</div>
            <div className="text-2xl font-bold text-white mt-0.5">
              {me?.counts.wishlist_total ?? me?.counts.wishlist_open ?? "—"}
            </div>
          </div>
          <span className="text-xs text-slate-400 font-medium">Total</span>
        </Link>
      </div>

      {/* Currently Reading & Watching */}
      {data && hasInProgress && (
        <section className="space-y-3">
          <h2 className="text-base font-bold tracking-tight text-white">Currently Reading &amp; Watching</h2>
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-5">
            {(data.in_progress_books || []).map((book) => (
              <BookCoverCard key={`prog-b-${book.source}-${book.id}`} book={book} />
            ))}
            {(data.in_progress_movies || []).map((movie) => (
              <MoviePosterCard key={`prog-m-${movie.id}`} movie={movie} />
            ))}
            {(data.in_progress_shows || []).map((show) => (
              <HomeShowCard key={`prog-s-${show.id}`} show={show} />
            ))}
          </div>
        </section>
      )}

      {/* Recent Books */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-bold tracking-tight text-white inline-flex items-center gap-2">
            <GhoLibEmoji name="reading" className="w-6 h-6" /> Recent Books
          </h2>
          <Link
            to="/books"
            className="inline-flex items-center gap-1 text-xs font-medium text-amber-300 hover:text-amber-200 whitespace-nowrap"
          >
            View all <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>
        {loading ? (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-5">
            {Array.from({ length: 6 }).map((_, i) => (
              <div key={i} className="aspect-[2/3] rounded-xl bg-[#162133] animate-pulse" />
            ))}
          </div>
        ) : data && data.recent_books.length > 0 ? (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-5">
            {data.recent_books.map((book) => (
              <BookCoverCard key={`${book.source}-${book.id}`} book={book} />
            ))}
          </div>
        ) : (
          <div className="p-6 rounded-xl bg-[#162133]/60 border border-slate-700/50 text-xs text-slate-400">
            No books yet. Connect your Kindle or add a book to get started.
          </div>
        )}
      </section>

      {/* Recent Movies */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-bold tracking-tight text-white inline-flex items-center gap-2">
            <GhoLibEmoji name="excited" className="w-6 h-6" /> Recent Movies
          </h2>
          <Link
            to="/movies"
            className="inline-flex items-center gap-1 text-xs font-medium text-teal-300 hover:text-teal-200 whitespace-nowrap"
          >
            View all <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>
        {loading ? (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-5">
            {Array.from({ length: 6 }).map((_, i) => (
              <div key={i} className="aspect-[2/3] rounded-xl bg-[#162133] animate-pulse" />
            ))}
          </div>
        ) : data && data.recent_movies.length > 0 ? (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-5">
            {data.recent_movies.map((movie) => (
              <MoviePosterCard key={movie.id} movie={movie} />
            ))}
          </div>
        ) : (
          <div className="p-6 rounded-xl bg-[#162133]/60 border border-slate-700/50 text-xs text-slate-400">
            No movies yet. Use Add Movie to search TMDB or add a disc.
          </div>
        )}
      </section>

      {/* Recent TV Shows */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-bold tracking-tight text-white inline-flex items-center gap-2">
            <Tv className="w-5 h-5 text-violet-400" /> Recent TV Shows
          </h2>
          <Link
            to="/shows"
            className="inline-flex items-center gap-1 text-xs font-medium text-violet-300 hover:text-violet-200 whitespace-nowrap"
          >
            View all <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>
        {loading ? (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-5">
            {Array.from({ length: 6 }).map((_, i) => (
              <div key={i} className="aspect-[2/3] rounded-xl bg-[#162133] animate-pulse" />
            ))}
          </div>
        ) : data && (data.recent_shows?.length ?? 0) > 0 ? (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-5">
            {(data.recent_shows || []).map((show) => (
              <HomeShowCard key={show.id} show={show} />
            ))}
          </div>
        ) : (
          <div className="p-6 rounded-xl bg-[#162133]/60 border border-slate-700/50 text-xs text-slate-400">
            No TV shows yet. Open{" "}
            <Link to="/shows" className="text-violet-300 hover:underline">
              TV Shows
            </Link>{" "}
            to add your favorite series by streaming service.
          </div>
        )}
      </section>
    </div>
  );
}
