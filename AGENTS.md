# AGENTS.md — FragClip

Guidance for AI coding agents working in this repository.

## Project

**FragClip** turns CS2 matchmaking demos into POV highlight clips with the real HUD. Everything runs locally on Windows: a FastAPI backend + job worker serves a React web UI at `http://127.0.0.1:8765`, drives CS2 through HLAE on an isolated desktop, and composes the final video with FFmpeg/Pillow. Repository: `https://github.com/CowJuice69/FragClip` (owner `CowJuice69`, default branch `master`). License: MIT. Version: `0.1.0` (MVP — analysis + UI work; automatic CS2 + HLAE recording still being validated against current CS2 builds; see README).

Hard rules: no account, no cloud, no telemetry; never ask for or store Steam passwords/API keys/Auth Codes; all data stays in the local data folder; only official sources are downloaded for tools (HLAE, FFmpeg, CS2 plugin from the official HLTV/Steam/Valve sources) and every network destination must be documented in the README privacy section.

## Stack and layout

- **Backend:** Python ≥3.12 (developed/tested on 3.14), FastAPI + uvicorn, pydantic v2, httpx, `demoparser2`, Pillow, `python-multipart`, `zstandard`. Entry points: `fragclip` (`fragclip.__main__`) and `fragclip-app` (`fragclip.launcher`, used by `FragClip.exe`). Local `.venv\Scripts\python.exe` is the dev interpreter.
- **Frontend:** `web/` — React 18 + Vite 6 + TypeScript (`npm run build` = `tsc --noEmit && vite build` → `web/dist`, which the backend serves). UI and docs are in English; code identifiers are English.
- `fragclip/main.py` — `/api/*` routes + static file serving; the API contract is **`docs/API.md` (v1)** — update it when routes/objects change.
- `fragclip/config.py`, `db.py` — portable/dev paths (`data/` next to the `.exe`, fallback `%LOCALAPPDATA%\FragClip\data`; env `FRAGCLIP_DATA`, `FRAGCLIP_CONFIG`), settings/credentials, SQLite (`data/app.db`).
- `fragclip/services/` — `steam.py` (share-code walk via `ICSGOPlayers_730/GetNextMatchSharingCode` using the local Steam session), `valve_gc.py` (GC protobuf boiler/parse for demo URLs), `demo_io.py` (download, compression detection, extraction), `ingest.py` (import upload / CS2 replays folder, dedupe by hash), `analysis.py` (demoparser2 → rounds, stats, moments), `scoring.py` (pure weights/tags/titles), `edl.py` (effect presets + EDL), `render.py` (CSDM plugin, actions file, HLAE launch, watchdog), `win_desktop.py` (separate desktop launcher), `compose.py` (FFmpeg/Pillow clip composition), `jobs.py` (in-process queue + handlers for download/analyze/render/tools), `tools.py` (locate/install CS2, HLAE, FFmpeg, plugin, boiler).
- `fragclip/sharecode.py`, `maps.py`, `data/maps.json` — share-code encode/decode (base57), map catalogue; map thumbnails live under `web/public/maps` and are copied/served with the built frontend (`scripts/fetch_map_assets.py` refreshes them).
- `web/src` — frontend pages/components; `docs/screenshots/` — README images; `config/settings.example.json`, `config/credentials.example.json`.
- `scripts/build_release.py` (builds web + PyInstaller `FragClip.exe` + zip + `SHA256SUMS.txt`), `scripts/fetch_map_assets.py`, `scripts/pyinstaller_entry.py`, `FragClip.spec`.
- `.github/workflows/ci.yml` (windows-latest: `pip install -e ".[dev]"`, `pytest`, `web npm ci && npm run build`) and `release.yml` (on tags `v*`: pytest → `build_release.py` → smoke test `FragClip.exe --no-browser --port 8791` `/api/health` + `/partidas` → GitHub Release).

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
- Tests in `tests/`: `test_api.py`, `test_scoring.py`, `test_edl.py`, `test_compose.py`, `test_render_builders.py`, `test_sharecode.py`, `test_gc_parse.py`, `test_launcher.py` (pytest, `testpaths = ["tests"]`, `-q`). Headless CI cannot exercise CS2/HLAE/GPU rendering — keep those paths mockable/pure (builders returning command lines/EDL/actions) so they stay unit-testable.
- Version lives in `pyproject.toml`, `web/package.json` and README badge/notes; release tags are `v<version>` (e.g. `v0.1.0`).

## Conventions

- Python: standard library typing, pure helper functions where possible, services in `fragclip/services/`; never block the FastAPI event loop with long jobs — use the `jobs.py` queue/worker and expose status through the existing job endpoints.
- Frontend: React function components + hooks + `react-router-dom`; keep the visual style and English copy consistent with existing pages; do not add heavy dependencies without need.
- Data safety: keep secrets only in `config/credentials.json`/environment (never commit; `.gitignore` excludes `data/`, `config/*.json`, `.venv/`, `build/`, `web/dist`, `dist/`). Don't store raw game files or user credentials in the repo or logs.
- Docs: `README.md` is in English (install, flows, privacy, limitations, dev section); `docs/API.md` is the English API contract; `docs/screenshots/` for README images. Update the API doc and README limitations/status when behaviour changes; be honest about unverified flows (e.g. automatic recording).
- License MIT; third-party credits/licenses are in the README "Credits and licenses" section. Only fetch tools/map thumbnails from their official sources.
- Commit messages in English, imperative, concise (`Credential-free flow + portable build (FragClip.exe) and GitHub release`).
