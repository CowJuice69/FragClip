# Changelog

All notable changes to FragClip are documented in this file. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project follows
[Semantic Versioning](https://semver.org/) (`0.10.0 > 0.9.0`, `0.3.0 > 0.3.0-beta.1`).

## [0.3.0] - 2026-12-31

### Added
- **In-app updater for the portable `FragClip.exe` build.** It checks GitHub Releases in the background (generic
  `FragClip-updater` user agent, at most one automatic request every 6 hours and only on demand when the new
  `auto_check_updates` setting is off), picks the newest version by SemVer ordering (pre-releases included and
  labelled, drafts, bad tags and releases without the exact win64 zip ignored) and shows a discreet banner:
  **FragClip X is available** with release notes, **Download and install** and **Later**. **Settings → Updates**
  has **Check for updates** (with the reason when offline or rate-limited) and the automatic-check switch.
- **Verified, safe install.** The release zip is fetched over HTTPS from GitHub hosts only (every redirect hop
  checked, size limit, progress, **Cancel**) and its SHA-256 must match both the API asset digest and
  `SHA256SUMS.txt` when present; the archive is extracted beside the app with zip-slip, absolute path,
  symlink/reparse-point and size checks plus `update-manifest.json` validation.
- **Hidden swap helper (`fragclip/update_helper.ps1`).** Kept in the update folder beside the app (never inside
  it), it waits for the exact old PID, moves only the program entries listed in the manifest to a backup
  (`FragClip.exe` is placed last), swaps the new ones in, waits for `/api/health` and removes the backup only
  after a healthy start; otherwise it restores the backup and restarts the old version. User data (`data\`,
  `config\`, `logs\`, tools, database) is never in the manifest and is never touched.
- **Refusals and recovery.** Installation is refused while a job is running or queued or while CS2 is open (and
  from the hand-over on new jobs are refused), in a read-only folder (with the GitHub Releases link), in a
  source checkout (link only) or when a second instance uses the folder. An interrupted swap (power loss) is
  rolled back on the next start or by running the visible `RESTORE FRAGCLIP.cmd` left in the app folder; the
  rollback is idempotent and the journal records `absent` entries so restored old files are never deleted.
  PowerShell, `cmd.exe` and `taskkill.exe` are located through `GetSystemDirectoryW` only.
- **Release build and docs.** `scripts/build_release.py` writes `update-manifest.json`, `FragClip.spec` bundles
  the helper, `docs/API.md` documents `/api/update*`, and the README has a short updater section plus privacy
  rows for the two new GitHub destinations.

### Notes
- **v0.2.0 users must update by hand once:** v0.2.0 has no updater. Download the 0.3.0 zip, close FragClip and
  extract it over `FragClip.exe` and `_internal\`; `data\` and `config\` are kept. Updates happen in the app from
  0.3.0 onward.
- Not yet exercised: the real GitHub API and release download from this app, the banner and Settings card in a
  browser (type-checked and built only), and any machine other than the development PC.
