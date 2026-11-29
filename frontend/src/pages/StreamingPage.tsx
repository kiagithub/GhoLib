import {
  BookmarkPlus,
  Check,
  ExternalLink,
  Film,
  Filter,
  Globe,
  Loader2,
  RotateCcw,
  Search,
  Star,
  Tv,
} from "lucide-react";
import { useMemo, useState } from "react";
import { apiGet, apiPost } from "../api";
import { GhoLibEmoji } from "../components/GhoLibMascot";

type ServiceId = "netflix" | "hbo" | "prime";
type ServiceFilter = "all" | ServiceId;
type RegionScope = "outside_home" | "all" | "home_only";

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
  services: ServiceId[];
  has_netflix: boolean;
  has_hbo: boolean;
  has_prime: boolean;
}

interface ServiceSummary {
  id: ServiceId;
  label: string;
  in_home: boolean;
  non_home_countries: CountryAvailability[];
  all_countries: CountryAvailability[];
  total_countries: number;
}

interface AvailabilityResult {
  ok: boolean;
  media_type: "movie" | "tv";
  tmdb_id: number;
  title: string;
  home_region: string;
  home_region_name: string;
  home_providers: string[];
  services: Record<ServiceId, ServiceSummary>;
  netflix_in_home: boolean;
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

const SERVICE_META: {
  id: ServiceId;
  label: string;
  shortLabel: string;
  badgeClass: string;
  pillActiveClass: string;
  cardBorderActive: string;
  cardBgActive: string;
  dotClass: string;
}[] = [
  {
    id: "netflix",
    label: "Netflix",
    shortLabel: "Netflix",
    badgeClass: "bg-rose-500/20 text-rose-300 border border-rose-500/40",
    pillActiveClass: "bg-rose-500 text-white border-rose-400",
    cardBorderActive: "border-rose-400/70 ring-1 ring-rose-400/35",
    cardBgActive: "bg-rose-500/12",
    dotClass: "bg-rose-400",
  },
  {
    id: "hbo",
    label: "HBO / Max",
    shortLabel: "HBO / Max",
    badgeClass: "bg-violet-500/20 text-violet-300 border border-violet-500/40",
    pillActiveClass: "bg-violet-500 text-white border-violet-400",
    cardBorderActive: "border-violet-400/70 ring-1 ring-violet-400/35",
    cardBgActive: "bg-violet-500/12",
    dotClass: "bg-violet-400",
  },
  {
    id: "prime",
    label: "Amazon Prime",
    shortLabel: "Prime",
    badgeClass: "bg-sky-500/20 text-sky-300 border border-sky-500/40",
    pillActiveClass: "bg-sky-500 text-white border-sky-400",
    cardBorderActive: "border-sky-400/70 ring-1 ring-sky-400/35",
    cardBgActive: "bg-sky-500/12",
    dotClass: "bg-sky-400",
  },
];

function countryMatchesService(c: CountryAvailability, svc: ServiceFilter): boolean {
  if (svc === "all") return true;
  if (Array.isArray(c.services) && c.services.includes(svc)) return true;
  if (svc === "netflix") return Boolean(c.has_netflix);
  if (svc === "hbo") return Boolean(c.has_hbo);
  if (svc === "prime") return Boolean(c.has_prime);
  return false;
}

export function StreamingPage({ onUpdated }: { onUpdated?: () => void }) {
  const [query, setQuery] = useState("");
  const [homeRegion, setHomeRegion] = useState("US");
  const [searching, setSearching] = useState(false);
  const [results, setResults] = useState<MultiHit[]>([]);
  const [fuzzyMatched, setFuzzyMatched] = useState(false);
  const [selected, setSelected] = useState<MultiHit | null>(null);
  const [availability, setAvailability] = useState<AvailabilityResult | null>(null);
  const [loadingAvail, setLoadingAvail] = useState(false);

  // Interactive filters
  const [serviceFilter, setServiceFilter] = useState<ServiceFilter>("all");
  const [regionScope, setRegionScope] = useState<RegionScope>("outside_home");
  const [countryFilter, setCountryFilter] = useState<string>("ALL");

  const [error, setError] = useState("");
  const [wishlistAdded, setWishlistAdded] = useState<Record<string, boolean>>({});
  const [failedImgs, setFailedImgs] = useState<Record<string, boolean>>({});

  const loadAvailability = async (hit: MultiHit, region = homeRegion) => {
    setSelected(hit);
    setLoadingAvail(true);
    setError("");
    setCountryFilter("ALL");
    try {
      const res = await apiGet<AvailabilityResult>(
        `/api/v2/streaming/availability/${hit.media_type}/${hit.tmdb_id}?region=${encodeURIComponent(
          region
        )}&title=${encodeURIComponent(hit.title)}`
      );
      setAvailability(res);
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
    setFuzzyMatched(false);
    try {
      const res = await apiGet<{ results: MultiHit[]; fuzzy?: boolean; error?: string }>(
        `/api/v2/streaming/search?q=${encodeURIComponent(query.trim())}`
      );
      if (res.error) setError(res.error);
      const list = res.results || [];
      setResults(list);
      setFuzzyMatched(Boolean(res.fuzzy));
      if (list.length > 0) {
        loadAvailability(list[0], homeRegion);
      } else if (!res.error) {
        setError("No movies or TV shows matched your search, even with fuzzy matching. Try a shorter keyword.");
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

  // Countries matching the current regionScope (used to compute per-service pill counts & country dropdown)
  const scopeCountries = useMemo(() => {
    if (!availability) return [];
    const home = availability.home_region;
    return availability.all_countries.filter((c) => {
      if (regionScope === "outside_home") return c.code !== home;
      if (regionScope === "home_only") return c.code === home;
      return true;
    });
  }, [availability, regionScope]);

  // Available countries for the region dropdown (filtered by current serviceFilter + regionScope)
  const dropdownCountries = useMemo(() => {
    return scopeCountries
      .filter((c) => countryMatchesService(c, serviceFilter))
      .slice()
      .sort((a, b) => a.name.localeCompare(b.name));
  }, [scopeCountries, serviceFilter]);

  // Final filtered country cards
  const filteredCountries = useMemo(() => {
    return scopeCountries.filter((c) => {
      if (!countryMatchesService(c, serviceFilter)) return false;
      if (countryFilter !== "ALL" && c.code !== countryFilter) return false;
      return true;
    });
  }, [scopeCountries, serviceFilter, countryFilter]);

  const serviceCountsInScope = useMemo(() => {
    return {
      all: scopeCountries.length,
      netflix: scopeCountries.filter((c) => countryMatchesService(c, "netflix")).length,
      hbo: scopeCountries.filter((c) => countryMatchesService(c, "hbo")).length,
      prime: scopeCountries.filter((c) => countryMatchesService(c, "prime")).length,
    };
  }, [scopeCountries]);

  const hasActiveFilters = serviceFilter !== "all" || regionScope !== "outside_home" || countryFilter !== "ALL";

  const resetFilters = () => {
    setServiceFilter("all");
    setRegionScope("outside_home");
    setCountryFilter("ALL");
  };

  const toggleServiceCard = (sid: ServiceId) => {
    setServiceFilter((prev) => (prev === sid ? "all" : sid));
    setCountryFilter("ALL");
  };

  return (
    <div className="space-y-5 max-w-6xl">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-white flex flex-wrap items-center gap-2">
            <Globe className="w-5 h-5 text-teal-400" /> Global Streaming Explorer
            <span className="inline-flex items-center gap-1.5 ml-1">
              <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-rose-500/20 text-rose-300 border border-rose-500/35">
                Netflix
              </span>
              <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-violet-500/20 text-violet-300 border border-violet-500/35">
                HBO / Max
              </span>
              <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-sky-500/20 text-sky-300 border border-sky-500/35">
                Amazon Prime
              </span>
            </span>
          </h1>
          <p className="text-xs text-slate-400 mt-1">
            Search any movie or TV show to check worldwide streaming availability across Netflix, HBO / Max, Amazon
            Prime, and all global regions — filter by streaming app and country.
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
            placeholder="Search any movie or TV show (e.g. Spirited Away, The Last of Us, Dune, The Boys)..."
            className="w-full h-10 pl-9 pr-3 rounded-lg bg-[#0f1726] border border-slate-700 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-teal-400/70"
          />
        </div>

        <select
          value={homeRegion}
          onChange={(e) => handleRegionChange(e.target.value)}
          title="Your home region"
          className="h-10 px-3 rounded-lg bg-[#0f1726] border border-slate-700 text-xs text-slate-200 focus:outline-none focus:border-teal-400/70"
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
          className="inline-flex items-center justify-center gap-1.5 h-10 px-5 rounded-lg bg-teal-500 hover:bg-teal-400 text-slate-950 font-semibold text-xs leading-none whitespace-nowrap disabled:opacity-60 transition-colors"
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
          <div className="text-sm font-semibold text-white">
            Explore global streaming across Netflix, HBO / Max &amp; Amazon Prime
          </div>
          <p className="text-xs text-slate-400 max-w-lg mx-auto leading-relaxed">
            Type any movie or TV show above to scan 60+ countries worldwide, compare availability inside vs. outside{" "}
            <strong className="text-slate-200">{homeRegion}</strong>, and filter by streaming app or country.
          </p>
        </div>
      )}

      {/* Two-Column Results + Global Availability */}
      {results.length > 0 && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* Left: Matching Titles */}
          <div className="lg:col-span-4 rounded-2xl bg-[#162133]/90 border border-slate-700/60 overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-700/60 flex items-center justify-between gap-2">
              <span className="text-xs font-bold text-slate-300 uppercase tracking-wider">
                Matches ({results.length})
              </span>
              {fuzzyMatched && (
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/35">
                  Fuzzy Match
                </span>
              )}
            </div>
            <div className="divide-y divide-slate-800/80 max-h-[680px] overflow-y-auto">
              {results.map((hit) => {
                const key = `${hit.media_type}-${hit.tmdb_id}`;
                const isActive = selected?.tmdb_id === hit.tmdb_id && selected?.media_type === hit.media_type;
                return (
                  <button
                    key={key}
                    type="button"
                    onClick={() => loadAvailability(hit, homeRegion)}
                    className={`w-full text-left p-3 flex items-center gap-3 transition-colors ${
                      isActive ? "bg-teal-500/15 border-l-2 border-teal-400" : "hover:bg-slate-800/50"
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

          {/* Right: Multi-Service Global Availability Panel */}
          <div className="lg:col-span-8 rounded-2xl bg-[#162133]/90 border border-slate-700/60 p-5 space-y-5">
            {loadingAvail ? (
              <div className="py-16 flex flex-col items-center justify-center gap-2 text-xs text-slate-400">
                <Loader2 className="w-6 h-6 animate-spin text-teal-400" />
                Scanning Netflix, HBO / Max, Amazon Prime &amp; global regions...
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
                        {availability.home_providers.length > 0 && (
                          <span className="text-slate-300">
                            {" "}
                            · In {availability.home_region}: {availability.home_providers.slice(0, 3).join(", ")}
                            {availability.home_providers.length > 3 ? ` +${availability.home_providers.length - 3}` : ""}
                          </span>
                        )}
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

                {/* 3 Clickable Service Summary Cards */}
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                  {SERVICE_META.map((meta) => {
                    const summary = availability.services?.[meta.id];
                    const inHome = summary?.in_home ?? false;
                    const outsideCount = summary?.non_home_countries?.length ?? 0;
                    const totalCount = summary?.total_countries ?? 0;
                    const isSelected = serviceFilter === meta.id;

                    return (
                      <button
                        key={meta.id}
                        type="button"
                        onClick={() => toggleServiceCard(meta.id)}
                        className={`text-left rounded-xl p-3.5 border transition-all ${
                          isSelected
                            ? `${meta.cardBgActive} ${meta.cardBorderActive}`
                            : "bg-[#0f1726]/85 border-slate-700/70 hover:border-slate-500/80 hover:bg-[#0f1726]"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="inline-flex items-center gap-1.5 text-xs font-bold text-white">
                            <span className={`w-2 h-2 rounded-full ${meta.dotClass}`} />
                            {meta.label}
                          </span>
                          {inHome ? (
                            <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 border border-emerald-500/35">
                              In {availability.home_region}
                            </span>
                          ) : outsideCount > 0 ? (
                            <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/35">
                              Abroad Only
                            </span>
                          ) : (
                            <span className="text-[10px] font-medium px-1.5 py-0.5 rounded bg-slate-800 text-slate-400">
                              Unavailable
                            </span>
                          )}
                        </div>
                        <div className="mt-2 flex items-baseline justify-between text-[11px]">
                          <span className="text-slate-300">
                            {outsideCount > 0 ? (
                              <>
                                <strong className="text-white">{outsideCount}</strong> outside {availability.home_region}
                              </>
                            ) : inHome ? (
                              <span>Only in {availability.home_region}</span>
                            ) : (
                              <span className="text-slate-500">0 regions tracked</span>
                            )}
                          </span>
                          <span className="text-[10px] text-slate-500">{totalCount} total</span>
                        </div>
                      </button>
                    );
                  })}
                </div>

                {/* Interactive Filter Controls: App + Region Scope + Country */}
                <div className="rounded-xl bg-[#0f1726]/75 border border-slate-700/60 p-3 space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    {/* Streaming App Filter Pills */}
                    <div className="flex flex-wrap items-center gap-1.5 text-xs">
                      <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-400 mr-1">
                        <Filter className="w-3.5 h-3.5" /> App:
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          setServiceFilter("all");
                          setCountryFilter("ALL");
                        }}
                        className={`h-7 px-2.5 rounded-lg border text-xs font-medium transition-colors ${
                          serviceFilter === "all"
                            ? "bg-teal-500 text-slate-950 border-teal-400 font-semibold"
                            : "bg-[#162133] text-slate-300 border-slate-700 hover:text-white"
                        }`}
                      >
                        All ({serviceCountsInScope.all})
                      </button>
                      {SERVICE_META.map((meta) => (
                        <button
                          key={meta.id}
                          type="button"
                          onClick={() => {
                            setServiceFilter(meta.id);
                            setCountryFilter("ALL");
                          }}
                          className={`h-7 px-2.5 rounded-lg border text-xs font-medium transition-colors ${
                            serviceFilter === meta.id
                              ? `${meta.pillActiveClass} font-semibold`
                              : "bg-[#162133] text-slate-300 border-slate-700 hover:text-white"
                          }`}
                        >
                          {meta.label} ({serviceCountsInScope[meta.id]})
                        </button>
                      ))}
                    </div>

                    {hasActiveFilters && (
                      <button
                        type="button"
                        onClick={resetFilters}
                        className="inline-flex items-center gap-1 text-[11px] text-slate-400 hover:text-white"
                      >
                        <RotateCcw className="w-3 h-3" /> Reset
                      </button>
                    )}
                  </div>

                  {/* Region Scope + Specific Country Filter */}
                  <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/80">
                    <div className="inline-flex rounded-lg bg-[#162133] border border-slate-700/70 p-0.5 text-[11px]">
                      <button
                        type="button"
                        onClick={() => {
                          setRegionScope("outside_home");
                          setCountryFilter("ALL");
                        }}
                        className={`h-7 px-2.5 rounded-md font-medium transition-colors ${
                          regionScope === "outside_home"
                            ? "bg-slate-700 text-white font-semibold"
                            : "text-slate-400 hover:text-white"
                        }`}
                      >
                        Outside {availability.home_region}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setRegionScope("all");
                          setCountryFilter("ALL");
                        }}
                        className={`h-7 px-2.5 rounded-md font-medium transition-colors ${
                          regionScope === "all"
                            ? "bg-slate-700 text-white font-semibold"
                            : "text-slate-400 hover:text-white"
                        }`}
                      >
                        All Regions
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setRegionScope("home_only");
                          setCountryFilter("ALL");
                        }}
                        className={`h-7 px-2.5 rounded-md font-medium transition-colors ${
                          regionScope === "home_only"
                            ? "bg-slate-700 text-white font-semibold"
                            : "text-slate-400 hover:text-white"
                        }`}
                      >
                        {availability.home_region} Only
                      </button>
                    </div>

