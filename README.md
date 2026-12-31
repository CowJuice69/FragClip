<div align="center">

<h1><img src="web/public/favicon.svg" alt="" width="40"> FragClip</h1>

### Turn your CS2 demos into POV clips with the real HUD — free, on your own PC and without login.

[![License: MIT](https://img.shields.io/badge/license-MIT-ff8a2a?style=for-the-badge)](LICENSE)
[![Version](https://img.shields.io/badge/version-0.1.0-ff8a2a?style=for-the-badge)](#get-started)
[![CI](https://img.shields.io/github/actions/workflow/status/CowJuice69/FragClip/ci.yml?branch=master&style=for-the-badge&label=CI)](https://github.com/CowJuice69/FragClip/actions/workflows/ci.yml)
[![Windows 10/11](https://img.shields.io/badge/Windows-10%20%7C%2011-2f81f7?style=for-the-badge&logo=windows11&logoColor=white)](#get-started)
[![No account · no cloud](https://img.shields.io/badge/no%20account%20%C2%B7%20no%20cloud-100%25%20local-2f81f7?style=for-the-badge)](#privacy)
[![Support me on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/cowjuice69)

<img src="docs/screenshots/matches.png" alt="FragClip Matches screen: match list, detected moments, round timeline and the Generate highlights button" width="900">

*Pick the moments, adjust the preset and click **Generate highlights** — the rest happens on your PC.*
</div>

## ✨ What is FragClip?

**FragClip** takes your Valve matchmaking matches, downloads the demo, finds the best moments — multi-kills, clutches, AWP shots, wallbangs… — and renders clips in **POV with the real CS2 HUD**.

Everything runs on your computer, through a local web UI at `http://127.0.0.1:8765`:

- 🎯 **Automatic moments** — FragClip analyzes the demo and scores every play; you pick the best ones or leave it on **Auto (top 5)**.
- 🎬 **POV clips with the real HUD** — CS2 is launched through **HLAE** on a separate, isolated desktop, and **FFmpeg** assembles the final video with title, fades and effects.
- 📥 **Hassle-free demos** — import from CS2, drag and drop a `.dem` or paste a **share code**. No option asks for a login or password.
- 🎨 **Three clip styles** — `Clean`, `Flash` and `Hype`, in 1080p60 or 720p60.
- 🗂️ **Everything organized** — render queue, library with a built-in player, round timeline, team stats and EDL export.
- 🔒 **100% local** — no account, no subscription and no telemetry.

> **Status (v0.1.0):** MVP in development. Demo analysis and the UI already work; automatic recording through CS2 + HLAE is still being validated against demos from the current CS2 build. See the details in [For developers](#dev).

<a name="get-started"></a>
## 🚀 Get started in 4 steps

> **Requirements:** Windows 10/11 x64 · dedicated GPU (tested on AMD RX 7600) · CS2 installed through Steam. Steam must be running to render and to download demos by share code — FragClip never asks for your password, API key or Auth Code.

1. **Open the app from source.** The portable version (`FragClip.exe`, nothing to install) **is coming soon**. For now, download this repository and follow **Run from source** in [For developers](#dev) — it takes a few commands, with Python 3.12+ and Node.js 20+. The browser opens at `http://127.0.0.1:8765` (if the port is busy, the app uses the next free one; if FragClip is already open, it just reopens the page). Your data — demos, clips and database — lives in `data\`, inside the project folder.
2. **Install the tools once.** In **Settings → Tools**, click **Install tools**. FragClip downloads HLAE, FFmpeg and the CS2 plugin from the official sources into `data\tools\`.
3. **Bring in a demo.** In **Matches**, pick one of the options — they all work without credentials:
    - **Import from CS2** — download the demo in-game under **Watch → Your Matches → Download** and click **Import from CS2**.
    - **Upload demo** — drag and drop a `.dem` (or `.dem.gz`, `.bz2`, `.zst`, `.zip`) onto the screen, or click **Upload demo**.
    - **Paste share code** — add the match with the `CSGO-…` code and, on the match screen, click **Download demo** with Steam running and CS2 closed. FragClip resolves the link through the Game Coordinator using the local Steam session.
4. **Generate your clips.** Open the match, review the moments in **Highlights**, adjust **Effects** and **Output** and click **Generate N highlights**. Follow along in the **Render queue**; finished clips show up in **Library** and in `data\clips\`.

> 💡 **Want the `.exe` right now?** You can build the portable version on your PC — the commands are also in [For developers](#dev).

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

FragClip runs entirely on your machine and **sends no data to any server of ours** (there is no telemetry). The only network connections are:

| When | Destination |
|---|---|
| Sync matches (optional) | `api.steampowered.com` (share codes) and `steamcommunity.com` (profile) |
| Resolve demo by share code | Steam Game Coordinator via `boiler-writter` (local session) + `replay*.valve.net` |
| Install tools | GitHub (`advancedfx/advancedfx`, `akiver/boiler-writter`), `gyan.dev`/GitHub (FFmpeg) and `raw.githubusercontent.com` (CS2 plugin) |

Optional credentials (API key, Auth Code) live only in `config/credentials.local.json` (or `credentials.local.json` in the portable build's data folder) and are never returned by the API.

<details>
<summary><b>🔄 I want automatic Steam sync (optional)</b></summary>

<br>

Without configuring anything, you can already use **Import from CS2**, **Upload demo** or **Paste share code**. Automatic sync lets FragClip fetch new Valve Matchmaking matches on its own.

In **Settings → Automatic sync (Steam)** (or by editing `config/credentials.local.json`, which is not committed to git):

| Field | Where to get it |
|---|---|
| `api_key` | https://steamcommunity.com/dev/apikey |
| `steamid` | your SteamID64 (17 digits) |
| `auth_code` | Steam Help → "Access to Your Match History" → Authentication Code (`AAAA-AAAAA-AAAA`) |
| `known_share_code` | a recent share code of yours (`CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX`), from the same page or from Watch → Your Matches in CS2 |

**How it works:** the Steam Web API has no "list matches" call for CS2. The only endpoint is `ICSGOPlayers_730/GetNextMatchSharingCode`, which returns **the next share code** after a known share code (`knowncode`) using the `auth_code`. FragClip walks that chain forward, stores the cursor and adds the new matches.

</details>

<a name="faq"></a>
## ❓ Tips and common issues

**Windows SmartScreen says the app is not recognized.**
`FragClip.exe` is not digitally signed yet. Click **More info → Run anyway**.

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
No. The normal flow (**Import from CS2**, **Upload demo** and **Paste share code**) asks for no credentials. Automatic sync with Valve is optional — see [Privacy and network](#privacy) above.

**Does it only work with Valve matches?**
Yes, in the automatic flow (Premier/Competitive/Wingman via share code). For FACEIT, ESEA or other platforms, upload the `.dem` manually. The POV is the featured player: the configured SteamID (if credentials exist) or the match's top fragger.

**Does FragClip touch my account or my CS2 config?**
CS2 is always launched with `-insecure` and an isolated profile (`data/cs2-cfg`); your real config is not touched. The CS2 plugin is only installed during recording and `gameinfo.gi` is restored at the end, including on error or timeout; if FragClip is closed mid-render, cleanup happens the next time it starts. Even so, don't use the app while connected to VAC-secured servers.

## 🧱 Known limitations (v0.1.0)

- Valve matchmaking only in the share-code flow. FACEIT/ESEA can be used by uploading the `.dem`/`.gz` manually.
- Detected moments: 2+ kills by the featured player in the same round (clustered with up to 15 s between them) or any won 1vN clutch.
- The render records only the featured player's POV — no camera switching, slow motion, vertical 9:16 or music. The EDL already includes those fields for future evolution.
- The portable executable is not digitally signed (SmartScreen may ask for confirmation).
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

The output goes to `dist\FragClip\FragClip.exe`, `dist\FragClip-0.1.0-win64.zip` and `dist\SHA256SUMS.txt`.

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
    steam.py              share-code walk (GetNextMatchSharingCode)
    valve_gc.py           boiler-writter + GC protobuf parse (demo URL)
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
    tools.py              locate/install CS2, HLAE, FFmpeg, plugin, boiler
  data/maps.json          map catalogue (names + assets)
web/                      React + TypeScript + Vite frontend
  public/maps/            map thumbnails and icons (WebP)
docs/API.md               v1 API contract
docs/screenshots/         images used in this README
scripts/
  build_release.py        portable build (PyInstaller → zip + SHA256SUMS)
  pyinstaller_entry.py    entry point of FragClip.exe
  fetch_map_assets.py     download/convert the map thumbnails
FragClip.spec             PyInstaller spec (onedir)
.github/workflows/        ci.yml (tests + build) and release.yml (v* tag → GitHub Release)
tests/                    pytest (share code, scoring, EDL, actions, GC, API, launcher…)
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
<summary><b>Validation status (v0.1.0)</b></summary>

<br>

| Part | Status |
|---|---|
| Demo analysis (`demoparser2`) | ✅ validated on real demos (73 and 26 rounds, 6 s for 644 MB) |
| API + frontend (Matches, moments, timeline, EDL, Settings, Queue, Library) | ✅ tested in a headless browser against the real backend |
| Credential-free flow (Paste share code, Import from CS2, drag/drop `.dem`) | ✅ API tested (pytest) and UI verified in a headless browser; replay import covered by a test with a simulated folder |
| HLAE/FFmpeg/plugin installation | ✅ via `POST /api/tools/install` (HLAE v2.194.0, FFmpeg 9.1, CSDM plugin) |
| Demo resolution via GC (`boiler-writter`) | ✅ ran and talked to the GC; the tested account had no recent matches on the GC |
| Separate desktop launcher (headless) | ✅ CS2 starts and renders off the desktop (tested with a simple command and with CS2+HLAE) |
| Portable build (`FragClip.exe`, PyInstaller onedir) | ✅ built and tested locally: starts in ~3 s, creates `data/` and `config/` next to the exe, serves UI/API/maps (200 MB unpacked; ~150 MB zipped) |
| Release workflow (`.github/workflows/release.yml`) | ⏳ ready (build + smoke test + zip + SHA256 + GitHub Release on a `v*` tag); the v0.1.0 release has not been published yet |
| **Clip recording via CS2 + HLAE** | ⚠️ **not yet confirmed end to end**: the public demos used for testing were recorded on older CS2 builds (13984 and 14137) and the current client (1.42.0.2, 2026-12-16) does not start their playback (`playdemo` stays on the menu). To validate, use a demo recorded on the current build — the pipeline is implemented and covered by unit tests (actions file, HLAE command line, FFmpeg composition) |

To validate the render: start the app with a demo from the current build (**Upload demo** on the Matches screen), open the match, click **Generate 1 highlight** and follow the Queue. If it fails, the job error shows up in the Queue and the log is in `data/logs/jobs.log`.

</details>

<details>
<summary><b>API, configuration and release</b></summary>

<br>

Environment variables: `FRAGCLIP_DATA` (default `data/`; in the portable exe, `data/` next to `FragClip.exe` or `%LOCALAPPDATA%\FragClip\data`), `FRAGCLIP_CONFIG` (same), `FRAGCLIP_PORT` (default 8765) and `FRAGCLIP_HOST` (default 127.0.0.1).

The full API contract is in [`docs/API.md`](docs/API.md).

To publish a release:

```powershell
git tag v0.1.0
git push origin v0.1.0
```

The `release.yml` workflow runs on GitHub Actions (Windows), runs the tests, builds `FragClip.exe`, smoke-tests the executable, generates `FragClip-0.1.0-win64.zip` + `SHA256SUMS.txt` and attaches everything to the GitHub Release for the tag. **The v0.1.0 release has not been published yet** — until then, use the local build described above.

</details>

## 🙏 Credits and licenses

Created and maintained by [CowJuice69](https://github.com/CowJuice69). Bug fixes, code review and translation with help from [Claude](https://claude.com) (Anthropic) and [DeepSeek](https://www.deepseek.com).

FragClip is distributed under the **MIT** license — see [`LICENSE`](LICENSE).

- Map thumbnails/icons: [MurkyYT/cs2-map-icons](https://github.com/MurkyYT/cs2-map-icons) (extracted from the game; Valve Corporation assets) — converted to WebP by `scripts/fetch_map_assets.py`.
- CS2 plugin (`server.dll`): [akiver/cs-demo-manager](https://github.com/akiver/cs-demo-manager) (MIT).
- [HLAE](https://github.com/advancedfx/advancedfx) and [FFmpeg](https://ffmpeg.org/) are downloaded from their official releases and follow their own licenses.
- `boiler-writter`: [akiver/boiler-writter](https://github.com/akiver/boiler-writter) (GPL-3.0-or-later), downloaded on demand.
- [demoparser2](https://github.com/LaihoE/demoparser) (MIT) for reading demos.
- The recording mechanics (actions file + plugin + HLAE + `mirv_streams`) were inspired by the CS Demo Manager flow (MIT).

<div align="center">

**If FragClip saves you some time (or gets you some good clips), buy me a coffee:** [ko-fi.com/cowjuice69](https://ko-fi.com/cowjuice69) ☕

</div>
