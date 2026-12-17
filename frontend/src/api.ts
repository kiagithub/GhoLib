export interface UserInfo {
  id: number | null;
  name: string;
  kindle_mail?: string;
  email_configured?: boolean;
  is_admin: boolean;
  can_edit: boolean;
  can_delete: boolean;
  can_upload: boolean;
  can_download: boolean;
}

export interface LibraryCounts {
  books: number;
  calibre_books: number;
  personal_books: number;
  movies: number;
  shows?: number;
  wishlist_total?: number;
  wishlist_open: number;
  highlights?: number;
}

export interface TvShowItem {
  id: number;
  title: string;
  tagline?: string;
  overview: string;
  first_air_date: string;
  release_year: string;
  seasons: number | null;
  episodes: number | null;
  creator: string;
  cast_members?: string;
  genres: string;
  tmdb_id: number | null;
  tmdb_rating: number | null;
  personal_rating: number | null;
  rating: number | null;
  streaming_service: string;
  status: "unwatched" | "watching" | "watched";
  current_season?: number | null;
  current_episode?: number | null;
  episode_progress?: string;
  poster_url: string;
  poster_proxy_url: string;
  backdrop_url?: string;
  backdrop_proxy_url?: string;
  trailer_url?: string;
  notes: string;
  added_at: string;
}

export interface BookHighlight {
  id: number;
  book_title: string;
  book_author: string;
  calibre_book_id: number | null;
  external_book_id: number | null;
  kind: "highlight" | "note" | "bookmark";
  location: string;
  highlighted_at: string;
  content: string;
  note: string;
  source: string;
  created_at: string;
}

export interface CompanionLink {
  label: string;
  url: string;
}

export interface MeResponse {
  user: UserInfo;
  csrf_token: string;
  counts: LibraryCounts;
  companion_links?: CompanionLink[];
}

export interface BookCard {
  id: number;
  source: "calibre" | "personal";
  media_type: string;
  title: string;
  authors: string[];
  formats: string[];
  rating: number | null;
  ratings_count?: number | null;
  rating_source?: string;
  page_count?: number | null;
  has_cover: boolean;
  cover_url: string | null;
  on_kindle: boolean;
  word_wise?: boolean;
  x_ray?: boolean;
  status?: string;
  progress_pct?: number;
  location?: string;
  edition_count?: number;
  added_at: string;
}

export interface MovieCard {
  id: number;
  title: string;
  tagline?: string;
  overview?: string;
  release_year: string;
  release_date: string;
  director: string;
  media_format: string;
  all_formats?: string[];
  edition_count?: number;
  location: string;
  rating: number | null;
  runtime: number | null;
  has_poster: boolean;
  poster_url: string | null;
  backdrop_url?: string | null;
  status?: string;
  progress_pct?: number;
  added_at: string;
}

export interface KindleJob {
  id: string;
  kind: "import" | "send" | "worddumb";
  title: string;
  status: "queued" | "running" | "done" | "error";
  message: string;
  result: {
    book_id?: number;
    title?: string;
    format?: string;
    mode?: string;
  } | null;
  error: string | null;
  created_at: number;
  finished_at: number | null;
}

export interface KindleBookItem {
  path: string;
  lpath: string;
  title: string;
  clean_title: string;
  authors: string[];
  format: string;
  size: number;
  size_display: string;
  in_library: boolean;
  library_source: "calibre" | "personal" | null;
  library_book_id: number | null;
  is_kfx: boolean;
}

export interface KindleOverview {
  bridge_configured: boolean;
  bridge_url?: string;
  health: {
    reachable: boolean;
    ok: boolean;
    driver: string | null;
    calibre_version: string | null;
    warning: string | null;
    error: string | null;
  };
  connected: boolean;
  device: {
    name: string;
    model: string;
    transport: string;
    supported_formats: string[];
  } | null;
  storage: {
    total: string;
    free: string;
    used: string;
    used_pct: number;
  } | null;
  device_books: KindleBookItem[];
  library_books: BookCard[];
  send_formats: string[];
  import_formats: string[];
  jobs: KindleJob[];
}

let cachedCsrf = "";

