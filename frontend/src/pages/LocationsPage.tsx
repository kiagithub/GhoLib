import { MapPin } from "lucide-react";
import { useEffect, useState } from "react";
import { apiGet, type BookCard, type MovieCard } from "../api";
import { BookCoverCard, MoviePosterCard } from "../components/MediaCards";

interface LocationGroup {
  name: string;
  total: number;
  books: BookCard[];
  movies: MovieCard[];
}

export function LocationsPage() {
  const [locations, setLocations] = useState<LocationGroup[]>([]);
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<string>("");

  useEffect(() => {
    apiGet<{ locations: LocationGroup[] }>("/api/v2/locations")
      .then((res) => setLocations(res.locations))
      .finally(() => setLoading(false));
  }, []);

  const visible = selected ? locations.filter((l) => l.name === selected) : locations;

  return (
    <div className="space-y-5">
      <div className="rounded-2xl bg-[#162133]/90 border border-slate-700/60 p-4 md:p-5 space-y-3">
        <div className="flex items-center gap-2.5">
          <MapPin className="w-5 h-5 text-amber-400 shrink-0" />
          <h1 className="text-xl font-bold text-white">Shelves & Locations</h1>
          <span className="inline-flex items-center justify-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-[#1c2a40] text-slate-200 border border-slate-700/60">
            {locations.length}
          </span>
        </div>
        <p className="text-xs text-slate-400">
          Browse your physical books and movie discs by room, bookcase, or storage bin.
        </p>

        {locations.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => setSelected("")}
              className={`inline-flex items-center justify-center h-7 px-3 rounded-full text-xs font-medium leading-none border ${
                selected === ""
                  ? "bg-amber-400 text-slate-950 border-amber-400 font-semibold"
                  : "bg-[#101928] text-slate-300 border-slate-700/70 hover:text-white"
              }`}
            >
              All Locations
            </button>
            {locations.map((loc) => (
              <button
                key={loc.name}
                type="button"
                onClick={() => setSelected(selected === loc.name ? "" : loc.name)}
                className={`inline-flex items-center justify-center h-7 px-3 rounded-full text-xs font-medium leading-none border ${
                  selected === loc.name
                    ? "bg-amber-400 text-slate-950 border-amber-400 font-semibold"
                    : "bg-[#101928] text-slate-300 border-slate-700/70 hover:text-white"
                }`}
              >
                {loc.name} ({loc.total})
              </button>
            ))}
          </div>
        )}
      </div>

      {loading ? (
        <div className="text-xs text-slate-400">Loading locations...</div>
      ) : visible.length === 0 ? (
        <div className="p-8 text-center rounded-xl bg-[#162133]/60 border border-slate-700/50 text-xs text-slate-400">
          No physical books or movies have shelf locations assigned yet.
        </div>
      ) : (
        <div className="space-y-6">
          {visible.map((loc) => (
            <section key={loc.name} className="space-y-3">
              <div className="flex items-center gap-2">
                <h2 className="text-base font-bold text-white">{loc.name}</h2>
                <span className="text-xs text-slate-400">
                  {loc.books.length} books · {loc.movies.length} movies
                </span>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-5">
                {loc.books.map((b) => (
                  <BookCoverCard key={`book-${b.id}`} book={b} />
                ))}
                {loc.movies.map((m) => (
                  <MoviePosterCard key={`movie-${m.id}`} movie={m} />
                ))}
              </div>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
