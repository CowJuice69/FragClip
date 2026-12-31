<div align="center">

<h1><img src="web/public/favicon.svg" alt="" width="40"> FragClip</h1>

### Turn your CS2 demos into POV clips with the real HUD — free, on your own PC. Steam sign-in is optional; FragClip never sees your password.

[![License: MIT](https://img.shields.io/badge/license-MIT-ff8a2a?style=for-the-badge)](LICENSE)
[![Version](https://img.shields.io/badge/version-0.2.0-ff8a2a?style=for-the-badge)](#get-started)
[![Release](https://img.shields.io/github/v/release/CowJuice69/FragClip?include_prereleases&style=for-the-badge&label=release)](https://github.com/CowJuice69/FragClip/releases)
[![CI](https://img.shields.io/github/actions/workflow/status/CowJuice69/FragClip/ci.yml?branch=master&style=for-the-badge&label=CI)](https://github.com/CowJuice69/FragClip/actions/workflows/ci.yml)
[![Windows 10/11](https://img.shields.io/badge/Windows-10%20%7C%2011-2f81f7?style=for-the-badge&logo=windows11&logoColor=white)](#get-started)
[![No telemetry · 100% local](https://img.shields.io/badge/no%20telemetry%20%C2%B7%20100%25%20local-2f81f7?style=for-the-badge)](#privacy)
[![Support me on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/cowjuice69)

<img src="docs/screenshots/matches.png" alt="FragClip Matches screen: match list, detected moments, round timeline and the Generate highlights button" width="900">

*Pick the moments, adjust the preset and click **Generate highlights** — the rest happens on your PC.*
</div>

## ✨ What is FragClip?

**FragClip** takes your Valve matchmaking matches, downloads the demo, finds the best moments — multi-kills, clutches, AWP shots, wallbangs… — and renders clips in **POV with the real CS2 HUD**.

Everything runs on your computer, through a local web UI at `http://127.0.0.1:8765`:

- 🎯 **Automatic moments** — FragClip analyzes the demo and scores every play; you pick the best ones or leave it on **Auto (top 5)**.
- 🎬 **POV clips with the real HUD** — CS2 is launched through **HLAE** on a separate, isolated desktop, and **FFmpeg** assembles the final video with title, fades and effects.
- 🔐 **Steam sign-in (optional)** — sign in on Steam's own page and click **Find my recent matches** to list your latest Valve Matchmaking matches without any key or code, then download only the demos you want. FragClip never sees your password and only receives your public SteamID (plus public name and avatar).
- 📥 **Hassle-free demos** — without signing in you can still import from CS2, drag and drop a `.dem` or paste a **share code**. An optional guided step (**Keep my full match history in sync**) adds older matches on demand.
- 🎨 **Three clip styles** — `Clean`, `Flash` and `Hype`, in 1080p60 or 720p60.
- 🗂️ **Everything organized** — render queue, library with a built-in player, round timeline, team stats and EDL export.
- 🔒 **100% local** — no cloud, no subscription and no telemetry.

> **Status (v0.2.0, pre-release):** first public download. Demo analysis, the English UI, optional Steam sign-in, **Find my recent matches** and the guided sync codes are implemented; Steam sign-in was confirmed by the owner against a real Steam account. **Not yet confirmed:** recording a clip end to end with CS2 + HLAE on a real match, and **Find my recent matches** / the guided sync codes with a real match. See the details in [For developers](#dev) and the [v0.2.0 release notes](docs/releases/v0.2.0.md).

<a name="get-started"></a>
## 🚀 Get started in 4 steps

> **Requirements:** Windows 10/11 x64 · dedicated GPU (tested on AMD RX 7600) · CS2 installed through Steam. Steam must be running to render, and to list recent matches or download demos through the Game Coordinator (with CS2 closed). Steam sign-in is optional; FragClip never sees your password. API keys and Authentication codes are optional, entered by you for the full-history sync, and stored only on this PC.

1. **Download the portable app.** Get `FragClip-0.2.0-win64.zip` from the [Releases page](https://github.com/CowJuice69/FragClip/releases) (v0.2.0 is a pre-release, so use `/releases`, not `/releases/latest`). Extract it anywhere (e.g. `Documents\FragClip`) and run `FragClip.exe` — nothing to install. The executable is **not digitally signed**, so Windows SmartScreen may warn you: click **More info → Run anyway**. The browser opens at `http://127.0.0.1:8765` (if the port is busy, the app uses the next free one; if FragClip is already open, it just reopens the page). Your data — demos, clips and database — lives in `data\`, next to `FragClip.exe`. Prefer to build it yourself? See **Run from source** in [For developers](#dev).
2. **Install the tools once.** In **Settings → Tools**, click **Install tools**. FragClip downloads HLAE, FFmpeg and the CS2 plugin from the official sources into `data\tools\`.
3. **Bring in a demo.** In **Matches**, pick one of the options:
    - **Sign in through Steam → Find my recent matches** — the browser goes to Steam's own page; after you sign in, click **Find my recent matches** (Steam running, CS2 closed). Your latest Valve Matchmaking matches are listed without typing any key or code; open a match and click **Download demo**. Nothing is downloaded until you choose.
    - **Keep my full match history in sync (optional)** — in **Settings → Sync codes**, add a **Match token**, an **Authentication code** and a **Steam Web API key** (each with a link to the official Steam page and a "Where to look" example; the Match token is prefilled with the oldest one from your recent matches). FragClip tests them with one Steam request before saving, then walks older matches on demand. Not needed for **Find my recent matches**.
    - **Import from CS2** — download the demo in-game under **Watch → Your Matches → Download** and click **Import from CS2**.
    - **Upload demo** — drag and drop a `.dem` (or `.dem.gz`, `.bz2`, `.zst`, `.zip`) onto the screen, or click **Upload demo**.
    - **Paste share code** — add the match with the `CSGO-…` code and, on the match screen, click **Download demo** with Steam running and CS2 closed. FragClip resolves the link through the Game Coordinator using the local Steam session.
4. **Generate your clips.** Open the match, review the moments in **Highlights**, adjust **Effects** and **Output** and click **Generate N highlights**. Follow along in the **Render queue**; finished clips show up in **Library** and in `data\clips\`.

> 💡 **Updating:** releases after v0.2.0 include an in-app updater — see [Updating FragClip](#updates). **v0.2.0 itself has no updater, so v0.2.0 users must update by hand once:** download the new zip from the [Releases page](https://github.com/CowJuice69/FragClip/releases), close FragClip and extract the zip into the same folder (overwrite `FragClip.exe` and `_internal\`) — your `data\`, `config\` and other folders are kept. The zip never contains user data or credentials.

<a name="updates"></a>
## 🔄 Updating FragClip

> **v0.2.0 users must update by hand once:** v0.2.0 was published before the updater existed, so it cannot update itself. From the first release that ships the updater onward, updates happen in the app.

**How it works (portable `FragClip.exe` build only):**

1. **Check.** Shortly after start, FragClip asks GitHub Releases (`api.github.com/repos/CowJuice69/FragClip/releases`, at most once every 6 hours) for the newest version, with a generic `FragClip-updater` user agent and no information about you or your PC. It picks the highest version (not the first item in the list: `0.10.0` is newer than `0.9.0`, `0.3.0` is newer than `0.3.0-beta.1`), includes pre-releases and labels them **pre-release**, and ignores drafts, invalid tags and releases without the exact `FragClip-<version>-win64.zip` file. Turn the automatic check off in **Settings → Updates**; **Check for updates** there always asks GitHub and tells you what went wrong when offline or rate-limited (the automatic check stays silent).
2. **Banner.** When a newer version exists, a discreet banner appears under the header: **FragClip X is available** with a **Release notes** link, **Download and install** and **Later**. **Later** hides that version until an even newer one appears.
3. **Download and verify.** FragClip downloads the release zip from GitHub over HTTPS only (GitHub hosts only, every redirect checked, size limit) with live progress and **Cancel**. The archive's SHA-256 must match **both** the GitHub asset digest and `SHA256SUMS.txt` when present; if neither exists, or they disagree, nothing is installed. It is extracted into a new folder *beside* the app (never over your files) with checks against zip-slip, absolute paths, symlinks/reparse points and oversized content, and the package is validated (`update-manifest.json` version, `FragClip.exe`, bundled UI).
4. **Swap.** The running app cannot replace itself. A small helper (`update_helper.ps1`, copied to your temp folder, started hidden — no window, no admin rights) waits for the exact old process to exit, moves only the program files listed in the release manifest (`FragClip.exe`, `_internal\`, `README.txt`, `LICENSE`, `THIRD_PARTY_NOTICES.txt`, `MAP_CREDITS.md`, `update-manifest.json`) to a backup folder beside the app, moves the new ones in, starts the new version with `--no-browser --port <same port>` and waits until `/api/health` answers with the new version. Only then is the backup removed. If anything fails (the new version does not start or does not answer correctly), the backup is restored and the old version is started again; the banner tells you why.
5. **Your data is never touched.** Settings, clips, demos, downloaded tools, the database, logs and credentials live in `data\` and `config\` (inside the app folder when it is writable, otherwise in `%LOCALAPPDATA%\FragClip\`). They are not in the release manifest, so the swap never renames, replaces or deletes them.
6. **When it refuses.** The update is not installed while a recording/render, download, analysis or tools job is running or queued, or while Counter-Strike 2 is open — the message says which one. A **read-only** app folder (or one that needs administrator rights) cannot be swapped automatically: FragClip says so and offers the GitHub Releases link instead. Running from a **source checkout** only shows the notice and link, never replaces files. A second instance using the same folder makes the helper abort before changing anything. If the power goes off in the middle of a swap, the next start recovers: an interrupted swap is rolled back and the previous version is started again.
7. **After the restart** the swap starts the new backend without opening a new browser tab; the page you already have open reloads itself as soon as it sees the new version.

**Manual update (any version):** download the zip from the [Releases page](https://github.com/CowJuice69/FragClip/releases), close FragClip, extract it into the same folder (overwrite the program files) or into a new folder next to it. Keep `data\` and `config\` (and any other folder such as `logs\`). Notes are logged in `data\logs\app.log`.

## 🎨 Inside the app

<p align="center">
  <img src="docs/screenshots/statistics.png" alt="FragClip Stats tab with both teams, K/D/A, ADR and HS%" width="445">
  <img src="docs/screenshots/effects.png" alt="FragClip Effects page with the Clean, Flash and Hype presets" width="445">
</p>

**Effect presets**

| Preset | What it does | Best for |
|---|---|---|
| `Clean` | POV clip with a fade and a discreet title at the bottom. | Sharing the moment without distractions. |
| `Flash` | Clean + a quick white flash on every kill. | Highlighting every frag. |
| `Hype` | Stronger flash + vignette + bold title. | Montage energy. |

The default output is **1080p60** (also available in **720p60**). The **Stats** tab shows K/D/A, ADR and HS% for both teams; the **Round timeline** lets you click a round with a moment to jump straight to it. Every selection can be exported as an **EDL (JSON)** with the **Export EDL** button, including ticks, events and effects used.

<a name="privacy"></a>
## 🔒 Privacy and network

FragClip runs entirely on your machine and **sends no data to any server of ours** (there is no telemetry). Steam sign-in is optional; FragClip never sees your password. The only network connections are:

| When | Destination |
|---|---|
| Sign in through Steam (optional) | `steamcommunity.com` (OpenID 2.0 `login` / `check_authentication` and the public profile `profiles/<id>/?xml=1`) |
| Find my recent matches (signed in, on click) | Steam Game Coordinator via `boiler-writter` (local session); no Web API key is used |
| Full-history sync (optional, on click) | `api.steampowered.com` (`ICSGOPlayers_730/GetNextMatchSharingCode`; `ISteamUser/GetPlayerSummaries` only to tell a rejected API key from a rejected Authentication code) and `steamcommunity.com` (profile after a sync) |
| Download demo | `replay*.valve.net` (includes resolving the demo by share code through the Game Coordinator via `boiler-writter`) |
| Install tools | GitHub (`advancedfx/advancedfx`, `akiver/boiler-writter`), `gyan.dev`/GitHub (FFmpeg), `raw.githubusercontent.com` (CS2 plugin) and `api.github.com` (HLAE release check) |
| Check for updates (automatic shortly after start, at most once every 6 hours, or on click) | `api.github.com` (`repos/CowJuice69/FragClip/releases?per_page=20`) with the generic User-Agent `FragClip-updater` only — no account, machine name or path data. Saved in `data/update/cache.json`; turn it off in **Settings → Updates** |
| Download and install an update (only when you click it) | `github.com` (release zip `FragClip-<version>-win64.zip` and `SHA256SUMS.txt`), following redirects only to GitHub's own hosts (`objects.githubusercontent.com`, `release-assets.githubusercontent.com`) |

**What is stored where:** signing in stores only your SteamID64 plus the public profile name and avatar (`data/state.json`). Optional sync codes (Steam Web API key, Authentication code, match token) live only in `config/credentials.local.json` (or `credentials.local.json` in the portable build's config folder), are never returned by the API, never logged, and are masked in the UI after saving. If you sign in with another account, the previous account's codes and cursor are discarded.

<details>
<summary><b>🔄 I want my full match history in sync (optional)</b></summary>

<br>

Without any codes, after signing in you can use **Find my recent matches** to list the latest Valve Matchmaking matches of the Steam client account. That already covers most use — the codes below are only for walking older matches on demand.

**Guided step (recommended):** in **Settings → Sync codes** (**Keep my full match history in sync**), paste:

| Field | Where to get it |
|---|---|
| **Match token** | One share code of a match you played (`CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX`). Prefilled with the oldest token from your recent matches; replace it with an older one to go further back. |
| **Authentication code** | Steam Help → *Access to Your Match History* (`AAAA-AAAAA-AAAA`), at https://help.steampowered.com/en/wizard/HelpWithGameIssue/?appid=730&issueid=128 |
| **Steam Web API key** | https://steamcommunity.com/dev/apikey (this Steam endpoint requires a key) |

Your SteamID64 comes from the sign-in, so you never type it. FragClip tests the codes with **one** Steam request before saving and shows distinct errors for a wrong API key, a wrong Authentication code, a wrong Match token, or Steam being unavailable. **Remove codes** clears them again. The manual fields (including SteamID64) remain under **Settings → Advanced**.

**How it works:** the Steam Web API has no "list matches" call for CS2. The only endpoint is `ICSGOPlayers_730/GetNextMatchSharingCode`, which returns **the next share code** after a known share code (`knowncode`) using the `auth_code`. FragClip walks that chain forward, stores the cursor and adds the new matches (deduplicated against the ones already in your list).

</details>

<a name="faq"></a>
## ❓ Tips and common issues

**Windows SmartScreen says the app is not recognized.**
`FragClip.exe` is not digitally signed yet. Click **More info → Run anyway**.

**Find my recent matches says it cannot find anything.**
Check that Steam is running and logged in, and that CS2 is closed (the Game Coordinator only accepts one connection). If Steam is logged in to a different account than the one you signed in with, FragClip warns you and adds nothing — sign in with that account, or switch accounts in Steam. Matches appear without downloading anything; open one and click **Download demo** to fetch the demo (Valve keeps demo links for about 1 month, so old matches may show **Demo expired**).

**I can't download the demo by share code.**
Check that Steam is running, CS2 is closed and the account owns CS2. The download uses the Game Coordinator via `boiler-writter` (the local Steam session). If it can't resolve automatically, the app offers to take a direct URL or upload the `.dem` file. Valve demo links expire after about 1 month.

**The render failed or `playdemo` stays on the game menu.**
CS2 does not play demos recorded on older builds. Use a demo recorded on the current build. If the game just received a patch, click **Reinstall** next to HLAE in **Settings → Tools** and try again.

**The render takes a long time.**
That's normal: each clip launches CS2, seeks to the moment in the demo and records at near real time — from tens of seconds to a few minutes per clip. The queue processes one job at a time. Close CS2 before generating clips (the render won't even start with the game open) and don't play while it records; the first render on a new CS2 profile can also take longer (shader compilation).

**The clip came out without audio.**
This can happen rarely; the final clip is still generated without audio. Worth checking whether the Windows audio output is muted or on a disconnected device and trying again.

**Where are my data and clips?**
In `data\`, inside the project folder (or next to `FragClip.exe` in the portable build) — demos, clips in `data\clips\`, database in `data\app.db` and logs in `data\logs\`. If the executable's folder is not writable, the app uses `%LOCALAPPDATA%\FragClip\`.

**Do I need a Steam account, API key or Auth Code?**
No. Steam sign-in is optional; FragClip never sees your password. **Import from CS2**, **Upload demo** and **Paste share code** ask for no credentials at all. Signing in through Steam (on Steam's own page) is what enables **Find my recent matches** without any key or code. The API key, Authentication code and match token are only needed for the optional full-history sync — see [Privacy and network](#privacy) above.

**Does it only work with Valve matches?**
Yes, in the automatic flow (Premier/Competitive/Wingman via share code). For FACEIT, ESEA or other platforms, upload the `.dem` manually. The POV is the featured player: the configured SteamID (if credentials exist) or the match's top fragger.

**Does FragClip touch my account or my CS2 config?**
CS2 is always launched with `-insecure` and an isolated profile (`data/cs2-cfg`); your real config is not touched. The CS2 plugin is only installed during recording and `gameinfo.gi` is restored at the end, including on error or timeout; if FragClip is closed mid-render, cleanup happens the next time it starts. Even so, don't use the app while connected to VAC-secured servers.

## 🧱 Known limitations (v0.2.0)

- **Pre-release:** recording a clip end to end with CS2 + HLAE has not been confirmed on a real match, and **Find my recent matches** and the guided sync codes have not been confirmed with a real match. Steam sign-in itself was confirmed by the owner.
- Valve matchmaking only. FACEIT/ESEA can be used by uploading the `.dem`/`.gz` manually.
- Steam sign-in lists the recent matches of the Steam account logged in to the local Steam client (the Game Coordinator limit); older matches need the optional full-history sync with codes. Nothing is fetched in the background: **Find my recent matches** and **Sync** run only when you click. Demos are never downloaded automatically.
- If the Steam client is logged in to a different account than the signed-in one, recent matches are not added (FragClip warns instead of mixing accounts).
- Detected moments: 2+ kills by the featured player in the same round (clustered with up to 15 s between them) or any won 1vN clutch.
- The render records only the featured player's POV — no camera switching, slow motion, vertical 9:16 or music. The EDL already includes those fields for future evolution.
- The portable executable is not digitally signed (SmartScreen may ask for confirmation).
- **In-app updates:** v0.2.0 has no updater — v0.2.0 users must update by hand once to the first release that includes it. Automatic installation only works in the portable `FragClip.exe` build (from a source checkout the banner only shows the notice and link). It is refused while a job is running or queued, while CS2 is open, when the app folder is read-only (download the zip from GitHub instead) and when a checksum is missing or does not match. The swap helper is a PowerShell script started hidden and the exe is still unsigned, so SmartScreen or an antivirus may comment on the new executable. The updater has been exercised with the real helper, tiny stand-in apps and the real packaged build (swap and rollback in a temp copy); it has not yet downloaded a release from GitHub in the wild or been run on a machine other than the development one.
- The "match date" only appears when the Game Coordinator returns `matchtime` or when the demo is analyzed from an upload (in that case the date added is used).
- If the raw clip comes out without audio (rare), the final clip is generated without audio.
- The first render on a new CS2 profile usually takes longer.

<a name="dev"></a>
## 🧑‍💻 For developers

<details>
<summary><b>Run from source</b></summary>

<br>

Requires **Python 3.12+** (tested with 3.14) and **Node.js 20+**.

```powershell
cd FragClip
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# frontend (once; builds web/dist)
cd web
npm install
npm run build
cd ..

# start the app (local server + opens the browser)
.\.venv\Scripts\python.exe -m fragclip.launcher
# or: .\.venv\Scripts\python.exe -m fragclip   (no automatic browser open)
```

`python -m fragclip.launcher --help` accepts `--port`, `--host` and `--no-browser`. To develop the frontend with hot reload: `cd web && npm run dev` (Vite at `http://localhost:5173`, proxying the API on 8765).

To build the portable version locally:

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe scripts\build_release.py
```

The build also writes `update-manifest.json` into `dist\FragClip\` and bundles `fragclip\update_helper.ps1` in `_internal\fragclip\`. The manifest names the app version and the exact top-level program entries an in-app update may replace; only entries listed there (never `data\`, `config\`, `logs\` and other user data) are swapped. After building `dist\FragClip\FragClip.exe`, run `.\.venv\Scripts\python.exe -m pytest tests\test_update_real_build.py` to exercise a real swap with that packaged build in a temp copy (skipped when `dist\FragClip\FragClip.exe` is not built).

The output goes to `dist\FragClip\FragClip.exe`, `dist\FragClip-0.2.0-win64.zip` and `dist\SHA256SUMS.txt`. The zip also includes `LICENSE`, `THIRD_PARTY_NOTICES.txt` (licence texts of the bundled third-party components), `MAP_CREDITS.md` and `README.txt` (quick start).

Tests and utilities:

```powershell
.\.venv\Scripts\python.exe -m pytest                        # unit/API tests (no GPU)
.\.venv\Scripts\python.exe scripts\fetch_map_assets.py      # re-download the map thumbnails
```

</details>

<details>
<summary><b>Repository layout</b></summary>

<br>

```text
fragclip/                 Python backend (FastAPI + job worker)
  main.py                 /api routes and frontend serving
  launcher.py             app launcher (free port, opens the browser) — entry point of FragClip.exe
  security.py             blocks access from other sites (Host/Origin)
  instance.py             one instance per data folder
  config.py, db.py        paths (portable/dev), settings, local credentials, SQLite
  sharecode.py            share code encode/decode (base57)
  services/
    steam_auth.py         Steam sign-in (OpenID 2.0) + safe public profile XML + sign-out
    recent_matches.py     keyless recent matches: parse, dedupe, account check, suggested match token
    steam.py              share-code walk (GetNextMatchSharingCode) + guided sync setup test/save
    valve_gc.py           boiler-writter + GC protobuf parse (demo URL, recent match list)
    demo_io.py            download, compression detection and extraction
    ingest.py             import demos (upload / CS2 replays folder), dedupe by hash
    analysis.py           demoparser2 → rounds, stats, moments
    scoring.py            weights, tags and titles (pure logic)
    edl.py                effect presets + EDL
    render.py             CSDM plugin, actions file, HLAE launch, watchdog
    win_desktop.py        separate desktop launcher (headless)
    win_job.py            recording process group (ends only what the app started)
    compose.py            FFmpeg/Pillow composition of the final clip
    jobs.py               in-process queue + handlers (download/analyze/render/tools)
    tools.py              locate/install CS2, HLAE, FFmpeg, plugin, boiler + guarded http_download
    updater.py            in-app updater: release check/cache, checksums, safe extraction, swap hand-over, startup recovery
  update_helper.ps1       swap helper copied outside the app folder (waits for the old PID, swaps program files, health check, rollback)
  data/maps.json          map catalogue (names + assets)
web/                      React + TypeScript + Vite frontend
  public/maps/            map thumbnails and icons (WebP)
docs/API.md               v1 API contract
docs/releases/            release notes (one file per tag, used as the GitHub Release body)
docs/screenshots/         images used in this README
scripts/
  build_release.py        portable build (PyInstaller → zip + SHA256SUMS)
  pyinstaller_entry.py    entry point of FragClip.exe
  fetch_map_assets.py     download/convert the map thumbnails
FragClip.spec             PyInstaller spec (onedir)
.github/workflows/        ci.yml (tests + build) and release.yml (v* tag → GitHub Release)
tests/                    pytest (share code, scoring, EDL, actions, GC, Steam sign-in, recent matches, sync setup, API, launcher, updater, real-helper swap tests…)
data/                     runtime, git-ignored (demos, clips, tools, app.db, logs)
config/                   credentials.local.json and settings.local.json (git-ignored)
```

</details>

<details>
<summary><b>Pipeline internals</b></summary>

<br>

```text
share codes (Steam Web API) ──► matches (SQLite)
                                     │ download / upload .dem
                                     ▼
             data/demos/<id>.dem ◄── downloaded and decompressed demo (.bz2/.gz/.zst/.zip)
                                     │ demoparser2
                                     ▼
   rounds, kills, bomb, damage, rosters, clutches ──► scoring ──► moments (data/moments)
                                     │ EDL (ticks + events + preset)
                                     ▼
   CS2 + HLAE (hidden desktop, -insecure, isolated USRLOCALCSGO)
     CSDM plugin runs commands per tick; mirv_streams → FFmpeg records video.mp4 + audio
                                     │
                                     ▼
   FFmpeg + Pillow: title PNG, fades, flash per kill, vignette → data/clips/<id>.mp4
                                     │
                                     ▼
                          Library (web player)
```

</details>

<details>
<summary><b>Validation status (v0.2.0)</b></summary>

<br>

| Part | Status |
|---|---|
| Demo analysis (`demoparser2`) | ✅ validated on real demos (73 and 26 rounds, 6 s for 644 MB); team side swaps and the second pistol round are covered by unit tests |
| API + frontend (Matches, moments, timeline, EDL, Settings, Queue, Library; English UI) | ✅ tested in a headless browser against the real backend |
| Credential-free flow (Paste share code, Import from CS2, drag/drop `.dem`) | ✅ API tested (pytest) and UI verified in a headless browser; replay import covered by a test with a simulated folder |
| Steam sign-in (OpenID 2.0) | ✅ **confirmed by the owner against a real Steam account**. Also covered by unit tests with mocked Steam HTTP (state cookie, forged `claimed_id`, wrong endpoint/return_to, missing/expired/reused state, missing cookie, reused/stale nonce, `is_valid:false`, network failure, unsigned fields, malicious profile XML, sign-out, account change) |
| Find my recent matches (keyless, `boiler-writter`) | ⚠️ implemented and covered by tests with a fake boiler executable and protobuf fixtures (metadata, share code derivation, Valve replay host validation, dedupe, account mismatch, every boiler exit code, demo expired on download). **Not yet confirmed with a real match** (real Steam client / Game Coordinator) |
| Keep my full match history in sync (optional guided step) | ⚠️ implemented and covered by unit tests with mocked Steam Web API (one-request test, whitespace handling, wrong key / wrong Authentication code / wrong Match token / Steam unavailable, saved values masked, Remove codes, sync failure badges). **Not yet confirmed with a real match** (live Steam Web API) |
| HLAE/FFmpeg/plugin installation | ✅ via `POST /api/tools/install` (HLAE v2.194.0, FFmpeg 9.1, CSDM plugin); **Reinstall** in Settings → Tools |
| Demo resolution via GC (`boiler-writter`) | ✅ ran and talked to the GC; the tested account had no recent matches on the GC |
| Separate desktop launcher (headless) | ✅ CS2 starts and renders off the desktop (tested with a simple command and with CS2+HLAE) |
| Portable build (`FragClip.exe`, PyInstaller onedir) | ✅ built from a clean clone and smoke-tested on 2026-12-31: starts with `--no-browser` using temp `FRAGCLIP_DATA`/`FRAGCLIP_CONFIG`, creates `data/` and `config/`, serves the UI routes, `/api/health` (version 0.2.0), `/api/status` and `/api/maps`; the zip bundles `LICENSE`, `THIRD_PARTY_NOTICES.txt`, `MAP_CREDITS.md`, `README.txt` and no user data (about 200 MB unpacked; about 88 MB zipped) |
| Release workflow (`.github/workflows/release.yml`) | ✅ on a `v*` tag: checks that the tag matches the project version and that `docs/releases/<tag>.md` exists, runs the tests, builds `FragClip.exe`, smoke-tests the executable and publishes a **pre-release** with the release notes file as the body. v0.2.0 is the first public download (there was no public release of 0.1.0) |
| **Clip recording via CS2 + HLAE** | ⚠️ **not yet confirmed end to end on a real match**: the public demos used for testing were recorded on older CS2 builds (13984 and 14137) and the current client (1.42.0.2, 2026-12-16) does not start their playback (`playdemo` stays on the menu). To validate, use a demo recorded on the current build — the pipeline is implemented and covered by unit tests (actions file, HLAE command line, FFmpeg composition) |

To validate the render: start the app with a demo from the current build (**Upload demo** on the Matches screen), open the match, click **Generate 1 highlight** and follow the Queue. If it fails, the job error shows up in the Queue and the log is in `data/logs/jobs.log`.

</details>

<details>
<summary><b>API, configuration and release</b></summary>

<br>

Environment variables: `FRAGCLIP_DATA` (default `data/`; in the portable exe, `data/` next to `FragClip.exe` or `%LOCALAPPDATA%\FragClip\data`), `FRAGCLIP_CONFIG` (same), `FRAGCLIP_PORT` (default 8765) and `FRAGCLIP_HOST` (default 127.0.0.1).

The full API contract is in [`docs/API.md`](docs/API.md).

To publish a release, first write `docs/releases/v<version>.md` (the release notes, also used as the GitHub Release body) and make sure the version matches everywhere (`pyproject.toml`, `fragclip/__init__.py`, `fragclip/config.py`, `web/package.json`, `web/package-lock.json`, `docs/API.md`, README badge). Then tag it:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_version.py   # version + release notes check
git tag v0.2.0
git push origin v0.2.0
```

The `release.yml` workflow runs on GitHub Actions (Windows). It checks that the tag matches the project version and that `docs/releases/<tag>.md` exists, runs the tests, builds `FragClip.exe`, smoke-tests the executable (`/api/health` including the version, `/api/maps` and the SPA routes `/partidas`, `/biblioteca`, `/fila`, `/efeitos`, `/ajustes` with temp data/config and `--no-browser`, then checks the zip contents), generates `FragClip-0.2.0-win64.zip` + `SHA256SUMS.txt` and attaches everything to a **pre-release** GitHub Release for the tag, using `docs/releases/<tag>.md` as the body. v0.2.0 is the first public download — there was never a public release of 0.1.0. Because pre-releases are not shown by `/releases/latest`, link to the [Releases page](https://github.com/CowJuice69/FragClip/releases) (`/releases`) for downloads.

</details>

## 🙏 Credits and licenses

Created and maintained by [CowJuice69](https://github.com/CowJuice69). Bug fixes, code review and translation with help from [Claude](https://claude.com) (Anthropic) and [DeepSeek](https://www.deepseek.com).

FragClip is distributed under the **MIT** license — see [`LICENSE`](LICENSE). The portable zip bundles `LICENSE` and `THIRD_PARTY_NOTICES.txt`, which contains the licence texts of the bundled third-party components (Python packages, the React frontend libraries and the map assets credit). Tools downloaded on demand at runtime (HLAE, FFmpeg, the CS2 plugin, `boiler-writter`) are not included in the zip and follow their own licenses.

- Map thumbnails/icons: [MurkyYT/cs2-map-icons](https://github.com/MurkyYT/cs2-map-icons) (extracted from the game; Valve Corporation assets) — converted to WebP by `scripts/fetch_map_assets.py`.
- CS2 plugin (`server.dll`): [akiver/cs-demo-manager](https://github.com/akiver/cs-demo-manager) (MIT).
- [HLAE](https://github.com/advancedfx/advancedfx) and [FFmpeg](https://ffmpeg.org/) are downloaded from their official releases and follow their own licenses.
- `boiler-writter`: [akiver/boiler-writter](https://github.com/akiver/boiler-writter) (GPL-3.0-or-later), downloaded on demand.
- [demoparser2](https://github.com/LaihoE/demoparser) (MIT) for reading demos.
- The recording mechanics (actions file + plugin + HLAE + `mirv_streams`) were inspired by the CS Demo Manager flow (MIT).

<div align="center">

**If FragClip saves you some time (or gets you some good clips), buy me a coffee:** [ko-fi.com/cowjuice69](https://ko-fi.com/cowjuice69) ☕

</div>
