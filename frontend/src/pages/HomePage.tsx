import { ArrowRight, BookOpen, Film, Plus, Tablet } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiGet, type BookCard, type MeResponse, type MovieCard } from "../api";
import { GhoLibEmoji, GhoLibMascot } from "../components/GhoLibMascot";
import { BookCoverCard, MoviePosterCard } from "../components/MediaCards";

interface HomeData {
  recent_books: BookCard[];
  recent_movies: MovieCard[];
  in_progress_books?: BookCard[];
  in_progress_movies?: MovieCard[];
}

export function HomePage({
  me,
  kindleConnected,
  onOpenAddBook,
  onOpenAddMovie,
}: {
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
  }, []);

  return (
    <div className="space-y-6">
      {/* Useful GhoLib Overview Header (no book/movie backdrop) */}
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
              <strong>{me?.counts.wishlist_open ?? 0}</strong> open wishlist{" "}
              {me?.counts.wishlist_open === 1 ? "item" : "items"}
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
            {kindleConnected ? "Kindle Connected" : "Kindle USB"}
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
        </div>
      </div>

      {/* Compact Stats Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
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
          to="/kindle"
          className="p-3.5 rounded-xl bg-[#162133]/85 border border-slate-700/50 hover:border-emerald-400/50 flex items-center justify-between transition-colors"
        >
          <div>
            <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">Kindle USB</div>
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
            <div className="text-2xl font-bold text-white mt-0.5">{me?.counts.wishlist_open ?? "—"}</div>
          </div>
          <span className="text-xs text-slate-400 font-medium">Open</span>
        </Link>
      </div>

      {/* Currently Reading & Watching */}
      {data && ((data.in_progress_books?.length ?? 0) > 0 || (data.in_progress_movies?.length ?? 0) > 0) && (
        <section className="space-y-3">
          <h2 className="text-base font-bold tracking-tight text-white">Currently Reading & Watching</h2>
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-5">
            {(data.in_progress_books || []).map((book) => (
              <BookCoverCard key={`prog-b-${book.source}-${book.id}`} book={book} />
            ))}
            {(data.in_progress_movies || []).map((movie) => (
              <MoviePosterCard key={`prog-m-${movie.id}`} movie={movie} />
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
    </div>
  );
}
