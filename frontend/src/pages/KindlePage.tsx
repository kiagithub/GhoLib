import {
  CheckCircle2,
  Download,
  Loader2,
  RefreshCw,
  Search,
  Send,
  Sparkles,
  Tablet,
  Trash2,
  Unplug,
  XCircle,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { apiGet, apiPost, type KindleBookItem, type KindleJob, type KindleOverview } from "../api";

export function KindlePage({ onJobsUpdated }: { onJobsUpdated: () => void }) {
  const [data, setData] = useState<KindleOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [statusLog, setStatusLog] = useState<{ ts: string; level: "info" | "ok" | "warn"; text: string }[]>([]);
  const [deviceFilter, setDeviceFilter] = useState("");
  const [libFilter, setLibFilter] = useState("");
  const [selectedPaths, setSelectedPaths] = useState<Record<string, boolean>>({});
  const [sendFormats, setSendFormats] = useState<Record<number, string>>({});
  const [importFormats, setImportFormats] = useState<Record<string, string>>({});
  const completedJobIdsRef = useRef<Set<string>>(new Set());

  const appendLog = useCallback((level: "info" | "ok" | "warn", text: string) => {
    const ts = new Date().toLocaleTimeString([], { hour12: false });
    setStatusLog((prev) => [{ ts, level, text }, ...prev].slice(0, 12));
  }, []);

  const load = useCallback(
    async (forceRefresh = false) => {
      setLoading(true);
      const endpoint = forceRefresh ? "/api/v2/kindle?refresh=1" : "/api/v2/kindle";
      appendLog("info", `Querying Mac Kindle USB bridge (${endpoint})...`);
      try {
        const res = await apiGet<KindleOverview>(endpoint);
        for (const j of res.jobs || []) {
          if (j.status === "done") completedJobIdsRef.current.add(j.id);
        }
        setData(res);
        if (!res.health.reachable) {
          appendLog(
            "warn",
            `Bridge unreachable${res.bridge_url ? ` at ${res.bridge_url}` : ""}: ${res.health.error || "offline"}`
          );
        } else if (!res.connected) {
          appendLog(
            "info",
            `Bridge online (${res.health.driver || "calibre-mtp"}, Calibre ${res.health.calibre_version || "?"}) — waiting for Kindle USB connection.`
          );
        } else {
          appendLog(
            "ok",
            `Connected: ${res.device?.name || "Kindle"} (${(res.device?.transport || "usb").toUpperCase()}) · ${res.device_books.length} books${res.storage ? ` · ${res.storage.free} free` : ""}`
          );
        }
      } catch (err) {
        appendLog("warn", err instanceof Error ? err.message : "Failed to reach Kindle endpoint.");
      } finally {
        setLoading(false);
      }
    },
    [appendLog]
  );

  useEffect(() => {
    load(false);
  }, [load]);

  // Poll active background jobs every 2s and refresh immediately as EACH import completes
  useEffect(() => {
    const hasActive = (data?.jobs || []).some((j) => j.status === "queued" || j.status === "running");
    if (!hasActive) return;
    const timer = window.setInterval(async () => {
      const res = await apiGet<{ jobs: KindleJob[] }>("/api/v2/kindle/jobs");
      setData((prev) => (prev ? { ...prev, jobs: res.jobs } : prev));
      let newlyCompleted = false;
      for (const j of res.jobs || []) {
        if (j.status === "done" && !completedJobIdsRef.current.has(j.id)) {
          completedJobIdsRef.current.add(j.id);
          newlyCompleted = true;
        }
      }
      onJobsUpdated();
      const stillActive = res.jobs.some((j) => j.status === "queued" || j.status === "running");
      if (newlyCompleted || !stillActive) {
        load(false);
      }
    }, 2000);
    return () => window.clearInterval(timer);
  }, [data?.jobs, load, onJobsUpdated]);

  const handleImport = async (item: KindleBookItem) => {
    if (item.in_library) {
      const ok = window.confirm(`${item.clean_title || item.title} is already in your library. Re-download it anyway?`);
      if (!ok) return;
    }
    const convertTo = importFormats[item.path] || "original";
    const res = await apiPost<{ job: KindleJob }>("/api/v2/kindle/import", {
      path: item.path || item.lpath,
      title: item.clean_title || item.title,
      authors: item.authors,
      convert_to: convertTo,
    });
    setData((prev) => (prev ? { ...prev, jobs: [res.job, ...prev.jobs] } : prev));
    onJobsUpdated();
  };

  const handleBulkImport = async () => {
    const chosen = (data?.device_books || []).filter((b) => selectedPaths[b.path || b.lpath]);
    if (chosen.length === 0) return;
    appendLog("info", `Queuing bulk import of ${chosen.length} book(s) from Kindle...`);
    const res = await apiPost<{ jobs: KindleJob[]; queued: number }>("/api/v2/kindle/import-bulk", {
      books: chosen.map((item) => ({
        path: item.path || item.lpath,
        title: item.clean_title || item.title,
        authors: item.authors,
        convert_to: importFormats[item.path] || "original",
      })),
    });
    setSelectedPaths({});
    setData((prev) => (prev ? { ...prev, jobs: [...res.jobs, ...prev.jobs] } : prev));
    appendLog("ok", `Queued ${res.queued} book(s) for background download & metadata enrichment.`);
    onJobsUpdated();
  };

  const handleSelectAllMissing = () => {
    const next: Record<string, boolean> = {};
    for (const item of filteredDeviceBooks) {
      if (!item.in_library) {
        next[item.path || item.lpath] = true;
      }
    }
    setSelectedPaths(next);
  };

  const selectedCount = Object.values(selectedPaths).filter(Boolean).length;

  const handleSend = async (bookId: number) => {
    const format = sendFormats[bookId] || "azw3";
    const res = await apiPost<{ job: KindleJob }>(`/api/v2/kindle/send/${bookId}`, { format });
    setData((prev) => (prev ? { ...prev, jobs: [res.job, ...prev.jobs] } : prev));
    onJobsUpdated();
  };

  const handleGenerateWordDumb = async (bookId: number) => {
    const res = await apiPost<{ job: KindleJob }>(`/api/v2/books/calibre/${bookId}/worddumb`, {
      word_wise: true,
      x_ray: true,
    });
    setData((prev) => (prev ? { ...prev, jobs: [res.job, ...prev.jobs] } : prev));
    onJobsUpdated();
  };

  const handleDelete = async (item: KindleBookItem) => {
    if (!window.confirm(`Remove "${item.clean_title || item.title}" from your Kindle?`)) return;
    await apiPost("/api/v2/kindle/delete", { path: item.path || item.lpath });
    load(true);
  };

  const handleEject = async () => {
    await apiPost("/api/v2/kindle/eject");
    load(true);
  };

  const filteredDeviceBooks = useMemo(() => {
    const q = deviceFilter.trim().toLowerCase();
    const list = data?.device_books || [];
    if (!q) return list;
    return list.filter(
      (b) =>
        (b.clean_title || b.title).toLowerCase().includes(q) ||
        b.authors.some((a) => a.toLowerCase().includes(q))
    );
  }, [data?.device_books, deviceFilter]);

  const filteredLibraryBooks = useMemo(() => {
    const q = libFilter.trim().toLowerCase();
    const list = data?.library_books || [];
    if (!q) return list;
    return list.filter(
      (b) => b.title.toLowerCase().includes(q) || b.authors.some((a) => a.toLowerCase().includes(q))
    );
  }, [data?.library_books, libFilter]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-lg font-bold text-white flex items-center gap-2">
            <Tablet className="w-5 h-5 text-emerald-400" /> Kindle USB
          </h1>
          <p className="text-xs text-slate-400">
            Non-blocking background imports, format conversion, and USB sync.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => load(true)}
            className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-[#162133] hover:bg-slate-800 text-xs font-medium text-slate-200 leading-none whitespace-nowrap border border-slate-700/70 shrink-0"
          >
            <RefreshCw className={`w-3.5 h-3.5 shrink-0 ${loading ? "animate-spin" : ""}`} /> Refresh
          </button>
          {data?.connected && (
            <button
              type="button"
              onClick={handleEject}
              className="inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-amber-400/20 hover:bg-amber-400/30 text-amber-300 text-xs font-medium leading-none whitespace-nowrap border border-amber-400/35 shrink-0"
            >
              <Unplug className="w-3.5 h-3.5 shrink-0" /> Eject
            </button>
          )}
        </div>
      </div>

      {/* Status & Live Log Card */}
      <div className="rounded-xl bg-[#162133]/90 border border-slate-700/60 p-4 space-y-3">
        {!data && loading ? (
          <div className="flex items-center gap-2 text-xs text-slate-300">
            <Loader2 className="w-4 h-4 animate-spin text-amber-400 shrink-0" />
            <span>Connecting to Mac Kindle USB bridge and scanning device...</span>
          </div>
        ) : data && !data.health.reachable ? (
          <div className="space-y-2">
            <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold leading-none bg-rose-500/20 text-rose-300 border border-rose-500/35">
              Mac USB Bridge Offline
            </span>
            <p className="text-xs text-slate-300">
              Start the Mac host bridge (or install auto-start with{" "}
              <code className="text-amber-300">./tools/kindle_bridge/install_launch_agent.sh</code>):
            </p>
            <pre className="p-2.5 rounded-lg bg-[#0f1726] border border-slate-700/70 text-xs text-emerald-300 overflow-x-auto">
              ./tools/kindle_bridge/run_kindle_bridge.sh
            </pre>
          </div>
        ) : data && !data.connected ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="space-y-1">
              <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold leading-none bg-amber-400/20 text-amber-300 border border-amber-400/35">
                Waiting for Kindle
              </span>
              <p className="text-xs text-slate-300">
                Bridge online ({data.health.driver}, Calibre {data.health.calibre_version}) at{" "}
                <code className="text-slate-200">{data.bridge_url || "host.docker.internal:8084"}</code>. Plug in your
                Kindle via USB and unlock it.
              </p>
            </div>
          </div>
        ) : data ? (
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold leading-none bg-emerald-400/20 text-emerald-300 border border-emerald-400/35">
                  Connected · {(data.device?.transport || "usb").toUpperCase()}
                </span>
                <span className="text-sm font-bold text-white">{data.device?.name}</span>
                {loading && (
                  <span className="inline-flex items-center gap-1 text-[11px] text-amber-300">
                    <Loader2 className="w-3 h-3 animate-spin" /> Syncing...
                  </span>
                )}
              </div>
              {data.storage && (
                <div className="flex flex-wrap items-center gap-3 text-xs text-slate-300">
                  <span>
                    <strong className="text-white">{data.storage.free}</strong> free of {data.storage.total} (
                    {data.storage.used_pct}% used)
                  </span>
                  <div className="w-36 h-1.5 rounded-full bg-slate-800 overflow-hidden">
                    <div className="h-full bg-emerald-400" style={{ width: `${data.storage.used_pct}%` }} />
                  </div>
                </div>
              )}
            </div>
            <div className="text-right">
              <div className="text-2xl font-bold text-white">{data.device_books.length}</div>
              <div className="text-[11px] text-slate-400">Books on Kindle</div>
            </div>
          </div>
        ) : null}

        {/* Live Bridge Activity Log */}
        {statusLog.length > 0 && (
          <div className="rounded-lg bg-[#0f1726]/90 border border-slate-700/60 p-2.5 space-y-1">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              Bridge Status Log
            </div>
            <div className="font-mono text-[11px] space-y-0.5 max-h-24 overflow-y-auto">
              {statusLog.map((entry, idx) => (
                <div key={`${entry.ts}-${idx}`} className="flex items-start gap-2">
                  <span className="text-slate-500 shrink-0">{entry.ts}</span>
                  <span
                    className={
                      entry.level === "ok"
                        ? "text-emerald-300"
                        : entry.level === "warn"
                        ? "text-rose-300"
                        : "text-slate-300"
                    }
                  >
                    {entry.text}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Live Background Jobs Queue */}
      {data && data.jobs.length > 0 && (
        <div className="rounded-lg bg-slate-900/70 border border-slate-800/80 p-3 space-y-2">
          <div className="text-xs font-semibold text-slate-300 uppercase tracking-wider">Background Transfer Queue</div>
          <div className="space-y-1.5 max-h-44 overflow-y-auto">
            {data.jobs.slice(0, 8).map((job) => (
              <div
                key={job.id}
                className="flex items-center justify-between gap-3 px-2.5 py-1.5 rounded bg-slate-950/70 border border-slate-800/80 text-xs"
              >
                <div className="flex items-center gap-2 min-w-0">
                  {job.status === "running" || job.status === "queued" ? (
                    <Loader2 className="w-3.5 h-3.5 text-amber-400 animate-spin shrink-0" />
                  ) : job.status === "done" ? (
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                  ) : (
                    <XCircle className="w-3.5 h-3.5 text-rose-400 shrink-0" />
                  )}
                  <span className="font-medium text-slate-200 truncate">{job.title}</span>
                  <span className="text-slate-400 truncate hidden sm:inline">— {job.message}</span>
                </div>
                {job.status === "done" && job.result?.book_id && (
                  <Link
                    to={`/books/calibre/${job.result.book_id}`}
                    className="text-amber-400 hover:text-amber-300 shrink-0 font-medium"
                  >
                    Open →
                  </Link>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Books on Kindle */}
      {data?.connected && (
        <div className="rounded-lg bg-slate-900/70 border border-slate-800/80 overflow-hidden">
          <div className="p-3 border-b border-slate-800/80 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-bold text-white">Books on Kindle ({filteredDeviceBooks.length})</h2>
              <button
                type="button"
                onClick={handleSelectAllMissing}
                className="inline-flex items-center justify-center h-7 px-2.5 rounded-md bg-[#101928] hover:bg-slate-800 text-slate-200 text-[11px] font-medium leading-none border border-slate-700/70"
              >
                Select All Missing
              </button>
              {selectedCount > 0 && (
                <button
                  type="button"
                  onClick={handleBulkImport}
                  className="inline-flex items-center justify-center gap-1.5 h-7 px-3 rounded-md bg-amber-400 hover:bg-amber-300 text-slate-950 text-[11px] font-semibold leading-none"
                >
                  <Download className="w-3 h-3 shrink-0" /> Import Selected ({selectedCount})
                </button>
              )}
            </div>
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="search"
                value={deviceFilter}
                onChange={(e) => setDeviceFilter(e.target.value)}
                placeholder="Filter Kindle books..."
                className="h-7 pl-8 pr-2.5 rounded bg-slate-950 border border-slate-800 text-xs text-slate-100 w-48"
              />
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950/60 text-slate-400 uppercase text-[10px]">
                <tr>
                  <th className="px-3 py-2 w-8"></th>
                  <th className="px-3 py-2">Title</th>
                  <th className="px-3 py-2">Authors</th>
                  <th className="px-3 py-2">Format</th>
                  <th className="px-3 py-2">Size</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {filteredDeviceBooks.map((item) => {
                  const key = item.path || item.lpath;
                  return (
                  <tr key={key} className="hover:bg-slate-800/35">
                    <td className="px-3 py-2">
                      <input
                        type="checkbox"
                        checked={Boolean(selectedPaths[key])}
                        onChange={(e) =>
                          setSelectedPaths((prev) => ({ ...prev, [key]: e.target.checked }))
                        }
                        className="accent-amber-400"
                        aria-label={`Select ${item.clean_title || item.title}`}
                      />
                    </td>
                    <td className="px-3 py-2 font-medium text-slate-100 max-w-xs truncate">
                      {item.clean_title || item.title}
                    </td>
                    <td className="px-3 py-2 text-slate-400 max-w-[180px] truncate">
                      {item.authors.join(", ") || "—"}
                    </td>
                    <td className="px-3 py-2">
                      <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 font-semibold uppercase text-[10px]">
                        {item.format}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-slate-400 whitespace-nowrap">{item.size_display}</td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      {item.in_library && item.library_book_id ? (
                        <Link
                          to={`/books/${item.library_source || "calibre"}/${item.library_book_id}`}
                          className="px-2 py-0.5 rounded-full bg-sky-500/20 text-sky-300 border border-sky-500/30 font-medium"
                        >
                          In Library
                        </Link>
                      ) : (
                        <span className="text-slate-500">Only on Kindle</span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-1.5">
                        {!item.is_kfx && (
                          <select
                            value={importFormats[item.path] || "original"}
                            onChange={(e) =>
                              setImportFormats((prev) => ({ ...prev, [item.path]: e.target.value }))
                            }
                            className="h-7 px-1.5 rounded bg-slate-950 border border-slate-700 text-[11px] text-slate-200"
                          >
                            <option value="original">Original</option>
                            <option value="epub">→ EPUB</option>
                            <option value="mobi">→ MOBI</option>
                            <option value="azw3">→ AZW3</option>
                          </select>
                        )}
                        <button
                          type="button"
                          onClick={() => handleImport(item)}
                          className={`inline-flex items-center justify-center gap-1.5 h-7 px-3 rounded-md text-[11px] font-semibold leading-none whitespace-nowrap shrink-0 ${
                            item.in_library
                              ? "bg-[#1c2a40] hover:bg-slate-700 text-slate-100 border border-slate-600/70"
                              : "bg-amber-400 hover:bg-amber-300 text-slate-950"
                          }`}
                        >
                          <Download className="w-3 h-3 shrink-0" /> {item.in_library ? "Re-import" : "Import"}
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDelete(item)}
                          title="Remove from Kindle"
                          className="h-7 w-7 rounded-md bg-rose-500/15 hover:bg-rose-500/30 text-rose-300 inline-flex items-center justify-center border border-rose-500/30 shrink-0"
                        >
                          <Trash2 className="w-3 h-3 shrink-0" />
                        </button>
                      </div>
                    </td>
                  </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Send from Home Library */}
      {data && (
        <div className="rounded-lg bg-slate-900/70 border border-slate-800/80 overflow-hidden">
          <div className="p-3 border-b border-slate-800/80 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-white">Send from Home Library</h2>
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="search"
                value={libFilter}
                onChange={(e) => setLibFilter(e.target.value)}
                placeholder="Filter library..."
                className="h-7 pl-8 pr-2.5 rounded bg-slate-950 border border-slate-800 text-xs text-slate-100 w-48"
              />
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950/60 text-slate-400 uppercase text-[10px]">
                <tr>
                  <th className="px-3 py-2">Title</th>
                  <th className="px-3 py-2">Authors</th>
                  <th className="px-3 py-2">Formats</th>
                  <th className="px-3 py-2">Device</th>
                  <th className="px-3 py-2 text-right">Convert & Send</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {filteredLibraryBooks.map((book) => (
                  <tr key={book.id} className="hover:bg-slate-800/35">
                    <td className="px-3 py-2 font-medium text-slate-100">
                      <Link to={`/books/calibre/${book.id}`} className="hover:text-amber-400">
                        {book.title}
                      </Link>
                    </td>
                    <td className="px-3 py-2 text-slate-400">{book.authors.join(", ") || "—"}</td>
                    <td className="px-3 py-2">
                      <div className="flex flex-wrap items-center gap-1">
                        {book.formats.map((f) => (
                          <span key={f} className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 text-[10px]">
                            {f}
                          </span>
                        ))}
                        {book.word_wise && (
                          <span className="px-1.5 py-0.5 rounded bg-sky-500/20 text-sky-300 border border-sky-400/30 text-[10px] font-semibold">
                            WW
                          </span>
                        )}
                        {book.x_ray && (
                          <span className="px-1.5 py-0.5 rounded bg-violet-500/20 text-violet-300 border border-violet-400/30 text-[10px] font-semibold">
                            X-Ray
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-3 py-2">
                      {book.on_kindle ? (
                        <span className="px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 font-medium">
                          On Kindle
                        </span>
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-1.5">
                        {book.formats.some((f) => ["EPUB", "AZW3", "MOBI"].includes(f.toUpperCase())) &&
                          !(book.word_wise && book.x_ray) && (
                            <button
                              type="button"
                              onClick={() => handleGenerateWordDumb(book.id)}
                              title="Generate Kindle Word Wise & X-Ray sidecars via WordDumb"
                              className="inline-flex items-center justify-center gap-1 h-7 px-2 rounded-md bg-sky-500/15 hover:bg-sky-500/25 text-sky-300 border border-sky-400/30 text-[11px] font-medium leading-none whitespace-nowrap shrink-0"
                            >
                              <Sparkles className="w-3 h-3 shrink-0" /> WW/X-Ray
                            </button>
                          )}
                        {data.connected ? (
                          <>
                            <select
                              value={sendFormats[book.id] || "azw3"}
                              onChange={(e) =>
                                setSendFormats((prev) => ({ ...prev, [book.id]: e.target.value }))
                              }
                              className="h-7 px-1.5 rounded bg-slate-950 border border-slate-700 text-[11px] text-slate-200"
                            >
                              <option value="azw3">AZW3</option>
                              <option value="mobi">MOBI</option>
                              <option value="pdf">PDF</option>
                              <option value="original">Original</option>
                            </select>
                            <button
                              type="button"
                              onClick={() => handleSend(book.id)}
                              className="inline-flex items-center justify-center gap-1.5 h-7 px-3 rounded-md bg-emerald-400 hover:bg-emerald-300 text-slate-950 font-semibold text-[11px] leading-none whitespace-nowrap shrink-0"
                            >
                              <Send className="w-3 h-3 shrink-0" /> Send
                            </button>
                          </>
                        ) : (
                          <span className="text-slate-500">Connect Kindle</span>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
