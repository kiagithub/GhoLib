# GhoLib 👻 — 20-Item Optimization Roadmap & Security Audit

> **Target User:** A collector & reader who maintains a hybrid library of **physical + digital books and movies**, and does most of their reading on a **Kindle**.
>
> Researched from real workflows across `r/selfhosted`, `r/Calibre`, `r/kindle`, `r/bookshelves`, `r/dvdcollection`, and `r/4kbluray` (comparing Calibre, Kavita, Audiobookshelf, StoryGraph, Readwise, My Movies by Blu-ray.com, CLZ Movies, and Letterboxd).

---

## Part 1 — Top 20 Improvements (Ranked by Importance)

### Tier 1 — Core Hybrid Library & Kindle Power Features (Highest Impact)

1. **✅ [DONE] Kindle `My Clippings.txt` Highlights & Notes Sync (Built-in Readwise Alternative)**
   - **Why:** On `r/kindle`, managing raw `My Clippings.txt` is the #1 frustration for Kindle readers (and Readwise costs $8–$10/mo).
   - **How:** When a Kindle connects over USB, automatically parse `/Volumes/Kindle/documents/My Clippings.txt` (or MTP equivalent), deduplicate highlights/notes, match them to books in GhoLib by title/author, and display a searchable **Highlights & Quotes** tab on every book detail page + a global quotes search & Markdown/Obsidian export.

2. **Mobile Camera ISBN / UPC Barcode Scanner (Physical Books & Movies)**
   - **Why:** Top requested feature on `r/bookshelves`, `r/dvdcollection`, and `r/4kbluray` (why collectors use StoryGraph, My Movies, and CLZ).
   - **How:** Add a lightweight browser camera scanner (`BarcodeDetector` API + `html5-qrcode` fallback) inside GhoLib's Add Book / Add Movie modals so you can walk up to a shelf with your phone, scan an ISBN-13 or Blu-ray/4K UPC barcode, and auto-fill metadata + cover in one tap.

3. **✅ [DONE] Unified "Owned Editions" Grouping (Physical + Kindle + Ebook + Audiobook Under One Work)**
   - **Why:** Right now, owning a hardcover *and* a Kindle copy of *Dune* creates two separate cards.
   - **How:** Group copies of the same work into one unified card with format badges (`Hardcover` · `Kindle` · `EPUB` · `4K UHD` · `Blu-ray`), while preserving per-copy metadata (location, condition, edition, barcode, file).

4. **✅ [DONE] Reading & Watching Status + Progress Tracking ("Currently Reading", "Up Next", "Finished", "Watched")**
   - **Why:** Core workflow across StoryGraph, Letterboxd, and My Movies — users want to see what they're actively reading/watching right on the Home screen, plus a "Re-read / Re-watch" log with finish dates.
   - **How:** Add `status` (`unread` / `reading` / `finished` / `dnf` for books; `unwatched` / `watching` / `watched` for movies), progress `%`, and finish dates directly in GhoLib's SPA with one-click toggles on cards and detail pages.

5. **Lending & Loan Tracker (Physical Books & Discs)**
   - **Why:** Consistently listed in the top 3 needs on `r/dvdcollection` and `r/bookshelves` — people lend a 4K Blu-ray or hardcover to a friend and forget who has it.
   - **How:** Add a lightweight `Loan` record (`borrower_name`, `loaned_at`, `due_date`, `returned_at`, `notes`) with a **"Loaned Out"** badge on cards and a quick overdue list on Home.

6. **✅ [DONE] One-Click Native Add/Edit Modals Inside the React SPA (No Legacy Page Jumps)**
   - **Why:** Currently clicking **Add Book**, **Add Movie**, or **Edit** jumps out of the fast React SPA to legacy Bootstrap 3 pages.
   - **How:** Build native React slide-over drawers for Add/Edit Book (with live parallel Google Books / Open Library / Hardcover search), Add/Edit Movie (with live TMDB search), and inline quick-editing of rating, tags, location, and cover.

7. **Series & Franchise Completion Tracker**
   - **Why:** Collectors love seeing *"You own 3 of 5 books in Mistborn"* or *"4 of 6 movies in Dune / Star Wars collection"* with one-click **"Add missing to Wishlist"**.
   - **How:** Group books by `series` and movies by TMDB `collection_name`, showing visual completion progress bars and missing entries.

