import {
  BookmarkPlus,
  Check,
  ExternalLink,
  Film,
  Globe,
  Loader2,
  Search,
  Star,
  Tv,
} from "lucide-react";
import { useState } from "react";
import { apiGet, apiPost } from "../api";
import { GhoLibEmoji } from "../components/GhoLibMascot";

interface MultiHit {
  tmdb_id: number;
  media_type: "movie" | "tv";
  title: string;
  release_date: string;
  year: string;
  overview: string;
  poster_url: string;
  poster_proxy_url: string;
  tmdb_rating: number | null;
}

interface CountryAvailability {
  code: string;
  name: string;
  flag: string;
  link: string;
  providers: string[];
  has_netflix: boolean;
}

interface AvailabilityResult {
  ok: boolean;
  media_type: "movie" | "tv";
  tmdb_id: number;
  title: string;
  home_region: string;
  home_region_name: string;
  netflix_in_home: boolean;
  home_providers: string[];
  netflix_non_home_countries: CountryAvailability[];
  netflix_total_countries: number;
  all_countries: CountryAvailability[];
  external_trackers: { name: string; url: string }[];
}

const HOME_REGIONS = [
  { code: "US", label: "🇺🇸 United States" },
  { code: "GB", label: "🇬🇧 United Kingdom" },
  { code: "CA", label: "🇨🇦 Canada" },
  { code: "DE", label: "🇩🇪 Germany" },
  { code: "FR", label: "🇫🇷 France" },
  { code: "JP", label: "🇯🇵 Japan" },
  { code: "KR", label: "🇰🇷 South Korea" },
  { code: "AU", label: "🇦🇺 Australia" },
];

