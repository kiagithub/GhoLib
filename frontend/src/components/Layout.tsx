import {
  BookOpen,
  Bookmark,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  Film,
  Globe,
  Home,
  Library,
  Loader2,
  LogOut,
  MapPin,
  Menu,
  Moon,
  Plus,
  Quote,
  Search,
  Settings,
  Sun,
  Tablet,
  Tv,
  Wrench,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import type { KindleJob, MeResponse } from "../api";
import { useTheme } from "../hooks/useTheme";
import { CommandPalette } from "./CommandPalette";
import { GhoLibMascot } from "./GhoLibMascot";

interface LayoutProps {
  me: MeResponse | null;
  kindleConnected: boolean;
  kindleName: string;
  activeJobs: KindleJob[];
  onOpenAddBook: () => void;
  onOpenAddMovie: () => void;
}

export function Layout({
  me,
  kindleConnected,
  kindleName,
  activeJobs,
  onOpenAddBook,
  onOpenAddMovie,
}: LayoutProps) {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const { theme, toggleTheme } = useTheme();

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      } else if (
        e.key === "/" &&
        document.activeElement?.tagName !== "INPUT" &&
        document.activeElement?.tagName !== "TEXTAREA"
      ) {
        e.preventDefault();
        setPaletteOpen(true);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    `flex items-center justify-between gap-2 px-3 py-2.5 rounded-lg text-sm font-medium leading-none transition-colors ${
      isActive
        ? "bg-amber-400/15 text-amber-300 border border-amber-400/30"
        : "text-slate-300 hover:bg-slate-800/60 hover:text-white border border-transparent"
    }`;

  const sidebarContent = (
    <div className="flex flex-col h-full bg-[#111b2b]/95 border-r border-slate-700/50 w-56 select-none">
      <div className="h-14 px-4 flex items-center justify-between border-b border-slate-700/50">
        <Link to="/" className="inline-flex items-center gap-2.5 font-bold text-base tracking-tight text-white">
          <GhoLibMascot className="w-8 h-8 rounded-lg" />
          <span className="truncate">GhoLib</span>
        </Link>
        <button
          type="button"
          onClick={() => setSidebarOpen(false)}
          className="lg:hidden inline-flex items-center justify-center w-8 h-8 rounded-md text-slate-400 hover:text-white hover:bg-slate-800"
          aria-label="Close menu"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
        <NavLink to="/" end className={navLinkClass} onClick={() => setSidebarOpen(false)}>
          <span className="inline-flex items-center gap-2.5 min-w-0">
            <Home className="w-4 h-4 shrink-0" />
            <span className="truncate">Home</span>
          </span>
        </NavLink>
        <NavLink to="/books" className={navLinkClass} onClick={() => setSidebarOpen(false)}>
          <span className="inline-flex items-center gap-2.5 min-w-0">
            <BookOpen className="w-4 h-4 shrink-0" />
            <span className="truncate">Books</span>
          </span>
          {me && <span className="text-xs text-slate-400 tabular-nums shrink-0">{me.counts.books}</span>}
        </NavLink>
        <NavLink to="/movies" className={navLinkClass} onClick={() => setSidebarOpen(false)}>
          <span className="inline-flex items-center gap-2.5 min-w-0">
            <Film className="w-4 h-4 shrink-0" />
            <span className="truncate">Movies</span>
          </span>
          {me && <span className="text-xs text-slate-400 tabular-nums shrink-0">{me.counts.movies}</span>}
        </NavLink>
        <NavLink to="/shows" className={navLinkClass} onClick={() => setSidebarOpen(false)}>
          <span className="inline-flex items-center gap-2.5 min-w-0">
            <Tv className="w-4 h-4 shrink-0" />
            <span className="truncate">TV Shows</span>
          </span>
          {me && <span className="text-xs text-slate-400 tabular-nums shrink-0">{me.counts.shows ?? 0}</span>}
        </NavLink>
        <NavLink to="/streaming" className={navLinkClass} onClick={() => setSidebarOpen(false)}>
          <span className="inline-flex items-center gap-2.5 min-w-0">
            <Globe className="w-4 h-4 shrink-0" />
            <span className="truncate">Streaming Availability</span>
          </span>
        </NavLink>
        <NavLink to="/shelves" className={navLinkClass} onClick={() => setSidebarOpen(false)}>
          <span className="inline-flex items-center gap-2.5 min-w-0">
            <Library className="w-4 h-4 shrink-0" />
            <span className="truncate">Shelves</span>
          </span>
        </NavLink>
        <NavLink to="/wishlist" className={navLinkClass} onClick={() => setSidebarOpen(false)}>
          <span className="inline-flex items-center gap-2.5 min-w-0">
            <Bookmark className="w-4 h-4 shrink-0" />
            <span className="truncate">Wishlist</span>
          </span>
          {me && (me.counts.wishlist_total ?? me.counts.wishlist_open) > 0 && (
            <span className="text-xs text-amber-300 tabular-nums shrink-0">
              {me.counts.wishlist_total ?? me.counts.wishlist_open}
            </span>
          )}
        </NavLink>
        {kindleConnected && (
          <NavLink to="/kindle" className={navLinkClass} onClick={() => setSidebarOpen(false)}>
            <span className="inline-flex items-center gap-2.5 min-w-0">
              <Tablet className="w-4 h-4 shrink-0" />
              <span className="truncate">Kindle Hub</span>
            </span>
            <span
              title={`${kindleName} connected`}
              className="inline-flex items-center justify-center px-2 py-0.5 rounded-full text-[10px] font-bold leading-none bg-emerald-500/20 text-emerald-300 border border-emerald-400/40 shrink-0"
            >
              USB
            </span>
          </NavLink>
        )}

        {/* Compact collapsible More section */}
        <div className="pt-2">
          <button
            type="button"
            onClick={() => setMoreOpen((v) => !v)}
            className="w-full flex items-center justify-between px-3 py-1.5 rounded-lg text-[11px] font-semibold uppercase tracking-wider text-slate-400 hover:text-slate-200 hover:bg-slate-800/40 transition-colors"
          >
            <span>More</span>
            {moreOpen ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
          </button>
          {moreOpen && (
            <div className="mt-1 space-y-0.5 pl-1">
              {!kindleConnected && (
                <NavLink
                  to="/kindle"
                  className={({ isActive }) =>
                    `flex items-center justify-between gap-2 px-3 py-2 rounded-lg text-xs font-medium leading-none transition-colors ${
                      isActive
                        ? "bg-amber-400/15 text-amber-300 border border-amber-400/30"
                        : "text-slate-400 hover:bg-slate-800/60 hover:text-white border border-transparent"
                    }`
                  }
                  onClick={() => setSidebarOpen(false)}
                >
                  <span className="inline-flex items-center gap-2 min-w-0">
                    <Tablet className="w-3.5 h-3.5 shrink-0" />
                    <span className="truncate">Kindle Hub</span>
                  </span>
                </NavLink>
              )}
              <NavLink
                to="/highlights"
                className={({ isActive }) =>
                  `flex items-center justify-between gap-2 px-3 py-2 rounded-lg text-xs font-medium leading-none transition-colors ${
                    isActive
                      ? "bg-amber-400/15 text-amber-300 border border-amber-400/30"
                      : "text-slate-400 hover:bg-slate-800/60 hover:text-white border border-transparent"
                  }`
                }
                onClick={() => setSidebarOpen(false)}
              >
                <span className="inline-flex items-center gap-2 min-w-0">
                  <Quote className="w-3.5 h-3.5 shrink-0" />
                  <span className="truncate">Highlights</span>
                </span>
                {me && (me.counts.highlights ?? 0) > 0 && (
                  <span className="text-[11px] text-slate-500 tabular-nums shrink-0">{me.counts.highlights}</span>
                )}
              </NavLink>
              <NavLink
                to="/tools"
                className={({ isActive }) =>
                  `flex items-center justify-between gap-2 px-3 py-2 rounded-lg text-xs font-medium leading-none transition-colors ${
                    isActive
                      ? "bg-amber-400/15 text-amber-300 border border-amber-400/30"
                      : "text-slate-400 hover:bg-slate-800/60 hover:text-white border border-transparent"
                  }`
                }
                onClick={() => setSidebarOpen(false)}
              >
                <span className="inline-flex items-center gap-2 min-w-0">
                  <Wrench className="w-3.5 h-3.5 shrink-0" />
                  <span className="truncate">Library Tools</span>
                </span>
              </NavLink>
              <NavLink
                to="/locations"
                className={({ isActive }) =>
                  `flex items-center justify-between gap-2 px-3 py-2 rounded-lg text-xs font-medium leading-none transition-colors ${
                    isActive
                      ? "bg-amber-400/15 text-amber-300 border border-amber-400/30"
                      : "text-slate-400 hover:bg-slate-800/60 hover:text-white border border-transparent"
                  }`
                }
                onClick={() => setSidebarOpen(false)}
              >
                <span className="inline-flex items-center gap-2 min-w-0">
                  <MapPin className="w-3.5 h-3.5 shrink-0" />
                  <span className="truncate">Locations</span>
                </span>
              </NavLink>
            </div>
          )}
        </div>

        <div className="pt-3 mt-3 border-t border-slate-700/50 space-y-1">
          <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
            Quick Actions
          </div>
          <button
            type="button"
            onClick={() => {
              setSidebarOpen(false);
              onOpenAddBook();
            }}
            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium text-slate-300 hover:bg-slate-800/60 hover:text-white text-left"
          >
            <Plus className="w-3.5 h-3.5 text-amber-400 shrink-0" /> Add Book
          </button>
          <button
            type="button"
            onClick={() => {
              setSidebarOpen(false);
              onOpenAddMovie();
            }}
            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium text-slate-300 hover:bg-slate-800/60 hover:text-white text-left"
          >
            <Plus className="w-3.5 h-3.5 text-teal-400 shrink-0" /> Add Movie
          </button>
        </div>

        {me?.companion_links && me.companion_links.length > 0 && (
          <div className="pt-3 mt-3 border-t border-slate-700/50 space-y-1">
            <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              Companion Apps
            </div>
            {me.companion_links.map((link) => (
              <a
                key={link.url}
                href={link.url}
                target="_blank"
                rel="noreferrer"
                className="flex items-center justify-between gap-2 px-3 py-1.5 rounded-lg text-xs text-slate-300 hover:bg-slate-800/60 hover:text-white"
              >
                <span className="truncate">{link.label}</span>
                <ExternalLink className="w-3 h-3 text-slate-500 shrink-0" />
              </a>
            ))}
          </div>
        )}
      </nav>

      <div className="p-3 border-t border-slate-700/50 space-y-1 text-xs">
        <NavLink
          to="/settings"
          className={({ isActive }) =>
            `flex items-center gap-2.5 px-3 py-2 rounded-lg transition-colors ${
              isActive ? "bg-amber-400/15 text-amber-300" : "text-slate-300 hover:text-white hover:bg-slate-800/60"
            }`
          }
          onClick={() => setSidebarOpen(false)}
        >
          <Settings className="w-3.5 h-3.5 shrink-0" /> Settings
        </NavLink>
        <a
          href="/logout"
          className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-slate-400 hover:text-rose-300 hover:bg-slate-800/60"
        >
          <LogOut className="w-3.5 h-3.5 shrink-0" />
          <span className="truncate">Sign Out ({me?.user.name || "User"})</span>
        </a>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex text-slate-100">
      <aside className="hidden lg:block sticky top-0 h-screen shrink-0">{sidebarContent}</aside>

      {sidebarOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="fixed inset-0 bg-black/60" onClick={() => setSidebarOpen(false)} />
          <div className="relative z-10 h-full">{sidebarContent}</div>
        </div>
      )}

      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-30 h-14 px-4 md:px-6 bg-[#111b2b]/90 border-b border-slate-700/50 flex items-center gap-3">
          <button
            type="button"
            onClick={() => setSidebarOpen(true)}
            className="lg:hidden inline-flex items-center justify-center w-9 h-9 rounded-lg text-slate-300 hover:bg-slate-800 shrink-0"
            aria-label="Open navigation"
          >
            <Menu className="w-5 h-5" />
          </button>

          <button
            type="button"
            onClick={() => setPaletteOpen(true)}
            className="flex-1 max-w-md h-9 px-3 rounded-lg bg-[#162133] border border-slate-700/70 hover:border-amber-400/60 flex items-center justify-between gap-2 text-xs text-slate-400 transition-colors"
          >
            <span className="inline-flex items-center gap-2 truncate">
              <Search className="w-3.5 h-3.5 shrink-0" />
              Search books, movies, highlights...
            </span>
            <kbd className="hidden sm:inline-flex items-center px-1.5 py-0.5 rounded bg-slate-800 text-[10px] text-slate-300 font-mono">
              ⌘K
            </kbd>
          </button>

          <div className="flex items-center gap-2 ml-auto shrink-0">
            <button
              type="button"
              onClick={toggleTheme}
              title={theme === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode"}
              aria-label={theme === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode"}
              className="inline-flex items-center justify-center w-8 h-8 rounded-lg bg-[#162133] hover:bg-slate-800 border border-slate-700/70 text-slate-300 hover:text-amber-300 transition-colors shrink-0"
            >
              {theme === "dark" ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>
            {activeJobs.length > 0 && (
              <Link
                to="/kindle"
                className="inline-flex items-center justify-center gap-1.5 h-8 px-3 rounded-full text-xs font-medium leading-none whitespace-nowrap bg-amber-400/15 text-amber-300 border border-amber-400/35"
              >
                <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                {activeJobs.length} {activeJobs.length === 1 ? "job" : "jobs"}
              </Link>
            )}
            {kindleConnected && (
              <Link
                to="/kindle"
                className="hidden sm:inline-flex items-center justify-center gap-2 h-8 px-3 rounded-full text-xs font-medium leading-none whitespace-nowrap bg-emerald-500/15 text-emerald-300 border border-emerald-400/35 hover:bg-emerald-500/25"
              >
                <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse shrink-0" />
                {kindleName}
              </Link>
            )}
          </div>
        </header>

        <main className="flex-1 p-5 md:p-6 max-w-[1520px] w-full mx-auto">
          <Outlet />
        </main>
      </div>

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />
    </div>
  );
}
