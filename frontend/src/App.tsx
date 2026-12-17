import { useCallback, useEffect, useRef, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { apiGet, setCsrfToken, type KindleJob, type MeResponse } from "./api";
import { AddEditBookModal } from "./components/AddEditBookModal";
import { AddEditMovieModal } from "./components/AddEditMovieModal";
import { Layout } from "./components/Layout";
import { BookDetailPage } from "./pages/BookDetailPage";
import { BooksPage } from "./pages/BooksPage";
import { HighlightsPage } from "./pages/HighlightsPage";
import { HomePage } from "./pages/HomePage";
import { KindlePage } from "./pages/KindlePage";
import { LibraryToolsPage } from "./pages/LibraryToolsPage";
import { LocationsPage } from "./pages/LocationsPage";
import { LoginPage } from "./pages/LoginPage";
import { MovieDetailPage } from "./pages/MovieDetailPage";
import { MoviesPage } from "./pages/MoviesPage";
import { SettingsPage } from "./pages/SettingsPage";
import { ShelvesPage } from "./pages/ShelvesPage";
import { ShowDetailPage } from "./pages/ShowDetailPage";
import { ShowsPage } from "./pages/ShowsPage";
import { StreamingPage } from "./pages/StreamingPage";
import { WishlistPage } from "./pages/WishlistPage";

export function App() {
  const [me, setMe] = useState<MeResponse | null>(null);
  const [kindleConnected, setKindleConnected] = useState(false);
  const [kindleName, setKindleName] = useState("Kindle");
  const [activeJobs, setActiveJobs] = useState<KindleJob[]>([]);
  const [addBookOpen, setAddBookOpen] = useState(false);
  const [addMovieOpen, setAddMovieOpen] = useState(false);
  const [refreshTick, setRefreshTick] = useState(0);
  const seenDoneJobsRef = useRef<Set<string> | null>(null);

  const triggerRefresh = useCallback(() => {
    setRefreshTick((t) => t + 1);
  }, []);

  const refreshMe = useCallback(() => {
    apiGet<MeResponse>("/api/v2/me")
      .then((data) => {
        setCsrfToken(data.csrf_token);
        setMe(data);
      })
      .catch(() => {});
  }, []);

  const refreshJobs = useCallback(() => {
    if (window.location.pathname.endsWith("/login")) return;
    apiGet<{ jobs: KindleJob[] }>("/api/v2/kindle/jobs")
      .then((res) => {
        const jobs = res.jobs || [];
        const running = jobs.filter((j) => j.status === "queued" || j.status === "running");
        setActiveJobs(running);

        const doneIds = jobs.filter((j) => j.status === "done").map((j) => j.id);
        if (seenDoneJobsRef.current === null) {
          seenDoneJobsRef.current = new Set(doneIds);
          return;
        }
        let hasNewDone = false;
        for (const id of doneIds) {
          if (!seenDoneJobsRef.current.has(id)) {
            seenDoneJobsRef.current.add(id);
            hasNewDone = true;
          }
        }
        if (hasNewDone) {
          refreshMe();
          triggerRefresh();
        }
      })
      .catch(() => {});
  }, [refreshMe, triggerRefresh]);

  const refreshStatus = useCallback(() => {
    if (window.location.pathname.endsWith("/login")) return;
    apiGet<{ connected: boolean; device?: { name?: string } }>("/api/v2/kindle/status")
      .then((res) => {
        setKindleConnected(Boolean(res.connected));
        if (res.device?.name) setKindleName(res.device.name);
      })
      .catch(() => {});

    refreshJobs();
  }, [refreshJobs]);

  useEffect(() => {
    if (!window.location.pathname.endsWith("/login")) {
      refreshMe();
      refreshStatus();
    }
    const timer = window.setInterval(refreshStatus, 10000);
    return () => window.clearInterval(timer);
  }, [refreshMe, refreshStatus]);

  // Fast 2s job polling across ALL tabs whenever background imports/sends are active
  useEffect(() => {
    if (activeJobs.length === 0) return;
    const timer = window.setInterval(refreshJobs, 2000);
    return () => window.clearInterval(timer);
  }, [activeJobs.length, refreshJobs]);

  return (
    <BrowserRouter basename="/app">
      <Routes>
        <Route
          path="login"
          element={
            <LoginPage
              onLoggedIn={() => {
                refreshMe();
                refreshStatus();
              }}
            />
          }
        />
        <Route
          element={
            <Layout
              me={me}
              kindleConnected={kindleConnected}
              kindleName={kindleName}
              activeJobs={activeJobs}
              onOpenAddBook={() => setAddBookOpen(true)}
              onOpenAddMovie={() => setAddMovieOpen(true)}
            />
          }
        >
          <Route
            index
            element={
              <HomePage
                refreshTick={refreshTick}
                me={me}
                kindleConnected={kindleConnected}
                onOpenAddBook={() => setAddBookOpen(true)}
                onOpenAddMovie={() => setAddMovieOpen(true)}
              />
            }
          />
          <Route
            path="books"
            element={
              <BooksPage
                refreshTick={refreshTick}
                onOpenAddBook={() => setAddBookOpen(true)}
                onJobsQueued={refreshStatus}
              />
            }
          />
          <Route
            path="books/:source/:id"
            element={
              <BookDetailPage
                me={me}
                kindleConnected={kindleConnected}
                onJobQueued={refreshStatus}
                onUpdated={refreshMe}
              />
            }
          />
          <Route
            path="movies"
            element={<MoviesPage key={refreshTick} onOpenAddMovie={() => setAddMovieOpen(true)} />}
          />
          <Route path="movies/:id" element={<MovieDetailPage me={me} onUpdated={refreshMe} />} />
          <Route path="shows" element={<ShowsPage onUpdated={refreshMe} />} />
          <Route path="shows/:id" element={<ShowDetailPage me={me} onUpdated={refreshMe} />} />
          <Route path="streaming" element={<StreamingPage onUpdated={refreshMe} />} />
          <Route
            path="kindle"
            element={
              <KindlePage
                onJobsUpdated={() => {
                  refreshStatus();
                  refreshMe();
                  triggerRefresh();
                }}
              />
            }
          />
          <Route
            path="highlights"
            element={<HighlightsPage kindleConnected={kindleConnected} onCountChange={refreshMe} />}
          />
          <Route path="shelves" element={<ShelvesPage />} />
          <Route path="shelves/:id" element={<ShelvesPage />} />
          <Route path="locations" element={<LocationsPage key={refreshTick} />} />
          <Route
            path="tools"
            element={
              <LibraryToolsPage
                onUpdated={() => {
                  refreshMe();
                  triggerRefresh();
                }}
              />
            }
          />
          <Route path="wishlist" element={<WishlistPage onUpdated={refreshMe} />} />
          <Route path="settings" element={<SettingsPage onUpdated={refreshMe} />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>

      {addBookOpen && (
        <AddEditBookModal
          open={addBookOpen}
          onClose={() => setAddBookOpen(false)}
          onSaved={() => {
            refreshMe();
            triggerRefresh();
          }}
        />
      )}
      {addMovieOpen && (
        <AddEditMovieModal
          open={addMovieOpen}
          onClose={() => setAddMovieOpen(false)}
          onSaved={() => {
            refreshMe();
            triggerRefresh();
          }}
        />
      )}
    </BrowserRouter>
  );
}
