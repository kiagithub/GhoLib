<p align="center">
  <img src="frontend/public/brand/gholib-badge.png" alt="GhoLib Logo" width="220" />
</p>

<h1 align="center">GhoLib</h1>

<p align="center">
  <strong>A fast, modern, self-hosted personal library for Calibre eBooks, physical books, movies, and Kindle USB / MTP sync.</strong><br/>
  Powered by React 19 + Vite + Tailwind CSS v4 and a lean multi-threaded Flask/Gunicorn backend with Calibre CLI integration.
</p>

---

## Screenshots

| Home Overview | Book Detail & Companion Reviews |
| :---: | :---: |
| ![GhoLib Home](docs/screenshots/home.webp) | ![GhoLib Book Detail](docs/screenshots/book-detail.webp) |

| Movies Library | Kindle USB / MTP Sync |
| :---: | :---: |
| ![GhoLib Movies](docs/screenshots/movies.webp) | ![GhoLib Kindle USB](docs/screenshots/kindle.webp) |

| Categorized Wishlist | GhoLib Sign In |
| :---: | :---: |
| ![GhoLib Wishlist](docs/screenshots/wishlist.webp) | ![GhoLib Login](docs/screenshots/login.webp) |

---

## Highlights

- **Unified Library:** Manage Calibre digital eBooks, physical books, and physical/digital movies in one snappy interface with dynamic cover-accent theming and Light/Dark mode.
- **Kindle USB & MTP Sync (macOS):** Connect modern MTP Kindles (Scribe, Paperwhite, Colorsoft) or USB Mass Storage Kindles via the lightweight macOS host bridge. Import with automatic EPUB/MOBI conversion, send books to Kindle via USB or `@kindle.com` email, and sync `My Clippings.txt` highlights.
- **Kindle-First Smart Metadata + Version Picker:** One-click Refresh Metadata prioritizes the first Amazon/Kindle match with strict title-relevance protection, plus a full **Choose Version** picker modal with same-origin cover previews.
- **Virtual Shelves & Physical Locations:** Organize Calibre books into custom shelves/collections, and track physical books & movies by room/bookcase location.
- **Built-in WebP Thumbnail Cache & Async Jobs:** Thread-safe WebP cover caching and background import/conversion job tracking.
- **Companion Integrations:** Optional TMDB artwork/metadata, OPDS feed (`/opds`), Google Drive library sync, and deep-links to Plex, Jellyfin, Audiobookshelf, and Grimmory.

---

## Quick Start (macOS — One-Click App or CLI)

GhoLib ships with a unified macOS launcher (`macos/gholib`) and `.app` bundler (`macos/build_mac_app.sh`) that automatically:
1. Generates `.env` with a secure `KINDLE_BRIDGE_TOKEN` on first run.
2. Installs & starts the macOS Kindle USB/MTP bridge (`~/Library/LaunchAgents/com.gholib.kindle-bridge.plist`).
3. Ensures Docker Desktop / OrbStack is running and starts the GhoLib container.
4. Opens `http://localhost:8083` once ready.

```bash
# Start GhoLib (bridge + Docker) in one command:
./macos/gholib start

# Other commands:
./macos/gholib status
./macos/gholib open
./macos/gholib logs
./macos/gholib stop

# Build a double-clickable macOS GhoLib.app bundle (in ./dist/GhoLib.app):
./macos/build_mac_app.sh
```

---

## Quick Start (Docker Compose)

```bash
cp .env.example .env
# Edit .env to add TMDB_API_KEY and KINDLE_BRIDGE_TOKEN if desired
docker compose --env-file .env -f compose.gholib.yml up -d --build
```

Open **http://localhost:8083** and sign in (default credentials on a fresh database: `admin` / `admin123` — change your password in **Settings**).

---

## Repository Structure & Adding New Features

GhoLib is organized cleanly so adding new features is straightforward:

```text
.
├── frontend/                   # React 19 + TypeScript + Vite + Tailwind CSS v4 SPA
│   ├── public/                 # GhoLib SVG mascot, PWA manifest
│   └── src/
│       ├── api.ts              # Typed fetch helpers (CSRF + auth redirect)
│       ├── components/         # Reusable UI (Layout, MediaCards, Modals, CommandPalette)
│       ├── hooks/              # useTheme, useCoverAccent
│       └── pages/              # Route-level pages (Home, Books, Movies, Kindle, Shelves, etc.)
├── cps/                        # Python Flask backend (Gunicorn gthread WSGI)
│   ├── wsgi.py                 # Production WSGI entrypoint
│   ├── spa/                    # GhoLib SPA API (/api/v2/*), jobs, WebP thumbnails, services
│   ├── kindle_usb/             # Kindle bridge client, KFX/MTP/USB import, metadata & highlights
│   ├── movie_library/          # Movie SQLAlchemy model & TMDB client
│   ├── external_books/         # Physical/personal book SQLAlchemy model
│   ├── wishlist/               # Wishlist SQLAlchemy model
│   ├── metadata_provider/      # Book metadata providers (Amazon, Google, Open Library, Hardcover)
│   └── templates/              # Minimal standalone in-browser reader templates (EPUB, PDF, TXT)
├── tools/kindle_bridge/        # macOS host HTTP bridge for USB & MTP Kindles + LaunchAgent
├── macos/                      # Unified macOS CLI (`gholib`) & `GhoLib.app` packager
├── tests/unit/                 # Fast socket-free pytest unit test suite
├── Dockerfile                  # Multi-stage Node 22 + Python 3.13 + Calibre CLI image
└── compose.gholib.yml          # Production Docker Compose stack
```

### How to Add a New Feature
1. **Backend:** Add business logic to `cps/spa/service.py` (or a dedicated module under `cps/<feature>/`) and expose a JSON route under `/api/v2/...` in `cps/spa/routes.py` decorated with `@user_login_required`.
2. **Frontend:** Add a page in `frontend/src/pages/<Feature>Page.tsx`, register its route in `frontend/src/App.tsx`, and add a sidebar link in `frontend/src/components/Layout.tsx`.
3. **Verify:**
   ```bash
   npm --prefix frontend run build
   PYTHONPATH=.:scripts .venv/bin/python -m pytest tests/unit/ -v
   ```

---

## License

GPL-3.0-or-later — see [LICENSE](LICENSE).
