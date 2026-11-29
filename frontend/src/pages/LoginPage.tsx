import { Loader2, Lock, User } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiGet, apiPost, setCsrfToken } from "../api";
import { GhoLibMascot } from "../components/GhoLibMascot";

export function LoginPage({ onLoggedIn }: { onLoggedIn: () => void }) {
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    apiGet<{ csrf_token: string; authenticated: boolean }>("/api/v2/auth/csrf")
      .then((res) => {
        if (res.csrf_token) setCsrfToken(res.csrf_token);
        if (res.authenticated) navigate("/", { replace: true });
      })
      .catch(() => {});
  }, [navigate]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError("");
    try {
      const res = await apiPost<{ ok: boolean; csrf_token?: string }>("/api/v2/auth/login", {
        username: username.trim(),
        password,
        remember,
      });
      if (res.csrf_token) setCsrfToken(res.csrf_token);
      onLoggedIn();
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid username or password");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-[#0f1726]">
      <div className="w-full max-w-sm rounded-2xl bg-[#162133] border border-slate-700/70 shadow-2xl p-6 space-y-5">
        <div className="flex flex-col items-center text-center gap-1.5">
          <GhoLibMascot variant="badge" className="w-36 h-36" />
          <p className="text-xs text-slate-400">Your personal books, movies &amp; Kindle library</p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3.5">
          {error && (
            <div className="rounded-lg bg-rose-500/15 border border-rose-500/40 px-3 py-2 text-xs text-rose-200">
              {error}
            </div>
          )}

          <div>
            <label className="block text-xs text-slate-300 mb-1">Username</label>
            <div className="relative">
              <User className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                autoFocus
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="admin"
                className="w-full h-10 pl-9 pr-3 rounded-lg bg-[#0f1726] border border-slate-700 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-amber-400/70"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs text-slate-300 mb-1">Password</label>
            <div className="relative">
              <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                className="w-full h-10 pl-9 pr-3 rounded-lg bg-[#0f1726] border border-slate-700 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-amber-400/70"
              />
            </div>
          </div>

          <label className="inline-flex items-center gap-2 text-xs text-slate-300 select-none cursor-pointer">
            <input
              type="checkbox"
              checked={remember}
              onChange={(e) => setRemember(e.target.checked)}
              className="accent-amber-400 rounded"
            />
            Keep me signed in
          </label>

          <button
            type="submit"
            disabled={submitting}
            className="w-full h-10 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-semibold text-sm inline-flex items-center justify-center gap-2 disabled:opacity-60 transition-colors"
          >
            {submitting && <Loader2 className="w-4 h-4 animate-spin" />}
            Sign In
          </button>
        </form>
      </div>
    </div>
  );
}
