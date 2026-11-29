import {
  ArrowLeft,
  BookOpen,
  Globe,
  Library,
  Lock,
  Plus,
  Trash2,
  X,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { apiDelete, apiGet, apiPost } from "../api";
import { GhoLibEmoji } from "../components/GhoLibMascot";

interface ShelfSummary {
  id: number;
  name: string;
  is_public: boolean;
  is_owner: boolean;
  can_edit: boolean;
  book_count: number;
  book_ids: number[];
  preview_covers: string[];
}

interface ShelfBook {
  id: number;
  source: "calibre";
  title: string;
  authors: string[];
  cover_url: string | null;
  formats: string[];
  rating: number | null;
  status: string;
}

interface ShelfDetail {
  id: number;
  name: string;
  is_public: boolean;
  is_owner: boolean;
  can_edit: boolean;
  books: ShelfBook[];
}

export function ShelvesPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [shelves, setShelves] = useState<ShelfSummary[]>([]);
  const [activeShelf, setActiveShelf] = useState<ShelfDetail | null>(null);
  const [newName, setNewName] = useState("");
  const [newPublic, setNewPublic] = useState(false);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState("");

  const loadList = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiGet<{ shelves: ShelfSummary[] }>("/api/v2/shelves");
      setShelves(res.shelves || []);
    } finally {
      setLoading(false);
    }
  }, []);

  const loadDetail = useCallback(async (shelfId: string) => {
    setLoading(true);
    try {
      const res = await apiGet<ShelfDetail>(`/api/v2/shelves/${shelfId}`);
      setActiveShelf(res);
    } catch {
      setActiveShelf(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (id) {
      loadDetail(id);
    } else {
      setActiveShelf(null);
      loadList();
    }
  }, [id, loadList, loadDetail]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    setMsg("");
    try {
      await apiPost("/api/v2/shelves", { name: newName.trim(), is_public: newPublic });
      setNewName("");
      setNewPublic(false);
      loadList();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Could not create shelf");
    }
  };

  const handleDeleteShelf = async (shelfId: number, shelfName: string) => {
    if (!window.confirm(`Delete shelf "${shelfName}"? (Your books will stay in your library.)`)) return;
    await apiDelete(`/api/v2/shelves/${shelfId}`);
    if (id) {
      navigate("/shelves");
    } else {
      loadList();
    }
  };

  const handleRemoveBook = async (shelfId: number, bookId: number) => {
    await apiDelete(`/api/v2/shelves/${shelfId}/books/${bookId}`);
    if (id) loadDetail(id);
  };

  if (id) {
    if (loading && !activeShelf) {
      return <div className="p-6 text-xs text-slate-400">Loading shelf...</div>;
    }
    if (!activeShelf) {
      return (
        <div className="space-y-3">
          <Link to="/shelves" className="inline-flex items-center gap-1.5 text-xs text-slate-300 hover:text-white">
            <ArrowLeft className="w-3.5 h-3.5" /> Back to Shelves
          </Link>
          <div className="text-sm text-slate-400">Shelf not found.</div>
        </div>
      );
    }

    return (
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-1">
            <Link to="/shelves" className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-white">
              <ArrowLeft className="w-3.5 h-3.5" /> All Shelves
            </Link>
            <h1 className="text-xl font-bold text-white flex items-center gap-2">
              <Library className="w-5 h-5 text-amber-400" />
              {activeShelf.name}
              <span className="text-xs font-normal text-slate-400">({activeShelf.books.length} books)</span>
            </h1>
          </div>
          {activeShelf.can_edit && (
            <button
              type="button"
              onClick={() => handleDeleteShelf(activeShelf.id, activeShelf.name)}
              className="inline-flex items-center gap-1.5 h-8 px-3 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 text-xs font-medium border border-rose-500/35"
            >
              <Trash2 className="w-3.5 h-3.5" /> Delete Shelf
            </button>
          )}
        </div>

        {activeShelf.books.length === 0 ? (
          <div className="rounded-xl bg-[#162133]/80 border border-slate-700/60 p-8 text-center text-xs text-slate-400">
            No books on this shelf yet. Open any book and click <strong className="text-amber-300">+ Shelf</strong> to
            assign it here.
          </div>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-3.5">
            {activeShelf.books.map((b) => (
              <div
                key={b.id}
                className="group relative rounded-xl bg-[#162133]/90 border border-slate-700/60 overflow-hidden hover:border-amber-400/50 transition-colors"
              >
                <Link to={`/books/calibre/${b.id}`} className="block">
                  <div className="aspect-[2/3] bg-[#0f1726] overflow-hidden">
                    {b.cover_url ? (
                      <img src={b.cover_url} alt={b.title} className="w-full h-full object-cover" loading="lazy" />
                    ) : (
                      <div className="w-full h-full flex items-center justify-center text-slate-600">
                        <BookOpen className="w-8 h-8" />
                      </div>
                    )}
                  </div>
                  <div className="p-2.5">
                    <div className="text-xs font-semibold text-white line-clamp-2 leading-snug">{b.title}</div>
                    <div className="text-[11px] text-slate-400 truncate mt-0.5">
                      {b.authors.join(", ") || "Unknown"}
                    </div>
                  </div>
                </Link>
                {activeShelf.can_edit && (
                  <button
                    type="button"
                    title="Remove from shelf"
                    onClick={() => handleRemoveBook(activeShelf.id, b.id)}
                    className="absolute top-1.5 right-1.5 p-1 rounded-full bg-slate-950/80 text-slate-300 hover:text-rose-300 opacity-0 group-hover:opacity-100 transition-opacity"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2">
            <Library className="w-5 h-5 text-amber-400" /> Shelves &amp; Collections
          </h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Organize your Calibre books into custom shelves. Open any book to assign it to one or more shelves.
          </p>
        </div>
      </div>

      {/* Create Shelf Form */}
      <form
        onSubmit={handleCreate}
        className="rounded-xl bg-[#162133]/90 border border-slate-700/60 p-4 flex flex-wrap items-center gap-2.5"
      >
        <input
          type="text"
          value={newName}
          onChange={(e) => setNewName(e.target.value)}
          placeholder="New shelf name (e.g. Favorites, History, Summer Reading)..."
          className="flex-1 min-w-[220px] h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-white placeholder:text-slate-500 focus:outline-none focus:border-amber-400/70"
        />
        <label className="inline-flex items-center gap-1.5 text-xs text-slate-300 px-2 select-none cursor-pointer">
          <input
            type="checkbox"
            checked={newPublic}
            onChange={(e) => setNewPublic(e.target.checked)}
            className="accent-amber-400 rounded"
          />
          Public
        </label>
        <button
          type="submit"
          className="inline-flex items-center justify-center gap-1.5 h-9 px-4 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-semibold text-xs leading-none whitespace-nowrap"
        >
          <Plus className="w-3.5 h-3.5" /> Create Shelf
        </button>
        {msg && <span className="text-xs text-rose-300 w-full">{msg}</span>}
      </form>

      {loading ? (
        <div className="text-xs text-slate-400">Loading shelves...</div>
      ) : shelves.length === 0 ? (
        <div className="rounded-xl bg-[#162133]/80 border border-slate-700/60 p-8 text-center text-xs text-slate-400 space-y-2">
          <GhoLibEmoji name="sleeping" className="w-16 h-16 mx-auto" />
          <div>No shelves yet. Create your first shelf above, then assign books from any book&apos;s detail page.</div>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {shelves.map((s) => (
            <div
              key={s.id}
              className="rounded-xl bg-[#162133]/90 border border-slate-700/60 hover:border-amber-400/45 transition-colors overflow-hidden flex flex-col"
            >
              <Link to={`/shelves/${s.id}`} className="p-4 flex gap-3.5 flex-1">
                <div className="w-16 h-20 shrink-0 rounded-lg bg-[#0f1726] border border-slate-700/70 overflow-hidden grid grid-cols-2 grid-rows-2 gap-0.5 p-0.5">
                  {s.preview_covers.length > 0 ? (
                    s.preview_covers.slice(0, 4).map((url, idx) => (
                      <img key={idx} src={url} alt="" className="w-full h-full object-cover rounded-[2px]" />
                    ))
                  ) : (
                    <div className="col-span-2 row-span-2 flex items-center justify-center text-slate-600">
                      <Library className="w-6 h-6" />
                    </div>
                  )}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="text-sm font-bold text-white truncate">{s.name}</div>
                  <div className="flex items-center gap-2 mt-1 text-[11px] text-slate-400">
                    <span>
                      {s.book_count} {s.book_count === 1 ? "book" : "books"}
                    </span>
                    <span className="inline-flex items-center gap-1">
                      {s.is_public ? <Globe className="w-3 h-3 text-teal-300" /> : <Lock className="w-3 h-3" />}
                      {s.is_public ? "Public" : "Private"}
                    </span>
                  </div>
                </div>
              </Link>
              {s.can_edit && (
                <div className="px-4 py-2 border-t border-slate-700/50 bg-[#0f1726]/40 flex justify-end">
                  <button
                    type="button"
                    onClick={() => handleDeleteShelf(s.id, s.name)}
                    className="inline-flex items-center gap-1 text-[11px] text-slate-400 hover:text-rose-300"
                  >
                    <Trash2 className="w-3 h-3" /> Delete
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
