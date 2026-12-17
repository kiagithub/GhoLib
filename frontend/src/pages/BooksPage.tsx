import { FileText, Layers, Loader2, Plus, RefreshCw, Search, Star } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { apiGet, apiPost, type BookCard } from "../api";
import { BookCoverCard } from "../components/MediaCards";

export function BooksPage({
  refreshTick = 0,
  onOpenAddBook,
  onJobsQueued,
}: {
  refreshTick?: number;
  onOpenAddBook: () => void;
  onJobsQueued: () => void;
}) {
  const [searchParams, setSearchParams] = useSearchParams();
  const [books, setBooks] = useState<BookCard[]>([]);
  const [missingCovers, setMissingCovers] = useState(0);
  const [missingPages, setMissingPages] = useState(0);
  const [missingRatings, setMissingRatings] = useState(0);
  const [fetchingPages, setFetchingPages] = useState(false);
  const [fetchingRatings, setFetchingRatings] = useState(false);
  const [loading, setLoading] = useState(true);
  const [source, setSource] = useState<"all" | "calibre" | "personal">("all");
  const [statusFilter, setStatusFilter] = useState("");
  const [sort, setSort] = useState<"recent" | "title" | "rating_desc" | "rating_asc" | "pages_asc" | "pages_desc">(
    "recent"
  );
  const [groupEditions, setGroupEditions] = useState(true);
  const [msg, setMsg] = useState("");
  const q = searchParams.get("q") || "";

  const loadBooks = useCallback(
    (silent = false) => {
      if (!silent) setLoading(true);
      const params = new URLSearchParams({
        source,
        sort,
        group: groupEditions ? "1" : "0",
      });
      if (statusFilter) params.set("status", statusFilter);
      apiGet<{ books: BookCard[]; missing_covers?: number; missing_pages?: number; missing_ratings?: number }>(
        `/api/v2/books?${params.toString()}`
      )
        .then((res) => {
          setBooks(res.books);
          setMissingCovers(res.missing_covers || 0);
          setMissingPages(res.missing_pages || 0);
          setMissingRatings(res.missing_ratings || 0);
        })
        .finally(() => {
          if (!silent) setLoading(false);
        });
    },
    [source, sort, statusFilter, groupEditions]
  );

  useEffect(() => {
    loadBooks(false);
  }, [loadBooks]);

  useEffect(() => {
    if (refreshTick > 0) {
      loadBooks(true);
    }
  }, [refreshTick, loadBooks]);

  const filtered = useMemo(() => {
    const term = q.trim().toLowerCase();
    if (!term) return books;
    return books.filter(
      (b) =>
        b.title.toLowerCase().includes(term) ||
        b.authors.some((a) => a.toLowerCase().includes(term))
    );
  }, [books, q]);

  const handleFixMissingCovers = async () => {
    setMsg("Queuing metadata & cover refresh for books missing covers...");
    try {
      const res = await apiPost<{ message: string }>("/api/v2/books/calibre/fix-missing-covers");
      setMsg(res.message);
      onJobsQueued();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Could not queue cover refresh.");
    }
  };

  const handleFetchPageCounts = async () => {
    setFetchingPages(true);
    setMsg("Counting pages from eBooks (ADE/APNX/CBZ/PDF), Google Books & Open Library...");
    try {
      const res = await apiPost<{ message: string }>("/api/v2/books/fetch-page-counts", { algorithm: "ade" });
      setMsg(res.message);
      loadBooks();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Could not fetch page counts.");
    } finally {
      setFetchingPages(false);
    }
  };

  const handleFetchRatings = async () => {
    setFetchingRatings(true);
    setMsg("Fetching community ratings from Open Library & Google Books...");
    try {
      const res = await apiPost<{ message: string }>("/api/v2/books/fetch-ratings");
      setMsg(res.message);
      loadBooks();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Could not fetch ratings.");
    } finally {
      setFetchingRatings(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <h1 className="text-xl font-bold text-white">Books</h1>
          <span className="inline-flex items-center justify-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-[#1c2a40] text-slate-200 border border-slate-700/60">
            {filtered.length}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="search"
              value={q}
              onChange={(e) => setSearchParams(e.target.value ? { q: e.target.value } : {})}
              placeholder="Filter books..."
              className="h-9 pl-9 pr-3 rounded-lg bg-[#162133] border border-slate-700/70 text-xs text-slate-100 focus:outline-none focus:border-amber-400/70 w-44 sm:w-52"
            />
          </div>

          <div className="inline-flex items-center rounded-lg bg-[#162133] border border-slate-700/70 p-0.5 text-xs">
            {(["all", "calibre", "personal"] as const).map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => setSource(s)}
                className={`inline-flex items-center justify-center h-7 px-2.5 rounded-md capitalize leading-none whitespace-nowrap transition-colors ${
                  source === s ? "bg-amber-400 text-slate-950 font-semibold" : "text-slate-300 hover:text-white"
                }`}
              >
                {s}
              </button>
            ))}
          </div>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="h-9 px-2.5 rounded-lg bg-[#162133] border border-slate-700/70 text-xs text-slate-200"
          >
            <option value="">All Statuses</option>
            <option value="reading">Reading</option>
            <option value="unread">Unread</option>
            <option value="finished">Finished</option>
            <option value="dnf">DNF</option>
          </select>

          <select
            value={sort}
            onChange={(e) =>
              setSort(e.target.value as "recent" | "title" | "rating_desc" | "rating_asc" | "pages_asc" | "pages_desc")
            }
            className="h-9 px-2.5 rounded-lg bg-[#162133] border border-slate-700/70 text-xs text-slate-200"
          >
            <option value="recent">Recent</option>
            <option value="title">Title A–Z</option>
            <option value="rating_desc">Highest Rated</option>
            <option value="rating_asc">Lowest Rated</option>
            <option value="pages_asc">Shortest First (Pages)</option>
            <option value="pages_desc">Longest First (Pages)</option>
          </select>

          <button
            type="button"
            onClick={() => setGroupEditions((v) => !v)}
            title="Group multiple owned editions of the same book"
            className={`inline-flex items-center justify-center gap-1.5 h-9 px-3 rounded-lg text-xs font-medium leading-none whitespace-nowrap border ${
              groupEditions
                ? "bg-amber-400/15 text-amber-300 border-amber-400/35"
                : "bg-[#162133] text-slate-400 border-slate-700/70"
            }`}
          >
            <Layers className="w-3.5 h-3.5 shrink-0" /> Group Editions
          </button>

          {missingPages > 0 && (
            <button
              type="button"
              disabled={fetchingPages}
              onClick={handleFetchPageCounts}
              title="Count pages from local EPUB/CBZ/PDF files, Google Books & Open Library"
              className="inline-flex items-center justify-center gap-1.5 h-9 px-3 rounded-lg bg-[#162133] hover:bg-slate-800 text-sky-300 text-xs font-medium leading-none whitespace-nowrap border border-sky-400/35 shrink-0 disabled:opacity-60"
            >
              {fetchingPages ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
              ) : (
                <FileText className="w-3.5 h-3.5 shrink-0" />
              )}
              Count Pages ({missingPages})
            </button>
          )}

          {missingRatings > 0 && (
            <button
              type="button"
              disabled={fetchingRatings}
              onClick={handleFetchRatings}
              title="Fetch book ratings from Open Library & Google Books"
              className="inline-flex items-center justify-center gap-1.5 h-9 px-3 rounded-lg bg-[#162133] hover:bg-slate-800 text-amber-300 text-xs font-medium leading-none whitespace-nowrap border border-amber-400/35 shrink-0 disabled:opacity-60"
            >
              {fetchingRatings ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
              ) : (
                <Star className="w-3.5 h-3.5 shrink-0" />
              )}
              Fetch Ratings ({missingRatings})
            </button>
          )}

          {missingCovers > 0 && (
            <button
              type="button"
              onClick={handleFixMissingCovers}
              className="inline-flex items-center justify-center gap-1.5 h-9 px-3 rounded-lg bg-[#162133] hover:bg-slate-800 text-amber-300 text-xs font-medium leading-none whitespace-nowrap border border-amber-400/35 shrink-0"
            >
              <RefreshCw className="w-3.5 h-3.5 shrink-0" /> Fix Missing Covers ({missingCovers})
            </button>
          )}

          <button
            type="button"
            onClick={onOpenAddBook}
            className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-semibold text-xs leading-none whitespace-nowrap shrink-0"
          >
            <Plus className="w-3.5 h-3.5 shrink-0" /> Add Book
          </button>
        </div>
      </div>

      {msg && (
        <div className="px-4 py-2.5 rounded-xl bg-amber-400/15 border border-amber-400/35 text-xs text-amber-200">
          {msg}
        </div>
      )}

      {loading ? (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-5">
          {Array.from({ length: 12 }).map((_, i) => (
            <div key={i} className="aspect-[2/3] rounded-xl bg-[#162133] animate-pulse" />
          ))}
        </div>
      ) : filtered.length > 0 ? (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-5">
          {filtered.map((book) => (
            <BookCoverCard key={`${book.source}-${book.id}`} book={book} />
          ))}
        </div>
      ) : (
        <div className="p-8 text-center rounded-xl bg-[#162133]/60 border border-slate-700/50 text-xs text-slate-400">
          No books match your filter.
        </div>
      )}
    </div>
  );
}
