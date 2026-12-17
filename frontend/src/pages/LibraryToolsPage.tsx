import {
  AlertTriangle,
  Barcode,
  BookOpen,
  CheckCircle2,
  Copy,
  FileText,
  GitMerge,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Star,
  Trash2,
  Wrench,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiDelete, apiGet, apiPost } from "../api";

type ToolTab = "duplicates" | "isbn" | "quality";

interface AuditBook {
  id: number;
  source: "calibre" | "personal";
  title: string;
  authors: string[];
  formats: string[];
  isbn?: string;
  has_cover?: boolean;
  cover_url?: string | null;
  location?: string;
}

interface DuplicateGroup {
  id: string;
  reason: "isbn" | "exact_title_author" | "fuzzy_title";
  match_key: string;
  confidence: "high" | "medium";
  items: AuditBook[];
}

interface ExtractedIsbnRow {
  source: string;
  id: number;
  title: string;
  isbn: string;
  via: string;
}

interface QualityReport {
  total_books: number;
  health_score: number;
  counts: Record<string, number>;
  issues: Record<string, AuditBook[]>;
}

const QUALITY_CATEGORIES: { key: string; label: string; color: string }[] = [
  { key: "missing_cover", label: "Missing Cover", color: "text-amber-300 border-amber-400/35" },
  { key: "missing_isbn", label: "Missing ISBN", color: "text-sky-300 border-sky-400/35" },
  { key: "missing_pages", label: "Missing Pages", color: "text-teal-300 border-teal-400/35" },
  { key: "missing_rating", label: "Missing Rating", color: "text-yellow-300 border-yellow-400/35" },
  { key: "missing_description", label: "Missing Synopsis", color: "text-indigo-300 border-indigo-400/35" },
  { key: "missing_author", label: "Missing Author", color: "text-orange-300 border-orange-400/35" },
  { key: "missing_file", label: "Missing File", color: "text-rose-300 border-rose-400/35" },
];