### Tier 2 — Kindle Sync Polish & Smart Discovery

8. **✅ [DONE] One-Click Bulk Kindle Sync ("Sync All New Books from Kindle")**
   - **Why:** Importing 20 books one-by-one is tedious.
   - **How:** Add a **"Select All Missing"** + **"Import Selected"** toolbar on the Kindle USB page that queues all un-imported Kindle books into the background worker pool with a single unified progress bar.

9. **✅ [DONE] Send-to-Kindle Email Fallback (Wireless When Away from Mac)**
   - **Why:** USB is great at your desk, but wireless Send-to-Kindle (`@kindle.com` with automatic EPUB fixing) lets you send books from your phone anywhere.
   - **How:** Surface a clean **"Send via Email"** option right beside **"Send via USB"** on Book Detail pages when SMTP + `@kindle.com` is configured.

10. **Smart Collections & Saved Filter Views**
    - **Why:** Replaces clunky static shelves with dynamic views like *"Unwatched 4K UHD Movies"*, *"Unread Kindle Books under 300 pages"*, *"4.5★+ Sci-Fi"*, or *"Shelf A Living Room"*.
    - **How:** Save any combination of media type, format, tag, rating, read/watch status, or shelf location as a pinned sidebar collection.

11. **✅ [DONE] Physical Shelf / Room Location Map**
    - **Why:** Large physical collections span multiple bookcases, bins, or rooms.
    - **How:** Turn `location` into structured autocomplete + a browsable **By Shelf / Location** view so you can instantly see everything stored on *"Living Room Bookcase — Row 2"*.

12. **✅ [DONE] Instant Global Command Palette (`Cmd+K` / `/`) Across Books, Movies, Authors, Directors, & Highlights**
    - **Why:** Right now `/` only searches books.
    - **How:** A Linear/Spotlight-style `Cmd+K` modal searching Books, Movies, Kindle books, Authors, Directors, Series, and Highlights simultaneously with instant keyboard navigation.

13. **✅ [DONE] One-Click Metadata & Cover Refresh (Single & Bulk)**
    - **Why:** Makes fixing older barebone imports (like missing covers or `0101-01-01` dates) effortless.
    - **How:** Add a **"Refresh Metadata & Cover"** button directly on the React Book Detail and Movie Detail pages (plus a bulk "Fix Missing Covers" action) using our parallel English providers + Open Library ISBN cover fallback.

### Tier 3 — Media Experience, Portability, & Delight

14. **✅ [DONE] Custom GhoLib 👻 Brand Pack (SVG Ghost Mascot Sticker, Favicon, PWA Icons, & Light/Dark Theme Switcher)**
    - **Why:** Replaces the temporary emoji placeholder with a crisp custom GhoLib ghost-with-book/clapperboard SVG mascot, matching PWA app icons (so you can "Install GhoLib" to your Mac Dock or iPhone Home Screen), and a polished Light Mode option.

15. **Progressive Web App (PWA) + Offline Catalog Snapshot**
    - **Why:** When you're in a bookstore or thrift shop checking if you already own a book or Blu-ray, you want your catalog to load instantly on your phone even with weak cell signal.
    - **How:** Add a Web App Manifest + Service Worker that caches the GhoLib UI shell and a lightweight JSON index of owned titles/ISBNs for instant offline "Do I own this?" checks.

16. **One-Click Full Backup & Portable Export (CSV / JSON / Goodreads / Letterboxd)**
    - **Why:** Collectors never want lock-in; CSV/JSON export also enables importing existing Goodreads or Letterboxd histories in seconds.
    - **How:** Add an **Import / Export** settings panel supporting Goodreads CSV import, Letterboxd CSV import, full JSON/CSV collection export, and one-click downloadable SQLite + artwork backup archive.

17. **Collection Analytics & Year-in-Review Dashboard**
    - **Why:** Huge community favorite (StoryGraph & Letterboxd Wrapped).
    - **How:** Visual breakdown of books read & movies watched per year, format distribution (`4K UHD` vs `Blu-ray` vs `Kindle` vs `Hardcover`), top authors/directors/genres, and estimated collection value/acquisition timeline.

