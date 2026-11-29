import {
  Check,
  Copy,
  Download,
  Loader2,
  Plus,
  Quote,
  Search,
  Tablet,
  Trash2,
  Upload,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { apiDelete, apiGet, apiPost, type BookHighlight } from "../api";

export function HighlightsPage({
  kindleConnected,
  onCountChange,
}: {
  kindleConnected: boolean;
  onCountChange: () => void;
}) {
  const [highlights, setHighlights] = useState<BookHighlight[]>([]);
  const [loading, setLoading] = useState(true);
  const [q, setQ] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [syncing, setSyncing] = useState(false);
  const [showAdd, setShowAdd] = useState(false);
  const [copiedId, setCopiedId] = useState<number | null>(null);
  const [formTitle, setFormTitle] = useState("");
  const [formAuthor, setFormAuthor] = useState("");
  const [formContent, setFormContent] = useState("");
  const [formNote, setFormNote] = useState("");
  const [formLocation, setFormLocation] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiGet<{ highlights: BookHighlight[] }>("/api/v2/highlights");
      setHighlights(res.highlights);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const filtered = useMemo(() => {
    const term = q.trim().toLowerCase();
    if (!term) return highlights;
    return highlights.filter(
      (h) =>
        h.content.toLowerCase().includes(term) ||
        h.book_title.toLowerCase().includes(term) ||
        h.book_author.toLowerCase().includes(term) ||
        h.note.toLowerCase().includes(term)
    );
  }, [highlights, q]);

  const handleSyncKindle = async () => {
    setSyncing(true);
    setStatusMsg("Reading My Clippings.txt from connected Kindle...");
    try {
      const res = await apiPost<{ message: string }>("/api/v2/highlights/sync-kindle");
      setStatusMsg(res.message);
      await load();
      onCountChange();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Could not sync Kindle highlights.");
    } finally {
      setSyncing(false);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setSyncing(true);
    setStatusMsg(`Importing ${file.name}...`);
    try {
      const text = await file.text();
      const res = await apiPost<{ message: string }>("/api/v2/highlights/upload", { text });
      setStatusMsg(res.message);
      await load();
      onCountChange();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setSyncing(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const handleAddManual = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!formTitle.trim() || !formContent.trim()) return;
    try {
      await apiPost("/api/v2/highlights", {
        book_title: formTitle.trim(),
        book_author: formAuthor.trim(),
        content: formContent.trim(),
        note: formNote.trim(),
        location: formLocation.trim(),
      });
      setFormTitle("");
      setFormAuthor("");
      setFormContent("");
      setFormNote("");
      setFormLocation("");
      setShowAdd(false);
      setStatusMsg("Saved highlight.");
      await load();
      onCountChange();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Could not save highlight.");
    }
  };

  const handleDelete = async (id: number) => {
    await apiDelete(`/api/v2/highlights/${id}`);
    setHighlights((prev) => prev.filter((h) => h.id !== id));
    onCountChange();
  };

  const handleCopy = (h: BookHighlight) => {
    const quote = `"${h.content}" — ${h.book_title}${h.book_author ? ` (${h.book_author})` : ""}`;
    navigator.clipboard.writeText(quote).catch(() => {});
    setCopiedId(h.id);
    window.setTimeout(() => setCopiedId(null), 1500);
  };

  return (
    <div className="space-y-5">
      <div className="rounded-2xl bg-[#162133]/90 border border-slate-700/60 p-4 md:p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2.5">
            <Quote className="w-5 h-5 text-amber-400 shrink-0" />
            <h1 className="text-xl font-bold text-white">Highlights & Notes</h1>
            <span className="inline-flex items-center justify-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-[#1c2a40] text-slate-200 border border-slate-700/60">
              {filtered.length}
            </span>
          </div>
          <p className="text-xs text-slate-400">
            Sync Kindle <code className="text-slate-300">My Clippings.txt</code> or save quotes from physical books.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={syncing || !kindleConnected}
            onClick={handleSyncKindle}
            title={kindleConnected ? "Import My Clippings.txt from connected Kindle" : "Connect Kindle via USB first"}
            className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-emerald-400 hover:bg-emerald-300 disabled:opacity-45 disabled:cursor-not-allowed text-slate-950 font-semibold text-xs leading-none whitespace-nowrap shrink-0"
          >
            {syncing ? <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" /> : <Tablet className="w-3.5 h-3.5 shrink-0" />}
            Sync Kindle Clippings
          </button>

          <input
            ref={fileRef}
            type="file"
            accept=".txt,text/plain"
            onChange={handleFileUpload}
            className="hidden"
          />
          <button
            type="button"
            disabled={syncing}
            onClick={() => fileRef.current?.click()}
            className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-[#101928] hover:bg-slate-800 text-slate-100 text-xs font-medium leading-none whitespace-nowrap border border-slate-700/70 shrink-0"
          >
            <Upload className="w-3.5 h-3.5 shrink-0" /> Upload Clippings.txt
          </button>

          <button
            type="button"
            onClick={() => setShowAdd((v) => !v)}
            className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-semibold text-xs leading-none whitespace-nowrap shrink-0"
          >
            <Plus className="w-3.5 h-3.5 shrink-0" /> Add Quote
          </button>

          <a
            href="/api/v2/highlights/export.md"
            className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-[#101928] hover:bg-slate-800 text-slate-200 text-xs font-medium leading-none whitespace-nowrap border border-slate-700/70 shrink-0"
          >
            <Download className="w-3.5 h-3.5 shrink-0" /> Export .md
          </a>
        </div>
      </div>

      {statusMsg && (
        <div className="px-4 py-2.5 rounded-xl bg-emerald-500/15 border border-emerald-400/35 text-xs text-emerald-200">
          {statusMsg}
        </div>
      )}

      {showAdd && (
        <form
          onSubmit={handleAddManual}
          className="rounded-xl bg-[#162133]/90 border border-slate-700/60 p-4 space-y-3"
        >
          <div className="text-xs font-bold text-white uppercase tracking-wider">Add Quote or Note</div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            <input
              required
              value={formTitle}
              onChange={(e) => setFormTitle(e.target.value)}
              placeholder="Book title *"
              className="h-9 px-3 rounded-lg bg-[#101928] border border-slate-700/70 text-xs text-white"
            />
            <input
              value={formAuthor}
              onChange={(e) => setFormAuthor(e.target.value)}
              placeholder="Author (optional)"
              className="h-9 px-3 rounded-lg bg-[#101928] border border-slate-700/70 text-xs text-white"
            />
            <input
              value={formLocation}
              onChange={(e) => setFormLocation(e.target.value)}
              placeholder="Page / Location (optional)"
              className="h-9 px-3 rounded-lg bg-[#101928] border border-slate-700/70 text-xs text-white"
            />
          </div>
          <textarea
            required
            rows={3}
            value={formContent}
            onChange={(e) => setFormContent(e.target.value)}
            placeholder="Highlight or quote text *"
            className="w-full p-3 rounded-lg bg-[#101928] border border-slate-700/70 text-xs text-white"
          />
          <input
            value={formNote}
            onChange={(e) => setFormNote(e.target.value)}
            placeholder="Personal note (optional)"
            className="w-full h-9 px-3 rounded-lg bg-[#101928] border border-slate-700/70 text-xs text-white"
          />
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowAdd(false)}
              className="inline-flex items-center justify-center h-8 px-3 rounded-lg bg-slate-800 text-xs text-slate-300"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="inline-flex items-center justify-center h-8 px-4 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-semibold text-xs"
            >
              Save Quote
            </button>
          </div>
        </form>
      )}

      {/* Search bar */}
      <div className="relative max-w-md">
        <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
        <input
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search highlights, notes, or book titles..."
          className="w-full h-9 pl-9 pr-3 rounded-lg bg-[#162133] border border-slate-700/70 text-xs text-slate-100 focus:outline-none focus:border-amber-400/70"
        />
      </div>

      {loading ? (
        <div className="text-xs text-slate-400">Loading highlights...</div>
      ) : filtered.length === 0 ? (
        <div className="p-8 text-center rounded-xl bg-[#162133]/60 border border-slate-700/50 text-xs text-slate-400 space-y-2">
          <p>No highlights saved yet.</p>
          <p className="text-slate-500">
            Connect your Kindle and click <strong>Sync Kindle Clippings</strong>, upload{" "}
            <code>My Clippings.txt</code>, or add a quote manually.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3.5">
          {filtered.map((h) => {
            const bookHref = h.calibre_book_id
              ? `/books/calibre/${h.calibre_book_id}`
              : h.external_book_id
              ? `/books/personal/${h.external_book_id}`
              : null;
            return (
              <div
                key={h.id}
                className="rounded-xl bg-[#162133]/85 border border-slate-700/55 p-4 flex flex-col justify-between gap-3"
              >
                <div className="space-y-2">
                  <blockquote className="text-sm text-slate-100 leading-relaxed border-l-2 border-amber-400/70 pl-3 whitespace-pre-line">
                    {h.content}
                  </blockquote>
                  {h.note && (
                    <p className="text-xs text-amber-200/90 bg-amber-400/10 border border-amber-400/20 rounded-lg px-3 py-1.5">
                      <strong>Note:</strong> {h.note}
                    </p>
                  )}
                </div>

                <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-700/50 text-xs">
                  <div className="min-w-0">
                    {bookHref ? (
                      <Link to={bookHref} className="font-semibold text-amber-300 hover:text-amber-200 truncate block">
                        {h.book_title}
                      </Link>
                    ) : (
                      <div className="font-semibold text-slate-200 truncate">{h.book_title}</div>
                    )}
                    <div className="text-[11px] text-slate-400 truncate">
                      {[h.book_author, h.location, h.highlighted_at].filter(Boolean).join(" · ")}
                    </div>
                  </div>
                  <div className="inline-flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      onClick={() => handleCopy(h)}
                      title="Copy quote"
                      className="h-7 w-7 rounded-md bg-[#101928] hover:bg-slate-800 text-slate-300 inline-flex items-center justify-center border border-slate-700/70"
                    >
                      {copiedId === h.id ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDelete(h.id)}
                      title="Delete highlight"
                      className="h-7 w-7 rounded-md bg-rose-500/15 hover:bg-rose-500/30 text-rose-300 inline-flex items-center justify-center border border-rose-500/25"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
