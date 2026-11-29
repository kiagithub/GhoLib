import { BookOpen, Film, Quote, Search, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiGet } from "../api";

interface GlobalSearchRes {
  books: { id: number; source: string; title: string; subtitle: string }[];
  movies: { id: number; title: string; subtitle: string }[];
  highlights: {
    id: number;
    book_title: string;
    content: string;
    calibre_book_id: number | null;
    external_book_id: number | null;
  }[];
}

export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [res, setRes] = useState<GlobalSearchRes>({ books: [], movies: [], highlights: [] });
  const [loading, setLoading] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();

  useEffect(() => {
    if (open) {
      setTimeout(() => inputRef.current?.focus(), 20);
    } else {
      setQ("");
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const term = q.trim();
    if (!term) {
      setRes({ books: [], movies: [], highlights: [] });
      return;
    }
    const timer = window.setTimeout(() => {
      setLoading(true);
      apiGet<GlobalSearchRes>(`/api/v2/search/global?q=${encodeURIComponent(term)}`)
        .then(setRes)
        .catch(() => {})
        .finally(() => setLoading(false));
    }, 150);
    return () => window.clearTimeout(timer);
  }, [open, q]);

  if (!open) return null;

  const go = (path: string) => {
    onClose();
    navigate(path);
  };

  const hasAny = res.books.length > 0 || res.movies.length > 0 || res.highlights.length > 0;

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center pt-16 px-4">
      <div className="fixed inset-0 bg-black/65" onClick={onClose} />
      <div className="relative z-10 w-full max-w-xl rounded-2xl bg-[#162133] border border-slate-600/70 shadow-2xl overflow-hidden">
        <div className="flex items-center gap-2.5 px-4 h-12 border-b border-slate-700/70">
          <Search className="w-4 h-4 text-amber-400 shrink-0" />
          <input
            ref={inputRef}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") onClose();
            }}
            placeholder="Search books, movies, authors, directors, or highlights..."
            className="flex-1 bg-transparent text-sm text-white placeholder:text-slate-400 focus:outline-none"
          />
          <button
            type="button"
            onClick={onClose}
            className="inline-flex items-center justify-center w-7 h-7 rounded-md text-slate-400 hover:text-white hover:bg-slate-800"
            aria-label="Close search"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="max-h-[60vh] overflow-y-auto p-3 space-y-3 text-xs">
          {!q.trim() ? (
            <div className="py-6 text-center text-slate-400">
              Type to search across your entire GhoLib collection. Press <kbd className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-200">Esc</kbd> to close.
            </div>
          ) : loading ? (
            <div className="py-6 text-center text-slate-400">Searching...</div>
          ) : !hasAny ? (
            <div className="py-6 text-center text-slate-400">No matches for &ldquo;{q}&rdquo;.</div>
          ) : (
            <>
              {res.books.length > 0 && (
                <div className="space-y-1">
                  <div className="px-2 text-[10px] font-bold uppercase tracking-wider text-slate-400">Books</div>
                  {res.books.map((b) => (
                    <button
                      key={`${b.source}-${b.id}`}
                      type="button"
                      onClick={() => go(`/books/${b.source}/${b.id}`)}
                      className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg hover:bg-slate-800/80 text-left"
                    >
                      <BookOpen className="w-4 h-4 text-amber-400 shrink-0" />
                      <div className="min-w-0">
                        <div className="font-semibold text-white truncate">{b.title}</div>
                        {b.subtitle && <div className="text-[11px] text-slate-400 truncate">{b.subtitle}</div>}
                      </div>
                    </button>
                  ))}
                </div>
              )}

              {res.movies.length > 0 && (
                <div className="space-y-1">
                  <div className="px-2 text-[10px] font-bold uppercase tracking-wider text-slate-400">Movies</div>
                  {res.movies.map((m) => (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => go(`/movies/${m.id}`)}
                      className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg hover:bg-slate-800/80 text-left"
                    >
                      <Film className="w-4 h-4 text-teal-400 shrink-0" />
                      <div className="min-w-0">
                        <div className="font-semibold text-white truncate">{m.title}</div>
                        {m.subtitle && <div className="text-[11px] text-slate-400 truncate">{m.subtitle}</div>}
                      </div>
                    </button>
                  ))}
                </div>
              )}

              {res.highlights.length > 0 && (
                <div className="space-y-1">
                  <div className="px-2 text-[10px] font-bold uppercase tracking-wider text-slate-400">Highlights</div>
                  {res.highlights.map((h) => (
                    <button
                      key={h.id}
                      type="button"
                      onClick={() =>
                        go(
                          h.calibre_book_id
                            ? `/books/calibre/${h.calibre_book_id}`
                            : h.external_book_id
                            ? `/books/personal/${h.external_book_id}`
                            : "/highlights"
                        )
                      }
                      className="w-full flex items-start gap-2.5 px-2.5 py-2 rounded-lg hover:bg-slate-800/80 text-left"
                    >
                      <Quote className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" />
                      <div className="min-w-0">
                        <div className="text-slate-100 line-clamp-2">{h.content}</div>
                        <div className="text-[11px] text-slate-400 truncate">{h.book_title}</div>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