export function LibraryToolsPage({ onUpdated }: { onUpdated?: () => void }) {
  const [tab, setTab] = useState<ToolTab>("duplicates");

  // Find Duplicates state
  const [dupMode, setDupMode] = useState<"all" | "isbn" | "title">("all");
  const [dupLoading, setDupLoading] = useState(false);
  const [dupGroups, setDupGroups] = useState<DuplicateGroup[]>([]);
  const [deletingKey, setDeletingKey] = useState<string | null>(null);
  const [mergingKey, setMergingKey] = useState<string | null>(null);
  const [dupMsg, setDupMsg] = useState("");

  // Extract ISBN state
  const [isbnLoading, setIsbnLoading] = useState(false);
  const [missingIsbnBooks, setMissingIsbnBooks] = useState<AuditBook[]>([]);
  const [allowOnlineIsbn, setAllowOnlineIsbn] = useState(true);
  const [extractingIsbn, setExtractingIsbn] = useState(false);
  const [extractedRows, setExtractedRows] = useState<ExtractedIsbnRow[]>([]);
  const [isbnMsg, setIsbnMsg] = useState("");

  // Quality Check state
  const [qcLoading, setQcLoading] = useState(false);
  const [qcReport, setQcReport] = useState<QualityReport | null>(null);
  const [qcCategory, setQcCategory] = useState<string>("missing_cover");
  const [qcMsg, setQcMsg] = useState("");
  const [qcBusy, setQcBusy] = useState<string | null>(null);

  const loadDuplicates = useCallback(async (mode = dupMode) => {
    setDupLoading(true);
    try {
      const res = await apiGet<{ groups: DuplicateGroup[] }>(`/api/v2/tools/duplicates?mode=${mode}`);
      setDupGroups(res.groups || []);
    } finally {
      setDupLoading(false);
    }
  }, [dupMode]);

  const loadMissingIsbns = useCallback(async () => {
    setIsbnLoading(true);
    try {
      const res = await apiGet<{ missing: AuditBook[] }>("/api/v2/tools/extract-isbn");
      setMissingIsbnBooks(res.missing || []);
    } finally {
      setIsbnLoading(false);
    }
  }, []);

  const loadQualityCheck = useCallback(async () => {
    setQcLoading(true);
    try {
      const res = await apiGet<QualityReport>("/api/v2/tools/quality-check");
      setQcReport(res);
    } finally {
      setQcLoading(false);
    }
  }, []);

  useEffect(() => {
    if (tab === "duplicates") loadDuplicates();
    if (tab === "isbn") loadMissingIsbns();
    if (tab === "quality") loadQualityCheck();
  }, [tab, loadDuplicates, loadMissingIsbns, loadQualityCheck]);

  const handleDeleteDuplicate = async (book: AuditBook) => {
    if (!window.confirm(`Delete "${book.title}" (${book.source}) from your library?`)) return;
    const key = `${book.source}-${book.id}`;
    setDeletingKey(key);
    setDupMsg("");
    try {
      await apiDelete(`/api/v2/books/${book.source}/${book.id}`);
      await loadDuplicates();
      onUpdated?.();
    } finally {
      setDeletingKey(null);
    }
  };

  const handleMergeDuplicateGroup = async (target: AuditBook, group: DuplicateGroup) => {
    const otherCalibre = group.items.filter((it) => it.source === "calibre" && it.id !== target.id);
    if (otherCalibre.length === 0) return;
    const extraFmts = Array.from(
      new Set(otherCalibre.flatMap((it) => it.formats || []).filter((f) => !(target.formats || []).includes(f)))
    );
    const fmtText = extraFmts.length > 0 ? ` (${extraFmts.join(", ")})` : "";
    if (
      !window.confirm(
        `Keep "${target.title}" and merge formats${fmtText} from ${otherCalibre.length} other duplicate${
          otherCalibre.length === 1 ? "" : "s"
        }? The redundant duplicate record${otherCalibre.length === 1 ? "" : "s"} will be removed after copying formats.`
      )
    ) {
      return;
    }
    const key = `calibre-${target.id}`;
    setMergingKey(key);
    setDupMsg("");
    try {
      const res = await apiPost<{ message: string }>("/api/v2/tools/duplicates/merge", {
        target_id: target.id,
        source_ids: otherCalibre.map((it) => it.id),
      });
      setDupMsg(res.message);
      await loadDuplicates();
      onUpdated?.();
    } catch (err) {
      setDupMsg(err instanceof Error ? err.message : "Could not merge duplicate books.");
    } finally {
      setMergingKey(null);
    }
  };

  const handleRunExtractIsbn = async () => {
    setExtractingIsbn(true);
    setIsbnMsg("Scanning local EPUB/PDF/TXT files & online databases for valid ISBN-13s...");
    try {
      const res = await apiPost<{ message: string; found?: ExtractedIsbnRow[] }>("/api/v2/tools/extract-isbn", {
        allow_online: allowOnlineIsbn,
      });
      setIsbnMsg(res.message);
      setExtractedRows(res.found || []);
      await loadMissingIsbns();
      onUpdated?.();
    } catch (err) {
      setIsbnMsg(err instanceof Error ? err.message : "Could not extract ISBNs.");
    } finally {
      setExtractingIsbn(false);
    }
  };

  const handleQuickFix = async (kind: "isbn" | "pages" | "ratings" | "covers") => {
    setQcBusy(kind);
    setQcMsg("");
    try {
      let res: { message?: string };
      if (kind === "isbn") {
        res = await apiPost("/api/v2/tools/extract-isbn", { allow_online: true });
      } else if (kind === "pages") {
        res = await apiPost("/api/v2/books/fetch-page-counts", { algorithm: "ade" });
      } else if (kind === "ratings") {
        res = await apiPost("/api/v2/books/fetch-ratings");
      } else {
        res = await apiPost("/api/v2/books/calibre/fix-missing-covers");
      }
      setQcMsg(res.message || "Quick fix completed.");
      await loadQualityCheck();
      onUpdated?.();
    } catch (err) {
      setQcMsg(err instanceof Error ? err.message : "Quick fix failed.");
    } finally {
      setQcBusy(null);
    }
  };

  return (
    <div className="space-y-5 max-w-5xl">
      {/* Header & Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2">
            <Wrench className="w-5 h-5 text-amber-400" /> Library Tools
          </h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Calibre-inspired maintenance plugins: Find Duplicates, Extract ISBN, and Quality Check.
          </p>
        </div>

        <div className="inline-flex rounded-xl bg-[#162133] border border-slate-700/70 p-1 text-xs">
          <button
            type="button"
            onClick={() => setTab("duplicates")}
            className={`inline-flex items-center gap-1.5 h-8 px-3 rounded-lg font-medium transition-colors ${
              tab === "duplicates" ? "bg-amber-400 text-slate-950 font-semibold" : "text-slate-300 hover:text-white"
            }`}
          >
            <Copy className="w-3.5 h-3.5" /> Find Duplicates
          </button>
          <button
            type="button"
            onClick={() => setTab("isbn")}
            className={`inline-flex items-center gap-1.5 h-8 px-3 rounded-lg font-medium transition-colors ${
              tab === "isbn" ? "bg-sky-400 text-slate-950 font-semibold" : "text-slate-300 hover:text-white"
            }`}
          >
            <Barcode className="w-3.5 h-3.5" /> Extract ISBN
          </button>
          <button
            type="button"
            onClick={() => setTab("quality")}
            className={`inline-flex items-center gap-1.5 h-8 px-3 rounded-lg font-medium transition-colors ${
              tab === "quality" ? "bg-emerald-400 text-slate-950 font-semibold" : "text-slate-300 hover:text-white"
            }`}
          >
            <ShieldCheck className="w-3.5 h-3.5" /> Quality Check
          </button>
        </div>
      </div>

      {/* TAB 1: FIND DUPLICATES */}
      {tab === "duplicates" && (
        <div className="space-y-4">
          <div className="rounded-xl bg-[#162133]/90 border border-slate-700/60 p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="text-slate-400 font-semibold">Match Mode:</span>
              {(
                [
                  ["all", "All (ISBN + Title/Author + Fuzzy)"],
                  ["isbn", "ISBN Only"],
                  ["title", "Title & Author"],
                ] as const
              ).map(([m, label]) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => {
                    setDupMode(m);
                    loadDuplicates(m);
                  }}
                  className={`h-8 px-3 rounded-lg border font-medium transition-colors ${
                    dupMode === m
                      ? "bg-amber-400/20 text-amber-200 border-amber-400/50"
                      : "bg-[#0f1726] text-slate-300 border-slate-700 hover:text-white"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
            <button
              type="button"
              disabled={dupLoading}
              onClick={() => loadDuplicates()}
              className="inline-flex items-center gap-1.5 h-8 px-3 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200"
            >
              {dupLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
              Rescan
            </button>
          </div>

          {dupMsg && (
            <div className="px-3 py-2 rounded-lg bg-emerald-500/15 border border-emerald-500/35 text-xs text-emerald-200">
              {dupMsg}
            </div>
          )}

          {dupLoading ? (
            <div className="py-12 text-center text-xs text-slate-400">Scanning library for duplicate books...</div>
          ) : dupGroups.length === 0 ? (
            <div className="rounded-2xl bg-[#162133]/70 border border-slate-700/60 p-8 text-center space-y-2">
              <CheckCircle2 className="w-10 h-10 text-emerald-400 mx-auto" />
              <div className="text-sm font-semibold text-white">No duplicate books found!</div>
              <p className="text-xs text-slate-400">Your Calibre and Personal book collections look clean.</p>
            </div>
          ) : (
            <div className="space-y-3">
              {dupGroups.map((group) => (
                <div
                  key={group.id}
                  className="rounded-xl bg-[#162133]/90 border border-slate-700/60 overflow-hidden"
                >
                  <div className="px-4 py-2.5 bg-[#0f1726]/80 border-b border-slate-700/60 flex items-center justify-between gap-2 text-xs">
                    <div className="font-semibold text-white truncate">{group.match_key}</div>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase ${
                        group.confidence === "high"
                          ? "bg-rose-500/20 text-rose-300 border border-rose-500/40"
                          : "bg-amber-500/20 text-amber-300 border border-amber-500/40"
                      }`}
                    >
                      {group.reason.replace(/_/g, " ")} · {group.items.length} copies
                    </span>
                  </div>
                  <div className="divide-y divide-slate-800/80">
                    {group.items.map((item) => {
                      const key = `${item.source}-${item.id}`;
                      const otherCalibreCount =
                        item.source === "calibre"
                          ? group.items.filter((it) => it.source === "calibre" && it.id !== item.id).length
                          : 0;
                      return (
                        <div key={key} className="px-4 py-3 flex items-center justify-between gap-3">
                          <div className="flex items-center gap-3 min-w-0">
                            <div className="w-9 h-13 rounded bg-[#0f1726] border border-slate-700 overflow-hidden shrink-0 flex items-center justify-center">
                              {item.cover_url ? (
                                <img src={item.cover_url} alt={item.title} className="w-full h-full object-cover" />
                              ) : (
                                <BookOpen className="w-4 h-4 text-slate-500" />
                              )}
                            </div>
                            <div className="min-w-0">
                              <Link
                                to={`/books/${item.source}/${item.id}`}
                                className="text-xs font-semibold text-white hover:text-amber-300 truncate block"
                              >
                                {item.title}
                              </Link>
                              <div className="text-[11px] text-slate-400 truncate">
                                {item.authors.join(", ") || "Unknown author"}
                              </div>
                              <div className="flex flex-wrap gap-1.5 mt-1 text-[10px]">
                                <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 uppercase">
                                  {item.source}
                                </span>
                                {item.formats.map((f) => (
                                  <span key={f} className="px-1.5 py-0.5 rounded bg-amber-400/15 text-amber-300">
                                    {f}
                                  </span>
                                ))}
                                {item.isbn && <span className="text-slate-400">ISBN: {item.isbn}</span>}
                              </div>
                            </div>
                          </div>
                          <div className="inline-flex items-center gap-1.5 shrink-0">
                            {otherCalibreCount > 0 && (
                              <button
                                type="button"
                                disabled={mergingKey !== null || deletingKey !== null}
                                onClick={() => handleMergeDuplicateGroup(item, group)}
                                title="Keep this book and integrate formats from the other duplicate copies"
                                className="inline-flex items-center gap-1 h-8 px-2.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-300 border border-emerald-500/35 text-xs font-medium shrink-0 disabled:opacity-50"
                              >
                                {mergingKey === key ? (
                                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                ) : (
                                  <GitMerge className="w-3.5 h-3.5" />
                                )}
                                Keep & Merge
                              </button>
                            )}
                            <button
                              type="button"
                              disabled={deletingKey === key || mergingKey !== null}
                              onClick={() => handleDeleteDuplicate(item)}
                              className="inline-flex items-center gap-1 h-8 px-2.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 border border-rose-500/35 text-xs shrink-0 disabled:opacity-50"
                            >
                              {deletingKey === key ? (
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                              ) : (
                                <Trash2 className="w-3.5 h-3.5" />
                              )}
                              Delete
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* TAB 2: EXTRACT ISBN */}
      {tab === "isbn" && (
        <div className="space-y-4">
          <div className="rounded-xl bg-[#162133]/90 border border-slate-700/60 p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-1">
              <div className="text-xs font-semibold text-white">
                {missingIsbnBooks.length} book{missingIsbnBooks.length === 1 ? "" : "s"} missing an ISBN
              </div>
              <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={allowOnlineIsbn}
                  onChange={(e) => setAllowOnlineIsbn(e.target.checked)}
                  className="accent-sky-400"
                />
                Also look up online (Google Books &amp; Open Library) if not embedded in file
              </label>
            </div>
            <button
              type="button"
              disabled={extractingIsbn || missingIsbnBooks.length === 0}
              onClick={handleRunExtractIsbn}
              className="inline-flex items-center gap-1.5 h-9 px-4 rounded-lg bg-sky-400 hover:bg-sky-300 text-slate-950 font-semibold text-xs disabled:opacity-60"
            >
              {extractingIsbn ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Barcode className="w-3.5 h-3.5" />}
              Scan &amp; Extract ISBNs
            </button>
          </div>

          {isbnMsg && (
            <div className="rounded-xl bg-sky-500/15 border border-sky-400/35 px-4 py-2.5 text-xs text-sky-200">
              {isbnMsg}
            </div>
          )}

          {extractedRows.length > 0 && (
            <div className="rounded-xl bg-[#162133]/90 border border-emerald-500/35 overflow-hidden">
              <div className="px-4 py-2.5 bg-emerald-500/10 border-b border-emerald-500/25 text-xs font-semibold text-emerald-300">
                Newly Extracted ISBNs ({extractedRows.length})
              </div>
              <div className="divide-y divide-slate-800/80 max-h-60 overflow-y-auto">
                {extractedRows.map((r) => (
                  <div key={`${r.source}-${r.id}`} className="px-4 py-2.5 flex items-center justify-between text-xs">
                    <Link to={`/books/${r.source}/${r.id}`} className="font-medium text-white hover:text-amber-300 truncate">
                      {r.title}
                    </Link>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className="font-mono text-emerald-300">{r.isbn}</span>
                      <span className="px-1.5 py-0.5 rounded bg-slate-800 text-[10px] text-slate-400">{r.via}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {isbnLoading ? (
            <div className="py-10 text-center text-xs text-slate-400">Checking library for missing ISBNs...</div>
          ) : missingIsbnBooks.length === 0 ? (
            <div className="rounded-2xl bg-[#162133]/70 border border-slate-700/60 p-8 text-center space-y-2">
              <CheckCircle2 className="w-10 h-10 text-emerald-400 mx-auto" />
              <div className="text-sm font-semibold text-white">Every book has an ISBN!</div>
            </div>
          ) : (
            <div className="rounded-xl bg-[#162133]/85 border border-slate-700/60 divide-y divide-slate-800/80 max-h-96 overflow-y-auto">
              {missingIsbnBooks.map((b) => (
                <Link
                  key={`${b.source}-${b.id}`}
                  to={`/books/${b.source}/${b.id}`}
                  className="px-4 py-2.5 flex items-center justify-between gap-3 hover:bg-slate-800/50 transition-colors text-xs"
                >
                  <div className="min-w-0">
                    <div className="font-semibold text-white truncate">{b.title}</div>
                    <div className="text-[11px] text-slate-400 truncate">
                      {b.authors.join(", ") || "Unknown author"}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {b.formats.slice(0, 2).map((f) => (
                      <span key={f} className="px-1.5 py-0.5 rounded bg-slate-800 text-[10px] text-slate-300">
                        {f}
                      </span>
                    ))}
                  </div>
                </Link>
              ))}
            </div>
          )}
        </div>
      )}

      {/* TAB 3: QUALITY CHECK */}
      {tab === "quality" && (
        <div className="space-y-4">
          {qcLoading && !qcReport ? (
            <div className="py-12 text-center text-xs text-slate-400">Running library quality audit...</div>
          ) : qcReport ? (
            <>
              {/* Health Score + Quick Fixes */}
              <div className="rounded-2xl bg-[#162133]/90 border border-slate-700/60 p-5 flex flex-wrap items-center justify-between gap-4">
                <div className="space-y-1.5">
                  <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Library Health Score ({qcReport.total_books} books audited)
                  </div>
                  <div className="flex items-baseline gap-3">
                    <span
                      className={`text-3xl font-bold ${
                        qcReport.health_score >= 85
                          ? "text-emerald-400"
                          : qcReport.health_score >= 60
                            ? "text-amber-300"
                            : "text-rose-400"
                      }`}
                    >
                      {qcReport.health_score}%
                    </span>
                    <div className="w-40 h-2 rounded-full bg-slate-800 overflow-hidden">
                      <div
                        className={`h-full rounded-full ${
                          qcReport.health_score >= 85
                            ? "bg-emerald-400"
                            : qcReport.health_score >= 60
                              ? "bg-amber-400"
                              : "bg-rose-400"
                        }`}
                        style={{ width: `${qcReport.health_score}%` }}
                      />
                    </div>
                  </div>
                </div>

                <div className="flex flex-wrap gap-2 text-xs">
                  {(qcReport.counts.missing_isbn || 0) > 0 && (
                    <button
                      type="button"
                      disabled={qcBusy !== null}
                      onClick={() => handleQuickFix("isbn")}
                      className="inline-flex items-center gap-1.5 h-8 px-3 rounded-lg bg-sky-500/20 hover:bg-sky-500/30 text-sky-200 border border-sky-400/40 disabled:opacity-60"
                    >
                      {qcBusy === "isbn" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Barcode className="w-3.5 h-3.5" />}
                      Extract ISBNs
                    </button>
                  )}
                  {(qcReport.counts.missing_pages || 0) > 0 && (
                    <button
                      type="button"
                      disabled={qcBusy !== null}
                      onClick={() => handleQuickFix("pages")}
                      className="inline-flex items-center gap-1.5 h-8 px-3 rounded-lg bg-teal-500/20 hover:bg-teal-500/30 text-teal-200 border border-teal-400/40 disabled:opacity-60"
                    >
                      {qcBusy === "pages" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileText className="w-3.5 h-3.5" />}
                      Count Pages
                    </button>
                  )}
                  {(qcReport.counts.missing_rating || 0) > 0 && (
                    <button
                      type="button"
                      disabled={qcBusy !== null}
                      onClick={() => handleQuickFix("ratings")}
                      className="inline-flex items-center gap-1.5 h-8 px-3 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 text-amber-200 border border-amber-400/40 disabled:opacity-60"
                    >
                      {qcBusy === "ratings" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Star className="w-3.5 h-3.5" />}
                      Fetch Ratings
                    </button>
                  )}
                  {(qcReport.counts.missing_cover || 0) > 0 && (
                    <button
                      type="button"
                      disabled={qcBusy !== null}
                      onClick={() => handleQuickFix("covers")}
                      className="inline-flex items-center gap-1.5 h-8 px-3 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-600 disabled:opacity-60"
                    >
                      {qcBusy === "covers" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
                      Fix Covers
                    </button>
                  )}
                </div>
              </div>

              {qcMsg && (
                <div className="rounded-xl bg-emerald-500/15 border border-emerald-400/35 px-4 py-2.5 text-xs text-emerald-200">
                  {qcMsg}
                </div>
              )}

              {/* Category Summary Cards */}
              <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2">
                {QUALITY_CATEGORIES.map((cat) => {
                  const count = qcReport.counts[cat.key] || 0;
                  const active = qcCategory === cat.key;
                  return (
                    <button
                      key={cat.key}
                      type="button"
                      onClick={() => setQcCategory(cat.key)}
                      className={`p-3 rounded-xl border text-left transition-colors ${
                        active
                          ? `bg-[#1b2940] ${cat.color}`
                          : "bg-[#162133]/80 border-slate-700/60 text-slate-300 hover:border-slate-500"
                      }`}
                    >
                      <div className="text-lg font-bold text-white tabular-nums">{count}</div>
                      <div className="text-[11px] leading-tight mt-0.5">{cat.label}</div>
                    </button>
                  );
                })}
              </div>

              {/* Affected Books List */}
              <div className="rounded-xl bg-[#162133]/90 border border-slate-700/60 overflow-hidden">
                <div className="px-4 py-2.5 bg-[#0f1726]/80 border-b border-slate-700/60 flex items-center justify-between text-xs">
                  <span className="font-semibold text-white flex items-center gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5 text-amber-400" />
                    {QUALITY_CATEGORIES.find((c) => c.key === qcCategory)?.label} (
                    {(qcReport.issues[qcCategory] || []).length})
                  </span>
                </div>
                {(qcReport.issues[qcCategory] || []).length === 0 ? (
                  <div className="p-6 text-center text-xs text-emerald-300 flex items-center justify-center gap-2">
                    <CheckCircle2 className="w-4 h-4" /> Zero issues in this category!
                  </div>
                ) : (
                  <div className="divide-y divide-slate-800/80 max-h-96 overflow-y-auto">
                    {(qcReport.issues[qcCategory] || []).map((b) => (
                      <Link
                        key={`${b.source}-${b.id}`}
                        to={`/books/${b.source}/${b.id}`}
                        className="px-4 py-2.5 flex items-center justify-between gap-3 hover:bg-slate-800/50 transition-colors text-xs"
                      >
                        <div className="min-w-0">
                          <div className="font-semibold text-white truncate">{b.title}</div>
                          <div className="text-[11px] text-slate-400 truncate">
                            {b.authors.join(", ") || "Unknown author"}
                          </div>
                        </div>
                        <span className="px-2 py-0.5 rounded bg-slate-800 text-[10px] text-slate-300 uppercase shrink-0">
                          {b.source}
                        </span>
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            </>
          ) : null}
        </div>
      )}
    </div>
  );
}
