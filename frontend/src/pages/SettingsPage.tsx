import {
  CheckCircle2,
  Cloud,
  Download,
  KeyRound,
  Loader2,
  Lock,
  Mail,
  Save,
  Server,
  Settings as SettingsIcon,
} from "lucide-react";
import { useEffect, useState } from "react";
import { apiDownloadPost, apiGet, apiPut } from "../api";

interface SettingsPayload {
  user: {
    id: number;
    name: string;
    email: string;
    kindle_mail: string;
    is_admin: boolean;
  };
  system: {
    app_name: string;
    calibre_library_path: string;
    tmdb_configured: boolean;
    smtp_configured: boolean;
    gdrive_enabled: boolean;
    opds_url: string;
    companion_links: { name: string; url: string }[];
  };
}

export function SettingsPage({ onUpdated }: { onUpdated: () => void }) {
  const [data, setData] = useState<SettingsPayload | null>(null);
  const [email, setEmail] = useState("");
  const [kindleMail, setKindleMail] = useState("");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [backupPassphrase, setBackupPassphrase] = useState("");
  const [exporting, setExporting] = useState(false);
  const [backupMsg, setBackupMsg] = useState("");

  useEffect(() => {
    apiGet<SettingsPayload>("/api/v2/settings").then((res) => {
      setData(res);
      setEmail(res.user.email || "");
      setKindleMail(res.user.kindle_mail || "");
    });
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMsg("");
    setErr("");
    try {
      const payload: Record<string, string> = {
        email: email.trim(),
        kindle_mail: kindleMail.trim(),
      };
      if (newPassword) {
        payload.current_password = currentPassword;
        payload.new_password = newPassword;
      }
      const res = await apiPut<{ ok: boolean; message: string }>("/api/v2/settings", payload);
      setMsg(res.message || "Settings saved.");
      setCurrentPassword("");
      setNewPassword("");
      onUpdated();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Could not save settings");
    } finally {
      setSaving(false);
    }
  };

  if (!data) {
    return <div className="p-6 text-xs text-slate-400">Loading settings...</div>;
  }

  return (
    <div className="space-y-5 max-w-3xl">
      <div>
        <h1 className="text-xl font-bold text-white flex items-center gap-2">
          <SettingsIcon className="w-5 h-5 text-amber-400" /> GhoLib Settings
        </h1>
        <p className="text-xs text-slate-400 mt-0.5">
          Manage your profile, Send-to-Kindle email, password, and inspect library integrations.
        </p>
      </div>

      <form
        onSubmit={handleSave}
        className="rounded-2xl bg-[#162133]/90 border border-slate-700/60 p-5 space-y-4"
      >
        <h2 className="text-sm font-bold text-white flex items-center gap-2">
          <Mail className="w-4 h-4 text-amber-400" /> Account &amp; Kindle Delivery
        </h2>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5 text-xs">
          <div>
            <label className="block text-slate-400 mb-1">Username</label>
            <input
              type="text"
              value={data.user.name}
              disabled
              className="w-full h-9 px-3 rounded-lg bg-[#0f1726]/60 border border-slate-700/60 text-slate-400"
            />
          </div>
          <div>
            <label className="block text-slate-400 mb-1">Email</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700 text-white focus:outline-none focus:border-amber-400/70"
            />
          </div>
          <div className="sm:col-span-2">
            <label className="block text-slate-400 mb-1">Send-to-Kindle Email (@kindle.com)</label>
            <input
              type="email"
              value={kindleMail}
              onChange={(e) => setKindleMail(e.target.value)}
              placeholder="yourname@kindle.com"
              className="w-full h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700 text-white focus:outline-none focus:border-amber-400/70"
            />
          </div>
        </div>

        <div className="pt-3 border-t border-slate-700/60 space-y-3">
          <h3 className="text-xs font-semibold text-slate-200 flex items-center gap-1.5">
            <KeyRound className="w-3.5 h-3.5 text-amber-400" /> Change Password (optional)
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5 text-xs">
            <input
              type="password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              placeholder="Current password"
              className="h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700 text-white focus:outline-none focus:border-amber-400/70"
            />
            <input
              type="password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="New password (min 6 chars)"
              className="h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700 text-white focus:outline-none focus:border-amber-400/70"
            />
          </div>
        </div>

        {msg && (
          <div className="text-xs text-emerald-300 inline-flex items-center gap-1.5">
            <CheckCircle2 className="w-3.5 h-3.5" /> {msg}
          </div>
        )}
        {err && <div className="text-xs text-rose-300">{err}</div>}

        <div className="pt-1">
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center justify-center gap-1.5 h-9 px-4 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-semibold text-xs leading-none disabled:opacity-60"
          >
            <Save className="w-3.5 h-3.5" /> {saving ? "Saving..." : "Save Settings"}
          </button>
        </div>
      </form>

      {/* One-Click Encrypted Backup & Export */}
      <div className="rounded-2xl bg-[#162133]/90 border border-slate-700/60 p-5 space-y-3.5 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-white flex items-center gap-2">
            <Lock className="w-4 h-4 text-emerald-400" /> Encrypted Library Backup &amp; Export
          </h2>
          <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-400/35">
            AES-256-GCM · PBKDF2
          </span>
        </div>
        <p className="text-slate-400 leading-relaxed">
          Download a complete snapshot of your entire library — Calibre &amp; personal books, movies, TV shows (with
          episode progress), wishlist, reviews, highlights, page counts, and ratings. Add a passphrase to encrypt the
          archive with AES-256-GCM, or leave blank for a standard ZIP snapshot.
        </p>
        <div className="flex flex-wrap items-center gap-2.5">
          <input
            type="password"
            value={backupPassphrase}
            onChange={(e) => setBackupPassphrase(e.target.value)}
            placeholder="Optional encryption passphrase (recommended)..."
            className="flex-1 min-w-[220px] h-9 px-3 rounded-lg bg-[#0f1726] border border-slate-700 text-white placeholder:text-slate-500 focus:outline-none focus:border-emerald-400/70"
          />
          <button
            type="button"
            disabled={exporting}
            onClick={async () => {
              setExporting(true);
              setBackupMsg("");
              try {
                const pw = backupPassphrase.trim();
                const filename = await apiDownloadPost(
                  "/api/v2/backup/export",
                  { passphrase: pw },
                  pw ? "gholib-backup.zip.enc" : "gholib-backup.zip"
                );
                setBackupMsg(
                  pw
                    ? `Downloaded AES-256-GCM encrypted backup: ${filename}`
                    : `Downloaded ZIP library snapshot: ${filename}`
                );
              } catch (e2) {
                setBackupMsg(e2 instanceof Error ? e2.message : "Backup export failed");
              } finally {
                setExporting(false);
              }
            }}
            className="inline-flex items-center gap-1.5 h-9 px-4 rounded-lg bg-emerald-400 hover:bg-emerald-300 text-slate-950 font-semibold text-xs whitespace-nowrap disabled:opacity-60"
          >
            {exporting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
            {backupPassphrase.trim() ? "Download Encrypted Backup" : "Download ZIP Snapshot"}
          </button>
        </div>
        {backupMsg && <div className="text-emerald-300 font-medium">{backupMsg}</div>}
      </div>

      <div className="rounded-2xl bg-[#162133]/90 border border-slate-700/60 p-5 space-y-3 text-xs">
        <h2 className="text-sm font-bold text-white flex items-center gap-2">
          <Server className="w-4 h-4 text-teal-400" /> System &amp; Integrations
        </h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <div className="rounded-lg bg-[#0f1726]/80 border border-slate-700/60 p-3">
            <div className="text-slate-400">Calibre Library Path</div>
            <div className="text-slate-100 font-mono text-[11px] mt-0.5 truncate">
              {data.system.calibre_library_path || "Not configured"}
            </div>
          </div>
          <div className="rounded-lg bg-[#0f1726]/80 border border-slate-700/60 p-3">
            <div className="text-slate-400">OPDS Catalog Feed</div>
            <div className="text-amber-300 font-mono text-[11px] mt-0.5">{data.system.opds_url}</div>
          </div>
          <div className="rounded-lg bg-[#0f1726]/80 border border-slate-700/60 p-3 flex items-center justify-between">
            <span className="text-slate-300">TMDB Movie Metadata</span>
            <span className={data.system.tmdb_configured ? "text-emerald-300 font-semibold" : "text-slate-500"}>
              {data.system.tmdb_configured ? "Configured" : "Set TMDB_API_KEY in .env"}
            </span>
          </div>
          <div className="rounded-lg bg-[#0f1726]/80 border border-slate-700/60 p-3 flex items-center justify-between">
            <span className="text-slate-300 inline-flex items-center gap-1.5">
              <Cloud className="w-3.5 h-3.5 text-sky-400" /> Google Drive Sync
            </span>
            <span className={data.system.gdrive_enabled ? "text-emerald-300 font-semibold" : "text-slate-500"}>
              {data.system.gdrive_enabled ? "Enabled" : "Local Library"}
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
