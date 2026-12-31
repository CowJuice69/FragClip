# FragClip — API contract (v1)

Backend: FastAPI on `http://127.0.0.1:8765`. Frontend (Vite dev server) proxies `/api`, `/maps` and `/files` to it.
All JSON, UTF-8. Errors use `{"detail": "<message in English>"}` with a non-2xx status.
Requests are answered with `403` when `Host` is a foreign domain name, or when a write (`POST`/`PUT`/`DELETE`) carries an `Origin` other than the app itself (or the Vite dev server when running from source).
The Steam sign-in callback (`GET /api/steam/login/callback`) is a cross-site **top-level GET** from Steam: it passes the same `Host` check (no wider exception) and its query string is never logged or echoed back. The app redirects only to fixed local paths.
Steam sign-in is optional; FragClip never sees the user's password.
The UI language is **English**.

## Static assets

| Path | Content |
|---|---|
| `GET /maps/thumb/{map}.webp` | 640×360 screenshot of a CS2 map (e.g. `/maps/thumb/de_mirage.webp`) |
| `GET /maps/icon/{map}.webp` | 64×64 map icon (e.g. `/maps/icon/de_mirage.webp`) |

`map` keys look like `de_mirage`, `de_inferno`, `de_dust2`, `cs_office` … A few maps may not have assets: always handle `<img>` `onError` (hide it / fallback gradient + map name).
`GET /api/maps` returns `[{ "key": "de_mirage", "name": "Mirage", "thumb": true, "icon": true }]`.

## Domain objects

### MatchSummary
```json
{
  "id": "7700123456789012345",
  "share_code": "CSGO-abcde-fghij-klmno-pqrst-uvwxy",
  "map": "de_mirage",
  "map_name": "Mirage",
  "mode": "Competitivo",
  "played_at": "2026-12-27T21:40:00Z",
  "result": "win",
  "score_us": 13,
  "score_them": 9,
  "kills": 24,
  "deaths": 14,
  "assists": 6,
  "adr": 91.2,
  "hs_pct": 41.7,
  "player_name": "CowJuice",
  "status": "new | demo_ready | analyzed | rendered | expired | error",
  "source": "steam | manual | upload | cs2",
  "has_demo": true,
  "moments_count": 6,
  "clips_count": 3,
  "error": null,
  "created_at": "2026-12-27T21:55:00Z"
}
```
- `map`, `mode`, `played_at`, `result`, `score_*`, `kills`… are `null` until the demo is downloaded and parsed (only `id`, `share_code`, `source`, `status`, `has_demo`, `moments_count`, `clips_count`, `error`, `created_at` are always present).
- `mode` is a stored value: `"Competitivo"` (Competitive) or `"Wingman"`; the UI displays it as "Competitive" or "Wingman".
- `status` is computed by the backend: `error` if last error; `rendered` if clips>0; `analyzed` if moments exist; `demo_ready` if demo on disk; `expired` if demo link expired; else `new`.
- `moments_count` / `clips_count` are integers.

### Moment
```json
{
  "id": "m_7700123456789012345_1",
  "rank": 1,
  "score": 98,
  "title": "AWP ACE",
  "round": 17,
  "side": "attack",
  "tags": ["ACE", "CLUTCH 1v3", "AWP"],
  "kills": 5,
  "start_tick": 51234,
  "end_tick": 53210,
  "duration_s": 30.8,
  "lead_in_s": 4.0,
  "lead_out_s": 3.0,
  "featured_steamid": "76561198000000001",
  "featured_name": "CowJuice",
  "reason": "5 kills · ACE · clutch 1v3",
  "events": [
    { "tick": 51500, "type": "kill", "label": "kill 1/5", "weapon": "awp", "headshot": true, "victim": "x" }
  ]
}
```
- `rank` is 1-based after sorting by `score` desc. `side` is `"attack"` or `"defense"` (may be null). `tags` are short uppercase strings.
- `events[].type` ∈ `kill | round_end | bomb_planted | bomb_defused | bomb_exploded`.