                    <div className="flex items-center gap-2">
                      <label htmlFor="streaming-country-filter" className="text-[11px] text-slate-400">
                        Region:
                      </label>
                      <select
                        id="streaming-country-filter"
                        value={countryFilter}
                        onChange={(e) => setCountryFilter(e.target.value)}
                        className="h-8 px-2.5 rounded-lg bg-[#162133] border border-slate-700 text-xs text-slate-200 focus:outline-none focus:border-teal-400/70"
                      >
                        <option value="ALL">All matching countries ({dropdownCountries.length})</option>
                        {dropdownCountries.map((c) => (
                          <option key={c.code} value={c.code}>
                            {c.flag} {c.name} ({c.code})
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                </div>

                {/* Filtered Countries Grid */}
                {filteredCountries.length > 0 ? (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 max-h-[340px] overflow-y-auto pr-1">
                    {filteredCountries.map((c) => (
                      <a
                        key={c.code}
                        href={
                          c.link ||
                          `https://www.justwatch.com/${c.code.toLowerCase()}/search?q=${encodeURIComponent(selected.title)}`
                        }
                        target="_blank"
                        rel="noreferrer"
                        className="group p-3 rounded-xl bg-[#0f1726]/85 hover:bg-slate-800/90 border border-slate-700/70 hover:border-teal-400/50 transition-colors space-y-1.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5 min-w-0">
                            <span className="text-xs font-semibold text-white truncate">
                              {c.flag} {c.name}
                            </span>
                            {c.code === availability.home_region && (
                              <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-teal-500/20 text-teal-300 border border-teal-500/35 shrink-0">
                                Home
                              </span>
                            )}
                          </div>
                          <ExternalLink className="w-3.5 h-3.5 text-slate-500 group-hover:text-teal-300 shrink-0 transition-colors" />
                        </div>

                        {/* Service Badges */}
                        {(c.has_netflix || c.has_hbo || c.has_prime) && (
                          <div className="flex flex-wrap gap-1">
                            {c.has_netflix && (
                              <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-rose-500/20 text-rose-300 border border-rose-500/35">
                                Netflix
                              </span>
                            )}
                            {c.has_hbo && (
                              <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-violet-500/20 text-violet-300 border border-violet-500/35">
                                HBO / Max
                              </span>
                            )}
                            {c.has_prime && (
                              <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-sky-500/20 text-sky-300 border border-sky-500/35">
                                Prime
                              </span>
                            )}
                          </div>
                        )}

                        <div className="text-[11px] text-slate-400 truncate" title={c.providers.join(", ")}>
                          {c.providers.join(", ")}
                        </div>
                      </a>
                    ))}
                  </div>
                ) : (
                  <div className="rounded-xl bg-[#0f1726]/60 border border-slate-800 p-6 text-center space-y-2">
                    <div className="text-xs font-medium text-slate-300">
                      No matching streaming regions for the current filter.
                    </div>
                    <p className="text-[11px] text-slate-500">
                      Try switching to &ldquo;All Services&rdquo; or &ldquo;All Regions&rdquo;, or check the external
                      global trackers below.
                    </p>
                    {hasActiveFilters && (
                      <button
                        type="button"
                        onClick={resetFilters}
                        className="inline-flex items-center gap-1.5 h-7 px-3 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200"
                      >
                        <RotateCcw className="w-3 h-3" /> Reset Filters
                      </button>
                    )}
                  </div>
                )}

                {/* External Global Trackers */}
                <div className="pt-3 border-t border-slate-700/60 space-y-2">
                  <div className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
                    Verify &amp; Filter Subtitles / Audio on Global Streaming Databases
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {availability.external_trackers.map((t) => (
                      <a
                        key={t.name}
                        href={t.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1.5 h-8 px-3 rounded-lg bg-[#0f1726] hover:bg-slate-800 text-xs font-medium text-slate-200 border border-slate-700/80 hover:border-teal-400/50 transition-colors"
                      >
                        <ExternalLink className="w-3.5 h-3.5 text-teal-400" /> {t.name}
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