export function StreamingPage({ onUpdated }: { onUpdated?: () => void }) {
  const [query, setQuery] = useState("");
  const [homeRegion, setHomeRegion] = useState("US");
  const [searching, setSearching] = useState(false);
  const [results, setResults] = useState<MultiHit[]>([]);
  const [selected, setSelected] = useState<MultiHit | null>(null);
  const [availability, setAvailability] = useState<AvailabilityResult | null>(null);
  const [loadingAvail, setLoadingAvail] = useState(false);
  const [viewMode, setViewMode] = useState<"netflix_non_home" | "all">("netflix_non_home");
  const [error, setError] = useState("");
  const [wishlistAdded, setWishlistAdded] = useState<Record<string, boolean>>({});
  const [failedImgs, setFailedImgs] = useState<Record<string, boolean>>({});

  const loadAvailability = async (hit: MultiHit, region = homeRegion) => {
    setSelected(hit);
    setLoadingAvail(true);
    setError("");
    try {
      const res = await apiGet<AvailabilityResult>(
        `/api/v2/streaming/availability/${hit.media_type}/${hit.tmdb_id}?region=${encodeURIComponent(
          region
        )}&title=${encodeURIComponent(hit.title)}`
      );
      setAvailability(res);
      setViewMode("netflix_non_home");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not fetch global streaming availability");
      setAvailability(null);
    } finally {
      setLoadingAvail(false);
    }
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    setError("");
    setAvailability(null);
    setSelected(null);
    try {
      const res = await apiGet<{ results: MultiHit[]; error?: string }>(
        `/api/v2/streaming/search?q=${encodeURIComponent(query.trim())}`
      );
      if (res.error) setError(res.error);
      const list = res.results || [];
      setResults(list);
      if (list.length > 0) {
        loadAvailability(list[0], homeRegion);
      } else if (!res.error) {
        setError("No movies or TV shows matched your search.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setSearching(false);
    }
  };

  const handleRegionChange = (nextRegion: string) => {
    setHomeRegion(nextRegion);
    if (selected) {
      loadAvailability(selected, nextRegion);
    }
  };

  const handleAddToWishlist = async (hit: MultiHit) => {
    const key = `${hit.media_type}-${hit.tmdb_id}`;
    await apiPost("/api/v2/wishlist", {
      content_type: "movie",
      tmdb_id: hit.media_type === "movie" ? hit.tmdb_id : undefined,
      title: hit.title,
      release_date: hit.release_date,
      overview: hit.overview,
      cover_url: hit.poster_url,
      metadata_provider: "tmdb",
      metadata_id: String(hit.tmdb_id),
      note: hit.media_type === "tv" ? "TV Show (from Streaming Explorer)" : "",
    });
    setWishlistAdded((prev) => ({ ...prev, [key]: true }));
    onUpdated?.();
  };

  return (
    <div className="space-y-5 max-w-6xl">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2">
            <Globe className="w-5 h-5 text-rose-400" /> Global Streaming Explorer
            <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-rose-500/20 text-rose-300 border border-rose-500/35">
              Netflix Global POC
            </span>
          </h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Search any movie or TV show to check if it&apos;s streaming on Netflix in regions outside your home country
            (powered by TMDB / JustWatch + quick links to uNoGS, Flixtrackr &amp; AroundTheStream).
          </p>
        </div>
      </div>

      {/* Search Form */}
      <form
        onSubmit={handleSearch}
        className="rounded-2xl bg-[#162133]/90 border border-slate-700/60 p-4 flex flex-wrap items-center gap-2.5 text-xs"
      >
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search any movie or TV show (e.g. Spirited Away, The Office, Inception, Parasite)..."
            className="w-full h-10 pl-9 pr-3 rounded-lg bg-[#0f1726] border border-slate-700 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-rose-400/70"
          />
        </div>

        <select
          value={homeRegion}
          onChange={(e) => handleRegionChange(e.target.value)}
          title="Your home region"
          className="h-10 px-3 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-slate-200"
        >
          {HOME_REGIONS.map((r) => (
            <option key={r.code} value={r.code}>
              Home: {r.label}
            </option>
          ))}
        </select>

        <button
          type="submit"
          disabled={searching}
          className="inline-flex items-center justify-center gap-1.5 h-10 px-5 rounded-lg bg-rose-500 hover:bg-rose-400 text-white font-semibold text-xs leading-none whitespace-nowrap disabled:opacity-60"
        >
          {searching ? <Loader2 className="w-4 h-4 animate-spin" /> : <Globe className="w-4 h-4" />}
          Check Worldwide
        </button>
      </form>

      {error && (
        <div className="rounded-xl bg-rose-500/15 border border-rose-500/40 px-4 py-3 text-xs text-rose-200">
          {error}
        </div>
      )}

      {/* Initial Empty State */}
      {results.length === 0 && !searching && !error && (
        <div className="rounded-2xl bg-[#162133]/80 border border-slate-700/60 p-8 text-center space-y-3">
          <GhoLibEmoji name="search" className="w-20 h-20 mx-auto" />
          <div className="text-sm font-semibold text-white">Find where any Movie or TV Show streams on Netflix</div>
          <p className="text-xs text-slate-400 max-w-lg mx-auto leading-relaxed">
            Type a title above to scan 60+ Netflix countries worldwide and instantly see every non-{homeRegion} region
            carrying it, with direct links to <strong>uNoGS</strong>, <strong>Flixtrackr</strong>,{" "}
            <strong>AroundTheStream</strong>, and <strong>JustWatch</strong>.
          </p>
        </div>
      )}

      {/* Two-Column Results + Global Availability */}
      {results.length > 0 && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* Left: Matching Titles */}
          <div className="lg:col-span-4 rounded-2xl bg-[#162133]/90 border border-slate-700/60 overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-700/60 text-xs font-bold text-slate-300 uppercase tracking-wider">
              Matches ({results.length})
            </div>
            <div className="divide-y divide-slate-800/80 max-h-[620px] overflow-y-auto">
              {results.map((hit) => {
                const key = `${hit.media_type}-${hit.tmdb_id}`;
                const isActive = selected?.tmdb_id === hit.tmdb_id && selected?.media_type === hit.media_type;
                return (
                  <button
                    key={key}
                    type="button"
                    onClick={() => loadAvailability(hit, homeRegion)}
                    className={`w-full text-left p-3 flex items-center gap-3 transition-colors ${
                      isActive ? "bg-rose-500/15 border-l-2 border-rose-400" : "hover:bg-slate-800/50"
                    }`}
                  >
                    <div className="w-11 h-16 shrink-0 rounded-md bg-[#0f1726] border border-slate-700/70 overflow-hidden flex items-center justify-center">
                      {hit.poster_proxy_url && !failedImgs[key] ? (
                        <img
                          src={hit.poster_proxy_url}
                          alt={hit.title}
                          className="w-full h-full object-cover"
                          onError={() => setFailedImgs((p) => ({ ...p, [key]: true }))}
                        />
                      ) : hit.media_type === "tv" ? (
                        <Tv className="w-4 h-4 text-sky-300" />
                      ) : (
                        <Film className="w-4 h-4 text-teal-300" />
                      )}
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="text-xs font-semibold text-white truncate">{hit.title}</div>
                      <div className="flex items-center gap-1.5 mt-1 text-[11px] text-slate-400">
                        <span
                          className={`px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase ${
                            hit.media_type === "tv"
                              ? "bg-sky-500/20 text-sky-300"
                              : "bg-teal-500/20 text-teal-300"
                          }`}
                        >
                          {hit.media_type === "tv" ? "TV" : "Movie"}
                        </span>
                        {hit.year && <span>{hit.year}</span>}
                        {hit.tmdb_rating ? (
                          <span className="inline-flex items-center gap-0.5 text-amber-300">
                            <Star className="w-3 h-3 fill-amber-300" /> {(hit.tmdb_rating / 2).toFixed(1)}
                          </span>
                        ) : null}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Right: Global Netflix Availability Panel */}
          <div className="lg:col-span-8 rounded-2xl bg-[#162133]/90 border border-slate-700/60 p-5 space-y-5">
            {loadingAvail ? (
              <div className="py-16 flex flex-col items-center justify-center gap-2 text-xs text-slate-400">
                <Loader2 className="w-6 h-6 animate-spin text-rose-400" />
                Scanning global Netflix regions...
              </div>
            ) : selected && availability ? (
              <>
                {/* Selected Title Header */}
                <div className="flex flex-col sm:flex-row gap-4 items-start justify-between">
                  <div className="flex gap-3.5 min-w-0">
                    <div className="w-16 h-24 shrink-0 rounded-lg bg-[#0f1726] border border-slate-700 overflow-hidden flex items-center justify-center">
                      {selected.poster_proxy_url ? (
                        <img src={selected.poster_proxy_url} alt={selected.title} className="w-full h-full object-cover" />
                      ) : (
                        <Film className="w-6 h-6 text-slate-500" />
                      )}
                    </div>
                    <div className="min-w-0 space-y-1">
                      <h2 className="text-lg font-bold text-white leading-tight">{selected.title}</h2>
                      <div className="text-xs text-slate-400">
                        {selected.media_type === "tv" ? "TV Series" : "Movie"}
                        {selected.year ? ` · ${selected.year}` : ""}
                      </div>
                      {selected.overview && (
                        <p className="text-xs text-slate-300 line-clamp-2 leading-relaxed">{selected.overview}</p>
                      )}
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={wishlistAdded[`${selected.media_type}-${selected.tmdb_id}`]}
                    onClick={() => handleAddToWishlist(selected)}
                    className="inline-flex items-center gap-1.5 h-8 px-3 rounded-lg bg-amber-400/15 hover:bg-amber-400/25 text-amber-200 text-xs font-medium border border-amber-400/35 shrink-0 disabled:opacity-70"
                  >
                    {wishlistAdded[`${selected.media_type}-${selected.tmdb_id}`] ? (
                      <>
                        <Check className="w-3.5 h-3.5 text-emerald-300" /> In Wishlist
                      </>
                    ) : (
                      <>
                        <BookmarkPlus className="w-3.5 h-3.5" /> Wishlist
                      </>
                    )}
                  </button>
                </div>

                {/* Big Verdict Banner */}
                {!availability.netflix_in_home && availability.netflix_non_home_countries.length > 0 ? (
                  <div className="rounded-xl bg-emerald-500/15 border border-emerald-400/40 p-4 space-y-1">
                    <div className="text-sm font-bold text-emerald-200">
                      Not on {availability.home_region} Netflix — Available on Netflix in{" "}
                      {availability.netflix_non_home_countries.length} other{" "}
                      {availability.netflix_non_home_countries.length === 1 ? "country" : "countries"}!
                    </div>
                    {availability.home_providers.length > 0 && (
                      <div className="text-xs text-slate-300">
                        Streaming in {availability.home_region} on: {availability.home_providers.join(", ")}
                      </div>
                    )}
                  </div>
                ) : availability.netflix_in_home ? (
                  <div className="rounded-xl bg-sky-500/15 border border-sky-400/40 p-4 space-y-1">
                    <div className="text-sm font-bold text-sky-200">
                      Available on {availability.home_region} Netflix
                      {availability.netflix_non_home_countries.length > 0
                        ? ` (plus ${availability.netflix_non_home_countries.length} other countries)`
                        : ""}
                    </div>
                    <div className="text-xs text-slate-300">
                      {availability.home_region} subscription providers: {availability.home_providers.join(", ")}
                    </div>
                  </div>
                ) : (
                  <div className="rounded-xl bg-slate-800/70 border border-slate-700 p-4 space-y-1">
                    <div className="text-sm font-bold text-slate-200">
                      Not currently listed on Netflix in any tracked region
                    </div>
                    {availability.home_providers.length > 0 ? (
                      <div className="text-xs text-slate-300">
                        Streaming in {availability.home_region} on: {availability.home_providers.join(", ")}
                      </div>
                    ) : (
                      <div className="text-xs text-slate-400">
                        Check the external global trackers below or switch to &ldquo;All Global Streaming&rdquo; to see
                        other services worldwide.
                      </div>
                    )}
                  </div>
                )}

                {/* View Mode Tabs */}
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="inline-flex rounded-lg bg-[#0f1726] border border-slate-700/70 p-0.5 text-xs">
                    <button
                      type="button"
                      onClick={() => setViewMode("netflix_non_home")}
                      className={`h-7 px-3 rounded-md font-medium transition-colors ${
                        viewMode === "netflix_non_home"
                          ? "bg-rose-500 text-white font-semibold"
                          : "text-slate-400 hover:text-white"
                      }`}
                    >
                      Netflix Outside {availability.home_region} ({availability.netflix_non_home_countries.length})
                    </button>
                    <button
                      type="button"
                      onClick={() => setViewMode("all")}
                      className={`h-7 px-3 rounded-md font-medium transition-colors ${
                        viewMode === "all"
                          ? "bg-slate-700 text-white font-semibold"
                          : "text-slate-400 hover:text-white"
                      }`}
                    >
                      All Global Streaming ({availability.all_countries.length})
                    </button>
                  </div>
                </div>

                {/* Countries Grid */}
                {viewMode === "netflix_non_home" ? (
                  availability.netflix_non_home_countries.length > 0 ? (
                    <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-2">
                      {availability.netflix_non_home_countries.map((c) => (
                        <a
                          key={c.code}
                          href={c.link || `https://www.justwatch.com/${c.code.toLowerCase()}/search?q=${encodeURIComponent(selected.title)}`}
                          target="_blank"
                          rel="noreferrer"
                          className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-[#0f1726]/85 hover:bg-slate-800 border border-slate-700/70 hover:border-rose-400/50 transition-colors"
                        >
                          <span className="text-xs font-medium text-slate-100 truncate">
                            {c.flag} {c.name}
                          </span>
                          <ExternalLink className="w-3 h-3 text-slate-500 shrink-0" />
                        </a>
                      ))}
                    </div>
                  ) : (
                    <div className="text-xs text-slate-400 py-2">
                      No non-{availability.home_region} Netflix regions reported by TMDB/JustWatch for this title.
                    </div>
                  )
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-72 overflow-y-auto pr-1">
                    {availability.all_countries.map((c) => (
                      <a
                        key={c.code}
                        href={c.link || "#"}
                        target="_blank"
                        rel="noreferrer"
                        className="p-2.5 rounded-lg bg-[#0f1726]/85 hover:bg-slate-800 border border-slate-700/70 space-y-1"
                      >
                        <div className="flex items-center justify-between text-xs font-semibold text-white">
                          <span>
                            {c.flag} {c.name}
                          </span>
                          {c.has_netflix && (
                            <span className="px-1.5 py-0.5 rounded text-[10px] bg-rose-500/20 text-rose-300 border border-rose-500/35">
                              Netflix
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-400 truncate">{c.providers.join(", ")}</div>
                      </a>
                    ))}
                  </div>
                )}

                {/* External Global Netflix Trackers */}
                <div className="pt-3 border-t border-slate-700/60 space-y-2">
                  <div className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
                    Verify &amp; Filter Subtitles / Audio on Global Netflix Databases
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {availability.external_trackers.map((t) => (
                      <a
                        key={t.name}
                        href={t.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1.5 h-8 px-3 rounded-lg bg-[#0f1726] hover:bg-slate-800 text-xs font-medium text-slate-200 border border-slate-700/80 hover:border-rose-400/50"
                      >
                        <ExternalLink className="w-3.5 h-3.5 text-rose-400" /> {t.name}
                      </a>
                    ))}
                  </div>
                </div>
              </>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}