### MatchDetail = MatchSummary + extra fields
```json
{
  "...MatchSummary fields...",
  "teams": {
    "CT": { "score": 13, "players": [PlayerStats] },
    "T":  { "score": 9, "players": [PlayerStats] }
  },
  "featured_steamid": "76561198000000001",
  "rounds": [
    { "index": 1, "winner": "CT", "result": "win", "start_tick": 1000, "end_tick": 7000, "has_moment": true }
  ],
  "moments": [ Moment ],
  "demo": { "path": "data/demos/7700….dem", "size_bytes": 81234567, "tickrate": 64, "downloaded_at": "2026-12-27T22:00:00Z" }
}
```
- `teams` is `null` if not analyzed. `CT`/`T` are the teams by **starting** side (rosters stay together after halftime); `score` is the total of rounds each team won. `result` in rounds = `"win" | "loss"` from the featured player's perspective. `moments` is `[]` if not analyzed. `demo` is `null` if no demo.
- `PlayerStats`: `{ "steamid", "name", "kills", "deaths", "assists", "adr", "hs_pct", "featured": true|false }`.

### Clip (library item)
```json
{
  "id": "c_0001",
  "match_id": "7700123456789012345",
  "moment_id": "m_7700123456789012345_1",
  "title": "AWP ACE",
  "map": "de_mirage",
  "map_name": "Mirage",
  "player_name": "CowJuice",
  "tags": ["ACE", "CLUTCH 1v3", "AWP"],
  "score": 98,
  "preset": "clean",
  "resolution": "1080p60",
  "duration_s": 30.8,
  "size_bytes": 12345678,
  "created_at": "2026-12-27T22:10:00Z",
  "url": "/api/library/c_0001/file",
  "thumb_url": "/api/library/c_0001/thumb"
}
```

### Job
```json
{
  "id": 12,
  "type": "render | download | analyze | tools_install",
  "status": "queued | running | done | error",
  "title": "Mirage — AWP ACE",
  "subtitle": "CS2 + HLAE · POV CowJuice · 1080p60",
  "progress": 0.62,
  "phase": "recording",
  "message": "clip 3 of 5 · 0:19 elapsed",
  "match_id": "7700123456789012345",
  "moment_id": "m_7700123456789012345_1",
  "clip_id": "c_0001",
  "error": null,
  "created_at": "2026-12-27T22:05:00Z",
  "started_at": "2026-12-27T22:05:02Z",
  "finished_at": null
}
```
- `progress` is 0..1 (float). `title`/`subtitle` are ready-to-display strings. `job.subtitle` while running describes what is happening (the queue card shows `title`, `subtitle`/`message`, progress bar and `%`).

## Endpoints

