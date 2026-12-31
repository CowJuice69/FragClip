# FragClip — Frontend (web)

SPA built with **React 18 + Vite + TypeScript (strict)** for FragClip, the CS2 highlights app.
The interface is 100% in **English**, with a dark theme following the project's visual mockup.

The frontend **does not start or control the backend**: it only talks to the local FastAPI API
(`http://127.0.0.1:8765`) through `/api`, `/maps` and `/files`.

## Requirements

- Node.js 18+ (20/22/26 recommended) and npm
- FragClip backend running at `http://127.0.0.1:8765` (contract in `../docs/API.md`)

## Running (development)

```bash
cd web
npm install
npm run dev
```

- Opens at **http://localhost:5173** (fixed port: `strictPort: true`).
- Vite proxies `/api`, `/maps` and `/files` to `http://127.0.0.1:8765` (see `vite.config.ts`).
- Map thumbnails/icons live in `public/maps/thumb/<key>.webp` and `public/maps/icon/<key>.webp`
  (credits in `public/maps/CREDITS.md`). Maps without an asset fall back to a gradient + map name.

If the backend is not up, the app shows a friendly panel
("Could not reach the local server…") with a **Try again** button — never a blank screen.

## Production build

```bash
npm run build      # tsc --noEmit && vite build  ->  generates web/dist/
npm run preview    # serves dist at http://localhost:4173 (no API proxy)
npm run typecheck  # type check only
```

In production, `dist/` is served by the FastAPI backend itself (with SPA fallback for the routes
`/partidas/:id`, `/biblioteca`, `/fila`, `/efeitos`, `/ajustes`).

## Environment variables

No variable is needed in the frontend. All requests use relative paths
(`/api/...`), so the same build works behind the Vite proxy (dev) or served by the backend.
To point the dev proxy at another address, change the `BACKEND` constant in `vite.config.ts`.

## Layout

```
web/
├─ index.html
├─ vite.config.ts          # React plugin + proxy /api, /maps, /files -> 127.0.0.1:8765
├─ tsconfig.json           # strict, noUnusedLocals/Parameters
├─ public/
│  ├─ favicon.svg
│  └─ maps/{thumb,icon}/   # map assets (webp) + CREDITS.md
└─ src/
   ├─ main.tsx             # bootstrap + ToastProvider/BrowserRouter/AppProvider
   ├─ App.tsx              # shell (Header/Footer), routes, splash and offline state
   ├─ api.ts               # typed fetch client + ApiError (extracts {detail}, needs_url, etc.)
   ├─ types.ts             # types for the docs/API.md contract
   ├─ styles.css           # global theme (mockup variables + components)
   ├─ context/
   │  ├─ ToastContext.tsx  # global toasts (success/error/info, auto-dismiss)
   │  └─ AppContext.tsx    # status, matches, library, jobs, presets/settings + polling
   ├─ hooks/
   │  ├─ useMatchDetail.ts # GET /api/matches/{id} with reload when a job finishes
   │  ├─ useSteamSync.ts   # POST /api/steam/sync (toast; 400 -> /ajustes)
   │  └─ useUploadDemo.ts  # POST /api/matches/upload (multipart `file`)
   ├─ utils/format.ts      # English dates, 1-decimal ADR, bytes, duration, pills, tags, jobs...
   ├─ components/          # Header, Footer, Icons (inline SVG), MapArt, Modal, JobParts...
   └─ pages/
      ├─ MatchesPage.tsx   # /partidas and /partidas/:id (list + detail)
      ├─ match/            # MatchDetailPanel + tabs (Highlights, Stats, Rounds, Files) + URL modal
      ├─ LibraryPage.tsx   # /biblioteca (grid + player modal + delete)
      ├─ QueuePage.tsx     # /fila (recent jobs)
      ├─ EffectsPage.tsx   # /efeitos (presets + top N + lead-in/out + resolution)
      └─ SettingsPage.tsx  # /ajustes (Steam, tools, about)
```

## Behaviour and decisions

- **Routes**: `/` redirects to `/partidas`; `/partidas` without an id automatically selects the
  most recent match and navigates to `/partidas/:id`. The route paths keep their original names
  as stable URLs.
- **Polling**: `GET /api/jobs?limit=50` every **1.2 s** while there is a `queued`/`running` job
  (every 4 s when idle, to pick up jobs started outside the app and keep badges/footer fresh).
  When an active job finishes, the app reloads matches, the selected detail, the library, the
  status and the settings; job errors become a toast with `job.error`.
- **Moment selection**: the "Auto (top N)" mode uses `settings.top_n`; turning it off keeps the
  current selection and allows manual picking; individual checkboxes work as an override. Clicking
  a timeline cell selects the round's first moment.
- **Render**: `POST /api/matches/{id}/render` with `{ moment_ids, preset, resolution }`; every
  returned job is tracked so completion triggers the refreshes even if it finishes between polls.
- **EDL**: "Export EDL" buttons are `<a download>` pointing to
  `/api/matches/{id}/edl?preset=…&moment_ids=a,b,c` (selected moments; without `moment_ids` the
  backend uses its own default).
- **Missing demo**: "Download demo" calls `POST /api/matches/{id}/download`; any 4xx (including
  `422 { needs_url: true }` and the `409` for an expired demo) opens the modal to paste a direct
  URL (`POST download { url }`) or upload a `.dem` through `/api/matches/upload`.
- **Upload**: creates a new match (`source: "upload"`) and navigates to it; the input accepts
  `.dem, .dem.gz, .dem.bz2, .dem.zst` (~500 MB limit validated on the client).
- **Steam credentials** (`/ajustes`): blank fields are not sent (they keep the current value);
  secrets are never pre-filled — we use `status.steam.api_key_set` / `auth_code_set` for the
  "already configured (leave blank to keep)" placeholders.
- **Formatting**: English dates ("Today, 21:40" / "Yesterday, 23:05" / "Dec 26, 19:44"), ADR and
  percentages with 1 decimal place (`Intl.NumberFormat('en-US')`), durations `m:ss`.
- **Layout**: designed for 1600×1000 (identical to the mockup) and usable from 1280 px without
  horizontal scrolling; below 1120 px the columns stack and the page scrolls normally.
- **Fallbacks**: map images with `onError` (thumbnail, icon and hero banner), clip thumbs with a
  gradient + map name, video with a friendly message, a match without a map uses "Match".
