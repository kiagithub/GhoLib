import { BookOpen, Check, Loader2, Search, Star, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { apiGet, apiPost } from "../api";
import { GhoLibEmoji } from "./GhoLibMascot";

export interface MetadataCandidate {
  title: string;
  authors: string[];
  description: string;
  description_preview?: string;
  publisher: string;
  publishedDate: string;
  tags: string[];
  languages: string[];
  series: string;
  series_index?: number | string | null;
  rating: number | null;
  cover: string;
  cover_proxy_url?: string;
  identifiers: Record<string, string>;
  url: string;
  source_id: string;
  source_name: string;
  is_kindle: boolean;
  score: number;
  rank: number;
}

export function MetadataPickerModal({
  open,
  bookId,
  bookTitle,
  onClose,
  onApplied,
}: {
  open: boolean;
  bookId: number;
  bookTitle: string;
  onClose: () => void;
  onApplied: (message: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [candidates, setCandidates] = useState<MetadataCandidate[]>([]);
  const [loading, setLoading] = useState(false);
  const [applyingIdx, setApplyingIdx] = useState<number | null>(null);
  const [failedCovers, setFailedCovers] = useState<Record<number, boolean>>({});
  const [error, setError] = useState("");

  const fetchCandidates = useCallback(
    async (customQuery?: string) => {
      setLoading(true);
      setError("");
      try {
        const qs = customQuery && customQuery.trim() ? `?q=${encodeURIComponent(customQuery.trim())}` : "";
        const res = await apiGet<{
          ok: boolean;
          query: string;
          candidates: MetadataCandidate[];
        }>(`/api/v2/books/calibre/${bookId}/metadata-candidates${qs}`);
        if (!customQuery) {
          setQuery(res.query || bookTitle);
        }
        setCandidates(res.candidates || []);
        setFailedCovers({});
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to search metadata providers");
      } finally {
        setLoading(false);
      }
    },
    [bookId, bookTitle]
  );

  useEffect(() => {
    if (open) {
      fetchCandidates();
    }
  }, [open, fetchCandidates]);

  if (!open) return null;

  const handleApply = async (cand: MetadataCandidate, idx: number) => {
    setApplyingIdx(idx);
    setError("");
    try {
      const res = await apiPost<{ ok: boolean; message: string }>(
        `/api/v2/books/calibre/${bookId}/refresh-metadata`,
        { candidate: cand }
      );
      onApplied(res.message);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to apply metadata");
    } finally {
      setApplyingIdx(null);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
      <div className="w-full max-w-3xl max-h-[85vh] flex flex-col rounded-2xl bg-[#162133] border border-slate-700/80 shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-slate-700/70">
          <div>
            <h2 className="text-base font-bold text-white flex items-center gap-2">
              <GhoLibEmoji name="search" className="w-6 h-6" />
              Choose Metadata Version
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Kindle / Amazon matches are prioritized first. Pick any edition below to apply its metadata &amp; cover.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
            aria-label="Close"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Search Bar */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            fetchCandidates(query);
          }}
          className="flex items-center gap-2 px-5 py-3 border-b border-slate-700/60 bg-[#0f1726]/60"
        >
          <div className="relative flex-1">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search title, author, or ASIN..."
              className="w-full h-9 pl-9 pr-3 rounded-lg bg-[#162133] border border-slate-700 text-xs text-white placeholder:text-slate-500 focus:outline-none focus:border-amber-400/70"
            />
          </div>
          <button
            type="submit"
            disabled={loading}
            className="inline-flex items-center justify-center gap-1.5 h-9 px-4 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-semibold text-xs leading-none whitespace-nowrap disabled:opacity-60"
          >
            {loading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Search className="w-3.5 h-3.5" />}
            Search
          </button>
        </form>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-3">
          {error && (
            <div className="rounded-lg bg-rose-500/15 border border-rose-500/40 px-3.5 py-2.5 text-xs text-rose-200">
              {error}
            </div>
          )}

          {loading ? (
            <div className="py-12 flex flex-col items-center justify-center gap-2 text-xs text-slate-400">
              <Loader2 className="w-5 h-5 animate-spin text-amber-400" />
              Searching Kindle / Amazon, Google Books, Open Library &amp; Hardcover...
            </div>
          ) : candidates.length === 0 ? (
            <div className="py-12 text-center text-xs text-slate-400">
              No metadata matches found. Try shortening the title or searching by author.
            </div>
          ) : (
            candidates.map((cand, idx) => {
              const isApplying = applyingIdx === idx;
              return (
                <div
                  key={`${cand.source_id}-${idx}-${cand.title}`}
                  className={`rounded-xl border p-3.5 flex gap-3.5 transition-colors ${
                    idx === 0
                      ? "bg-[#1a2740]/95 border-amber-400/45"
                      : "bg-[#0f1726]/75 border-slate-700/70 hover:border-slate-600"
                  }`}
                >
                  <div className="w-16 h-24 shrink-0 rounded-lg overflow-hidden bg-slate-900 border border-slate-700/70">
                    {(cand.cover_proxy_url || cand.cover) && !failedCovers[idx] ? (
                      <img
                        src={cand.cover_proxy_url || cand.cover}
                        alt={cand.title}
                        className="w-full h-full object-cover"
                        loading="lazy"
                        onError={() => setFailedCovers((prev) => ({ ...prev, [idx]: true }))}
                      />
                    ) : (
                      <div className="w-full h-full flex items-center justify-center text-slate-600">
                        <BookOpen className="w-5 h-5" />
                      </div>
                    )}
                  </div>

                  <div className="flex-1 min-w-0 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      {idx === 0 && (
                        <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-400/20 text-amber-300 border border-amber-400/40 leading-none">
                          {cand.is_kindle ? "Kindle · Top Match" : "Top Match"}
                        </span>
                      )}
                      <span
                        className={`inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-medium leading-none border ${
                          cand.is_kindle
                            ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/35"
                            : "bg-slate-800 text-slate-300 border-slate-700"
                        }`}
                      >
                        {cand.source_name || cand.source_id}
                      </span>
                      {cand.publishedDate && (
                        <span className="text-[11px] text-slate-400">{cand.publishedDate}</span>
                      )}
                      {cand.publisher && (
                        <span className="text-[11px] text-slate-400 truncate max-w-[180px]">· {cand.publisher}</span>
                      )}
                      {cand.rating ? (
                        <span className="inline-flex items-center gap-0.5 text-[11px] text-amber-300">
                          <Star className="w-3 h-3 fill-amber-300" /> {Number(cand.rating).toFixed(1)}
                        </span>
                      ) : null}
                    </div>

                    <div className="text-sm font-semibold text-white leading-snug">{cand.title}</div>
                    {cand.authors.length > 0 && (
                      <div className="text-xs text-amber-200/90">{cand.authors.join(", ")}</div>
                    )}
                    {cand.description_preview && (
                      <p className="text-[11px] text-slate-300/90 line-clamp-2 leading-relaxed">
                        {cand.description_preview}
                      </p>
                    )}
                  </div>

                  <div className="shrink-0 flex items-center">
                    <button
                      type="button"
                      disabled={applyingIdx !== null}
                      onClick={() => handleApply(cand, idx)}
                      className="inline-flex items-center justify-center gap-1.5 h-8 px-3 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-semibold text-xs leading-none whitespace-nowrap disabled:opacity-60"
                    >
                      {isApplying ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Check className="w-3.5 h-3.5" />
                      )}
                      Use This
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
