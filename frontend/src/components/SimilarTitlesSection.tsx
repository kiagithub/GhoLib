import { BookmarkPlus, BookOpen, Check, ExternalLink, Film, Loader2, Sparkles, Star, Tv } from "lucide-react";
import { useEffect, useState } from "react";
import { apiGet, apiPost } from "../api";

interface RecommendationItem {
  tmdb_id?: number;
  media_type?: "movie" | "tv";
  title: string;
  authors?: string[];
  year?: string;
  release_date?: string;
  overview?: string;
  poster_url?: string;
  poster_proxy_url?: string;
  rating?: number | null;
  source: string;
  reason?: string;
  url?: string;
}

export function SimilarTitlesSection({
  kind,
  itemId,
  onWishlistUpdated,
}: {
  kind: "calibre" | "personal" | "movie" | "tv";
  itemId: number;
  onWishlistUpdated?: () => void;
}) {
  const [items, setItems] = useState<RecommendationItem[]>([]);
  const [sourceLabel, setSourceLabel] = useState("");
  const [loading, setLoading] = useState(true);
  const [addingKey, setAddingKey] = useState<string | null>(null);
  const [addedKeys, setAddedKeys] = useState<Record<string, boolean>>({});
  const [failedImgs, setFailedImgs] = useState<Record<string, boolean>>({});

  useEffect(() => {
    setLoading(true);
    setItems([]);
    apiGet<{ items: RecommendationItem[]; source?: string }>(`/api/v2/recommendations/${kind}/${itemId}`)
      .then((res) => {
        setItems(res.items || []);
        setSourceLabel(res.source || (kind === "movie" || kind === "tv" ? "TMDB" : "Open Library"));
      })
      .catch(() => setItems([]))
      .finally(() => setLoading(false));
  }, [kind, itemId]);

  const handleAddToWishlist = async (rec: RecommendationItem, key: string) => {
    setAddingKey(key);
    try {
      const contentType = kind === "movie" ? "movie" : kind === "tv" ? "tv" : "book";
      await apiPost("/api/v2/wishlist", {
        content_type: contentType,
        tmdb_id: rec.tmdb_id,
        title: rec.title,
        authors: rec.authors || [],
        release_date: rec.release_date || rec.year || "",
        overview: rec.overview || "",
        cover_url: rec.poster_url || "",
        metadata_provider: rec.source.toLowerCase(),
        metadata_id: rec.tmdb_id ? String(rec.tmdb_id) : "",
        metadata_url: rec.url || "",
        note: rec.reason ? `Recommended via ${rec.source} (${rec.reason})` : `Recommended via ${rec.source}`,
      });
      setAddedKeys((prev) => ({ ...prev, [key]: true }));
      onWishlistUpdated?.();
    } finally {
      setAddingKey(null);
    }
  };

  if (!loading && items.length === 0) return null;

  const isMovie = kind === "movie";
  const isTv = kind === "tv";
  const accentText = isMovie ? "text-teal-300" : isTv ? "text-violet-300" : "text-amber-300";

  return (
    <section className="rounded-2xl bg-[#162133]/90 border border-slate-700/60 p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-bold text-white flex items-center gap-2">
          <Sparkles className={`w-4 h-4 ${accentText}`} /> If You Liked This...
        </h2>
        {sourceLabel && (
          <span className="text-[10px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded-full bg-[#0f1726] text-slate-300 border border-slate-700/80">
            Source: {sourceLabel}
          </span>
        )}
      </div>

      {loading ? (
        <div className="py-6 flex items-center justify-center gap-2 text-xs text-slate-400">
          <Loader2 className="w-4 h-4 animate-spin" /> Loading accredited recommendations...
        </div>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-3.5">
          {items.map((rec, idx) => {
            const key = `${rec.tmdb_id || rec.title}-${idx}`;
            const added = Boolean(addedKeys[key]);
            return (
              <div
                key={key}
                className="flex flex-col rounded-xl bg-[#0f1726]/85 border border-slate-700/60 overflow-hidden"
              >
                <div className="relative aspect-[2/3] bg-[#0b1220] overflow-hidden">
                  {rec.poster_proxy_url && !failedImgs[key] ? (
                    <img
                      src={rec.poster_proxy_url}
                      alt={rec.title}
                      loading="lazy"
                      className="w-full h-full object-cover"
                      onError={() => setFailedImgs((p) => ({ ...p, [key]: true }))}
                    />
                  ) : (
                    <div className="w-full h-full flex flex-col items-center justify-center gap-1.5 p-3 text-center text-slate-500">
                      {isMovie ? (
                        <Film className="w-6 h-6 opacity-60" />
                      ) : isTv ? (
                        <Tv className="w-6 h-6 opacity-60" />
                      ) : (
                        <BookOpen className="w-6 h-6 opacity-60" />
                      )}
                      <span className="text-[11px] font-medium text-slate-400 line-clamp-3">{rec.title}</span>
                    </div>
                  )}
                  {rec.rating != null && (
                    <span className="absolute top-1.5 right-1.5 inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-slate-950/85 text-[10px] font-bold text-amber-300 border border-amber-400/30">
                      <Star className="w-2.5 h-2.5 fill-amber-300" /> {rec.rating.toFixed(1)}
                    </span>
                  )}
                </div>

                <div className="p-2.5 flex-1 flex flex-col justify-between gap-2">
                  <div className="space-y-0.5">
                    <div className="text-xs font-semibold text-white line-clamp-2 leading-snug" title={rec.title}>
                      {rec.title}
                    </div>
                    <div className="text-[10px] text-slate-400 truncate">
                      {rec.authors?.length
                        ? rec.authors[0]
                        : rec.year || rec.reason || rec.source}
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={added || addingKey === key}
                      onClick={() => handleAddToWishlist(rec, key)}
                      className={`flex-1 inline-flex items-center justify-center gap-1 h-7 px-2 rounded-lg text-[11px] font-semibold transition-colors ${
                        added
                          ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/35"
                          : "bg-amber-400/15 hover:bg-amber-400/25 text-amber-200 border border-amber-400/35"
                      }`}
                    >
                      {addingKey === key ? (
                        <Loader2 className="w-3 h-3 animate-spin" />
                      ) : added ? (
                        <Check className="w-3 h-3" />
                      ) : (
                        <BookmarkPlus className="w-3 h-3" />
                      )}
                      {added ? "Saved" : "Wishlist"}
                    </button>
                    {rec.url && (
                      <a
                        href={rec.url}
                        target="_blank"
                        rel="noreferrer"
                        title={`View on ${rec.source}`}
                        className="inline-flex items-center justify-center w-7 h-7 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 shrink-0"
                      >
                        <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