18. **✅ [DONE] Where to Watch / Digital Companion Links (Plex, Jellyfin, Audiobookshelf, JustWatch)**
    - **Why:** Reddit's consensus is that Plex/Jellyfin excels at video streaming while GhoLib excels at cataloging + books.
    - **How:** Deep-link owned movies directly to your Plex/Jellyfin server (when configured) and show a quick "Play on Jellyfin/Plex" button right on Movie Detail pages.

19. **SQLite Full-Text Search (FTS5) + Virtualized Grids for 10,000+ Item Libraries**
    - **Why:** Currently `/api/v2/books` and `/api/v2/movies` return full lists; great for <1,000 items, but FTS5 + cursor pagination keeps search under 5ms even at 20,000 items.
    - **How:** Add SQLite FTS5 virtual tables for books + movies + highlights and virtualized/infinite-scroll grids in React.

20. **✅ [DONE] Automated Docker Image Slimming & Multi-Arch CI Build (with Trivy Vulnerability Scanning)**
    - **Why:** Even after pruning, `linuxserver/baseimage` + X11/Mesa libs for Calibre still weigh ~650–800 MB.
    - **How:** Move to a minimal Debian slim base with only headless Calibre CLI libraries, add GitHub Actions CI running `pytest`, `tsc`, `vite build`, and `trivy` container vulnerability scanning on every push.

---

## Part 2 — Docker & Code Security Vulnerability Audit

### Findings & Fixes Applied on `kia-revamp`

| Area | Finding | Severity | Status / Fix Applied |
| --- | --- | --- | --- |
| **SPA Book Detail (`cps/spa/routes.py`)** | `BookDetailPage.tsx` renders `book.description` with `dangerouslySetInnerHTML`, and `/api/v2/books/calibre/<id>` returned raw unsanitized HTML from Calibre `metadata.db` (Stored XSS risk from untrusted EPUB/OPF metadata). | **High** | **Fixed:** Added `sanitize_description_html()` using `bleach.clean()` with a strict allowlist of safe formatting tags and `http`/`https`-only links. |
| **HTTP Security Headers (`cps/spa/routes.py`)** | SPA & `/api/v2/*` responses lacked defensive browser security headers. | **Medium** | **Fixed:** Added `@spa.after_request` setting `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, and `Referrer-Policy: strict-origin-when-cross-origin`. |
| **Dockerfile Supply Chain (`Dockerfile`)** | Piped remote script `curl -sS https://bootstrap.pypa.org/get-pip.py \| python3.13` directly into Python; used `npm install` instead of `npm ci`. | **Medium** | **Fixed:** Replaced `get-pip.py` curl-pipe with Python's built-in `ensurepip`, and switched frontend stage to `npm ci` whenever `package-lock.json` is present. |
| **Container Runtime Hardening (`compose.home-library.yml`)** | Missing `no-new-privileges`, unbounded container log growth, and hardcoded `0.0.0.0` bind. | **Medium** | **Fixed:** Added `security_opt: [no-new-privileges:true]`, log rotation (`10m` × 3 files), and configurable `LIBRARY_BIND_HOST` (set `127.0.0.1` in `.env` for local-only access). |
| **Frontend Dependencies (`frontend/package.json`)** | Ran `npm --prefix frontend audit --omit=dev`. | **Clean** | **0 vulnerabilities found.** |
| **Deprecated `oauth2client` (`requirements.txt`)** | `oauth2client` has been unmaintained since 2016 (kept only as a transitive dependency of `PyDrive2` for Google Drive). | **Low (Tracked)** | **Documented:** Keep isolated to optional Google Drive; migrate Google Drive to `google-auth` directly (or remove GDrive) in a future cleanup. |
| **Kindle Bridge Auth (`tools/kindle_bridge/bridge.py`)** | Runs on `127.0.0.1:8084` with optional `KINDLE_BRIDGE_TOKEN`; path traversal and upload size limits (150 MiB) already enforced. | **Low (Advisory)** | **Recommended:** Set `KINDLE_BRIDGE_TOKEN` in `.env` if sharing the Mac host with other local users/processes. |
