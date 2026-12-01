import {
  Check,
  Copy,
  DownloadCloud,
  Edit3,
  ExternalLink,
  Eye,
  EyeOff,
  Loader2,
  MessageSquareText,
  ShieldCheck,
  Star,
  Trash2,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { apiDelete, apiGet, apiPost, apiPut } from "../api";
import { GhoLibEmoji } from "./GhoLibMascot";

export interface CommunityReviewItem {
  id: number;
  source: string;
  author: string;
  rating: number | null;
  is_spoiler: boolean;
  content: string;
  url: string;
  published_at: string;
}

export interface MediaReviewItem {
  id: number;
  user_id: number;
  user_name: string;
  is_mine: boolean;
  media_kind: "calibre" | "personal" | "movie" | "tv";
  item_id: number;
  rating: number | null;
  verdict: string;
  spoiler_free: string;
  spoiler_text: string;
  has_spoilers: boolean;
  created_at: string;
  updated_at: string;
}

const BOOK_VERDICTS = ["Must Read", "Page-Turner", "Thought-Provoking", "Cozy", "Slow Burn", "Re-readable"];
const MOVIE_VERDICTS = ["Masterpiece", "Rewatchable", "Mind-Bending", "Fun Ride", "Slow Burn", "Visual Feast"];
const TV_VERDICTS = ["Binge-Worthy", "Masterpiece", "Slow Burn", "Must Watch", "Great Cast", "Gripping"];
const RATING_STEPS = [0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5];

export function CompanionReviews({
  kind,
  itemId,
  title,
}: {
  kind: "calibre" | "personal" | "movie" | "tv";
  itemId: number;
  title: string;
}) {
  const [reviews, setReviews] = useState<MediaReviewItem[]>([]);
  const [myReview, setMyReview] = useState<MediaReviewItem | null>(null);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState(false);

  const [rating, setRating] = useState<number | null>(null);
  const [verdict, setVerdict] = useState("");
  const [spoilerFree, setSpoilerFree] = useState("");
  const [spoilerText, setSpoilerText] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const [revealedIds, setRevealedIds] = useState<Record<number, boolean>>({});
  const [copiedId, setCopiedId] = useState<number | null>(null);

  // Community reviews (TMDB / Book catalogs)
  const [commSpoilerFree, setCommSpoilerFree] = useState<CommunityReviewItem[]>([]);
  const [commSpoilers, setCommSpoilers] = useState<CommunityReviewItem[]>([]);
  const [extLinks, setExtLinks] = useState<{ name: string; url: string }[]>([]);
  const [commTab, setCommTab] = useState<"spoiler_free" | "spoilers">("spoiler_free");
  const [fetchingComm, setFetchingComm] = useState(false);
  const [commMsg, setCommMsg] = useState("");
  const [commRevealed, setCommRevealed] = useState<Record<number, boolean>>({});

  const isMovie = kind === "movie";
  const isTv = kind === "tv";
  const accentBtn = isMovie
    ? "bg-teal-400 hover:bg-teal-300 text-slate-950"
    : isTv
      ? "bg-violet-400 hover:bg-violet-300 text-slate-950"
      : "bg-amber-400 hover:bg-amber-300 text-slate-950";
  const accentPill = isMovie
    ? "bg-teal-400/15 text-teal-200 border-teal-400/35"
    : isTv
      ? "bg-violet-400/15 text-violet-200 border-violet-400/35"
      : "bg-amber-400/15 text-amber-200 border-amber-400/35";
  const verdictPresets = isMovie ? MOVIE_VERDICTS : isTv ? TV_VERDICTS : BOOK_VERDICTS;

  const load = useCallback(() => {
    setLoading(true);
    apiGet<{ reviews: MediaReviewItem[]; my_review: MediaReviewItem | null }>(
      `/api/v2/reviews/${kind}/${itemId}`
    )
      .then((res) => {
        setReviews(res.reviews || []);
        setMyReview(res.my_review || null);
      })
      .catch(() => {})
      .finally(() => setLoading(false));

    apiGet<{
      spoiler_free: CommunityReviewItem[];
      spoilers: CommunityReviewItem[];
      external_links: { name: string; url: string }[];
    }>(`/api/v2/reviews/${kind}/${itemId}/community`)
      .then((res) => {
        setCommSpoilerFree(res.spoiler_free || []);
        setCommSpoilers(res.spoilers || []);
        setExtLinks(res.external_links || []);
      })
      .catch(() => {});
  }, [kind, itemId]);

  const handleFetchCommunity = async () => {
    setFetchingComm(true);
    setCommMsg("");
    try {
      const res = await apiPost<{
        ok: boolean;
        message: string;
        spoiler_free: CommunityReviewItem[];
        spoilers: CommunityReviewItem[];
        external_links: { name: string; url: string }[];
      }>(`/api/v2/reviews/${kind}/${itemId}/fetch-community`);
      setCommSpoilerFree(res.spoiler_free || []);
      setCommSpoilers(res.spoilers || []);
      setExtLinks(res.external_links || []);
      setCommMsg(res.message || "");
      setCommRevealed({});
      if ((res.spoiler_free || []).length === 0 && (res.spoilers || []).length > 0) {
        setCommTab("spoilers");
      } else {
        setCommTab("spoiler_free");
      }
    } catch (err) {
      setCommMsg(err instanceof Error ? err.message : "Could not fetch online reviews");
    } finally {
      setFetchingComm(false);
    }
  };

  useEffect(() => {
    setEditing(false);
    setRevealedIds({});
    load();
  }, [load]);

  const openEditor = () => {
    setRating(myReview?.rating ?? null);
    setVerdict(myReview?.verdict ?? "");
    setSpoilerFree(myReview?.spoiler_free ?? "");
    setSpoilerText(myReview?.spoiler_text ?? "");
    setError("");
    setEditing(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError("");
    try {
      await apiPut(`/api/v2/reviews/${kind}/${itemId}`, {
        rating,
        verdict: verdict.trim(),
        spoiler_free: spoilerFree.trim(),
        spoiler_text: spoilerText.trim(),
      });
      setEditing(false);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save review");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!window.confirm("Delete your review?")) return;
    setSaving(true);
    try {
      await apiDelete(`/api/v2/reviews/${kind}/${itemId}`);
      setEditing(false);
      load();
    } finally {
      setSaving(false);
    }
  };

  const handleCopyMarkdown = (rev: MediaReviewItem) => {
    const parts: string[] = [`## ${title}`];
    const meta: string[] = [];
    if (rev.rating !== null) meta.push(`Rating: ${rev.rating.toFixed(1)}/5`);
    if (rev.verdict) meta.push(`Verdict: ${rev.verdict}`);
    if (meta.length) parts.push(`*${meta.join(" · ")}*`);
    if (rev.spoiler_free) {
      parts.push(`\n### Spoiler-Free Review\n${rev.spoiler_free}`);
    }
    if (rev.spoiler_text) {
      parts.push(`\n<details>\n<summary>Spoilers / Deep Dive</summary>\n\n${rev.spoiler_text}\n</details>`);
    }
    navigator.clipboard?.writeText(parts.join("\n")).then(() => {
      setCopiedId(rev.id);
      window.setTimeout(() => setCopiedId(null), 2000);
    });
  };

  return (
    <section className="rounded-2xl bg-[#162133]/90 border border-slate-700/60 p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-bold text-white flex items-center gap-2">
          <MessageSquareText className={`w-4 h-4 ${isMovie ? "text-teal-400" : "text-amber-400"}`} />
          Companion Reviews ({reviews.length})
        </h2>
        {!editing && (
          <button
            type="button"
            onClick={openEditor}
            className={`inline-flex items-center justify-center gap-1.5 h-8 px-3 rounded-lg font-semibold text-xs leading-none whitespace-nowrap ${accentBtn}`}
          >
            <Edit3 className="w-3.5 h-3.5" />
            {myReview ? "Edit My Review" : "Write Review"}
          </button>
        )}
      </div>

      {/* Inline Editor */}
      {editing && (
        <form
          onSubmit={handleSave}
          className="rounded-xl bg-[#0f1726]/85 border border-slate-700/70 p-4 space-y-4 text-xs"
        >
          {/* Rating */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <label className="font-semibold text-slate-200">Your Rating</label>
              {rating !== null && (
                <button
                  type="button"
                  onClick={() => setRating(null)}
                  className="text-[11px] text-slate-400 hover:text-slate-200"
                >
                  Clear
                </button>
              )}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {RATING_STEPS.map((step) => (
                <button
                  key={step}
                  type="button"
                  onClick={() => setRating(step)}
                  className={`inline-flex items-center gap-1 h-7 px-2 rounded-md border text-[11px] font-medium transition-colors ${
                    rating === step
                      ? "bg-amber-400 text-slate-950 border-amber-300 font-bold"
                      : "bg-[#162133] text-slate-300 border-slate-700 hover:border-amber-400/50"
                  }`}
                >
                  <Star className={`w-3 h-3 ${rating === step ? "fill-slate-950" : "fill-amber-300 text-amber-300"}`} />
                  {step.toFixed(1)}
                </button>
              ))}
            </div>
          </div>

          {/* Verdict / Vibe */}
          <div className="space-y-1.5">
            <label className="block font-semibold text-slate-200">Verdict / Vibe (optional)</label>
            <div className="flex flex-wrap gap-1.5">
              {verdictPresets.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => setVerdict(verdict === preset ? "" : preset)}
                  className={`h-7 px-2.5 rounded-full border text-[11px] transition-colors ${
                    verdict === preset
                      ? accentPill + " font-semibold"
                      : "bg-[#162133] text-slate-300 border-slate-700 hover:border-slate-500"
                  }`}
                >
                  {preset}
                </button>
              ))}
            </div>
            <input
              type="text"
              value={verdict}
              onChange={(e) => setVerdict(e.target.value)}
              placeholder="Or type a custom one-line verdict..."
              className="w-full h-8 px-3 rounded-lg bg-[#162133] border border-slate-700 text-white placeholder:text-slate-500 focus:outline-none focus:border-amber-400/70"
            />
          </div>

          {/* Spoiler-Free Review */}
          <div className="space-y-1.5">
            <label className="font-semibold text-emerald-300 flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5" /> Spoiler-Free Review
              <span className="font-normal text-slate-400">(always visible — safe to share)</span>
            </label>
            <textarea
              rows={3}
              value={spoilerFree}
              onChange={(e) => setSpoilerFree(e.target.value)}
              placeholder={`Overall impressions of "${title}" without giving away twists or endings...`}
              className="w-full p-3 rounded-lg bg-[#162133] border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-emerald-400/70 leading-relaxed"
            />
          </div>

          {/* Spoiler Review */}
          <div className="space-y-1.5">
            <label className="font-semibold text-rose-300 flex items-center gap-1.5">
              <EyeOff className="w-3.5 h-3.5" /> Spoiler Thoughts / Deep Dive
              <span className="font-normal text-slate-400">(blurred &amp; hidden until clicked)</span>
            </label>
            <textarea
              rows={4}
              value={spoilerText}
              onChange={(e) => setSpoilerText(e.target.value)}
              placeholder="Ending analysis, favorite twists, character arcs, and full spoilers..."
              className="w-full p-3 rounded-lg bg-[#162133] border border-rose-500/35 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-rose-400/70 leading-relaxed"
            />
          </div>

          {error && <div className="text-rose-300">{error}</div>}

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <div className="flex items-center gap-2">
              <button
                type="submit"
                disabled={saving}
                className={`inline-flex items-center gap-1.5 h-8 px-4 rounded-lg font-semibold leading-none disabled:opacity-60 ${accentBtn}`}
              >
                {saving && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                Save Review
              </button>
              <button
                type="button"
                onClick={() => setEditing(false)}
                className="h-8 px-3 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300"
              >
                Cancel
              </button>
            </div>
            {myReview && (
              <button
                type="button"
                disabled={saving}
                onClick={handleDelete}
                className="inline-flex items-center gap-1 h-8 px-3 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 border border-rose-500/35"
              >
                <Trash2 className="w-3.5 h-3.5" /> Delete
              </button>
            )}
          </div>
        </form>
      )}

      {/* Existing Reviews */}
      {loading ? (
        <div className="text-xs text-slate-400">Loading reviews...</div>
      ) : reviews.length === 0 && !editing ? (
        <div className="rounded-xl bg-[#0f1726]/65 border border-slate-700/50 p-5 flex items-center gap-3.5 text-xs text-slate-400">
          <GhoLibEmoji name={isMovie ? "excited" : "reading"} className="w-11 h-11" />
          <div>
            No companion review yet. Capture your <strong className="text-emerald-300">spoiler-free</strong> take and
            hide your <strong className="text-rose-300">full spoiler deep dive</strong> behind a reveal toggle.
          </div>
        </div>
      ) : (
        <div className="space-y-3">
          {reviews.map((rev) => {
            const revealed = Boolean(revealedIds[rev.id]);
            return (
              <div
                key={rev.id}
                className="rounded-xl bg-[#0f1726]/80 border border-slate-700/60 p-4 space-y-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="font-semibold text-white">{rev.user_name}</span>
                    {rev.is_mine && (
                      <span className="px-1.5 py-0.5 rounded text-[10px] bg-slate-800 text-slate-300 border border-slate-700">
                        You
                      </span>
                    )}
                    {rev.rating !== null && (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-amber-400/15 text-amber-300 font-semibold border border-amber-400/30">
                        <Star className="w-3 h-3 fill-amber-300" /> {rev.rating.toFixed(1)}
                      </span>
                    )}
                    {rev.verdict && (
                      <span className={`px-2 py-0.5 rounded-full text-[11px] font-medium border ${accentPill}`}>
                        {rev.verdict}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-2 text-[11px] text-slate-400">
                    {rev.updated_at && <span>{rev.updated_at.slice(0, 10)}</span>}
                    <button
                      type="button"
                      onClick={() => handleCopyMarkdown(rev)}
                      title="Copy review as Markdown"
                      className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-slate-800/80 hover:bg-slate-700 text-slate-300"
                    >
                      {copiedId === rev.id ? (
                        <>
                          <Check className="w-3 h-3 text-emerald-300" /> Copied
                        </>
                      ) : (
                        <>
                          <Copy className="w-3 h-3" /> Markdown
                        </>
                      )}
                    </button>
                  </div>
                </div>

                {/* Spoiler-Free Version */}
                {rev.spoiler_free && (
                  <div className="space-y-1">
                    <div className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-300">
                      <ShieldCheck className="w-3.5 h-3.5" /> Spoiler-Free
                    </div>
                    <p className="text-xs sm:text-sm text-slate-100 leading-relaxed whitespace-pre-line">
                      {rev.spoiler_free}
                    </p>
                  </div>
                )}

                {/* Spoiler Version (Blurred until revealed) */}
                {rev.has_spoilers && (
                  <div className="rounded-lg border border-rose-500/30 bg-rose-950/20 p-3 space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-rose-300">
                        {revealed ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
                        Spoiler Deep Dive
                      </span>
                      <button
                        type="button"
                        onClick={() => setRevealedIds((prev) => ({ ...prev, [rev.id]: !prev[rev.id] }))}
                        className="inline-flex items-center gap-1 h-6 px-2.5 rounded-md bg-rose-500/20 hover:bg-rose-500/30 text-rose-200 text-[11px] font-medium border border-rose-500/35"
                      >
                        {revealed ? "Hide Spoilers" : "Reveal Spoilers"}
                      </button>
                    </div>
                    {revealed ? (
                      <p className="text-xs sm:text-sm text-slate-100 leading-relaxed whitespace-pre-line">
                        {rev.spoiler_text}
                      </p>
                    ) : (
                      <div
                        onClick={() => setRevealedIds((prev) => ({ ...prev, [rev.id]: true }))}
                        className="cursor-pointer select-none relative overflow-hidden rounded-md py-2"
                      >
                        <p className="text-xs text-slate-300 blur-sm opacity-45 line-clamp-2 pointer-events-none">
                          {rev.spoiler_text}
                        </p>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Community / Downloaded Best Reviews (TMDB & Book Catalogs) */}
      <div className="pt-4 border-t border-slate-700/60 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-xs font-bold text-slate-200 uppercase tracking-wider">
              Best Online Reviews ({commSpoilerFree.length + commSpoilers.length})
            </h3>
            {extLinks.map((lnk) => (
              <a
                key={lnk.name}
                href={lnk.url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-[#0f1726]/85 hover:bg-slate-800 text-[11px] text-slate-300 hover:text-white border border-slate-700/70"
              >
                <ExternalLink className="w-3 h-3" /> {lnk.name}
              </a>
            ))}
          </div>
          <button
            type="button"
            disabled={fetchingComm}
            onClick={handleFetchCommunity}
            className="inline-flex items-center justify-center gap-1.5 h-8 px-3 rounded-lg bg-[#0f1726]/85 hover:bg-slate-800 text-slate-200 text-xs font-medium border border-slate-600/70 disabled:opacity-60"
          >
            {fetchingComm ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <DownloadCloud className="w-3.5 h-3.5 text-amber-300" />
            )}
            {commSpoilerFree.length + commSpoilers.length > 0
              ? isMovie
                ? "Refresh TMDB Reviews"
                : "Refresh Online Reviews"
              : isMovie
              ? "Download Best TMDB Reviews"
              : "Download Online Reviews"}
          </button>
        </div>

        {commMsg && <div className="text-xs text-emerald-300">{commMsg}</div>}

        {commSpoilerFree.length + commSpoilers.length > 0 && (
          <div className="space-y-3">
            <div className="inline-flex rounded-lg bg-[#0f1726] border border-slate-700/70 p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setCommTab("spoiler_free")}
                className={`h-7 px-3 rounded-md inline-flex items-center gap-1.5 font-medium transition-colors ${
                  commTab === "spoiler_free"
                    ? "bg-emerald-500/20 text-emerald-200 border border-emerald-500/35"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                <ShieldCheck className="w-3.5 h-3.5" /> Spoiler-Free ({commSpoilerFree.length})
              </button>
              <button
                type="button"
                onClick={() => setCommTab("spoilers")}
                className={`h-7 px-3 rounded-md inline-flex items-center gap-1.5 font-medium transition-colors ${
                  commTab === "spoilers"
                    ? "bg-rose-500/20 text-rose-200 border border-rose-500/35"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                <EyeOff className="w-3.5 h-3.5" /> Contains Spoilers ({commSpoilers.length})
              </button>
            </div>

            {commTab === "spoiler_free" ? (
              commSpoilerFree.length === 0 ? (
                <div className="text-xs text-slate-400 py-2">
                  No spoiler-free reviews in this batch — check the Contains Spoilers tab or Letterboxd/Goodreads links above.
                </div>
              ) : (
                <div className="space-y-2.5">
                  {commSpoilerFree.map((cr) => (
                    <div
                      key={cr.id}
                      className="rounded-xl bg-[#0f1726]/75 border border-slate-700/60 p-3.5 space-y-1.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-slate-100">{cr.author}</span>
                          <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700">
                            {cr.source}
                          </span>
                          {cr.rating !== null && (
                            <span className="inline-flex items-center gap-0.5 text-amber-300 font-semibold">
                              <Star className="w-3 h-3 fill-amber-300" /> {cr.rating.toFixed(1)}
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-2 text-slate-400">
                          {cr.published_at && <span>{cr.published_at}</span>}
                          {cr.url && (
                            <a
                              href={cr.url}
                              target="_blank"
                              rel="noreferrer"
                              className="text-amber-300 hover:underline inline-flex items-center gap-0.5"
                            >
                              Source <ExternalLink className="w-2.5 h-2.5" />
                            </a>
                          )}
                        </div>
                      </div>
                      <p className="text-xs text-slate-200 leading-relaxed whitespace-pre-line line-clamp-6">
                        {cr.content}
                      </p>
                    </div>
                  ))}
                </div>
              )
            ) : commSpoilers.length === 0 ? (
              <div className="text-xs text-slate-400 py-2">No spoiler-tagged reviews in this batch.</div>
            ) : (
              <div className="space-y-2.5">
                {commSpoilers.map((cr) => {
                  const isShown = Boolean(commRevealed[cr.id]);
                  return (
                    <div
                      key={cr.id}
                      className="rounded-xl bg-rose-950/20 border border-rose-500/30 p-3.5 space-y-2"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-slate-100">{cr.author}</span>
                          <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700">
                            {cr.source}
                          </span>
                          {cr.rating !== null && (
                            <span className="inline-flex items-center gap-0.5 text-amber-300 font-semibold">
                              <Star className="w-3 h-3 fill-amber-300" /> {cr.rating.toFixed(1)}
                            </span>
                          )}
                        </div>
                        <button
                          type="button"
                          onClick={() => setCommRevealed((p) => ({ ...p, [cr.id]: !p[cr.id] }))}
                          className="inline-flex items-center gap-1 h-6 px-2.5 rounded-md bg-rose-500/20 hover:bg-rose-500/30 text-rose-200 border border-rose-500/35 font-medium"
                        >
                          {isShown ? <Eye className="w-3 h-3" /> : <EyeOff className="w-3 h-3" />}
                          {isShown ? "Hide" : "Reveal Spoiler"}
                        </button>
                      </div>
                      {isShown ? (
                        <p className="text-xs text-slate-200 leading-relaxed whitespace-pre-line">{cr.content}</p>
                      ) : (
                        <div
                          onClick={() => setCommRevealed((p) => ({ ...p, [cr.id]: true }))}
                          className="cursor-pointer select-none py-1"
                        >
                          <p className="text-xs text-slate-300 blur-sm opacity-45 line-clamp-2 pointer-events-none">
                            {cr.content}
                          </p>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
