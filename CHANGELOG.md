# Changelog

All notable changes to FragClip are documented in this file. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project follows
[Semantic Versioning](https://semver.org/) (`0.10.0 > 0.9.0`, `0.3.0 > 0.3.0-beta.1`).

## [Unreleased]

### Added
- **In-app updater (portable `FragClip.exe` build).**
  - **Check:** `GET https://api.github.com/repos/CowJuice69/FragClip/releases?per_page=20` with the generic
    User-Agent `FragClip-updater` (no user, machine or path data). The newest version is chosen by SemVer
    ordering, never the first list item. Pre-releases are included and labelled **pre-release**; drafts, bad
    tags and releases without the exact `FragClip-<version>-win64.zip` asset are ignored. Results are cached in
    `data/update/cache.json`; the automatic check runs shortly after start at most once every 6 hours and is
    silent when offline or rate-limited. **Settings → Updates** has a **Check for updates** button (which
    explains failures: offline, timeout, GitHub rate limit, HTTP error) and a switch to turn the automatic
    check off (`auto_check_updates` setting, default on).
  - **Banner:** a discreet "FragClip X is available" banner with a release notes link, **Download and install**
    and **Later** (hides that version until a newer release appears). Shows download progress with **Cancel**
    and clear error messages.
  - **Install safety:** only in the packaged portable build (a source checkout only shows the notice and
    link). Refused with a reason while a recording/render, download, analysis or tools job is running or
    queued, or while Counter-Strike 2 is open. HTTPS to GitHub's own hosts only, every redirect hop checked,
    size limits, and SHA-256 verified against **both** the GitHub API asset digest and `SHA256SUMS.txt` when
    present (refused when neither exists or they disagree). Extraction happens in a new folder beside the app
    with zip-slip, absolute path, drive/stream, symlink/reparse point, size and entry-count checks, and the
    package is validated (`update-manifest.json` version, `FragClip.exe`, bundled UI). The new update
    endpoints are `POST` and go through the existing local-only `Host`/`Origin` protection; they never accept
    a URL or path from the client.
  - **Swap helper (`fragclip/update_helper.ps1`):** copied outside the app folder, started hidden (no window,
    no admin rights). Waits for the exact old PID, moves only the program entries listed in the release
    manifest (`FragClip.exe`, `_internal\`, licence/readme files, `update-manifest.json`) to a backup beside
    the app, moves the new ones in, starts the new version with `--no-browser --port <same port>` and waits
    for `/api/health` to answer with the new version. On any failure the backup is restored and the old
    version is started again; the backup is removed only after a healthy start. Handles spaces and non-ASCII
    paths, refuses when a second instance still uses the folder, reports a read-only folder (and offers the
    GitHub Releases link), and recovers an interrupted swap (power loss) on the next start.
  - **User data untouched:** settings, clips, demos, downloaded tools, the database, logs and credentials
    (`data\`, `config\`, `logs\`, also when they live inside the app folder) are never in the manifest and
    are never moved, replaced or deleted by an update.
  - **Release build:** `scripts/build_release.py` now writes `update-manifest.json` into the package and
    `FragClip.spec` bundles the helper script; `tools.http_download` gained optional header, size, cancel and
    redirect-allowlist guards.
  - **Docs/API:** README "Updating FragClip" section, privacy table rows for the update check/download, API
    contract entries for `/api/update*`, `config/settings.example.json` shows `auto_check_updates`.
  - **Tests:** `tests/test_updater.py` (version ordering, pre-release, draft, missing asset, wrong hash,
    digest disagreement, missing checksum, zip-slip/symlink/size archive cases, cancel, busy job, source
    checkout, read-only folder, CSRF/Host/Origin protection, auto-check setting, cache and rate limit) and
    `tests/test_update_helper.py` (real PowerShell helper swaps in temp folders with spaces/non-ASCII paths:
    success, failed swap restores the old version, second instance aborts, interrupted swap recovered, user
    data untouched).

### Notes
- **v0.2.0 users must update by hand once:** v0.2.0 was published without the updater, so it cannot update
  itself. Download the new zip from GitHub Releases, close FragClip and extract it over the program files;
  `data\` and `config\` are kept. From the first release that includes the updater onward, updates happen in
  the app.
- The portable executable is still not digitally signed; the update helper is a PowerShell script started
  hidden, so SmartScreen or an antivirus may comment on the new executable.