### `GET /api/status`
```json
{
  "version": "0.3.0",
  "user": { "steamid": "7656119…" | null, "name": "CowJuice" | null, "avatar": "https://avatars.steamstatic.com/…" | null, "signed_in": true },
  "steam": {
    "configured": true,
    "api_key_set": true, "auth_code_set": true, "steamid": "7656119…",
    "known_share_code": "CSGO-…" | null, "cursor": "CSGO-…" | null,
    "last_sync_at": "…" | null, "error": null,
    "error_code": null, "error_field": null,
    "suggested_share_code": "CSGO-…" | null
  },
  "tools": {
    "cs2": { "ok": true, "path": "C:/…/cs2.exe", "version": "14152" },
    "steam_running": true,
    "hlae": { "ok": true, "path": "…/HLAE.exe", "version": "v2.150.0" },
    "ffmpeg": { "ok": false, "path": null, "version": null },
    "plugin": { "ok": true, "path": "…/server.dll" },
    "gpu": { "name": "AMD Radeon RX 7600" },
    "agent": { "online": true }
  },
  "stats": { "matches": 12, "demos": 3, "clips": 5 }
}
```
`configured` = api_key + auth_code + steamid all present. `error_code` / `error_field` describe the last sync failure: `code` ∈ `wrong_share_code | wrong_api_key | wrong_auth_code | steam_unavailable` and `field` ∈ `match_token | auth_code | api_key | null` (null when Steam's answer cannot tell which code is wrong). `suggested_share_code` is the oldest share code derived from the recent matches already found for the signed-in account (used to prefill the optional sync "Match token"); it is `null` when signed out or when the record belongs to another account.

### Steam sign-in (OpenID 2.0) & recent matches
FragClip never receives the Steam password: the browser goes to `https://steamcommunity.com/openid/login` and comes back to the loopback callback. Sign-in stores only the SteamID64 plus the public profile name/avatar (`state.json` → `steam_signin`).
- `GET /api/steam/login` → `302` to Steam (`checkid_setup`). `openid.return_to` and `openid.realm` are built from the app's own loopback host and port (never from request headers; `return_to = http://<loopback>:<port>/api/steam/login/callback?state=<state>`). Sets the one-time `fragclip_steam_state` cookie: `HttpOnly; SameSite=Lax; Path=/api/steam; Max-Age=600`.
- `GET /api/steam/login/callback?state=…&openid.*` → validates `openid.mode=id_res`, `op_endpoint`, `return_to` (exact, including state), `claimed_id == identity` matching `https?://steamcommunity.com/openid/id/<17 digits>`, the required fields in `openid.signed`, nonce freshness/non-reuse and consumes the one-time state (bound to the cookie); then POSTs all `openid.*` fields back to Steam with `openid.mode=check_authentication` and requires the exact line `is_valid:true`. On success fetches the public profile `https://steamcommunity.com/profiles/<id>/?xml=1` (size-limited, DTD/entity declarations rejected, https avatars from Steam hosts only; failures still sign in with the SteamID alone). Always answers with a fixed local redirect: `303 /partidas?steam=connected` or `303 /partidas?steam_error=<code>` with `code` ∈ `state | expired | browser | cancelled | openid | nonce | verify | network`. Clears the state cookie.
- `POST /api/steam/logout` → clears the stored SteamID, name and avatar; matches and clips are kept. Response `{ "user": UserStatus }`.
- `UserStatus`: `{ "steamid": string|null, "name": string|null, "avatar": string|null, "signed_in": boolean }`.
- `POST /api/steam/recent-matches` (requires sign-in; Steam running and CS2 closed) → asks `boiler-writter` (started with only an output path) for `CMsgGCCStrike15_v2_MatchList` of the Steam client account, adds the matches **without downloading demos** and returns:
```json
{ "added": 2, "already_known": 1, "skipped": 0, "expired": 1, "total": 4, "matches": [MatchSummary] }
```
  - Each new match stores match id, date (`played_at`), map when available, demo URL (only `http(s)` on `replay*.valve.net`), and a share code derived from match id + reservation id + tv port; `source: "steam"`, `has_demo: false`. Existing matches are deduplicated by id (missing metadata is filled in). `expired` counts added matches without a usable demo link.
  - The response `matches` are the added ones. Errors: `{ "detail": "…", "code": "…" }` — `400 not_signed_in`; `404 no_recent_matches`; `409 account_mismatch` (the Game Coordinator answered for another account; nothing is added; also includes `steam_client_steamid`); `422 steam_closed | cs2_open | steam_restart | steam_offline | gc_unreachable | boiler_error | empty`; `502 invalid_response`. Nothing is downloaded until the user clicks **Download demo** on a match.

### Steam credentials & guided full-history sync
- `POST /api/steam/sync-setup` body `{ "api_key"?: string, "auth_code"?: string, "match_token"?: string }` (optional fields; whitespace in pasted text is ignored) → for the signed-in account only; the SteamID64 is never sent. Blank fields reuse the value already saved for the same signed-in account (so one broken code can be replaced alone). Tests the codes with **one** `GetNextMatchSharingCode` request (on `403`, one extra key-only `GetPlayerSummaries` request distinguishes a bad API key from a bad Authentication code); saves to the local credentials file and resets the cursor only on success. Response `200 { "steam": SteamStatus }` (secrets are never returned). Errors `{ "detail", "code", "field"? }`: `400` not signed in; `422 invalid_api_key | invalid_auth_code | invalid_share_code` (with `field` ∈ `api_key | auth_code | match_token`); `422 wrong_api_key | wrong_auth_code | wrong_share_code` (with `field`); `502 steam_unavailable` (no `field`; when a `403` cannot be attributed the detail says so instead of guessing).
- `DELETE /api/steam/credentials` ("Remove codes") → clears API key, Auth Code, match token, SteamID64 and cursor; response `{ "steam": SteamStatus }`. Signed-in identity is kept.
- `PUT /api/steam/credentials` body `{ "api_key"?: string, "steamid"?: string, "auth_code"?: string, "known_share_code"?: string }` → manual/advanced update (only provided fields change; empty string clears). Changing `steamid` clears the old account's Auth Code, starting share code and cursor. Returns `{ "steam": {…same as status.steam…} }`. Secrets are never returned.
- `POST /api/steam/sync` → walks the share-code chain from the cursor/match token and adds new matches (deduplicated by match id). Response `{ "added": 2, "total": 2, "matches": [MatchSummary] }`. `400` if not configured or the saved codes belong to another account; `502` on a sync error (`detail` explains; `status.steam.error_code` / `error_field` point at the field to update; matches already found are kept and nothing retries automatically).
- Signing in as another account clears the previous account's API key, Authentication code, match token, cursor and recent-match suggestion.
- `POST /api/matches/code` body `{ "share_code": "CSGO-…" }` → adds a single match by share code (decoded to match id). Response `{ "match": MatchSummary }`; `400` if invalid code.
- `POST /api/matches/upload` (multipart form field **`file`**: `.dem`, `.dem.gz`, `.dem.bz2`, `.dem.zst`, `.zip`, max ~600 MB) → saves the demo, parses metadata, adds a match (`source: "upload"`) and queues analysis. Response `{ "match": MatchSummary, "job": Job | null }` (`job` is `null` when the same demo content was already imported — dedupe by SHA-1). `400` when the file is not a valid CS2 demo, is corrupted/truncated or expands beyond 2 GB.

### CS2 replays folder (credential-free flow)
- `GET /api/cs2/replays` → `{ "dir": "C:/…/Counter-Strike Global Offensive/game/csgo/replays" | null, "dir_exists": true, "demos": [{ "name": "match730_….dem", "size_bytes": 81234567, "modified_at": "2026-12-28T01:00:00Z" }] }`. Lists the demo files the CS2 client itself downloaded (Watch → Your Matches → Download), newest first. `dir_exists` is `false` when the folder was never created; `dir` is still returned when CS2 is installed.
- `POST /api/cs2/import` body `{ "names"?: string[] }` (default: all files, newest first, max 25) → copies each demo into `data/demos` (decompressing when needed, dedupe by content hash), creates matches with `source: "cs2"` and queues analysis. Response `{ "dir": "…", "found": 2, "imported": [{ "match": MatchSummary, "job": Job }], "skipped": 1, "errors": [] }`. `404` when the CS2 replays folder does not exist.

### Matches
- `GET /api/matches?query=&mode=` → `{ "matches": [MatchSummary] }` (newest first).
- `GET /api/matches/{id}` → `MatchDetail`.
- `POST /api/matches/{id}/analyze` body `{ "steamid"?: "7656…" }` (optional featured player override) → `{ "job": Job }` (202). `404` unknown match, `409` if no demo on disk.
- `POST /api/matches/{id}/download` body `{ "url"?: "https://…/file.dem.bz2" }` → `{ "job": Job | null, "message"?: string }`.
  - If a demo already exists → `200 { "job": null, "message": "Demo is already available" }`.
  - If the demo URL can't be resolved automatically and no `url` was given → `422` `{ "detail": "…", "needs_url": true }`; the UI then asks for a direct URL or upload.
  - An expired Valve link sets the match `error` to `expired` when the job runs; a failed pasted `url` never does, so the automatic download can still be tried.
- `POST /api/matches/{id}/render` body `{ "moment_ids"?: string[], "preset"?: "clean", "resolution"?: "1080p60" }` → `{ "jobs": [Job] }` (202). Default `moment_ids` = top 5 by rank. `409` if not analyzed; `422` if no demo.
- `GET /api/matches/{id}/edl?preset=clean&moment_ids=m_..,m_..` → EDL JSON document (download-friendly, `Content-Disposition: attachment` optional). `404` if not analyzed.

### Jobs & queue
- `GET /api/jobs?limit=50` → `{ "jobs": [Job], "running": Job | null, "queued": 3 }` (jobs newest first; `queued` = count of jobs with status `queued`).
- Job types & phases (for UI copy): `download` (phases `resolving`, `downloading`, `extracting`, `analyzing`), `analyze` (`parsing`, `scoring`), `render` (`queued`, `preparing`, `recording`, `composing`, `done`), `tools_install` (`downloading`).

### Library
- `GET /api/library` → `{ "clips": [Clip] }` newest first.
- `GET /api/library/{id}/file` → `video/mp4` (supports HTTP Range for `<video>` seeking).
- `GET /api/library/{id}/thumb` → JPEG poster.
- `DELETE /api/library/{id}` → `204`.

### Presets, settings, tools
- `GET /api/presets` →
```json
{
  "presets": [
    { "id": "clean", "name": "Clean", "description": "Raw clip with a soft fade and a discreet title. Great for sharing the moment without distractions." },
    { "id": "flash", "name": "Flash", "description": "Clean + a quick white flash on every kill by the featured player." },
    { "id": "hype", "name": "Hype", "description": "Stronger flash, dark vignette on the edges and a bold title — montage energy." }
  ],
  "resolutions": [
    { "id": "1080p60", "label": "1080p60", "width": 1920, "height": 1080, "fps": 60 },
    { "id": "720p60", "label": "720p60", "width": 1280, "height": 720, "fps": 60 }
  ]
}
```
- `GET /api/settings` → `{ "default_preset": "clean", "default_resolution": "1080p60", "top_n": 5, "lead_in_s": 4.0, "lead_out_s": 3.0, "auto_check_updates": true }`
- `PUT /api/settings` (partial body of the above; `auto_check_updates` is a strict boolean, other types are rejected with `422`) → updated settings object.
- `POST /api/tools/install` body `{ "tool"?: "all" | "hlae" | "ffmpeg" | "plugin", "force"?: false }` → `{ "job": Job }` (202). Installs missing tools into `data/tools/` (HLAE from GitHub releases, FFmpeg build, CS2 server plugin). `400` when already installed, unless `force` is `true` (reinstall with the latest version).

### In-app updater
All update endpoints are state-changing (`POST`) and go through the same local-only protection as every other write: foreign `Host` headers and cross-site `Origin` values get `403`. **No endpoint accepts a URL, a path or a version to install**: the release, the asset and the target folder are chosen by the backend from the cached GitHub answer.

`UpdateStatus` (returned by every endpoint below, directly or as `"update"`):
```json
{
  "current_version": "0.3.0",
  "packaged": false,
  "install_supported": false,
  "install_blocked_reason": "FragClip is running from a source checkout, ..." | null,
  "checked_at": "2026-12-31T12:00:00Z" | null,
  "last_check_error": null,
  "latest": UpdateReleaseInfo | null,
  "available": UpdateReleaseInfo | null,
  "prerelease": true,
  "dismissed_version": null,
  "auto_check": true,
  "releases_url": "https://github.com/CowJuice69/FragClip/releases",
  "install": {
    "phase": "idle", "progress": 0.0, "message": "", "error": null, "error_code": null,
    "target_version": null, "release_url": null
  }
}
```
- `UpdateReleaseInfo`: `{ "version": "0.3.0", "tag": "v0.3.0", "name": "FragClip 0.3.0", "notes": "...markdown...", "prerelease": true, "published_at": "..." | null, "release_url": "https://github.com/CowJuice69/FragClip/releases/tag/v0.3.0", "size": 86527456 }`. `latest` is the newest release on GitHub when it is newer than this build (SemVer ordering: `0.10.0 > 0.9.0`, `0.3.0 > 0.3.0-beta.1`); `available` is `latest` unless that version was hidden with `Later`. Pre-releases are included and flagged `prerelease: true`; drafts, releases with an invalid tag and releases without the exact `FragClip-<version>-win64.zip` asset are ignored.
- `install.phase`: `idle | starting | downloading | verifying | extracting | restarting | error`. `progress` is 0..1 while downloading. After `restarting`, the old server stops within about a second, the helper swaps the program files and starts the new version; the browser page should poll `GET /api/health` and reload when `version` differs from the version the page was loaded with.
- `install.error_code`: `busy` (a job is running/queued or CS2 is open), `read_only`, `source_checkout`, `no_checksum`, `checksum_disagreement`, `bad_sums`, `hash_mismatch`, `size_mismatch`, `bad_zip`, `unsafe_archive`, `archive_too_large`, `bad_manifest`, `version_mismatch`, `bad_package`, `download_failed`, `rolled_back`, `helper_aborted`, `no_update`, `busy_install`, `restarting`, `error`.
- `GET /api/update` → `UpdateStatus`. Reads the cache in `data/update/cache.json`; never contacts GitHub.
- `POST /api/update/check` → `UpdateStatus` plus `"check": { "ok": true|false, "error": string|null, "error_code": "offline|timeout|rate_limited|http_error|bad_response"|null }`. Always asks GitHub (`GET https://api.github.com/repos/CowJuice69/FragClip/releases?per_page=20`, User-Agent `FragClip-updater`, short timeout) and updates the cache; this is the only check that reports errors. The automatic check at start is silent and runs at most once per 6 hours (`auto_check_updates` turns it off).
- `POST /api/update/install` (empty body; any extra fields are ignored) → `202 { "update": UpdateStatus }`. Refusals are `409 { "detail": "...", "code": "...", "update": UpdateStatus }`: source checkout (`source_checkout`, notice + link only), busy (`busy`, the message names the running job or CS2), read-only folder (`read_only`, message suggests GitHub Releases), nothing newer known (`no_update`), already downloading (`busy_install`) or already restarting (`restarting`). While downloading, the release zip and `SHA256SUMS.txt` are fetched from GitHub hosts only (HTTPS, every redirect hop checked, size limit). The SHA-256 of the zip must match the GitHub asset digest and `SHA256SUMS.txt` when present; if neither exists, or they disagree, nothing is installed. The zip is extracted beside the app folder with zip-slip/absolute path/symlink/size checks and validated (`update-manifest.json` version, `FragClip.exe`, `_internal/web/dist/index.html`). The worker re-checks busy jobs, CS2 and folder writability right before hand-over.
- `POST /api/update/cancel` → `{ "update": UpdateStatus }` while `starting | downloading | verifying | extracting` (phase returns to `idle` with `message: "Update cancelled."` and staging is removed); `409` otherwise (`not_downloading`, `restarting`).
- `POST /api/update/dismiss` body `{ "version": "0.3.0" }` → `{ "update": UpdateStatus }`. Marks that version as seen (`Later`): `available` becomes `null` until a newer release appears; `latest` and the Settings → Updates card still show it.
- **Hand-over gate:** from the moment the install worker hands over to the helper until the process exits (or the hand-over is cancelled), every endpoint that queues a job answers `409 { "detail": "FragClip is restarting to install an update, so new jobs cannot be started. Try again in a moment.", "code": "update_restarting" }` (`jobs.manager.submit` raises `updater.HandoverInProgress`; the gate and the last busy check are one atomic step). After a short delay (`RESTART_EXIT_DELAY_S`, so the HTTP response can flush) the worker looks once more for running work (for example CS2 opened meanwhile): if found, it writes `abort.flag` in the update folder, the waiting helper exits without touching anything, the staging folder is removed, the gate is released and `install` becomes `phase: "error"`, `error_code: "busy"` with the reason and "Nothing was changed." Otherwise the worker stops the job worker thread, flushes SQLite (`PRAGMA wal_checkpoint(TRUNCATE)`) and exits; the gate stays closed.

#### How the swap works (implementation notes)

- **Update folder:** `<parent of app>\.fragclip-update-<sha1(app folder name)[:8]>` - beside the app, same volume, ASCII-only name. It holds `helper.ps1` (copied from the build), `job.json`, `journal.json`, `new/` (validated staging), `backup/` (old program entries during the swap), `helper.log`, later `restore-job.json`. Nothing is copied to `%TEMP%` any more; at start, old `%TEMP%\fragclip-update-helper-*` folders (real folders with exactly that prefix, never links/junctions, older than one day) are removed.
- **Helper start:** `System32\WindowsPowerShell\v1.0\powershell.exe` resolved through `kernel32.GetSystemDirectoryW` (Python via ctypes) / `GetSystemDirectoryW` (helper via `Add-Type`) only - never `PATH`, the current folder or `%SystemRoot%`. Started hidden (`CREATE_NO_WINDOW`, `-WindowStyle Hidden`, stdout/stderr to NUL, working directory `%TEMP%`) so Windows can delete the update folder while the helper runs from it. `cmd.exe` and `taskkill.exe` used by the helper come from the same real System32 folder. A named mutex per update id keeps the swap helper and a manually started restore helper from working on the same files.
- **Journal states:** `armed` → `swapping` (moving old entries into `backup/`; entries the old version does not have are recorded in `absent`) → `placing` (moving new entries from `new/` into the app, **`FragClip.exe` last**) → `verifying` → `done`. On failure: `rolling_back` → `rolled_back`, or `rollback_failed` if the restore itself could not finish. `aborted` = nothing was moved (timeout, another instance, unsafe entry, or the app's `abort.flag`). Every step is written atomically (temp file + replace with retries).
- **Rollback (idempotent, used for failures and for recovery):** for every manifest entry, a copy in `backup/` is restored (a new file at that name is removed first); an entry listed in `absent` is deleted from the app folder if present; every other entry is an untouched old file and is left alone. Because deletion depends only on `absent` (never on what has already been restored), running the rollback twice - or after a power loss at any step of a rollback - leaves the old version complete. New-only entries such as `update-manifest.json` are always in `absent`.
- **Visible restore command:** before the first move the helper writes `RESTORE FRAGCLIP.cmd` (pure ASCII) into the app folder and `restore-job.json` into the update folder. The batch file runs `start "" /b "<System32 PowerShell>" ... -File "%~dp0..\<update folder>\helper.ps1" "%~dp0..\<update folder>\restore-job.json"` and exits, so it reaches the update folder through `%~dp0` even when the app path contains spaces or non-ASCII characters. Run by hand (double-click) it starts the helper in `recover` mode: roll back, remove the restore command, start the previous version. The swap helper removes it after a healthy start, after a completed rollback, or on abort; `startup_recovery` removes leftover copies when it consumes the journal. It is never a valid manifest entry.
- **Next start (`updater.startup_recovery(config.ROOT)` in the launcher, packaged build only):** no journal → remove stale update folder and restore command; `armed` with a live helper → exit ("an update is being installed"); `armed` with a dead helper → nothing was moved, clean up; `swapping/placing/verifying/rolling_back/rollback_failed` → if this process was started by the helper (env `FRAGCLIP_UPDATE_TOKEN` matches the journal id and the helper is alive, state `placing`/`verifying`) it is a supervised start, otherwise the helper is started in `recover` mode with `wait_pid` = this PID and the launcher exits at once (if no helper can be started, a synchronous idempotent rollback runs in-process); `done/rolled_back/aborted/failed` → clean up, and for `rolled_back`/`aborted` surface the stored message once as the next `install.error` (`error_code: "rolled_back"` / `"helper_aborted"`). `config.ROOT` (folder of `FragClip.exe`) and `updater.app_dir()` are the same folder also when `data/` and `config/` fall back to `%LOCALAPPDATA%\FragClip\`.
- **Automatic checks:** the backend runs one silent check shortly after start and then a daemon tick every 60 s; `check_for_update(manual=False)` itself enforces the setting and the 6-hour interval, so an app left open for days picks up new releases too.

## Notes for the frontend
- Poll `GET /api/status` on mount; poll `GET /api/jobs` every 1.2 s while any job is `queued`/`running`; when a job finishes, refresh `/api/matches`, the selected match detail and `/api/library`.
- Treat the API as source of truth; optimistic UI only for checkbox selection.
- "PC agent online" chip: show `Tools ok` when `status.tools.hlae.ok && status.tools.ffmpeg.ok && status.tools.cs2.ok`; otherwise "Tools pending" (amber) → link to `/ajustes`.
- All user-facing strings in **English**.
- Update state is shared by the banner and Settings → Updates (`web/src/context/UpdateContext.tsx`: one `GET /api/update` on mount, a few refreshes during the first minute, then every 30 minutes and whenever the tab becomes visible again; every ~600 ms while `install.phase` is `starting|downloading|verifying|extracting|restarting`). A manual check in Settings therefore updates the banner at once. After `restarting` poll `GET /api/health` until `version` changes (then reload; if the old version answers again the swap was rolled back and `/api/update` carries the `rolled_back` error). Hide the banner with `Later` (`POST /api/update/dismiss`); in a source checkout the banner and the Settings card show an **Open GitHub Releases** link instead of an install button.
