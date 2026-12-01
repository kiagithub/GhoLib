import {
  Bookmark,
  BookOpen,
  Check,
  ChevronRight,
  ExternalLink,
  Film,
  Library,
  Loader2,
  Plus,
  Save,
  Search,
  Trash2,
  Tv,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { apiDelete, apiGet, apiPost, apiPut } from "../api";
import { GhoLibEmoji } from "../components/GhoLibMascot";

interface WishlistItem {
  id: number;
  title: string;
  authors: string[];
  director: string;
  authors_or_director: string;
  content_type: string;
  status: string;
  note: string;
  cover_url: string;
  cover_proxy_url: string;
  identifiers: Record<string, string>;
  release_date: string;
  overview: string;
  publisher: string;
  streaming_service?: string;
  metadata_provider: string;
  metadata_id: string;
  metadata_url: string;
  created_at: string;
}

interface BookSearchHit {
  title: string;
  authors: string[];
  publisher: string;
  pubdate: string;
  description: string;
  cover_url: string;
  cover_proxy_url: string;
  isbn_13: string;
  asin: string;
  identifiers: Record<string, string>;
  url: string;
  source_id: string;
  source: string;
}

interface MovieSearchHit {
  tmdb_id: number;
  title: string;
  release_date: string;
  overview: string;
  poster_url: string;
  poster_proxy_url: string;
}

export function WishlistPage({ onUpdated }: { onUpdated?: () => void }) {
  const [items, setItems] = useState<WishlistItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [filterTab, setFilterTab] = useState<"all" | "book" | "movie" | "tv">("all");
  const [selectedItem, setSelectedItem] = useState<WishlistItem | null>(null);
  const [noteDraft, setNoteDraft] = useState("");
  const [savingNote, setSavingNote] = useState(false);
  const [movingToLib, setMovingToLib] = useState(false);

  const [searchKind, setSearchKind] = useState<"book" | "movie" | "tv">("book");
  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [bookHits, setBookHits] = useState<BookSearchHit[]>([]);
  const [movieHits, setMovieHits] = useState<MovieSearchHit[]>([]);
  const [tvHits, setTvHits] = useState<MovieSearchHit[]>([]);
  const [searchError, setSearchError] = useState("");
  const [addingKey, setAddingKey] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState("");
  const [failedImgs, setFailedImgs] = useState<Record<string, boolean>>({});

  const [manualOpen, setManualOpen] = useState(false);
  const [manualTitle, setManualTitle] = useState("");
  const [manualCreator, setManualCreator] = useState("");

  const load = useCallback(() => {
    setLoading(true);
    apiGet<{ items: WishlistItem[] }>("/api/v2/wishlist")
      .then((res) => {
        const list = res.items || [];
        setItems(list);
        setSelectedItem((prev) => (prev ? list.find((i) => i.id === prev.id) || null : null));
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const bookItems = useMemo(
    () => items.filter((i) => i.content_type !== "movie" && i.content_type !== "tv"),
    [items]
  );
  const movieItems = useMemo(() => items.filter((i) => i.content_type === "movie"), [items]);
  const tvItems = useMemo(() => items.filter((i) => i.content_type === "tv"), [items]);

  const openDetail = (item: WishlistItem) => {
    setSelectedItem(item);
    setNoteDraft(item.note || "");
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    setSearchError("");
    setStatusMsg("");
    setBookHits([]);
    setMovieHits([]);
    setTvHits([]);
    try {
      if (searchKind === "book") {
        const res = await apiGet<{ results: BookSearchHit[] }>(
          `/api/v2/search/books?q=${encodeURIComponent(query.trim())}`
        );
        setBookHits(res.results || []);
        if (!res.results?.length) setSearchError("No online book matches found.");
      } else if (searchKind === "movie") {
        const res = await apiGet<{ results: MovieSearchHit[]; error?: string }>(
          `/api/v2/search/movies?q=${encodeURIComponent(query.trim())}`
        );
        if (res.error) setSearchError(res.error);
        setMovieHits(res.results || []);
        if (!res.error && !res.results?.length) setSearchError("No TMDB movie matches found.");
      } else {
        const res = await apiGet<{ results: MovieSearchHit[]; error?: string }>(
          `/api/v2/shows/lookup?q=${encodeURIComponent(query.trim())}`
        );
        if (res.error) setSearchError(res.error);
        setTvHits(res.results || []);
        if (!res.error && !res.results?.length) setSearchError("No TMDB TV show matches found.");
      }
    } catch (err) {
      setSearchError(err instanceof Error ? err.message : "Online search failed");
    } finally {
      setSearching(false);
    }
  };

  const handleAddBookHit = async (hit: BookSearchHit, key: string) => {
    setAddingKey(key);
    setSearchError("");
    try {
      await apiPost("/api/v2/wishlist", {
        content_type: "book",
        title: hit.title,
        authors: hit.authors,
        publisher: hit.publisher,
        overview: hit.description,
        cover_url: hit.cover_url,
        pubdate: hit.pubdate,
        isbn_13: hit.isbn_13,
        asin: hit.asin,
        identifiers: hit.identifiers,
        metadata_provider: hit.source_id || hit.source,
        metadata_url: hit.url,
      });
      setStatusMsg(`Added "${hit.title}" to Books wishlist.`);
      setBookHits([]);
      setQuery("");
      load();
      onUpdated?.();
    } catch (err) {
      setSearchError(err instanceof Error ? err.message : "Could not add to wishlist");
    } finally {
      setAddingKey(null);
    }
  };

  const handleAddMovieHit = async (hit: MovieSearchHit, key: string) => {
    setAddingKey(key);
    setSearchError("");
    try {
      await apiPost("/api/v2/wishlist", {
        content_type: "movie",
        tmdb_id: hit.tmdb_id,
        title: hit.title,
        release_date: hit.release_date,
        overview: hit.overview,
        cover_url: hit.poster_url,
        metadata_provider: "tmdb",
        metadata_id: String(hit.tmdb_id),
      });
      setStatusMsg(`Added "${hit.title}" to Movies wishlist with TMDB metadata.`);
      setMovieHits([]);
      setQuery("");
      load();
      onUpdated?.();
    } catch (err) {
      setSearchError(err instanceof Error ? err.message : "Could not add to wishlist");
    } finally {
      setAddingKey(null);
    }
  };

  const handleAddTvHit = async (hit: MovieSearchHit, key: string) => {
    setAddingKey(key);
    setSearchError("");
    try {
      await apiPost("/api/v2/wishlist", {
        content_type: "tv",
        tmdb_id: hit.tmdb_id,
        title: hit.title,
        release_date: hit.release_date,
        overview: hit.overview,
        cover_url: hit.poster_url,
        metadata_provider: "tmdb",
        metadata_id: String(hit.tmdb_id),
      });
      setStatusMsg(`Added "${hit.title}" to TV Shows wishlist with TMDB metadata.`);
      setTvHits([]);
      setQuery("");
      load();
      onUpdated?.();
    } catch (err) {
      setSearchError(err instanceof Error ? err.message : "Could not add to wishlist");
    } finally {
      setAddingKey(null);
    }
  };

  const handleManualAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualTitle.trim()) return;
    setSearchError("");
    try {
      await apiPost("/api/v2/wishlist", {
        content_type: searchKind,
        title: manualTitle.trim(),
        authors_or_director: manualCreator.trim(),
      });
      setManualTitle("");
      setManualCreator("");
      setManualOpen(false);
      setStatusMsg("Added to wishlist.");
      load();
      onUpdated?.();
    } catch (err) {
      setSearchError(err instanceof Error ? err.message : "Could not add to wishlist");
    }
  };

  const handleMarkFulfilled = async (item: WishlistItem, e?: React.MouseEvent) => {
    e?.stopPropagation();
    const nextStatus = item.status === "fulfilled" ? "pending" : "fulfilled";
    await apiPut(`/api/v2/wishlist/${item.id}`, { status: nextStatus });
    load();
    onUpdated?.();
  };

  const handleDelete = async (id: number, e?: React.MouseEvent) => {
    e?.stopPropagation();
    await apiDelete(`/api/v2/wishlist/${id}`);
    if (selectedItem?.id === id) setSelectedItem(null);
    load();
    onUpdated?.();
  };

  const handleSaveNote = async () => {
    if (!selectedItem) return;
    setSavingNote(true);
    try {
      await apiPut(`/api/v2/wishlist/${selectedItem.id}`, { note: noteDraft.trim() });
      setStatusMsg("Wishlist note saved.");
      load();
    } finally {
      setSavingNote(false);
    }
  };

  const handleMoveToLibrary = async (item: WishlistItem) => {
    setMovingToLib(true);
    try {
      if (item.content_type === "movie") {
        await apiPost("/api/v2/movies", {
          title: item.title,
          tmdb_id: item.identifiers?.tmdb_id || item.metadata_id || undefined,
          director: item.director,
          release_date: item.release_date,
          overview: item.overview,
          media_format: "Blu-ray",
          notes: item.note,
        });
      } else if (item.content_type === "tv") {
        await apiPost("/api/v2/shows", {
          title: item.title,
          tmdb_id: item.identifiers?.tmdb_id || item.metadata_id || undefined,
          creator: item.director,
          first_air_date: item.release_date,
          overview: item.overview,
          poster_url: item.cover_url,
          streaming_service: item.streaming_service || item.identifiers?.streaming_service || "HBO / Max",
          seasons: item.identifiers?.seasons ? Number(item.identifiers.seasons) : null,
          notes: item.note,
        });
      } else {
        await apiPost("/api/v2/books/personal", {
          title: item.title,
          authors: item.authors,
          publisher: item.publisher,
          pubdate: item.release_date,
          description: item.overview,
          cover_url: item.cover_url,
          isbn_13: item.identifiers?.isbn || item.identifiers?.isbn13 || "",
          asin: item.identifiers?.amazon || "",
          media_type: "physical",
          notes: item.note,
        });
      }
      await apiPut(`/api/v2/wishlist/${item.id}`, { status: "fulfilled" });
      setStatusMsg(`Added "${item.title}" to your library and marked as Acquired!`);
      load();
      onUpdated?.();
    } catch (err) {
      setSearchError(err instanceof Error ? err.message : "Could not add to library");
    } finally {
      setMovingToLib(false);
    }
  };

  const renderWishlistSection = (sectionTitle: string, list: WishlistItem[], kind: "book" | "movie" | "tv") => {
    if (list.length === 0) return null;
    return (
      <section className="space-y-2.5">
        <h2 className="text-xs font-bold uppercase tracking-wider text-slate-300 flex items-center gap-2">
          {kind === "movie" ? (
            <Film className="w-4 h-4 text-teal-400" />
          ) : kind === "tv" ? (
            <Tv className="w-4 h-4 text-violet-400" />
          ) : (
            <BookOpen className="w-4 h-4 text-amber-400" />
          )}
          {sectionTitle} ({list.length})
        </h2>
        <div className="rounded-xl bg-[#162133]/85 border border-slate-700/60 divide-y divide-slate-800/80 overflow-hidden">
          {list.map((item) => {
            const imgKey = `item-${item.id}`;
            return (
              <div
                key={item.id}
                role="button"
                tabIndex={0}
                onClick={() => openDetail(item)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    openDetail(item);
                  }
                }}
                className="px-4 py-3 flex items-center justify-between gap-3 cursor-pointer hover:bg-slate-800/45 transition-colors"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <div className="w-11 h-16 rounded-lg bg-[#0f1726] border border-slate-700/70 overflow-hidden flex items-center justify-center text-slate-400 shrink-0">
                    {item.cover_proxy_url && !failedImgs[imgKey] ? (
                      <img
                        src={item.cover_proxy_url}
                        alt={item.title}
                        className="w-full h-full object-cover"
                        onError={() => setFailedImgs((p) => ({ ...p, [imgKey]: true }))}
                      />
                    ) : kind === "movie" ? (
                      <Film className="w-4 h-4 text-teal-300" />
                    ) : kind === "tv" ? (
                      <Tv className="w-4 h-4 text-violet-300" />
                    ) : (
                      <BookOpen className="w-4 h-4 text-amber-300" />
                    )}
                  </div>
                  <div className="min-w-0">
                    <div
                      className={`text-sm font-semibold truncate ${
                        item.status === "fulfilled" ? "line-through text-slate-500" : "text-slate-100"
                      }`}
                    >
                      {item.title}
                    </div>
                    <div className="text-xs text-slate-400 truncate flex items-center gap-1.5">
                      <span>{item.authors_or_director || (kind === "movie" ? "Movie" : kind === "tv" ? "TV Show" : "Book")}</span>
                      {item.streaming_service && (
                        <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-violet-500/20 text-violet-300 border border-violet-500/35">
                          {item.streaming_service}
                        </span>
                      )}
                      {item.release_date && <span>· {item.release_date.slice(0, 4)}</span>}
                    </div>
                    {item.overview && (
                      <p className="text-[11px] text-slate-400/90 line-clamp-1 mt-0.5">{item.overview}</p>
                    )}
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={(e) => handleMarkFulfilled(item, e)}
                    title={item.status === "fulfilled" ? "Mark pending" : "Mark acquired"}
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-medium border ${
                      item.status === "fulfilled"
                        ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/35"
                        : "bg-slate-800 text-slate-300 border-slate-700 hover:border-emerald-400/50"
                    }`}
                  >
                    <Check className="w-3 h-3" />
                    {item.status === "fulfilled" ? "Acquired" : "Pending"}
                  </button>
                  <button
                    type="button"
                    onClick={(e) => handleDelete(item.id, e)}
                    title="Remove from wishlist"
                    className="p-1.5 rounded-lg text-slate-400 hover:text-rose-300 hover:bg-slate-800"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                  <ChevronRight className="w-4 h-4 text-slate-500" />
                </div>
              </div>
            );
          })}
        </div>
      </section>
    );
  };

  return (
    <div className="space-y-5 max-w-4xl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2">
            <Bookmark className="w-5 h-5 text-amber-400" /> Wishlist
          </h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Search online book databases or TMDB to add books, movies &amp; TV shows, then click any item for full details.
          </p>
        </div>

        {/* Category Filter Tabs */}
        <div className="inline-flex flex-wrap rounded-lg bg-[#162133] border border-slate-700/70 p-0.5 text-xs">
          <button
            type="button"
            onClick={() => setFilterTab("all")}
            className={`h-8 px-3 rounded-md font-medium transition-colors ${
              filterTab === "all" ? "bg-slate-700 text-white" : "text-slate-400 hover:text-white"
            }`}
          >
            All ({items.length})
          </button>
          <button
            type="button"
            onClick={() => setFilterTab("book")}
            className={`h-8 px-3 rounded-md inline-flex items-center gap-1.5 font-medium transition-colors ${
              filterTab === "book" ? "bg-amber-400 text-slate-950 font-semibold" : "text-slate-400 hover:text-white"
            }`}
          >
            <BookOpen className="w-3.5 h-3.5" /> Books ({bookItems.length})
          </button>
          <button
            type="button"
            onClick={() => setFilterTab("movie")}
            className={`h-8 px-3 rounded-md inline-flex items-center gap-1.5 font-medium transition-colors ${
              filterTab === "movie" ? "bg-teal-400 text-slate-950 font-semibold" : "text-slate-400 hover:text-white"
            }`}
          >
            <Film className="w-3.5 h-3.5" /> Movies ({movieItems.length})
          </button>
          <button
            type="button"
            onClick={() => setFilterTab("tv")}
            className={`h-8 px-3 rounded-md inline-flex items-center gap-1.5 font-medium transition-colors ${
              filterTab === "tv" ? "bg-violet-400 text-slate-950 font-semibold" : "text-slate-400 hover:text-white"
            }`}
          >
            <Tv className="w-3.5 h-3.5" /> TV Shows ({tvItems.length})
          </button>
        </div>
      </div>

      {/* Online Search Bar */}
      <div className="rounded-xl bg-[#162133]/90 border border-slate-700/60 p-4 space-y-3">
        <form onSubmit={handleSearch} className="flex flex-wrap items-center gap-2 text-xs">
          <div className="inline-flex rounded-lg bg-[#0f1726] border border-slate-700 p-0.5">
            <button
              type="button"
              onClick={() => {
                setSearchKind("book");
                setMovieHits([]);
                setTvHits([]);
                setSearchError("");
              }}
              className={`h-8 px-3 rounded-md inline-flex items-center gap-1.5 font-medium transition-colors ${
                searchKind === "book" ? "bg-amber-400 text-slate-950 font-semibold" : "text-slate-300 hover:text-white"
              }`}
            >
              <BookOpen className="w-3.5 h-3.5" /> Book
            </button>
            <button
              type="button"
              onClick={() => {
                setSearchKind("movie");
                setBookHits([]);
                setTvHits([]);
                setSearchError("");
              }}
              className={`h-8 px-3 rounded-md inline-flex items-center gap-1.5 font-medium transition-colors ${
                searchKind === "movie" ? "bg-teal-400 text-slate-950 font-semibold" : "text-slate-300 hover:text-white"
              }`}
            >
              <Film className="w-3.5 h-3.5" /> Movie
            </button>
            <button
              type="button"
              onClick={() => {
                setSearchKind("tv");
                setBookHits([]);
                setMovieHits([]);
                setSearchError("");
              }}
              className={`h-8 px-3 rounded-md inline-flex items-center gap-1.5 font-medium transition-colors ${
                searchKind === "tv" ? "bg-violet-400 text-slate-950 font-semibold" : "text-slate-300 hover:text-white"
              }`}
            >
              <Tv className="w-3.5 h-3.5" /> TV Show
            </button>
          </div>

          <div className="relative flex-1 min-w-[200px]">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={
                searchKind === "book"
                  ? "Search books by title, author, or ISBN..."
                  : searchKind === "tv"
                    ? "Search TV shows on TMDB..."
                    : "Search movies on TMDB..."
              }
              className="w-full h-9 pl-9 pr-3 rounded-lg bg-[#0f1726] border border-slate-700 text-white placeholder:text-slate-500 focus:outline-none focus:border-amber-400/70"
            />
          </div>

          <button
            type="submit"
            disabled={searching}
            className="inline-flex items-center justify-center gap-1.5 h-9 px-4 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-semibold leading-none whitespace-nowrap disabled:opacity-60"
          >
            {searching ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Search className="w-3.5 h-3.5" />}
            Search Online
          </button>

          <button
            type="button"
            onClick={() => setManualOpen((v) => !v)}
            className="text-[11px] text-slate-400 hover:text-slate-200 px-2"
          >
            {manualOpen ? "Hide manual" : "Manual entry"}
          </button>
        </form>

        {manualOpen && (
          <form onSubmit={handleManualAdd} className="pt-2 border-t border-slate-700/60 flex flex-wrap gap-2 text-xs">
            <input
              type="text"
              required
              value={manualTitle}
              onChange={(e) => setManualTitle(e.target.value)}
              placeholder="Title..."
              className="flex-1 min-w-[180px] h-8 px-3 rounded-lg bg-[#0f1726] border border-slate-700 text-white"
            />
            <input
              type="text"
              value={manualCreator}
              onChange={(e) => setManualCreator(e.target.value)}
              placeholder={searchKind === "movie" ? "Director" : searchKind === "tv" ? "Creator" : "Author"}
              className="flex-1 min-w-[160px] h-8 px-3 rounded-lg bg-[#0f1726] border border-slate-700 text-white"
            />
            <button
              type="submit"
              className="h-8 px-3.5 rounded-lg bg-slate-700 hover:bg-slate-600 text-white font-medium"
            >
              Add Manually
            </button>
          </form>
        )}

        {searchError && <div className="text-xs text-rose-300">{searchError}</div>}
        {statusMsg && <div className="text-xs text-emerald-300">{statusMsg}</div>}

        {/* Book Search Results */}
        {bookHits.length > 0 && (
          <div className="pt-2 border-t border-slate-700/60 space-y-2 max-h-80 overflow-y-auto">
            <div className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
              Online Book Matches ({bookHits.length})
            </div>
            {bookHits.map((hit, idx) => {
              const key = `book-${idx}`;
              return (
                <div
                  key={key}
                  className="flex items-center gap-3 p-2.5 rounded-lg bg-[#0f1726]/80 border border-slate-700/60"
                >
                  <div className="w-10 h-14 shrink-0 rounded bg-slate-900 overflow-hidden border border-slate-700/60">
                    {hit.cover_proxy_url && !failedImgs[key] ? (
                      <img
                        src={hit.cover_proxy_url}
                        alt={hit.title}
                        className="w-full h-full object-cover"
                        onError={() => setFailedImgs((p) => ({ ...p, [key]: true }))}
                      />
                    ) : (
                      <div className="w-full h-full flex items-center justify-center text-slate-600">
                        <BookOpen className="w-4 h-4" />
                      </div>
                    )}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="text-xs font-semibold text-white truncate">{hit.title}</div>
                    <div className="text-[11px] text-amber-200/90 truncate">
                      {hit.authors.join(", ") || "Unknown author"}
                    </div>
                    <div className="text-[10px] text-slate-400 flex items-center gap-2 mt-0.5">
                      {hit.source && <span>{hit.source}</span>}
                      {hit.pubdate && <span>· {hit.pubdate}</span>}
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={addingKey !== null}
                    onClick={() => handleAddBookHit(hit, key)}
                    className="inline-flex items-center gap-1 h-8 px-3 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-semibold text-xs shrink-0 disabled:opacity-60"
                  >
                    {addingKey === key ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
                    Add
                  </button>
                </div>
              );
            })}
          </div>
        )}

        {/* Movie Search Results */}
        {movieHits.length > 0 && (
          <div className="pt-2 border-t border-slate-700/60 space-y-2 max-h-80 overflow-y-auto">
            <div className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
              TMDB Movie Matches ({movieHits.length})
            </div>
            {movieHits.map((hit) => {
              const key = `movie-${hit.tmdb_id}`;
              return (
                <div
                  key={key}
                  className="flex items-center gap-3 p-2.5 rounded-lg bg-[#0f1726]/80 border border-slate-700/60"
                >
                  <div className="w-10 h-14 shrink-0 rounded bg-slate-900 overflow-hidden border border-slate-700/60">
                    {hit.poster_proxy_url && !failedImgs[key] ? (
                      <img
                        src={hit.poster_proxy_url}
                        alt={hit.title}
                        className="w-full h-full object-cover"
                        onError={() => setFailedImgs((p) => ({ ...p, [key]: true }))}
                      />
                    ) : (
                      <div className="w-full h-full flex items-center justify-center text-slate-600">
                        <Film className="w-4 h-4" />
                      </div>
                    )}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="text-xs font-semibold text-white truncate">
                      {hit.title}{" "}
                      {hit.release_date && (
                        <span className="text-slate-400 font-normal">({hit.release_date.slice(0, 4)})</span>
                      )}
                    </div>
                    {hit.overview && (
                      <p className="text-[11px] text-slate-400 line-clamp-2 mt-0.5">{hit.overview}</p>
                    )}
                  </div>
                  <button
                    type="button"
                    disabled={addingKey !== null}
                    onClick={() => handleAddMovieHit(hit, key)}
                    className="inline-flex items-center gap-1 h-8 px-3 rounded-lg bg-teal-400 hover:bg-teal-300 text-slate-950 font-semibold text-xs shrink-0 disabled:opacity-60"
                  >
                    {addingKey === key ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
                    Add
                  </button>
                </div>
              );
            })}
          </div>
        )}
        {/* TV Show Search Results */}
        {tvHits.length > 0 && (
          <div className="pt-2 border-t border-slate-700/60 space-y-2 max-h-80 overflow-y-auto">
            <div className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
              TMDB TV Show Matches ({tvHits.length})
            </div>
            {tvHits.map((hit) => {
              const key = `tv-${hit.tmdb_id}`;
              return (
                <div
                  key={key}
                  className="flex items-center gap-3 p-2.5 rounded-lg bg-[#0f1726]/80 border border-slate-700/60"
                >
                  <div className="w-10 h-14 shrink-0 rounded bg-slate-900 overflow-hidden border border-slate-700/60">
                    {hit.poster_proxy_url && !failedImgs[key] ? (
                      <img
                        src={hit.poster_proxy_url}
                        alt={hit.title}
                        className="w-full h-full object-cover"
                        onError={() => setFailedImgs((p) => ({ ...p, [key]: true }))}
                      />
                    ) : (
                      <div className="w-full h-full flex items-center justify-center text-slate-600">
                        <Tv className="w-4 h-4" />
                      </div>
                    )}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="text-xs font-semibold text-white truncate">
                      {hit.title}{" "}
                      {hit.release_date && (
                        <span className="text-slate-400 font-normal">({hit.release_date.slice(0, 4)})</span>
                      )}
                    </div>
                    {hit.overview && (
                      <p className="text-[11px] text-slate-400 line-clamp-2 mt-0.5">{hit.overview}</p>
                    )}
                  </div>
                  <button
                    type="button"
                    disabled={addingKey !== null}
                    onClick={() => handleAddTvHit(hit, key)}
                    className="inline-flex items-center gap-1 h-8 px-3 rounded-lg bg-violet-400 hover:bg-violet-300 text-slate-950 font-semibold text-xs shrink-0 disabled:opacity-60"
                  >
                    {addingKey === key ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
                    Add
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Categorized Wishlist Items */}
      {loading ? (
        <div className="text-xs text-slate-400">Loading wishlist...</div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-8 text-center text-xs text-slate-400 space-y-2">
          <GhoLibEmoji name="sleeping" className="w-16 h-16 mx-auto" />
          <div>Your wishlist is empty. Search above to add a book, movie, or TV show!</div>
        </div>
      ) : (
        <div className="space-y-5">
          {(filterTab === "all" || filterTab === "book") &&
            renderWishlistSection("Books Wishlist", bookItems, "book")}
          {(filterTab === "all" || filterTab === "movie") &&
            renderWishlistSection("Movies Wishlist", movieItems, "movie")}
          {(filterTab === "all" || filterTab === "tv") &&
            renderWishlistSection("TV Shows Wishlist", tvItems, "tv")}
          {filterTab === "book" && bookItems.length === 0 && (
            <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-6 text-center text-xs text-slate-400">
              No books in your wishlist yet.
            </div>
          )}
          {filterTab === "movie" && movieItems.length === 0 && (
            <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-6 text-center text-xs text-slate-400">
              No movies in your wishlist yet.
            </div>
          )}
          {filterTab === "tv" && tvItems.length === 0 && (
            <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-6 text-center text-xs text-slate-400">
              No TV shows in your wishlist yet.
            </div>
          )}
        </div>
      )}

      {/* Clickable Wishlist Item Detail Modal */}
      {selectedItem && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4"
          onClick={() => setSelectedItem(null)}
        >
          <div
            className="w-full max-w-xl max-h-[85vh] overflow-y-auto rounded-2xl bg-[#162133] border border-slate-700/80 shadow-2xl p-5 space-y-4"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3">
              <div className="flex gap-4 min-w-0">
                <div className="w-24 h-36 shrink-0 rounded-xl bg-[#0f1726] border border-slate-700/70 overflow-hidden flex items-center justify-center">
                  {selectedItem.cover_proxy_url && !failedImgs[`modal-${selectedItem.id}`] ? (
                    <img
                      src={selectedItem.cover_proxy_url}
                      alt={selectedItem.title}
                      className="w-full h-full object-cover"
                      onError={() => setFailedImgs((p) => ({ ...p, [`modal-${selectedItem.id}`]: true }))}
                    />
                  ) : selectedItem.content_type === "movie" ? (
                    <Film className="w-8 h-8 text-teal-400/70" />
                  ) : selectedItem.content_type === "tv" ? (
                    <Tv className="w-8 h-8 text-violet-400/70" />
                  ) : (
                    <BookOpen className="w-8 h-8 text-amber-400/70" />
                  )}
                </div>
                <div className="min-w-0 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase border ${
                        selectedItem.content_type === "movie"
                          ? "bg-teal-400/15 text-teal-200 border-teal-400/35"
                          : selectedItem.content_type === "tv"
                            ? "bg-violet-400/15 text-violet-200 border-violet-400/35"
                            : "bg-amber-400/15 text-amber-200 border-amber-400/35"
                      }`}
                    >
                      {selectedItem.content_type === "movie"
                        ? "Movie"
                        : selectedItem.content_type === "tv"
                          ? "TV Show"
                          : "Book"}
                    </span>
                    {selectedItem.streaming_service && (
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-violet-500/20 text-violet-200 border border-violet-500/40">
                        {selectedItem.streaming_service}
                      </span>
                    )}
                  </div>
                  <h2 className="text-lg font-bold text-white leading-snug">{selectedItem.title}</h2>
                  {selectedItem.authors_or_director && (
                    <p className="text-xs font-medium text-amber-200/90">{selectedItem.authors_or_director}</p>
                  )}
                  <div className="flex flex-wrap gap-1.5 text-[11px] text-slate-400">
                    {selectedItem.release_date && <span>{selectedItem.release_date}</span>}
                    {selectedItem.publisher && <span>· {selectedItem.publisher}</span>}
                    {selectedItem.metadata_provider && (
                      <span className="uppercase">· {selectedItem.metadata_provider}</span>
                    )}
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setSelectedItem(null)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {selectedItem.overview && (
              <p className="text-xs sm:text-sm text-slate-200 leading-relaxed whitespace-pre-line">
                {selectedItem.overview}
              </p>
            )}

            {/* External Lookup Links */}
            <div className="flex flex-wrap gap-2 text-xs">
              {selectedItem.metadata_url && (
                <a
                  href={selectedItem.metadata_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#0f1726] hover:bg-slate-800 text-amber-300 border border-slate-700"
                >
                  <ExternalLink className="w-3 h-3" /> Source Page
                </a>
              )}
              {selectedItem.content_type === "movie" ? (
                <a
                  href={`https://letterboxd.com/search/${encodeURIComponent(selectedItem.title)}/`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#0f1726] hover:bg-slate-800 text-teal-300 border border-slate-700"
                >
                  <ExternalLink className="w-3 h-3" /> Letterboxd
                </a>
              ) : (
                <a
                  href={`https://www.goodreads.com/search?q=${encodeURIComponent(selectedItem.title)}`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#0f1726] hover:bg-slate-800 text-amber-300 border border-slate-700"
                >
                  <ExternalLink className="w-3 h-3" /> Goodreads
                </a>
              )}
            </div>

            {/* Editable Notes */}
            <div className="space-y-1.5 text-xs">
              <label className="block font-semibold text-slate-300">Notes</label>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={noteDraft}
                  onChange={(e) => setNoteDraft(e.target.value)}
                  placeholder="Where to buy, edition wanted, who recommended it..."
                  className="flex-1 h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700 text-white focus:outline-none focus:border-amber-400/70"
                />
                <button
                  type="button"
                  disabled={savingNote}
                  onClick={handleSaveNote}
                  className="inline-flex items-center gap-1 h-9 px-3 rounded-lg bg-slate-700 hover:bg-slate-600 text-white font-medium disabled:opacity-60"
                >
                  <Save className="w-3.5 h-3.5" /> Save
                </button>
              </div>
            </div>

            {/* Footer Actions */}
            <div className="pt-3 border-t border-slate-700/60 flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={movingToLib}
                  onClick={() => handleMoveToLibrary(selectedItem)}
                  className={`inline-flex items-center gap-1.5 h-9 px-3.5 rounded-lg font-semibold leading-none disabled:opacity-60 ${
                    selectedItem.content_type === "movie"
                      ? "bg-teal-400 hover:bg-teal-300 text-slate-950"
                      : "bg-amber-400 hover:bg-amber-300 text-slate-950"
                  }`}
                >
                  {movingToLib ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Library className="w-3.5 h-3.5" />}
                  Add to Library
                </button>
                <button
                  type="button"
                  onClick={() => handleMarkFulfilled(selectedItem)}
                  className="inline-flex items-center gap-1.5 h-9 px-3 rounded-lg bg-[#0f1726] hover:bg-slate-800 text-slate-200 border border-slate-700"
                >
                  <Check className="w-3.5 h-3.5 text-emerald-300" />
                  {selectedItem.status === "fulfilled" ? "Mark Pending" : "Mark Acquired"}
                </button>
              </div>
              <button
                type="button"
                onClick={() => handleDelete(selectedItem.id)}
                className="inline-flex items-center gap-1 h-9 px-3 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 border border-rose-500/35"
              >
                <Trash2 className="w-3.5 h-3.5" /> Delete
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
