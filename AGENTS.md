# AGENTS.md — FragClip

Guidance for AI coding agents working in this repository.

## Project

**FragClip** turns CS2 matchmaking demos into POV highlight clips with the real HUD. Everything runs locally on Windows: a FastAPI backend + job worker serves a React web UI at `http://127.0.0.1:8765`, drives CS2 through HLAE on an isolated desktop, and composes the final video with FFmpeg/Pillow. Repository: `https://github.com/CowJuice69/FragClip` (owner `CowJuice69`, default branch `master`). License: MIT. Version: `0.2.0` (first public pre-release: English UI, optional Steam sign-in, keyless recent matches and guided sync codes; recording a clip end to end with CS2 + HLAE has not been confirmed on a real match; see README and `docs/releases/v0.2.0.md`).

Hard rules: no cloud, no telemetry; **never ask for or store Steam passwords** — the optional Steam sign-in uses OpenID 2.0 on Steam's own page and stores only the SteamID64 plus the public profile name/avatar. The Steam Web API key and the match-history Authentication code are **optional**, entered by the user for the optional full-history sync, and stored only locally in `config/credentials.local.json` (never returned to the browser, never logged). All data stays in the local data folder; only official sources are downloaded for tools (HLAE, FFmpeg, CS2 plugin from the official HLTV/Steam/Valve sources) and every network destination must be documented in the README privacy section. Steam sign-in is optional; FragClip never sees your password, and import/upload/share-code flows keep working without signing in.

## Stack and layout