export function setCsrfToken(token: string) {
  cachedCsrf = token;
}

async function refreshCsrfToken(): Promise<string> {
  try {
    const resp = await fetch("/api/v2/auth/csrf", {
      credentials: "same-origin",
      headers: { Accept: "application/json" },
    });
    if (resp.ok) {
      const data = (await resp.json().catch(() => ({}))) as { csrf_token?: string };
      if (data.csrf_token) {
        cachedCsrf = data.csrf_token;
        return cachedCsrf;
      }
    }
  } catch {
    // ignore
  }
  return cachedCsrf;
}

async function mutateJson<T>(
  method: "POST" | "PUT" | "DELETE",
  url: string,
  body?: Record<string, unknown>,
  allowRetry = true
): Promise<T> {
  if (!cachedCsrf) {
    await refreshCsrfToken();
  }
  const headers: Record<string, string> = {
    Accept: "application/json",
    "X-CSRFToken": cachedCsrf,
  };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  const resp = await fetch(url, {
    method,
    credentials: "same-origin",
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  if (resp.status === 401 || (resp.redirected && resp.url.includes("/login"))) {
    if (!window.location.pathname.endsWith("/login")) {
      window.location.href = "/app/login";
    }
    throw new Error("Authentication required");
  }

  const text = await resp.text();
  if (resp.status === 400 && allowRetry && /csrf/i.test(text)) {
    await refreshCsrfToken();
    return mutateJson<T>(method, url, body, false);
  }

  let data: Record<string, unknown> = {};
  try {
    data = text ? (JSON.parse(text) as Record<string, unknown>) : {};
  } catch {
    data = {};
  }
  if (!resp.ok) {
    throw new Error(typeof data.error === "string" ? data.error : `HTTP ${resp.status}`);
  }
  return data as T;
}

export async function apiGet<T>(url: string): Promise<T> {
  const resp = await fetch(url, {
    credentials: "same-origin",
    headers: { Accept: "application/json" },
  });
  if (resp.status === 401 || (resp.redirected && resp.url.includes("/login"))) {
    if (!window.location.pathname.endsWith("/login")) {
      window.location.href = "/app/login";
    }
    throw new Error("Authentication required");
  }
  if (!resp.ok) {
    throw new Error(`HTTP ${resp.status}`);
  }
  return resp.json() as Promise<T>;
}

export async function apiPost<T>(url: string, body: Record<string, unknown> = {}): Promise<T> {
  return mutateJson<T>("POST", url, body);
}

export async function apiPut<T>(url: string, body: Record<string, unknown> = {}): Promise<T> {
  return mutateJson<T>("PUT", url, body);
}

export async function apiDelete<T>(url: string): Promise<T> {
  return mutateJson<T>("DELETE", url);
}

export async function apiDownloadPost(
  url: string,
  body: Record<string, unknown>,
  fallbackFilename: string
): Promise<string> {
  if (!cachedCsrf) {
    await refreshCsrfToken();
  }
  const resp = await fetch(url, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": cachedCsrf,
    },
    body: JSON.stringify(body),
  });
  if (!resp.ok) {
    throw new Error(`Backup export failed (${resp.status})`);
  }
  const disp = resp.headers.get("Content-Disposition") || "";
  const match = disp.match(/filename="?([^"]+)"?/i);
  const filename = match?.[1] || fallbackFilename;
  const blob = await resp.blob();
  const objUrl = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = objUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(objUrl);
  return filename;
}

export async function apiUploadFiles<T>(url: string, files: File[], allowRetry = true): Promise<T> {
  if (!cachedCsrf) {
    await refreshCsrfToken();
  }
  const form = new FormData();
  for (const f of files) {
    form.append("files", f);
  }
  const resp = await fetch(url, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      "X-CSRFToken": cachedCsrf,
    },
    body: form,
  });
  if (resp.status === 400 && allowRetry) {
    await refreshCsrfToken();
    return apiUploadFiles<T>(url, files, false);
  }
  const data = (await resp.json().catch(() => ({}))) as { error?: string } & T;
  if (!resp.ok) {
    throw new Error(data.error || `Upload failed (${resp.status})`);
  }
  return data;
}
