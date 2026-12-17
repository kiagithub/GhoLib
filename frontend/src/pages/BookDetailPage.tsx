import {
  ArrowLeft,
  BookOpen,
  Check,
  Download,
  Edit3,
  ExternalLink,
  GitMerge,
  Layers,
  Library,
  ListFilter,
  Loader2,
  Mail,
  Plus,
  Quote,
  RefreshCw,
  Send,
  Sparkles,
  Star,
  Tablet,
  Trash2,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { apiDelete, apiGet, apiPost, apiPut, type BookHighlight, type MeResponse } from "../api";
import { AddEditBookModal } from "../components/AddEditBookModal";
import { CompanionReviews } from "../components/CompanionReviews";
import { MetadataPickerModal } from "../components/MetadataPickerModal";
import { SimilarTitlesSection } from "../components/SimilarTitlesSection";
import { useCoverAccent } from "../hooks/useCoverAccent";

interface BookDetail {
  id: number;
  source: "calibre" | "personal";
  title: string;
  authors: string[];
  media_type?: string;
  description: string;
  publisher: string;
  pubdate: string;
  tags: string[];
  shelves?: { id: number; name: string; is_public?: boolean }[];
  series: string;
  series_index?: number | string | null;
  rating: number | null;
  page_count?: number | null;
  cover_url: string | null;
  edit_url: string;
  status: string;
  progress_pct: number;
  finished_at?: string;
  formats?: {
    format: string;
    size_display: string;
    download_url: string;
    read_url: string | null;
  }[];
  other_editions?: { id: number; source: string; title: string; formats: string[]; location: string }[];
  worddumb?: {
    has_word_wise: boolean;
    has_x_ray: boolean;
    sidecars: string[];
    has_azw3: boolean;
    can_generate: boolean;
  };
  play_links?: { name: string; url: string }[];
  location?: string;
  condition?: string;
  isbn_13?: string;
  asin?: string;
  notes?: string;
}

const BOOK_STATUS_OPTS = [
  { id: "unread", label: "Unread" },
  { id: "reading", label: "Reading" },
  { id: "finished", label: "Finished" },
  { id: "dnf", label: "DNF" },
];

export function BookDetailPage({
  me,
  kindleConnected,
  onJobQueued,
  onUpdated,
}: {
  me: MeResponse | null;
  kindleConnected: boolean;
  onJobQueued: () => void;
  onUpdated: () => void;
}) {
  const { source, id } = useParams();
  const navigate = useNavigate();
  const [book, setBook] = useState<BookDetail | null>(null);
  const [highlights, setHighlights] = useState<BookHighlight[]>([]);
  const [sendFmt, setSendFmt] = useState("azw3");
  const [statusMsg, setStatusMsg] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [generatingWordDumb, setGeneratingWordDumb] = useState(false);
  const [merging, setMerging] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const [allShelves, setAllShelves] = useState<{ id: number; name: string; can_edit: boolean }[]>([]);
  const [shelfMenuOpen, setShelfMenuOpen] = useState(false);
  const [newShelfName, setNewShelfName] = useState("");

  const load = useCallback(() => {
    if (!source || !id) return;
    apiGet<BookDetail>(`/api/v2/books/${source}/${id}`).then(setBook);
    const param = source === "calibre" ? `calibre_book_id=${id}` : `external_book_id=${id}`;
    apiGet<{ highlights: BookHighlight[] }>(`/api/v2/highlights?${param}`)
      .then((res) => setHighlights(res.highlights))
      .catch(() => {});
    if (source === "calibre") {
      apiGet<{ shelves: { id: number; name: string; can_edit: boolean }[] }>("/api/v2/shelves")
        .then((res) => setAllShelves(res.shelves || []))
        .catch(() => {});
    }
  }, [source, id]);

  useEffect(() => {
    load();
  }, [load]);

  const accent = useCoverAccent(book?.cover_url);

  const handleStatusChange = async (newStatus: string, progress?: number) => {
    if (!book) return;
    const pct =
      progress !== undefined
        ? progress
        : newStatus === "finished"
        ? 100
        : newStatus === "unread"
        ? 0
        : book.progress_pct || 25;
    setBook((prev) => (prev ? { ...prev, status: newStatus, progress_pct: pct } : prev));
    await apiPost(`/api/v2/status/${book.source}/${book.id}`, { status: newStatus, progress_pct: pct });
  };

  const handleSendToKindle = async () => {
    if (!book || book.source !== "calibre") return;
    setStatusMsg("Queuing USB send to Kindle...");
    try {
      await apiPost(`/api/v2/kindle/send/${book.id}`, { format: sendFmt });
      setStatusMsg(`Queued ${sendFmt.toUpperCase()} transfer to Kindle.`);
      onJobQueued();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Send failed");
    }
  };

  const handleSendEmail = async () => {
    if (!book || book.source !== "calibre") return;
    const defaultEmail = me?.user.kindle_mail || "";
    const email = defaultEmail || window.prompt("Enter @kindle.com email address:") || "";
    if (!email.trim()) return;
    setStatusMsg(`Emailing to ${email}...`);
    try {
      const res = await apiPost<{ message: string }>(`/api/v2/kindle/send-email/${book.id}`, { email });
      setStatusMsg(res.message);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Email send failed");
    }
  };

  const handleRefreshMetadata = async () => {
    if (!book || book.source !== "calibre") return;
    setRefreshing(true);
    setStatusMsg("Refreshing metadata & cover...");
    try {
      const res = await apiPost<{ message: string }>(`/api/v2/books/calibre/${book.id}/refresh-metadata`);
      setStatusMsg(res.message);
      load();
      onUpdated();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Refresh failed");
    } finally {
      setRefreshing(false);
    }
  };

  const handleDeleteBook = async () => {
    if (!book) return;
    const extra =
      book.source === "calibre"
        ? "This will permanently delete the book and its files from your Calibre library."
        : "This will permanently remove this book from your collection.";
    if (!window.confirm(`Delete "${book.title}"?\n\n${extra}`)) return;
    setDeleting(true);
    setStatusMsg("Deleting book...");
    try {
      await apiDelete<{ ok: boolean; message: string }>(`/api/v2/books/${book.source}/${book.id}`);
      onUpdated();
      navigate("/books");
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Delete failed");
      setDeleting(false);
    }
  };

  const handleToggleShelf = async (shelfId: number, assigned: boolean) => {
    if (!book || book.source !== "calibre") return;
    try {
      if (assigned) {
        const res = await apiDelete<{ message: string }>(`/api/v2/shelves/${shelfId}/books/${book.id}`);
        setStatusMsg(res.message);
      } else {
        const res = await apiPost<{ message: string }>(`/api/v2/shelves/${shelfId}/books/${book.id}`);
        setStatusMsg(res.message);
      }
      load();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Shelf update failed");
    }
  };

  const handleCreateAndAssignShelf = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!book || book.source !== "calibre" || !newShelfName.trim()) return;
    try {
      const created = await apiPost<{ ok: boolean; shelf: { id: number; name: string } }>("/api/v2/shelves", {
        name: newShelfName.trim(),
      });
      await apiPost(`/api/v2/shelves/${created.shelf.id}/books/${book.id}`);
      setNewShelfName("");
      setStatusMsg(`Added to new shelf '${created.shelf.name}'.`);
      load();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Could not create shelf");
    }
  };

  if (!book) {
    return <div className="p-6 text-xs text-slate-400">Loading book...</div>;
  }

  return (
    <div className="space-y-4 max-w-5xl">
      <Link
        to="/books"
        className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-300 hover:text-white"
      >
        <ArrowLeft className="w-3.5 h-3.5" /> Back to Books
      </Link>

      <div
        className="rounded-2xl border p-5 md:p-7 flex flex-col md:flex-row gap-6 shadow-xl shadow-black/30 transition-all duration-500"
        style={{
          backgroundColor: "#162133",
          backgroundImage: `radial-gradient(ellipse 85% 75% at 15% 15%, rgba(${accent}, 0.34), transparent 70%)`,
          borderColor: `rgba(${accent}, 0.38)`,
        }}
      >
        <div className="w-44 md:w-56 shrink-0 mx-auto md:mx-0">
          <div className="aspect-[2/3] rounded-xl overflow-hidden bg-[#101928] border border-slate-600/60 shadow-2xl">
            {book.cover_url ? (
              <img src={book.cover_url} alt={book.title} className="w-full h-full object-cover" />
            ) : (
              <div className="w-full h-full flex items-center justify-center text-slate-500">
                <BookOpen className="w-12 h-12" />
              </div>
            )}
          </div>
        </div>

        <div className="flex-1 min-w-0 space-y-4">
          <div>
            <h1 className="text-2xl md:text-3xl font-bold text-white leading-tight">{book.title}</h1>
            <p className="text-sm font-medium text-amber-300 mt-1">
              {book.authors.length > 0 ? book.authors.join(", ") : "Unknown author"}
            </p>
          </div>

          {/* Reading Status & Progress */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex items-center rounded-lg bg-[#0f1726]/85 border border-slate-700/70 p-0.5 text-xs">
              {BOOK_STATUS_OPTS.map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => handleStatusChange(opt.id)}
                  className={`inline-flex items-center justify-center h-7 px-2.5 rounded-md leading-none whitespace-nowrap transition-colors ${
                    book.status === opt.id
                      ? "bg-amber-400 text-slate-950 font-semibold"
                      : "text-slate-300 hover:text-white"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
            {book.status === "reading" && (
              <div className="inline-flex items-center gap-2 text-xs text-slate-200 bg-[#0f1726]/80 px-3 h-8 rounded-lg border border-slate-700/70">
                <input
                  type="range"
                  min={0}
                  max={100}
                  value={book.progress_pct}
                  onChange={(e) => handleStatusChange("reading", Number(e.target.value))}
                  className="w-24 accent-amber-400"
                />
                <span className="tabular-nums font-semibold">{book.progress_pct}%</span>
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-200">
            <button
              type="button"
              onClick={async () => {
                const raw = window.prompt(
                  "Enter rating (0.5 to 5.0, leave empty to clear):",
                  book.rating !== null ? String(book.rating) : ""
                );
                if (raw === null) return;
                try {
                  const res = await apiPut<{ rating: number | null }>(
                    `/api/v2/books/${book.source}/${book.id}/rating`,
                    { rating: raw.trim() ? Number(raw.trim()) : null }
                  );
                  setBook((prev) => (prev ? { ...prev, rating: res.rating } : prev));
                } catch (err) {
                  setStatusMsg(err instanceof Error ? err.message : "Could not update rating");
                }
              }}
              title="Click to edit rating"
              className="inline-flex items-center justify-center gap-1 px-2.5 py-1 rounded-md bg-[#0f1726]/80 hover:bg-slate-800 text-amber-300 font-semibold leading-none border border-slate-700/60"
            >
              <Star className={`w-3.5 h-3.5 shrink-0 ${book.rating !== null ? "fill-amber-300" : ""}`} />
              {book.rating !== null ? book.rating.toFixed(1) : "+ Rate"}
            </button>
            <button
              type="button"
              onClick={async () => {
                const raw = window.prompt(
                  "Enter page count (leave empty to clear):",
                  book.page_count ? String(book.page_count) : ""
                );
                if (raw === null) return;
                try {
                  const res = await apiPut<{ page_count: number | null }>(
                    `/api/v2/books/${book.source}/${book.id}/page-count`,
                    { page_count: raw.trim() ? Number(raw.trim()) : null }
                  );
                  setBook((prev) => (prev ? { ...prev, page_count: res.page_count } : prev));
                } catch (err) {
                  setStatusMsg(err instanceof Error ? err.message : "Could not update page count");
                }
              }}
              title="Click to edit page count"
              className="inline-flex items-center px-2.5 py-1 rounded-md bg-[#0f1726]/80 hover:bg-slate-800 text-slate-200 leading-none border border-slate-700/60"
            >
              {book.page_count ? `${book.page_count} pages` : "+ Pages"}
            </button>
            {book.pubdate && (
              <span className="inline-flex items-center px-2.5 py-1 rounded-md bg-[#0f1726]/80 leading-none border border-slate-700/60">
                {book.pubdate}
              </span>
            )}
            {book.publisher && (
              <span className="inline-flex items-center px-2.5 py-1 rounded-md bg-[#0f1726]/80 leading-none border border-slate-700/60">
                {book.publisher}
              </span>
            )}
            {book.location && (
              <span className="inline-flex items-center px-2.5 py-1 rounded-md bg-[#0f1726]/80 leading-none border border-slate-700/60">
                Shelf: {book.location}
              </span>
            )}
            {book.worddumb?.has_word_wise && (
              <span className="inline-flex items-center px-2.5 py-1 rounded-md bg-sky-500/20 text-sky-300 font-semibold leading-none border border-sky-400/35">
                Word Wise
              </span>
            )}
            {book.worddumb?.has_x_ray && (
              <span className="inline-flex items-center px-2.5 py-1 rounded-md bg-violet-500/20 text-violet-300 font-semibold leading-none border border-violet-400/35">
                X-Ray
              </span>
            )}
          </div>

          {/* Actions */}
          <div className="flex flex-wrap items-center gap-2 pt-1">
            {book.formats?.map((f) => (
              <div key={f.format} className="inline-flex items-center gap-2">
                {f.read_url && (
                  <a
                    href={f.read_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-semibold text-xs leading-none whitespace-nowrap shrink-0"
                  >
                    <BookOpen className="w-3.5 h-3.5 shrink-0" /> Read {f.format}
                  </a>
                )}
                <a
                  href={f.download_url}
                  className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-[#0f1726]/85 hover:bg-slate-800 text-slate-100 text-xs font-medium leading-none whitespace-nowrap border border-slate-600/70 shrink-0"
                >
                  <Download className="w-3.5 h-3.5 shrink-0" /> {f.format} ({f.size_display})
                </a>
              </div>
            ))}

            {book.source === "calibre" && kindleConnected && (
              <div className="inline-flex items-center gap-1.5">
                <select
                  value={sendFmt}
                  onChange={(e) => setSendFmt(e.target.value)}
                  className="h-9 px-2.5 rounded-lg bg-[#0f1726] border border-slate-600/70 text-xs text-slate-200"
                >
                  <option value="azw3">AZW3</option>
                  <option value="mobi">MOBI</option>
                  <option value="pdf">PDF</option>
                  <option value="original">Original</option>
                </select>
                <button
                  type="button"
                  onClick={handleSendToKindle}
                  className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-emerald-400 hover:bg-emerald-300 text-slate-950 font-semibold text-xs leading-none whitespace-nowrap shrink-0"
                >
                  <Tablet className="w-3.5 h-3.5 shrink-0" /> Send USB
                </button>
              </div>
            )}

            {book.source === "calibre" && (
              <button
                type="button"
                onClick={handleSendEmail}
                className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-[#0f1726]/85 hover:bg-slate-800 text-slate-100 text-xs font-medium leading-none whitespace-nowrap border border-slate-600/70 shrink-0"
              >
                <Mail className="w-3.5 h-3.5 shrink-0" /> Send Email
              </button>
            )}

            {book.source === "calibre" && book.worddumb?.can_generate && (me?.user.can_edit || me?.user.is_admin) && (
              <button
                type="button"
                disabled={generatingWordDumb}
                onClick={async () => {
                  setGeneratingWordDumb(true);
                  setStatusMsg("Queuing Word Wise & X-Ray generation (converting to AZW3 if needed)...");
                  try {
                    const res = await apiPost<{ message: string }>(`/api/v2/books/calibre/${book.id}/worddumb`, {
                      word_wise: true,
                      x_ray: true,
                    });
                    setStatusMsg(res.message);
                    onJobQueued();
                  } catch (err) {
                    setStatusMsg(err instanceof Error ? err.message : "Could not queue WordDumb.");
                  } finally {
                    setGeneratingWordDumb(false);
                  }
                }}
                title="Generate Kindle Word Wise (.kll) and X-Ray (.asc) sidecars via WordDumb"
                className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-[#0f1726]/85 hover:bg-slate-800 text-sky-300 text-xs font-medium leading-none whitespace-nowrap border border-sky-400/35 shrink-0 disabled:opacity-50"
              >
                {generatingWordDumb ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                ) : (
                  <Sparkles className="w-3.5 h-3.5 shrink-0" />
                )}
                {book.worddumb.has_word_wise || book.worddumb.has_x_ray
                  ? "Regenerate Word Wise / X-Ray"
                  : "Generate Word Wise & X-Ray"}
              </button>
            )}

            {book.source === "calibre" && (
              <div className="inline-flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={refreshing}
                  onClick={handleRefreshMetadata}
                  title="Auto-fetch metadata & cover (prioritizes first Kindle / Amazon match)"
                  className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-[#0f1726]/85 hover:bg-slate-800 text-amber-300 text-xs font-medium leading-none whitespace-nowrap border border-amber-400/35 shrink-0"
                >
                  {refreshing ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                  ) : (
                    <RefreshCw className="w-3.5 h-3.5 shrink-0" />
                  )}
                  Refresh Metadata
                </button>
                <button
                  type="button"
                  disabled={refreshing}
                  onClick={() => setPickerOpen(true)}
                  title="Browse full list of metadata matches and pick another edition"
                  className="inline-flex items-center justify-center gap-1.5 h-9 px-3 rounded-lg bg-[#0f1726]/85 hover:bg-slate-800 text-slate-200 text-xs font-medium leading-none whitespace-nowrap border border-slate-600/70 shrink-0"
                >
                  <ListFilter className="w-3.5 h-3.5 shrink-0" />
                  Choose Version
                </button>
              </div>
            )}

            <button
              type="button"
              onClick={() => setEditOpen(true)}
              className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-[#0f1726]/85 hover:bg-slate-800 text-slate-200 text-xs font-medium leading-none whitespace-nowrap border border-slate-600/70 shrink-0"
            >
              <Edit3 className="w-3.5 h-3.5 shrink-0" /> Edit
            </button>

            {me?.user.can_delete && (
              <button
                type="button"
                disabled={deleting}
                onClick={handleDeleteBook}
                className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 text-xs font-medium leading-none whitespace-nowrap border border-rose-500/40 shrink-0 disabled:opacity-60"
              >
                {deleting ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                ) : (
                  <Trash2 className="w-3.5 h-3.5 shrink-0" />
                )}
                Delete
              </button>
            )}

            {book.play_links?.map((pl) => (
              <a
                key={pl.name}
                href={pl.url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-indigo-500/20 hover:bg-indigo-500/30 text-indigo-200 text-xs font-medium leading-none whitespace-nowrap border border-indigo-400/35 shrink-0"
              >
                <ExternalLink className="w-3.5 h-3.5 shrink-0" /> {pl.name}
              </a>
            ))}
          </div>

          {statusMsg && (
            <div className="text-xs text-emerald-300 inline-flex items-center gap-1.5">
              <Send className="w-3.5 h-3.5 shrink-0" /> {statusMsg}
            </div>
          )}

          {book.source === "calibre" && (
            <div className="pt-1 flex flex-wrap items-center gap-2 text-xs relative">
              <span className="inline-flex items-center gap-1 text-slate-400 font-medium">
                <Library className="w-3.5 h-3.5" /> Shelves:
              </span>
              {(book.shelves || []).map((sh) => (
                <Link
                  key={sh.id}
                  to={`/shelves/${sh.id}`}
                  className="inline-flex items-center px-2.5 py-1 rounded-full bg-amber-400/15 hover:bg-amber-400/25 text-amber-200 border border-amber-400/35 leading-none"
                >
                  {sh.name}
                </Link>
              ))}
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setShelfMenuOpen((v) => !v)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-[#0f1726]/85 hover:bg-slate-800 text-slate-200 border border-slate-600/70 leading-none"
                >
                  <Plus className="w-3 h-3" /> Shelf
                </button>
                {shelfMenuOpen && (
                  <div className="absolute left-0 mt-1.5 w-60 rounded-xl bg-[#162133] border border-slate-700 shadow-2xl p-2.5 z-30 space-y-2">
                    <div className="max-h-44 overflow-y-auto space-y-1">
                      {allShelves.filter((s) => s.can_edit).length === 0 ? (
                        <div className="text-[11px] text-slate-400 px-1 py-1">No shelves yet. Create one below.</div>
                      ) : (
                        allShelves
                          .filter((s) => s.can_edit)
                          .map((sh) => {
                            const assigned = (book.shelves || []).some((bs) => bs.id === sh.id);
                            return (
                              <button
                                key={sh.id}
                                type="button"
                                onClick={() => handleToggleShelf(sh.id, assigned)}
                                className="w-full flex items-center justify-between gap-2 px-2 py-1.5 rounded-lg text-left text-xs hover:bg-slate-800/80 text-slate-200"
                              >
                                <span className="truncate">{sh.name}</span>
                                {assigned && <Check className="w-3.5 h-3.5 text-amber-400 shrink-0" />}
                              </button>
                            );
                          })
                      )}
                    </div>
                    <form onSubmit={handleCreateAndAssignShelf} className="flex items-center gap-1.5 pt-1.5 border-t border-slate-700/70">
                      <input
                        type="text"
                        value={newShelfName}
                        onChange={(e) => setNewShelfName(e.target.value)}
                        placeholder="New shelf..."
                        className="flex-1 min-w-0 h-7 px-2 rounded-md bg-[#0f1726] border border-slate-700 text-[11px] text-white placeholder:text-slate-500 focus:outline-none focus:border-amber-400/70"
                      />
                      <button
                        type="submit"
                        className="h-7 px-2 rounded-md bg-amber-400 hover:bg-amber-300 text-slate-950 font-semibold text-[11px]"
                      >
                        Add
                      </button>
                    </form>
                  </div>
                )}
              </div>
            </div>
          )}

          {book.other_editions && book.other_editions.length > 0 && (
            <div className="pt-1 flex flex-wrap items-center gap-2 text-xs">
              <span className="inline-flex items-center gap-1 text-slate-400 font-medium">
                <Layers className="w-3.5 h-3.5" /> Other Owned Editions:
              </span>
              {book.other_editions.map((ed) => (
                <Link
                  key={`${ed.source}-${ed.id}`}
                  to={`/books/${ed.source}/${ed.id}`}
                  className="inline-flex items-center px-2.5 py-1 rounded-md bg-[#0f1726]/85 hover:bg-slate-800 text-amber-300 border border-slate-700/70 leading-none"
                >
                  {ed.formats.join(", ") || ed.source}
                  {ed.location ? ` · ${ed.location}` : ""}
                </Link>
              ))}
              {book.source === "calibre" &&
                book.other_editions.some((ed) => ed.source === "calibre") &&
                (me?.user.can_edit || me?.user.is_admin) &&
                (me?.user.can_delete || me?.user.is_admin) && (
                  <button
                    type="button"
                    disabled={merging}
                    onClick={async () => {
                      const calibreOthers = (book.other_editions || []).filter((ed) => ed.source === "calibre");
                      const fmts = calibreOthers.flatMap((ed) => ed.formats).join(", ");
                      if (
                        !window.confirm(
                          `Integrate ${fmts || "formats"} from ${calibreOthers.length} other edition${
                            calibreOthers.length === 1 ? "" : "s"
                          } into "${book.title}" and remove the duplicate record${
                            calibreOthers.length === 1 ? "" : "s"
                          }?`
                        )
                      ) {
                        return;
                      }
                      setMerging(true);
                      try {
                        const res = await apiPost<{ message: string }>("/api/v2/tools/duplicates/merge", {
                          target_id: book.id,
                          source_ids: calibreOthers.map((ed) => ed.id),
                        });
                        setStatusMsg(res.message);
                        load();
                        onUpdated();
                      } catch (err) {
                        setStatusMsg(err instanceof Error ? err.message : "Could not merge editions.");
                      } finally {
                        setMerging(false);
                      }
                    }}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-300 border border-emerald-500/35 font-medium leading-none disabled:opacity-50"
                  >
                    {merging ? <Loader2 className="w-3 h-3 animate-spin" /> : <GitMerge className="w-3 h-3" />}
                    Merge Formats Here
                  </button>
                )}
            </div>
          )}

          {book.tags.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pt-1">
              {book.tags.map((tag) => (
                <span
                  key={tag}
                  className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] leading-none bg-[#0f1726]/75 text-slate-200 border border-slate-700/70"
                >
                  {tag}
                </span>
              ))}
            </div>
          )}

          {book.description && (
            <div
              className="text-sm leading-relaxed text-slate-200 pt-3 border-t border-slate-700/60 prose prose-invert prose-sm max-w-none"
              dangerouslySetInnerHTML={{ __html: book.description }}
            />
          )}
        </div>
      </div>

      <CompanionReviews kind={book.source} itemId={book.id} title={book.title} />

      {highlights.length > 0 && (
        <div className="rounded-2xl bg-[#162133]/90 border border-slate-700/60 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-white flex items-center gap-2">
              <Quote className="w-4 h-4 text-amber-400" /> Highlights & Notes ({highlights.length})
            </h2>
            {book.source === "calibre" && (
              <a
                href={`/api/v2/highlights/export.md?calibre_book_id=${book.id}`}
                className="text-xs text-amber-300 hover:text-amber-200"
              >
                Export .md
              </a>
            )}
          </div>
          <div className="space-y-2.5">
            {highlights.map((h) => (
              <div key={h.id} className="rounded-lg bg-[#0f1726]/80 border border-slate-700/60 p-3 space-y-1">
                <blockquote className="text-xs text-slate-100 leading-relaxed border-l-2 border-amber-400/70 pl-3 whitespace-pre-line">
                  {h.content}
                </blockquote>
                {h.note && <p className="text-[11px] text-amber-200/90 pl-3">Note: {h.note}</p>}
                {(h.location || h.highlighted_at) && (
                  <div className="text-[11px] text-slate-400 pl-3">
                    {[h.location, h.highlighted_at].filter(Boolean).join(" · ")}
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      <SimilarTitlesSection kind={book.source} itemId={book.id} onWishlistUpdated={onUpdated} />

      {pickerOpen && book.source === "calibre" && (
        <MetadataPickerModal
          open={pickerOpen}
          bookId={book.id}
          bookTitle={book.title}
          onClose={() => setPickerOpen(false)}
          onApplied={(msg) => {
            setStatusMsg(msg);
            load();
            onUpdated();
          }}
        />
      )}

      {editOpen && (
        <AddEditBookModal
          open={editOpen}
          initial={book}
          onClose={() => setEditOpen(false)}
          onSaved={() => {
            load();
            onUpdated();
          }}
        />
      )}
    </div>
  );
}