- **Backend:** Python ≥3.12 (developed/tested on 3.14), FastAPI + uvicorn, pydantic v2, httpx, `demoparser2`, Pillow, `python-multipart`, `zstandard`. Entry points: `fragclip` (`fragclip.__main__`) and `fragclip-app` (`fragclip.launcher`, used by `FragClip.exe`). Local `.venv\Scripts\python.exe` is the dev interpreter.
- **Frontend:** `web/` — React 18 + Vite 6 + TypeScript (`npm run build` = `tsc --noEmit && vite build` → `web/dist`, which the backend serves). UI and docs are in English; code identifiers are English.
- `fragclip/main.py` — `/api/*` routes + static file serving; the API contract is **`docs/API.md` (v1)** — update it when routes/objects change.
- `fragclip/config.py`, `db.py` — portable/dev paths (`data/` next to the `.exe`, fallback `%LOCALAPPDATA%\FragClip\data`; env `FRAGCLIP_DATA`, `FRAGCLIP_CONFIG`), settings/credentials, SQLite (`data/app.db`).
- `fragclip/services/` — `steam_auth.py` (Steam sign-in with OpenID 2.0: one-time state cookie, `check_authentication`, safe public profile XML, sign-out), `recent_matches.py` (keyless recent matches of the Steam client account: parse, dedupe, no downloads, account check, oldest share-code suggestion), `steam.py` (share-code walk via `ICSGOPlayers_730/GetNextMatchSharingCode` using the local Steam session + guided sync setup test/save/remove and structured sync errors), `valve_gc.py` (GC protobuf boiler/parse for demo URLs, recent-match list fetch, Valve replay host validation), `demo_io.py` (download, compression detection, extraction), `ingest.py` (import upload / CS2 replays folder, dedupe by hash), `analysis.py` (demoparser2 → rounds, stats, moments), `scoring.py` (pure weights/tags/titles), `edl.py` (effect presets + EDL), `render.py` (CSDM plugin, actions file, HLAE launch, watchdog), `win_desktop.py` (separate desktop launcher), `compose.py` (FFmpeg/Pillow clip composition), `jobs.py` (in-process queue + handlers for download/analyze/render/tools), `tools.py` (locate/install CS2, HLAE, FFmpeg, plugin, boiler; `http_download` with optional size/cancel/redirect-allowlist guards), `updater.py` (in-app updater: GitHub release check/cache, SHA-256 verification against the API asset digest and `SHA256SUMS.txt`, safe zip extraction, swap hand-over, startup recovery); `fragclip/update_helper.ps1` is the PowerShell swap helper bundled into `_internal/fragclip` and copied outside the app folder at install time.
- Updater routes: `GET /api/update`, `POST /api/update/check`, `POST /api/update/install`, `POST /api/update/cancel`, `POST /api/update/dismiss`; they never accept a URL or path from the client, and an update only touches the program entries listed in the release's `update-manifest.json` (written by `build_release.py`), never `data/`, `config/` or other user data. Full internals are in `docs/API.md` ("How the swap works"). The essentials: the update folder is `<parent>/.fragclip-update-<hash8>` beside the app (ASCII name) and holds `helper.ps1`, `job.json`, `journal.json`, `restore-job.json`, `new/`, `backup/`; the visible `RESTORE FRAGCLIP.cmd` in the app folder (pure ASCII, reaches the folder via `%~dp0..`) runs the helper in `recover` mode when the user double-clicks it; the journal records `absent` entries before anything is placed and rollback only deletes entries listed there (never restored ones) so recovery is idempotent; `FragClip.exe` is placed last; the helper swaps only after the exact old PID exits, verifies `/api/health` and removes the backup only after a healthy start. PowerShell / `cmd.exe` / `taskkill.exe` are located through `GetSystemDirectoryW` only. From the hand-over on, `jobs.manager.submit` raises `updater.HandoverInProgress` (409 `update_restarting`) and the worker re-checks busy work before exiting, writing `abort.flag` to cancel the hand-over safely; before leaving it stops the job worker and checkpoints SQLite. The backend ticks every 60 s so the 6-hour auto-check rule also works for an app left open; `%TEMP%\fragclip-update-helper-*` folders from older builds are removed at start when real folders older than a day. `auto_check_updates` in settings turns the automatic check off; "Later" is stored in `data/update/cache.json`. v0.2.0 has no updater (users update by hand once); the current release is 0.3.0.
- `fragclip/sharecode.py`, `maps.py`, `data/maps.json` — share-code encode/decode (base57), map catalogue; map thumbnails live under `web/public/maps` and are copied/served with the built frontend (`scripts/fetch_map_assets.py` refreshes them).
- `web/src` — frontend pages/components (`components/SyncCodesStep.tsx` is the optional "Keep my full match history in sync" guided step; `hooks/useSteamAccount.ts` has sign-out and find-recent-matches); `docs/screenshots/` — README images; `config/settings.example.json`, `config/credentials.example.json`.
- Steam routes: `GET /api/steam/login` → Steam; `GET /api/steam/login/callback` (cross-site top-level GET allowed by the existing Host check; its query string is never logged and `__main__`/launcher disable uvicorn's access log); `POST /api/steam/logout`; `POST /api/steam/recent-matches`; `POST /api/steam/sync-setup` (one test request, distinct errors, saves only on success); `DELETE /api/steam/credentials` ("Remove codes").
- `scripts/build_release.py` (builds web + PyInstaller `FragClip.exe` + bundled license notices + zip + `SHA256SUMS.txt`), `scripts/collect_licenses.py` (assembles `THIRD_PARTY_NOTICES.txt` for the zip from the installed Python/npm packages), `scripts/fetch_map_assets.py`, `scripts/pyinstaller_entry.py`, `FragClip.spec`.
- `.github/workflows/ci.yml` (windows-latest: `pip install -e ".[dev]"`, `pytest`, `web npm ci && npm run build`) and `release.yml` (on tags `v*`: tag/version + release-notes check → pytest → `build_release.py` → smoke test `FragClip.exe --no-browser --port 8791` `/api/health` + `/partidas` → GitHub pre-release with `docs/releases/<tag>.md` as body).

## Commands

PowerShell, from the repo root:

```powershell
# Backend (dev)
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest                         # unit/API tests, no GPU/CS2 needed
.\.venv\Scripts\python.exe -m fragclip.launcher              # local app + opens browser
.\.venv\Scripts\python.exe -m fragclip                       # server only (no auto-open browser)

# Frontend
cd web; npm install; npm run build; npm run dev              # dev server on :5173 proxies API :8765
cd web; npm run typecheck

# Portable build (local)
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe scripts\build_release.py          # dist\FragClip\FragClip.exe, zip, SHA256SUMS.txt

# Map thumbnails
.\.venv\Scripts\python.exe scripts\fetch_map_assets.py
```

- `python -m fragclip.launcher --help` accepts `--port`, `--host`, `--no-browser`.
- If the frontend changed, rebuild `web/dist` before testing the backend UI (the backend serves the built files).
- Tests in `tests/`: `test_api.py`, `test_scoring.py`, `test_edl.py`, `test_compose.py`, `test_render_builders.py`, `test_sharecode.py`, `test_gc_parse.py`, `test_steam_auth.py` (mocked Steam HTTP), `test_recent_matches.py` (fake boiler `.cmd` + protobuf fixtures), `test_sync_setup.py` (mocked HTTP), `test_updater.py` (fake local release server + temp folders: version order, checksums, archive safety, blockers, cancel, hand-over gate, periodic auto-check, legacy temp cleanup, powershell path), `test_update_helper.py` (real PowerShell helper with tiny stand-ins in temp folders: power loss via `FRAGCLIP_UPDATE_TEST_HALT` at every swap and rollback step, recovery twice, running the visible `RESTORE FRAGCLIP.cmd`, abort flag, fake PATH/ComSpec), `test_update_real_build.py` (real packaged build swap and rollback in a temp copy; skipped when `dist/FragClip/FragClip.exe` is not built), `test_launcher.py` (pytest, `testpaths = ["tests"]`, `-q`). Headless CI cannot exercise CS2/HLAE/GPU rendering — keep those paths mockable/pure (builders returning command lines/EDL/actions) so they stay unit-testable. Never run the real boiler-writter, CS2 or a real Steam account in tests; never read Steam cookies/tokens/config files.
- Version lives in `pyproject.toml`, `fragclip/__init__.py`, `fragclip/config.py`, `web/package.json`, `web/package-lock.json`, `docs/API.md`, README badge/notes and `docs/releases/v<version>.md`; `tests/test_version.py` fails when they disagree. Release tags are `v<version>` (e.g. `v0.2.0`); the release workflow requires the tag to match the version and `docs/releases/<tag>.md` to exist, and publishes a pre-release with that file as the body.

## Conventions

- Python: standard library typing, pure helper functions where possible, services in `fragclip/services/`; never block the FastAPI event loop with long jobs — use the `jobs.py` queue/worker and expose status through the existing job endpoints.
- Frontend: React function components + hooks + `react-router-dom`; keep the visual style and English copy consistent with existing pages; do not add heavy dependencies without need.
- Data safety: keep secrets (API key, Authentication code) only in `config/credentials.local.json`/environment (never commit; `.gitignore` excludes `data/`, `config/*.json`, `.venv/`, `build/`, `web/dist`, `dist/`); the sign-in identity (SteamID64 + public name/avatar) lives in `data/state.json`. Never log credentials or the Steam OpenID callback query string; a changed account must not reuse the previous account's codes, cursor or recent-match token. Don't store raw game files or user credentials in the repo or logs.
- Steam UI copy: say "Steam sign-in is optional; FragClip never sees your password"; in the sync step use Steam's field names "Match token" and "Authentication code" (not "known share code"), keep the saved Authentication code and API key masked and never returned by the API. If Steam's answer cannot tell which code is wrong, say so instead of guessing.
- Docs: `README.md` is in English (install, flows, privacy, limitations, dev section); `docs/API.md` is the English API contract; `docs/screenshots/` for README images. Update the API doc and README limitations/status when behaviour changes; be honest about unverified flows (e.g. automatic recording).
- License MIT; third-party credits/licenses are in the README "Credits and licenses" section. Only fetch tools/map thumbnails from their official sources.
- Commit messages in English, imperative, concise (`Credential-free flow + portable build (FragClip.exe) and GitHub release`).
