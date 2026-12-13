import { BookOpen, FileUp, Loader2, Search, Upload, X } from "lucide-react";
import { useState } from "react";
import { apiGet, apiPost, apiPut, apiUploadFiles } from "../api";

interface BookSearchResult {
  title: string;
  authors: string[];
  publisher: string;
  pubdate: string;
  description: string;
  cover_url: string;
  isbn_13: string;
  source: string;
}

export interface BookModalInitial {
  id?: number;
  source?: "calibre" | "personal";
  title?: string;
  authors?: string[];
  media_type?: string;
  publisher?: string;
  pubdate?: string;
  location?: string;
  condition?: string;
  isbn_13?: string;
  asin?: string;
  rating?: number | null;
  description?: string;
  notes?: string;
}

export function AddEditBookModal({
  open,
  initial,
  onClose,
  onSaved,
}: {
  open: boolean;
  initial?: BookModalInitial | null;
  onClose: () => void;
  onSaved: (createdId?: number) => void;
}) {
  const isEdit = Boolean(initial?.id);
  const [mode, setMode] = useState<"upload" | "catalog">(isEdit ? "catalog" : "upload");
  const [uploadFiles, setUploadFiles] = useState<File[]>([]);
  const [dragActive, setDragActive] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadMsg, setUploadMsg] = useState("");
  const [searchQ, setSearchQ] = useState("");
  const [searching, setSearching] = useState(false);
  const [results, setResults] = useState<BookSearchResult[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const [title, setTitle] = useState(initial?.title || "");
  const [authors, setAuthors] = useState((initial?.authors || []).join(", "));
  const [mediaType, setMediaType] = useState(initial?.media_type || "physical");
  const [publisher, setPublisher] = useState(initial?.publisher || "");
  const [pubdate, setPubdate] = useState(initial?.pubdate || "");
  const [location, setLocation] = useState(initial?.location || "");
  const [condition, setCondition] = useState(initial?.condition || "Good");
  const [isbn13, setIsbn13] = useState(initial?.isbn_13 || "");
  const [asin, setAsin] = useState(initial?.asin || "");
  const [rating, setRating] = useState(initial?.rating ? String(initial.rating) : "");
  const [description, setDescription] = useState(initial?.description || "");
  const [notes, setNotes] = useState(initial?.notes || "");
  const [coverUrl, setCoverUrl] = useState("");

  if (!open) return null;

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!searchQ.trim()) return;
    setSearching(true);
    setError("");
    try {
      const res = await apiGet<{ results: BookSearchResult[] }>(
        `/api/v2/search/books?q=${encodeURIComponent(searchQ.trim())}`
      );
      setResults(res.results);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setSearching(false);
    }
  };

  const applyResult = (r: BookSearchResult) => {
    setTitle(r.title);
    setAuthors(r.authors.join(", "));
    setPublisher(r.publisher);
    setPubdate(r.pubdate.slice(0, 10));
    setDescription(r.description);
    setIsbn13(r.isbn_13);
    setCoverUrl(r.cover_url);
    setResults([]);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) {
      setError("Title is required.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      const payload = {
        title: title.trim(),
        authors,
        media_type: mediaType,
        publisher,
        pubdate,
        location,
        condition,
        isbn_13: isbn13,
        asin,
        rating: rating ? Number(rating) : null,
        description,
        notes,
        cover_url: coverUrl,
      };
      if (isEdit && initial?.id) {
        const endpoint =
          initial.source === "calibre"
            ? `/api/v2/books/calibre/${initial.id}`
            : `/api/v2/books/personal/${initial.id}`;
        await apiPut(endpoint, payload);
        onSaved(initial.id);
      } else {
        const res = await apiPost<{ id: number }>("/api/v2/books/personal", payload);
        onSaved(res.id);
      }
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save book");
    } finally {
      setSaving(false);
    }
  };

  const handleUploadSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (uploadFiles.length === 0) {
      setError("Choose or drop an .epub / .pdf / .azw3 / .mobi file first.");
      return;
    }
    setUploading(true);
    setError("");
    setUploadMsg("");
    try {
      const res = await apiUploadFiles<{
        ok: boolean;
        imported: { filename: string; book_id: number | null }[];
        message: string;
      }>("/api/v2/books/upload", uploadFiles);
      setUploadMsg(res.message);
      setUploadFiles([]);
      onSaved(res.imported?.[0]?.book_id ?? undefined);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div className="fixed inset-0 bg-black/60" onClick={onClose} />
      <div className="relative z-10 w-full max-w-lg h-full bg-[#131d2e] border-l border-slate-700/70 flex flex-col shadow-2xl">
        <div className="h-14 px-5 flex items-center justify-between border-b border-slate-700/70 shrink-0">
          <h2 className="text-base font-bold text-white">{isEdit ? "Edit Book" : "Add Book"}</h2>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex items-center justify-center w-8 h-8 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {!isEdit && (
          <div className="px-5 pt-4 shrink-0">
            <div className="grid grid-cols-2 rounded-xl bg-[#0f1726] border border-slate-700/70 p-1 text-xs">
              <button
                type="button"
                onClick={() => {
                  setMode("upload");
                  setError("");
                }}
                className={`inline-flex items-center justify-center gap-1.5 h-8 rounded-lg font-medium transition-colors ${
                  mode === "upload" ? "bg-amber-400 text-slate-950 font-semibold" : "text-slate-300 hover:text-white"
                }`}
              >
                <Upload className="w-3.5 h-3.5" /> Upload eBook File
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode("catalog");
                  setError("");
                }}
                className={`inline-flex items-center justify-center gap-1.5 h-8 rounded-lg font-medium transition-colors ${
                  mode === "catalog" ? "bg-amber-400 text-slate-950 font-semibold" : "text-slate-300 hover:text-white"
                }`}
              >
                <BookOpen className="w-3.5 h-3.5" /> Physical / Manual
              </button>
            </div>
          </div>
        )}

        <div className="flex-1 overflow-y-auto p-5 space-y-4 text-xs">
          {!isEdit && mode === "upload" ? (
            <form onSubmit={handleUploadSubmit} className="space-y-4">
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragActive(true);
                }}
                onDragLeave={() => setDragActive(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragActive(false);
                  const dropped = Array.from(e.dataTransfer.files || []);
                  if (dropped.length > 0) setUploadFiles((prev) => [...prev, ...dropped]);
                }}
                className={`rounded-2xl border-2 border-dashed p-8 text-center transition-colors space-y-3 ${
                  dragActive
                    ? "border-amber-400 bg-amber-400/10"
                    : "border-slate-700 bg-[#0f1726]/80 hover:border-slate-500"
                }`}
              >
                <FileUp className="w-10 h-10 text-amber-400 mx-auto" />
                <div className="space-y-1">
                  <div className="text-sm font-semibold text-white">Drop your eBook file here</div>
                  <p className="text-xs text-slate-400">
                    Supports EPUB, PDF, AZW3, MOBI, CBZ, CBR, TXT, FB2, DJVU, KFX
                  </p>
                </div>
                <label className="inline-flex items-center gap-1.5 h-9 px-4 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-100 font-semibold cursor-pointer border border-slate-600">
                  <Upload className="w-3.5 h-3.5" /> Choose File(s)
                  <input
                    type="file"
                    multiple
                    accept=".epub,.pdf,.azw3,.mobi,.cbz,.cbr,.txt,.fb2,.djvu,.kfx"
                    className="hidden"
                    onChange={(e) => {
                      const picked = Array.from(e.target.files || []);
                      if (picked.length > 0) setUploadFiles((prev) => [...prev, ...picked]);
                    }}
                  />
                </label>
              </div>

              {uploadFiles.length > 0 && (
                <div className="rounded-xl bg-[#0f1726] border border-slate-700/70 divide-y divide-slate-800">
                  {uploadFiles.map((f, idx) => (
                    <div key={`${f.name}-${idx}`} className="px-3 py-2 flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="text-xs font-medium text-white truncate">{f.name}</div>
                        <div className="text-[11px] text-slate-400">{(f.size / 1024 / 1024).toFixed(2)} MB</div>
                      </div>
                      <button
                        type="button"
                        onClick={() => setUploadFiles((prev) => prev.filter((_, i) => i !== idx))}
                        className="text-slate-400 hover:text-rose-300 p-1"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              )}

              {error && (
                <div className="rounded-lg bg-rose-500/15 border border-rose-500/40 px-3 py-2 text-xs text-rose-200">
                  {error}
                </div>
              )}
              {uploadMsg && (
                <div className="rounded-lg bg-emerald-500/15 border border-emerald-500/40 px-3 py-2 text-xs text-emerald-200">
                  {uploadMsg}
                </div>
              )}

              <button
                type="submit"
                disabled={uploading || uploadFiles.length === 0}
                className="w-full inline-flex items-center justify-center gap-2 h-10 rounded-xl bg-amber-400 hover:bg-amber-300 text-slate-950 font-bold text-xs disabled:opacity-60"
              >
                {uploading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Upload className="w-4 h-4" />}
                {uploading
                  ? "Importing into Calibre Library..."
                  : `Upload ${uploadFiles.length || ""} eBook${uploadFiles.length === 1 ? "" : "s"} to Library`}
              </button>
            </form>
          ) : (
            <>
              {!isEdit && (
                <form onSubmit={handleSearch} className="space-y-2">
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Lookup Online (Google Books / Open Library / Hardcover)
                  </label>
                  <div className="flex gap-2">
                    <input
                  value={searchQ}
                  onChange={(e) => setSearchQ(e.target.value)}
                  placeholder="Title, author, or ISBN..."
                  className="flex-1 h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                />
                <button
                  type="submit"
                  disabled={searching}
                  className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-semibold leading-none whitespace-nowrap"
                >
                  {searching ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Search className="w-3.5 h-3.5" />}
                  Search
                </button>
              </div>
              {results.length > 0 && (
                <div className="max-h-48 overflow-y-auto rounded-lg bg-[#0f1726] border border-slate-700/70 divide-y divide-slate-800">
                  {results.map((r, i) => (
                    <button
                      key={i}
                      type="button"
                      onClick={() => applyResult(r)}
                      className="w-full p-2.5 flex items-center gap-3 hover:bg-slate-800/70 text-left"
                    >
                      {r.cover_url && (
                        <img src={r.cover_url} alt="" className="w-8 h-12 object-cover rounded shrink-0" />
                      )}
                      <div className="min-w-0">
                        <div className="font-semibold text-white truncate">{r.title}</div>
                        <div className="text-[11px] text-slate-400 truncate">
                          {[r.authors.join(", "), r.pubdate.slice(0, 4), r.source].filter(Boolean).join(" · ")}
                        </div>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </form>
          )}

          {error && (
            <div className="p-2.5 rounded-lg bg-rose-500/15 border border-rose-500/35 text-rose-200">{error}</div>
          )}

          <form id="gholib-book-form" onSubmit={handleSubmit} className="space-y-3">
            <div>
              <label className="block text-slate-400 mb-1">Title *</label>
              <input
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
              />
            </div>

            {initial?.source !== "calibre" && (
              <>
                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <label className="block text-slate-400 mb-1">Authors (comma-separated)</label>
                    <input
                      value={authors}
                      onChange={(e) => setAuthors(e.target.value)}
                      className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">Format / Type</label>
                    <select
                      value={mediaType}
                      onChange={(e) => setMediaType(e.target.value)}
                      className="w-full h-9 px-2.5 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                    >
                      <option value="physical">Physical</option>
                      <option value="kindle">Kindle</option>
                      <option value="other_digital">Other Digital</option>
                      <option value="audiobook">Audiobook</option>
                    </select>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <label className="block text-slate-400 mb-1">Shelf / Room Location</label>
                    <input
                      value={location}
                      onChange={(e) => setLocation(e.target.value)}
                      placeholder="e.g. Living Room Shelf A"
                      className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">Rating (0–5)</label>
                    <input
                      type="number"
                      step="0.5"
                      min="0"
                      max="5"
                      value={rating}
                      onChange={(e) => setRating(e.target.value)}
                      className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-3 gap-2.5">
                  <div>
                    <label className="block text-slate-400 mb-1">Publisher</label>
                    <input
                      value={publisher}
                      onChange={(e) => setPublisher(e.target.value)}
                      className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">Pub Date</label>
                    <input
                      value={pubdate}
                      onChange={(e) => setPubdate(e.target.value)}
                      placeholder="YYYY-MM-DD"
                      className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">Condition</label>
                    <select
                      value={condition}
                      onChange={(e) => setCondition(e.target.value)}
                      className="w-full h-9 px-2 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                    >
                      <option value="New">New</option>
                      <option value="Like new">Like new</option>
                      <option value="Good">Good</option>
                      <option value="Fair">Fair</option>
                      <option value="Poor">Poor</option>
                    </select>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <label className="block text-slate-400 mb-1">ISBN-13</label>
                    <input
                      value={isbn13}
                      onChange={(e) => setIsbn13(e.target.value)}
                      className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">Amazon ASIN</label>
                    <input
                      value={asin}
                      onChange={(e) => setAsin(e.target.value)}
                      className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                    />
                  </div>
                </div>
              </>
            )}

            <div>
              <label className="block text-slate-400 mb-1">Description</label>
              <textarea
                rows={4}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="w-full p-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
              />
            </div>

            {initial?.source !== "calibre" && (
              <div>
                <label className="block text-slate-400 mb-1">Personal Notes</label>
                <textarea
                  rows={2}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  className="w-full p-3 rounded-lg bg-[#0f1726] border border-slate-700/70 text-white"
                />
              </div>
            )}
          </form>
            </>
          )}
        </div>

        {(isEdit || mode === "catalog") && (
          <div className="h-14 px-5 border-t border-slate-700/70 flex items-center justify-end gap-2 shrink-0">
            <button
              type="button"
              onClick={onClose}
              className="inline-flex items-center justify-center h-9 px-4 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-medium leading-none"
            >
              Cancel
            </button>
            <button
              type="submit"
              form="gholib-book-form"
              disabled={saving}
              className="inline-flex items-center justify-center gap-1.5 h-9 px-4 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-semibold text-xs leading-none"
            >
              {saving && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              {isEdit ? "Save Changes" : "Add Book"}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
