"""In-app updater for the portable FragClip build.

Check
    ``GET https://api.github.com/repos/CowJuice69/FragClip/releases?per_page=20`` with a generic
    ``FragClip-updater`` User-Agent. The answer is cached in ``data/update/cache.json``; an
    automatic check runs shortly after start at most once every 6 hours (and can be disabled in
    Settings). Manual checks report what went wrong; automatic checks stay silent. The newest
    version is chosen by SemVer ordering - never the first item of the API list.

Install (packaged ``FragClip.exe`` only, never from a source checkout)
    1. The release must be the exact ``FragClip-<version>-win64.zip`` asset of the newest
       release (drafts, bad tags and releases without that asset are ignored; pre-releases are
       included and labelled).
    2. Download over HTTPS from GitHub hosts only (every redirect hop is checked), with a size
       limit and cancel support. No URL or path ever comes from the client.
    3. SHA-256 of the zip must match the GitHub API asset digest AND ``SHA256SUMS.txt`` when
       present; if neither exists, or they disagree, the update is refused.
    4. Extract into a new folder beside the app (zip-slip, absolute path, drive/ADS, symlink or
       reparse point, size and entry-count checks) and validate the expected executable, the
       bundle and the embedded ``update-manifest.json`` version.
    5. Hand over to ``update_helper.ps1`` (copied outside the app folder). It waits for this
       exact process to exit, moves ONLY the program entries listed in the manifest to a backup
       folder, moves the new ones in, starts the new version and waits for its ``/api/health``.
       On any failure it restores the backup and starts the old version again. The backup is
       removed only after a healthy start. User data (``data/``, ``config/``, ``logs/``: settings,
       clips, demos, downloaded tools, database) is never in the manifest and is never touched.
    ``startup_recovery`` rolls back a swap that was interrupted (for example by a power loss).
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator
from urllib.parse import quote, urlsplit

import httpx

from .. import config, db
from . import tools

# --------------------------------------------------------------------------- #
# constants
# --------------------------------------------------------------------------- #
REPO_URL = "https://github.com/CowJuice69/FragClip"
RELEASES_PAGE_URL = REPO_URL + "/releases"
RELEASES_API_URL = "https://api.github.com/repos/CowJuice69/FragClip/releases?per_page=20"
# Generic User-Agent only: no user, machine or path data leaves the PC.
USER_AGENT = "FragClip-updater"
TRUSTED_HOSTS = frozenset({
    "api.github.com",
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
})
ALLOWED_SCHEMES = frozenset({"https"})

AUTO_CHECK_INTERVAL_S = 6 * 3600
AUTO_CHECK_DELAY_S = 2.5
AUTO_LOOP_TICK_S = 60.0
CHECK_TIMEOUT_S = 8.0
RESTART_EXIT_DELAY_S = 0.9
PROBE_LOCK_GRACE_S = 15.0
ABORT_WAIT_S = 8.0
TEMP_HELPER_PREFIX = "fragclip-update-helper-"
TEMP_HELPER_MAX_AGE_S = 24 * 3600

MAX_DOWNLOAD_BYTES = 600 * 1024 * 1024
MAX_SUMS_BYTES = 64 * 1024
MAX_EXTRACTED_BYTES = 2 * 1024 * 1024 * 1024
MAX_ENTRY_BYTES = 900 * 1024 * 1024
MAX_ZIP_ENTRIES = 60000

EXE_NAME = "FragClip.exe"
MANIFEST_NAME = "update-manifest.json"
RELEASE_ROOT = "FragClip"
SUMS_NAME = "SHA256SUMS.txt"
JOURNAL_NAME = "journal.json"
HELPER_NAME = "helper.ps1"
RESTORE_CMD_NAME = "RESTORE FRAGCLIP.cmd"
RESTORE_JOB_NAME = "restore-job.json"
ABORT_FLAG_NAME = "abort.flag"
RESTORE_CMD_MARKER = "helper.ps1"
ENV_TOKEN = "FRAGCLIP_UPDATE_TOKEN"
UPDATE_ROOT_PREFIX = ".fragclip-update-"
PROGRAM_APP = "FragClip"

# Top-level names that are user data even when they live inside the app folder. They must
# never be listed in a release manifest and are never touched by the swap.
USER_DATA_NAMES = frozenset({"data", "config", "logs", "demos", "clips", "work", "tools"})
FORBIDDEN_SUFFIXES = (".local.json", ".db", ".sqlite", ".sqlite3", ".dem", ".mp4", ".log", ".zip", ".part")
FORBIDDEN_NAMES = frozenset({
    "state.json", "app.lock", "app.url", "credentials.local.json", "settings.local.json", "restore fragclip.cmd",
})
_ENTRY_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._ -]{0,80}$")
_RESERVED_NAMES = frozenset({
    "con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10)),
})

SOURCE_CHECKOUT_MESSAGE = (
    "FragClip is running from a source checkout, so it cannot replace its own files. "
    "Download the new release from GitHub Releases instead."
)
READ_ONLY_MESSAGE = (
    "The FragClip folder is read-only (it may need administrator rights), so the update cannot "
    "be installed automatically. Download the new version from GitHub Releases and replace the "
    "folder by hand - your data and config folders stay where they are."
)
ROLLED_BACK_MESSAGE = "The update to FragClip {new} failed and the previous version {old} was restored. {reason}"
HANDOVER_MESSAGE = "FragClip is restarting to install an update, so new jobs cannot be started. Try again in a moment."

_JOB_LABELS = {
    "render": "A recording/render job",
    "download": "A demo download job",
    "analyze": "A demo analysis job",
    "tools_install": "A tools installation job",
}


# --------------------------------------------------------------------------- #
# errors
# --------------------------------------------------------------------------- #
class UpdateError(RuntimeError):
    """User-facing updater problem with a stable machine code for the UI."""

    def __init__(self, message: str, code: str = "error") -> None:
        super().__init__(message)
        self.code = code


class UpdateCheckError(RuntimeError):
    def __init__(self, message: str, code: str = "error") -> None:
        super().__init__(message)
        self.code = code


class _Cancelled(Exception):
    pass


class HandoverInProgress(RuntimeError):
    """Raised when a new job is submitted after the update hand-over has begun."""


# --------------------------------------------------------------------------- #
# versions
# --------------------------------------------------------------------------- #
_VERSION_RE = re.compile(r"^[vV]?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z]+(?:[.-][0-9A-Za-z]+)*))?(?:\+[0-9A-Za-z.]+)?$")


def normalize_version(tag: Any) -> str | None:
    """``v0.3.0-beta.1`` -> ``0.3.0-beta.1``; None for tags that are not a version."""
    match = _VERSION_RE.match(str(tag or "").strip())
    if not match:
        return None
    core = f"{int(match.group(1))}.{int(match.group(2))}.{int(match.group(3))}"
    pre = match.group(4)
    if pre:
        return f"{core}-{pre}"
    return core


def parse_version(text: Any) -> tuple[Any, ...] | None:
    """SemVer sort key: 0.10.0 > 0.9.0 and 0.3.0 > 0.3.0-beta.1. Build metadata is ignored."""
    match = _VERSION_RE.match(str(text or "").strip())
    if not match:
        return None
    major, minor, patch = int(match.group(1)), int(match.group(2)), int(match.group(3))
    pre = match.group(4)
    if pre is None:
        pre_key: tuple[Any, ...] = (1,)
    else:
        identifiers = tuple(
            (0, int(part)) if part.isdigit() else (1, part.lower()) for part in pre.split(".")
        )
        pre_key = (0, identifiers)
    return (major, minor, patch, pre_key)


def is_newer(candidate: Any, current: Any) -> bool:
    a, b = parse_version(candidate), parse_version(current)
    return bool(a and b and a > b)


# --------------------------------------------------------------------------- #
# release metadata
# --------------------------------------------------------------------------- #
def url_allowed(url: str) -> bool:
    """HTTPS only and only GitHub's own hosts; no credentials or backslashes in the URL."""
    try:
        parts = urlsplit(str(url or ""))
        host = (parts.hostname or "").lower()
        parts.port  # noqa: B018 - raises ValueError for a malformed port
    except ValueError:
        return False
    if parts.scheme.lower() not in ALLOWED_SCHEMES:
        return False
    if parts.username is not None or parts.password is not None:
        return False
    if "\\" in parts.netloc or not host:
        return False
    return host in TRUSTED_HOSTS


def _release_page_url(release: dict[str, Any], version: str) -> str:
    html = str(release.get("html_url") or "")
    if html.startswith(RELEASES_PAGE_URL + "/") and url_allowed(html):
        return html
    tag = str(release.get("tag_name") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", tag):
        tag = f"v{version}"
    return f"{RELEASES_PAGE_URL}/tag/{quote(tag)}"


def _asset_entry(asset: dict[str, Any]) -> dict[str, Any] | None:
    url = asset.get("browser_download_url")
    if not isinstance(url, str) or not url_allowed(url):
        return None
    size = asset.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        return None
    digest = asset.get("digest")
    return {
        "name": str(asset.get("name") or ""),
        "size": size,
        "digest": digest if isinstance(digest, str) else None,
        "url": url,
    }


def select_release(releases: Any) -> dict[str, Any] | None:
    """Highest version among non-draft releases with a valid tag and the exact win64 zip."""
    best: dict[str, Any] | None = None
    best_key: tuple[Any, ...] | None = None
    if not isinstance(releases, list):
        return None
    for release in releases:
        if not isinstance(release, dict) or release.get("draft") is True:
            continue
        version = normalize_version(release.get("tag_name"))
        key = parse_version(version) if version else None
        if not version or key is None:
            continue
        if best_key is not None and key <= best_key:
            continue
        assets = release.get("assets") if isinstance(release.get("assets"), list) else []
        zip_name = f"FragClip-{version}-win64.zip"
        asset = None
        for item in assets:
            if isinstance(item, dict) and item.get("name") == zip_name:
                asset = item
                break
        if asset is None:
            continue
        entry = _asset_entry(asset)
        if entry is None or entry["size"] > MAX_DOWNLOAD_BYTES:
            continue
        sums = None
        for item in assets:
            if isinstance(item, dict) and item.get("name") == SUMS_NAME:
                candidate = _asset_entry(item)
                if candidate is not None and candidate["size"] <= MAX_SUMS_BYTES:
                    sums = candidate
                break
        body = release.get("body")
        name = release.get("name")
        best = {
            "version": version,
            "tag": str(release.get("tag_name") or f"v{version}").strip(),
            "name": str(name).strip() if isinstance(name, str) and name.strip() else f"FragClip {version}",
            "notes": body[:30000] if isinstance(body, str) else "",
            "prerelease": bool(release.get("prerelease")) or "-" in version,
            "published_at": str(release.get("published_at") or "") or None,
            "release_url": _release_page_url(release, version),
            "asset": entry,
            "sums": sums,
        }
        best_key = key
    return best


def fetch_releases(timeout: float = CHECK_TIMEOUT_S) -> list[Any]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        resp = httpx.get(
            RELEASES_API_URL, timeout=httpx.Timeout(timeout, connect=min(4.0, timeout)),
            headers=headers, follow_redirects=False,
        )
    except httpx.TimeoutException as exc:
        raise UpdateCheckError(
            "GitHub did not answer in time. Check your internet connection and try again.", "timeout"
        ) from exc
    except httpx.HTTPError as exc:
        raise UpdateCheckError(
            "Could not reach GitHub. Check your internet connection and try again.", "offline"
        ) from exc
    if resp.status_code == 429 or (
        resp.status_code == 403 and resp.headers.get("x-ratelimit-remaining") == "0"
    ):
        raise UpdateCheckError(
            "GitHub is rate-limiting update checks right now. Try again in a few minutes.", "rate_limited"
        )
    if resp.status_code != 200:
        raise UpdateCheckError(f"GitHub returned an error (HTTP {resp.status_code}). Try again later.", "http_error")
    try:
        data = resp.json()
    except ValueError as exc:
        raise UpdateCheckError("GitHub returned an unexpected answer. Try again later.", "bad_response") from exc
    if not isinstance(data, list):
        raise UpdateCheckError("GitHub returned an unexpected answer. Try again later.", "bad_response")
    return data


# --------------------------------------------------------------------------- #
# cache
# --------------------------------------------------------------------------- #
_lock = threading.RLock()
_check_inflight = False


def _update_dir() -> Path:
    return config.DATA_DIR / "update"


def _cache_path() -> Path:
    return _update_dir() / "cache.json"


def _write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    # The helper may be reading the same file at this instant: retry the replace briefly.
    for attempt in range(12):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 11:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.05)


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def load_cache() -> dict[str, Any]:
    with _lock:
        return _read_json(_cache_path()) or {}


def save_cache(data: dict[str, Any]) -> None:
    with _lock:
        try:
            _write_json_atomic(_cache_path(), data)
        except OSError:
            pass


def auto_check_enabled() -> bool:
    return bool(config.load_settings().get("auto_check_updates", True))


def check_for_update(manual: bool = False) -> dict[str, Any]:
    """Ask GitHub for the newest release. Automatic checks are silent and rate-limited."""
    global _check_inflight
    with _lock:
        if not manual:
            if not auto_check_enabled():
                return {"ok": True, "skipped": True}
            cache = load_cache()
            if time.time() - float(cache.get("last_check_at") or 0) < AUTO_CHECK_INTERVAL_S:
                return {"ok": True, "skipped": True, "cached": True}
            if _check_inflight:
                return {"ok": True, "skipped": True}
        _check_inflight = True
    try:
        releases = fetch_releases()
        latest = select_release(releases)
        cache = load_cache()
        cache["last_check_at"] = time.time()
        cache["latest"] = latest
        cache["last_error"] = None if latest else "No FragClip release with a Windows download was found on GitHub yet."
        save_cache(cache)
        return {"ok": True, "latest": latest}
    except UpdateCheckError as exc:
        cache = load_cache()
        cache["last_check_at"] = time.time()
        cache["last_error"] = str(exc)
        save_cache(cache)
        if manual:
            return {"ok": False, "error": str(exc), "error_code": exc.code}
        return {"ok": True, "silent": True}
    except Exception:  # noqa: BLE001 - an automatic check must never break the app
        if manual:
            return {"ok": False, "error": "Could not check for updates. Try again later.", "error_code": "error"}
        return {"ok": True, "silent": True}
    finally:
        with _lock:
            _check_inflight = False


def cleanup_old_helper_dirs(now: float | None = None, max_age_s: float = TEMP_HELPER_MAX_AGE_S) -> list[str]:
    """Remove old ``%TEMP%\\fragclip-update-helper-*`` folders left by earlier builds.

    Only real folders with exactly that name pattern are removed, never links/junctions,
    and only when older than one day.
    """
    removed: list[str] = []
    base = Path(tempfile.gettempdir())
    current = time.time() if now is None else float(now)
    try:
        entries = list(base.iterdir())
    except OSError:
        return removed
    for entry in entries:
        name = entry.name
        if not name.startswith(TEMP_HELPER_PREFIX) or len(name) <= len(TEMP_HELPER_PREFIX):
            continue
        try:
            if _is_reparse_point(entry):
                continue  # never follow or delete symlinks / junctions
            st = os.lstat(entry)
            if not stat.S_ISDIR(st.st_mode):
                continue
            if current - float(st.st_mtime) < max_age_s:
                continue
            shutil.rmtree(entry)
            removed.append(name)
        except OSError:
            continue
    return removed


def _auto_loop(stop_event: threading.Event, tick: float) -> None:
    """Periodic tick so the 6-hour rule also works for an app left open for days."""
    while not stop_event.wait(tick):
        try:
            check_for_update(manual=False)
        except Exception:  # noqa: BLE001 - background ticks are always silent
            pass


def start_auto_check(
    delay: float | None = None, tick: float | None = None, stop_event: threading.Event | None = None,
) -> None:
    """Schedule the silent automatic check shortly after start and keep ticking while the app runs.

    ``check_for_update`` itself enforces the setting and the 6-hour interval, so ticks are cheap.
    """
    cleanup_old_helper_dirs()
    if not auto_check_enabled():
        return
    stop = stop_event if stop_event is not None else _auto_stop

    def run() -> None:
        if stop.is_set():
            return
        try:
            check_for_update(manual=False)
        except Exception:  # noqa: BLE001
            pass

    timer = threading.Timer(AUTO_CHECK_DELAY_S if delay is None else delay, run)
    timer.daemon = True
    timer.start()
    loop = threading.Thread(
        target=_auto_loop, args=(stop, AUTO_LOOP_TICK_S if tick is None else tick),
        name="fragclip-update-check", daemon=True,
    )
    loop.start()


def _newer_latest(cache: dict[str, Any]) -> dict[str, Any] | None:
    latest = cache.get("latest")
    if not isinstance(latest, dict):
        return None
    version = latest.get("version")
    if not isinstance(version, str) or not is_newer(version, config.VERSION):
        return None
    return latest


def dismiss_version(version: str) -> None:
    """'Later': hide this version's banner until a newer release appears."""
    cache = load_cache()
    latest = cache.get("latest")
    if isinstance(latest, dict) and latest.get("version") == version:
        cache["dismissed_version"] = version
        save_cache(cache)


def _public_candidate(release: dict[str, Any] | None) -> dict[str, Any] | None:
    if not release:
        return None
    asset = release.get("asset") or {}
    return {
        "version": release.get("version"),
        "tag": release.get("tag"),
        "name": release.get("name"),
        "notes": release.get("notes") or "",
        "prerelease": bool(release.get("prerelease")),
        "published_at": release.get("published_at"),
        "release_url": release.get("release_url"),
        "size": asset.get("size"),
    }


def _iso(ts: Any) -> str | None:
    try:
        value = float(ts)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(value))


# --------------------------------------------------------------------------- #
# runtime state (download / extract / restart)
# --------------------------------------------------------------------------- #
_state: dict[str, Any] = {
    "phase": "idle",  # idle | starting | downloading | verifying | extracting | restarting | error
    "progress": 0.0,
    "message": "",
    "error": None,
    "error_code": None,
    "target_version": None,
    "release_url": None,
}
_install_thread: threading.Thread | None = None
_cancel = threading.Event()
_auto_stop = threading.Event()
_startup_notice: str | None = None
_helper_procs: list[subprocess.Popen[Any]] = []
_exit_process: Callable[[], None] = lambda: os._exit(0)

# Hand-over gate: from the moment the update is handed to the helper until the process exits
# (or the hand-over is cancelled) no new job may be queued, so nothing can be killed by the restart.
_handover_lock = threading.RLock()
_handover: dict[str, Any] = {"active": False, "token": None, "root": None}


def handover_active() -> bool:
    with _handover_lock:
        return bool(_handover["active"])


@contextmanager
def job_gate() -> Iterator[None]:
    """Context for queueing a job: refuses with a clear error while an update is taking over."""
    with _handover_lock:
        if _handover["active"]:
            raise HandoverInProgress(HANDOVER_MESSAGE)
        yield


def _set(**fields: Any) -> None:
    with _lock:
        _state.update(fields)


def _snapshot() -> dict[str, Any]:
    with _lock:
        snap = dict(_state)
    snap["progress"] = round(float(snap.get("progress") or 0.0), 4)
    return snap


def cancel_requested() -> bool:
    return _cancel.is_set()


# --------------------------------------------------------------------------- #
# where things live / blockers
# --------------------------------------------------------------------------- #
def is_packaged_build() -> bool:
    """True only inside the portable PyInstaller build (never in a source checkout)."""
    return bool(config.IS_FROZEN) and bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    if config.IS_FROZEN:
        return Path(sys.executable).resolve().parent
    return Path(config.ROOT)


def update_root(app: Path) -> Path:
    """Staging/backup/journal folder beside the app folder (same volume, outside the app).

    The folder name is ASCII-only (a short hash of the app folder name), so the visible
    "RESTORE FRAGCLIP.cmd" written into the app folder stays pure ASCII and works with
    spaces and non-ASCII characters in the app path (it reaches the folder via ``%~dp0..``).
    """
    key = hashlib.sha1(app.name.lower().encode("utf-8")).hexdigest()[:8]
    return app.parent / f"{UPDATE_ROOT_PREFIX}{key}"


def restore_cmd_path(app: Path) -> Path:
    return app / RESTORE_CMD_NAME


def _restore_cmd_text(app: Path) -> str:
    """Text of the visible RESTORE FRAGCLIP.cmd (pure ASCII; reaches the update folder via %~dp0)."""
    root_name = update_root(app).name
    powershell = str(system32_dir() / "WindowsPowerShell" / "v1.0" / "powershell.exe")
    # "start /b" lets the batch file finish at once, so removing it after the rollback is safe.
    return "\r\n".join([
        "@echo off",
        "rem FragClip restore helper: run this if FragClip does not start after an interrupted update.",
        "rem It puts the previous program files back from the backup and starts FragClip again.",
        f'start "" /b "{powershell}" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden '
        f'-File "%~dp0..\\{root_name}\\{HELPER_NAME}" "%~dp0..\\{root_name}\\{RESTORE_JOB_NAME}"',
        "exit /b 0",
        "",
    ])


def _remove_restore_cmd(app: Path) -> None:
    """Remove the visible restore command, but only if it is the one the helper wrote."""
    path = restore_cmd_path(app)
    try:
        if not path.is_file() or _is_reparse_point(path):
            return
        text = path.read_text(encoding="ascii", errors="ignore")
        if "helper.ps1" in text and "restore-job.json" in text:
            path.unlink(missing_ok=True)
    except OSError:
        pass


def busy_reason() -> str | None:
    """Why installing right now would interrupt work: running/queued jobs or CS2."""
    try:
        running = db.running_job()
        queued = db.count_queued_jobs()
    except sqlite3.Error:
        running, queued = None, 0
    if running is not None:
        label = _JOB_LABELS.get(str(running["type"]), "A job")
        title = str(running["title"] or "").strip()
        suffix = f" ({title})" if title else ""
        return f"{label} is running{suffix}. Wait for it to finish before installing the update."
    if queued > 0:
        noun = "job is" if queued == 1 else "jobs are"
        return f"{queued} {noun} waiting in the queue. Wait for the queue to finish before installing the update."
    try:
        if tools.cs2_running():
            return "Counter-Strike 2 is running. Close the game before installing the update."
    except OSError:
        pass
    return None


def _probe_writable(folder: Path) -> bool:
    probe = folder / f".fragclip-write-probe-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    try:
        with open(probe, "wb") as fh:
            fh.write(b"ok")
        probe.unlink()
        return True
    except OSError:
        try:
            probe.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def install_location_problem(app: Path) -> str | None:
    """Read-only or unexpected install folder -> user-facing message (None when fine)."""
    if not app.is_dir():
        return "The FragClip folder was not found. Download the new release from GitHub Releases instead."
    if not (app / EXE_NAME).is_file():
        return (
            "This does not look like the portable FragClip folder (FragClip.exe is missing). "
            "Download the new release from GitHub Releases instead."
        )
    for folder in (app, app.parent):
        if not _probe_writable(folder):
            return READ_ONLY_MESSAGE
    return None


# --------------------------------------------------------------------------- #
# status / check API
# --------------------------------------------------------------------------- #
def update_status() -> dict[str, Any]:
    global _startup_notice
    cache = load_cache()
    newer = _newer_latest(cache)
    dismissed = cache.get("dismissed_version")
    available = newer if (newer and newer.get("version") != dismissed) else None
    packaged = is_packaged_build()
    with _lock:
        if _startup_notice and _state["phase"] == "idle":
            _state.update(phase="error", error=_startup_notice, error_code="rolled_back", message="", progress=0.0)
            _startup_notice = None
        if _state["phase"] == "restarting":
            journal = _read_json(update_root(app_dir()) / JOURNAL_NAME)
            if journal and journal.get("state") == "aborted":
                _state.update(
                    phase="error", error=str(journal.get("error") or "The update could not be started."),
                    error_code="helper_aborted", message="", progress=0.0,
                )
                shutil.rmtree(update_root(app_dir()), ignore_errors=True)
    return {
        "current_version": config.VERSION,
        "packaged": packaged,
        "install_supported": packaged,
        "install_blocked_reason": None if packaged else SOURCE_CHECKOUT_MESSAGE,
        "checked_at": _iso(cache.get("last_check_at")),
        "last_check_error": cache.get("last_error") if not newer else None,
        "latest": _public_candidate(newer),
        "available": _public_candidate(available),
        "prerelease": bool(newer.get("prerelease")) if newer else False,
        "dismissed_version": dismissed if isinstance(dismissed, str) else None,
        "auto_check": auto_check_enabled(),
        "releases_url": RELEASES_PAGE_URL,
        "install": _snapshot(),
    }


def manual_check() -> dict[str, Any]:
    result = check_for_update(manual=True)
    status = update_status()
    status["check"] = {
        "ok": bool(result.get("ok")),
        "error": result.get("error"),
        "error_code": result.get("error_code"),
    }
    return status


# --------------------------------------------------------------------------- #
# checksum verification
# --------------------------------------------------------------------------- #
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_sums(text: str, filename: str) -> set[str]:
    """All SHA-256 digests listed for ``filename`` in a ``sha256sum`` style file."""
    found: set[str] = set()
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = re.match(r"^([0-9a-fA-F]{64})\s+[* ]?(.+)$", line)
        if not match:
            continue
        name = match.group(2).strip().replace("\\", "/").rsplit("/", 1)[-1]
        if name == filename:
            found.add(match.group(1).lower())
    return found


def expected_sha256(api_digest: Any, sums_text: str | None, filename: str) -> str:
    """Agree the API asset digest with SHA256SUMS.txt. Raises UpdateError when missing or different."""
    from_api: str | None = None
    if isinstance(api_digest, str) and api_digest.strip():
        raw = api_digest.strip().lower()
        if not raw.startswith("sha256:"):
            raise UpdateError("GitHub reported an unsupported checksum for this release asset.", "bad_digest")
        value = raw[len("sha256:"):]
        if not re.fullmatch(r"[0-9a-f]{64}", value):
            raise UpdateError("GitHub reported a malformed checksum for this release asset.", "bad_digest")
        from_api = value
    from_sums: set[str] | None = None
    if sums_text is not None:
        from_sums = parse_sums(sums_text, filename)
        if not from_sums:
            raise UpdateError(f"{SUMS_NAME} does not list {filename}, so the update was not installed.", "bad_sums")
    if from_api and from_sums:
        if from_sums != {from_api}:
            raise UpdateError(
                f"The GitHub asset digest and {SUMS_NAME} disagree, so the update was not installed.",
                "checksum_disagreement",
            )
        return from_api
    if from_api:
        return from_api
    if from_sums:
        if len(from_sums) > 1:
            raise UpdateError(f"{SUMS_NAME} lists conflicting digests for {filename}.", "checksum_disagreement")
        return next(iter(from_sums))
    raise UpdateError(
        "This release has no checksum (no asset digest and no SHA256SUMS.txt), so the update was not installed.",
        "no_checksum",
    )


# --------------------------------------------------------------------------- #
# safe archive extraction
# --------------------------------------------------------------------------- #
def _bad_entry(name: str, why: str) -> UpdateError:
    shown = name if len(name) <= 120 else name[:117] + "..."
    return UpdateError(f"The update archive is not safe ({why}: {shown!r}).", "unsafe_archive")


def safe_member_parts(name: str) -> tuple[str, ...]:
    """Validate a zip member name and split it. Raises UpdateError for anything risky."""
    if not isinstance(name, str) or not name or "\x00" in name:
        raise _bad_entry(str(name), "empty name")
    if "\\" in name:
        raise _bad_entry(name, "backslash in path")
    if name.startswith("/"):
        raise _bad_entry(name, "absolute path")
    if ":" in name:
        raise _bad_entry(name, "drive letter or stream name")
    if any(ord(ch) < 32 for ch in name):
        raise _bad_entry(name, "control character")
    parts = name.split("/")
    if parts and parts[-1] == "":
        parts = parts[:-1]
    if not parts:
        raise _bad_entry(name, "empty path")
    for part in parts:
        if part in ("", ".", ".."):
            raise _bad_entry(name, "relative path segment")
        if part != part.rstrip(" .") or part.startswith(" "):
            raise _bad_entry(name, "trailing dot or space")
        if part.split(".", 1)[0].lower() in _RESERVED_NAMES:
            raise _bad_entry(name, "reserved device name")
    return tuple(parts)


def is_program_entry(entry: str) -> bool:
    """Entries the swap is allowed to replace: plain top-level program names only."""
    if not isinstance(entry, str) or not _ENTRY_RE.match(entry):
        return False
    if entry.endswith((".", " ")):
        return False
    lower = entry.lower()
    if lower in USER_DATA_NAMES or entry in FORBIDDEN_NAMES or lower in FORBIDDEN_NAMES:
        return False
    if lower.endswith(FORBIDDEN_SUFFIXES):
        return False
    return True


def _is_reparse_point(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    attributes = getattr(st, "st_file_attributes", 0)
    return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def _scan_no_reparse(root: Path) -> None:
    for current, dirs, files in os.walk(root, followlinks=False):
        base = Path(current)
        for name in [*dirs, *files]:
            if _is_reparse_point(base / name):
                raise UpdateError(
                    "The update archive contains a symbolic link or reparse point, so it was not installed.",
                    "unsafe_archive",
                )


def _read_manifest(new_dir: Path) -> dict[str, Any] | None:
    path = new_dir / MANIFEST_NAME
    if not path.is_file() or _is_reparse_point(path):
        return None
    data = _read_json(path)
    return data if data else None


def validate_release_tree(new_dir: Path, expected_version: str) -> dict[str, Any]:
    """Check the extracted release: launcher, bundle, manifest version, program-only entries."""
    if not new_dir.is_dir() or _is_reparse_point(new_dir):
        raise UpdateError("The update archive did not contain a usable FragClip folder.", "bad_package")
    _scan_no_reparse(new_dir)
    manifest = _read_manifest(new_dir)
    if manifest is None:
        raise UpdateError(
            "This release has no update manifest, so it cannot be installed automatically. "
            "Download it from GitHub Releases instead.",
            "bad_manifest",
        )
    if manifest.get("app") != PROGRAM_APP:
        raise UpdateError("The update archive is not a FragClip release.", "bad_manifest")
    if manifest.get("version") != expected_version:
        raise UpdateError(
            f"The update archive contains version {manifest.get('version')!r} instead of {expected_version}.",
            "version_mismatch",
        )
    if manifest.get("exe") != EXE_NAME:
        raise UpdateError("The update archive names an unexpected launcher.", "bad_manifest")
    raw_entries = manifest.get("entries")
    if not isinstance(raw_entries, list) or not raw_entries or not all(isinstance(e, str) for e in raw_entries):
        raise UpdateError("The update manifest has no valid program file list.", "bad_manifest")
    entries = list(dict.fromkeys(raw_entries))
    for entry in entries:
        if not is_program_entry(entry):
            raise UpdateError(
                f"The update manifest lists a file that is not a program file ({entry!r}), so it was not installed.",
                "bad_manifest",
            )
    actual = sorted(p.name for p in new_dir.iterdir())
    if sorted(entries) != actual:
        raise UpdateError(
            "The update archive does not match its manifest (unexpected or missing files).", "bad_package"
        )
    exe = new_dir / EXE_NAME
    if not exe.is_file() or _is_reparse_point(exe):
        raise UpdateError("The update archive does not contain FragClip.exe.", "bad_package")
    with open(exe, "rb") as fh:
        head = fh.read(2)
    if head != b"MZ" or exe.stat().st_size < 1024:
        raise UpdateError("The FragClip.exe in the update archive is not a valid Windows program.", "bad_package")
    internal = new_dir / "_internal"
    if not internal.is_dir() or _is_reparse_point(internal):
        raise UpdateError("The update archive is missing its _internal folder.", "bad_package")
    launcher_ui = internal / "web" / "dist" / "index.html"
    if not launcher_ui.is_file() or _is_reparse_point(launcher_ui):
        raise UpdateError("The update archive is missing its bundled interface.", "bad_package")
    return {
        "app": PROGRAM_APP,
        "version": expected_version,
        "exe": EXE_NAME,
        "entries": entries,
    }


def extract_release_zip(
    zip_path: Path,
    new_dir: Path,
    expected_version: str,
    *,
    cancel: Callable[[], bool] | None = None,
    max_entries: int = MAX_ZIP_ENTRIES,
    max_total: int = MAX_EXTRACTED_BYTES,
    max_entry: int = MAX_ENTRY_BYTES,
) -> dict[str, Any]:
    """Extract the release zip into ``new_dir`` and validate it. Raises UpdateError."""
    if new_dir.exists():
        shutil.rmtree(new_dir, ignore_errors=True)
    new_dir.mkdir(parents=True, exist_ok=True)
    try:
        try:
            zf = zipfile.ZipFile(zip_path)
        except (zipfile.BadZipFile, OSError) as exc:
            raise UpdateError("The downloaded update is not a valid zip file.", "bad_zip") from exc
        with zf:
            infos = zf.infolist()
            if len(infos) > max_entries:
                raise UpdateError("The update archive contains too many files.", "unsafe_archive")
            seen: set[str] = set()
            declared = 0
            planned: list[tuple[zipfile.ZipInfo, tuple[str, ...], bool]] = []
            top_entries: set[str] = set()
            for info in infos:
                parts = safe_member_parts(info.filename)
                if parts[0] != RELEASE_ROOT:
                    raise _bad_entry(info.filename, "unexpected top-level folder")
                is_dir = info.filename.endswith("/") or info.is_dir()
                rel = parts[1:]
                if not rel:
                    if not is_dir:
                        raise _bad_entry(info.filename, "file at the archive root")
                    continue
                mode = (info.external_attr >> 16) & 0o170000
                if stat.S_ISLNK(mode):
                    raise UpdateError(
                        "The update archive contains a symbolic link, so it was not installed.", "unsafe_archive"
                    )
                if info.flag_bits & 0x1:
                    raise UpdateError("The update archive contains encrypted files.", "unsafe_archive")
                key = "/".join(rel).lower()
                if key in seen:
                    raise _bad_entry(info.filename, "duplicate entry")
                seen.add(key)
                if not is_dir:
                    if info.file_size > max_entry:
                        raise UpdateError("A file in the update archive is too large.", "archive_too_large")
                    declared += info.file_size
                    if declared > max_total:
                        raise UpdateError("The update archive expands beyond the allowed size.", "archive_too_large")
                top_entries.add(rel[0])
                planned.append((info, rel, is_dir))
            for entry in top_entries:
                if not is_program_entry(entry):
                    raise UpdateError(
                        f"The update archive contains user data or an unexpected top-level entry ({entry!r}), "
                        "so it was not installed.",
                        "unsafe_archive",
                    )
            written_total = 0
            for info, rel, is_dir in planned:
                if cancel is not None and cancel():
                    raise _Cancelled()
                target = new_dir.joinpath(*rel)
                if is_dir:
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                # Every parent we just created inside the fresh new_dir must be a real folder.
                probe = target.parent
                while probe != new_dir and probe != probe.parent:
                    if _is_reparse_point(probe):
                        raise UpdateError(
                            "The update archive contains a symbolic link or reparse point, so it was not installed.",
                            "unsafe_archive",
                        )
                    probe = probe.parent
                try:
                    with zf.open(info, "r") as src, open(target, "wb") as dst:
                        written = 0
                        while True:
                            if cancel is not None and cancel():
                                raise _Cancelled()
                            chunk = src.read(1 << 18)
                            if not chunk:
                                break
                            written += len(chunk)
                            written_total += len(chunk)
                            if written > max_entry or written_total > max_total:
                                raise UpdateError(
                                    "The update archive expands beyond the allowed size.", "archive_too_large"
                                )
                            dst.write(chunk)
                except UpdateError:
                    raise
                except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
                    raise UpdateError(
                        "The update archive is damaged (bad checksum or unreadable entry).", "bad_zip"
                    ) from exc
        return validate_release_tree(new_dir, expected_version)
    except _Cancelled:
        shutil.rmtree(new_dir, ignore_errors=True)
        raise
    except UpdateError:
        shutil.rmtree(new_dir, ignore_errors=True)
        raise
    except OSError as exc:
        shutil.rmtree(new_dir, ignore_errors=True)
        raise UpdateError(f"The update could not be extracted: {exc}", "extract_failed") from exc


# --------------------------------------------------------------------------- #
# process / journal helpers
# --------------------------------------------------------------------------- #
def process_create_time(pid: int) -> int:
    """Windows creation time (FILETIME as int) of a process, 0 when unknown. Identifies the exact PID."""
    if os.name != "nt":
        return 0
    try:
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.GetProcessTimes.restype = wintypes.BOOL
        kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        kernel32.CloseHandle.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return 0
        try:
            created, exited, kernel, user = (wintypes.FILETIME() for _ in range(4))
            if not kernel32.GetProcessTimes(
                handle, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(kernel), ctypes.byref(user)
            ):
                return 0
            return (int(created.dwHighDateTime) << 32) | int(created.dwLowDateTime)
        finally:
            kernel32.CloseHandle(handle)
    except Exception:  # noqa: BLE001 - identification is best effort
        return 0


def _process_alive(pid: Any, create_time: Any = 0) -> bool:
    """True when a live process with exactly this PID (and creation time, when given) exists."""
    if os.name != "nt":
        return False
    try:
        pid_int = int(pid)
        expected = int(create_time or 0)
    except (TypeError, ValueError):
        return False
    if pid_int <= 0:
        return False
    try:
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.CloseHandle.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.OpenProcess(0x1000, False, pid_int)
        if not handle:
            return False
        try:
            code = wintypes.DWORD(0)
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != 259:  # STILL_ACTIVE
                return False
        finally:
            kernel32.CloseHandle(handle)
    except Exception:  # noqa: BLE001
        return False
    if expected:
        actual = process_create_time(pid_int)
        if actual and actual != expected:
            return False
    return True


def _read_journal(root: Path) -> dict[str, Any] | None:
    return _read_json(root / JOURNAL_NAME)


def _write_journal(root: Path, journal: dict[str, Any]) -> None:
    journal["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    _write_json_atomic(root / JOURNAL_NAME, journal)


def _helper_alive(root: Path, journal: dict[str, Any] | None = None) -> bool:
    journal = journal if journal is not None else _read_journal(root)
    if not journal:
        return False
    pid = journal.get("helper_pid")
    if pid:
        return _process_alive(pid, journal.get("helper_create_time") or 0)
    # The helper was just launched and has not written its PID yet.
    try:
        return time.time() - float(journal.get("armed_at") or 0) < PROBE_LOCK_GRACE_S
    except (TypeError, ValueError):
        return False


def _helper_source_path() -> Path:
    if config.IS_FROZEN and getattr(sys, "_MEIPASS", None):
        return Path(sys._MEIPASS) / "fragclip" / "update_helper.ps1"
    return Path(__file__).resolve().parents[1] / "update_helper.ps1"


def system32_dir() -> Path:
    """The real Windows system directory (GetSystemDirectoryW) - never PATH, cwd or env vars."""
    if os.name != "nt":
        raise OSError("Windows system directory is only available on Windows")
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetSystemDirectoryW.restype = wintypes.UINT
    kernel32.GetSystemDirectoryW.argtypes = [wintypes.LPWSTR, wintypes.UINT]
    buffer = ctypes.create_unicode_buffer(600)
    length = kernel32.GetSystemDirectoryW(buffer, len(buffer))
    if length <= 0 or length >= len(buffer):
        raise OSError("GetSystemDirectoryW failed")
    return Path(buffer.value)


def _powershell_exe() -> str:
    """Absolute PowerShell path under the real System32 directory (nothing from PATH or cwd)."""
    return str(system32_dir() / "WindowsPowerShell" / "v1.0" / "powershell.exe")


def launch_helper(root: Path, job: dict[str, Any]) -> int:
    """Start the helper hidden (no window, no console) from the update folder and return its PID.

    The helper script and job stay in the update folder beside the app (nothing is copied to
    %TEMP%), so the visible RESTORE FRAGCLIP.cmd can always point at them. stdout/stderr go to
    NUL and the working directory is the temp folder, so Windows lets the helper delete the
    update folder at the end.
    """
    job_path = root / "job.json"
    _write_json_atomic(job_path, job)
    script = root / HELPER_NAME
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    args = [
        _powershell_exe(), "-NoLogo", "-NoProfile", "-NonInteractive",
        "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
        "-File", str(script), str(job_path),
    ]
    proc = subprocess.Popen(
        args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=creationflags, close_fds=True, cwd=tempfile.gettempdir(),
    )
    _helper_procs.append(proc)
    return int(proc.pid)


def _cleanup_root(root: Path) -> None:
    for _ in range(5):
        try:
            if root.exists():
                shutil.rmtree(root)
            return
        except OSError:
            time.sleep(0.2)


def _prepare_root(root: Path) -> None:
    if root.exists():
        if _helper_alive(root):
            raise UpdateError("Another update is already in progress.", "busy_install")
        _cleanup_root(root)
    root.mkdir(parents=True, exist_ok=True)
    source = _helper_source_path()
    if not source.is_file():
        raise UpdateError("The update helper is missing from this build.", "error")
    shutil.copyfile(source, root / HELPER_NAME)


def _probe_install_ready(app: Path) -> str | None:
    """Writable probes without deleting an in-progress staging folder."""
    for folder in (app, app.parent):
        if not _probe_writable(folder):
            return READ_ONLY_MESSAGE
    return None


# --------------------------------------------------------------------------- #
# install
# --------------------------------------------------------------------------- #
def start_install() -> dict[str, Any]:
    """Validate and start the background download/verify/extract/restart flow."""
    global _install_thread
    with _lock:
        if _install_thread is not None and _install_thread.is_alive():
            raise UpdateError("An update is already being downloaded.", "busy_install")
        if _state["phase"] == "restarting":
            raise UpdateError("FragClip is already restarting to finish the update.", "restarting")
        if not is_packaged_build():
            raise UpdateError(SOURCE_CHECKOUT_MESSAGE, "source_checkout")
        cache = load_cache()
        release = _newer_latest(cache)
        if release is None:
            raise UpdateError(
                "No newer FragClip version is known. Check for updates first.", "no_update"
            )
        reason = busy_reason()
        if reason:
            raise UpdateError(reason, "busy")
        app = app_dir()
        problem = install_location_problem(app)
        if problem:
            raise UpdateError(problem, "read_only")
        root = update_root(app)
        if root.exists() and not _helper_alive(root):
            _cleanup_root(root)
        _cancel.clear()
        _state.update(
            phase="starting", progress=0.0, message="Preparing the update…", error=None, error_code=None,
            target_version=release["version"], release_url=release.get("release_url"),
        )
        _install_thread = threading.Thread(
            target=_install_worker, args=(release, app, root), name="fragclip-update", daemon=True
        )
        _install_thread.start()
    return update_status()


def cancel_install() -> dict[str, Any]:
    with _lock:
        phase = _state["phase"]
        if phase == "restarting":
            raise UpdateError("FragClip is already restarting to finish the update.", "restarting")
        if phase not in ("starting", "downloading", "verifying", "extracting"):
            raise UpdateError("No update is being downloaded right now.", "not_downloading")
        _cancel.set()
    return update_status()


def _release_handover() -> None:
    with _handover_lock:
        _handover.update(active=False, token=None, root=None)


def _exit_blocker() -> str | None:
    """Last look for running work just before leaving (new jobs are already refused)."""
    with _handover_lock:
        return busy_reason()


def _abort_handover(root: Path, abort_flag: Path, reason: str) -> None:
    """Cancel the hand-over while the helper is still waiting: tell it to abort, wait for it to
    leave everything unchanged, clean the staging folder and stay in the running app."""
    try:
        abort_flag.write_text("abort\n", encoding="ascii")
    except OSError:
        pass
    deadline = time.time() + ABORT_WAIT_S
    while time.time() < deadline:
        journal = _read_journal(root) or {}
        pid = journal.get("helper_pid")
        if journal.get("state") == "aborted" and not _process_alive(pid, journal.get("helper_create_time") or 0):
            break
        time.sleep(0.1)
    _release_handover()
    _cleanup_root(root)
    _set(
        phase="error", progress=0.0, message="", error_code="busy",
        error=(
            "The update was cancelled before restarting because new work started: "
            f"{reason} Nothing was changed."
        ),
    )


def _commit_exit() -> None:
    """Leave cleanly so the helper can swap the files: stop the job worker, flush the database, exit."""
    from . import jobs  # local import: jobs imports this module for the job gate

    try:
        jobs.manager.stop()
        jobs.manager.join(2.0)
    except Exception:  # noqa: BLE001 - best effort before leaving
        pass
    try:
        db.checkpoint()
    except Exception:  # noqa: BLE001
        pass
    _exit_process()


def _install_worker(release: dict[str, Any], app: Path, root: Path) -> None:
    version = str(release["version"])
    asset = release["asset"]
    try:
        reason = busy_reason()
        if reason:
            raise UpdateError(reason, "busy")
        _prepare_root(root)
        if cancel_requested():
            raise _Cancelled()
        zip_path = root / "update.zip"
        _set(phase="downloading", progress=0.0, message=f"Downloading FragClip {version}…", error=None, error_code=None)

        def on_progress(p: float) -> None:
            _set(progress=0.7 * p, message=f"Downloading FragClip {version}… {int(p * 100)}%")

        tools.http_download(
            asset["url"], zip_path, on_progress, timeout=300.0,
            headers={"User-Agent": USER_AGENT, "Accept": "application/octet-stream"},
            max_bytes=MAX_DOWNLOAD_BYTES, allow_url=url_allowed,
            should_cancel=cancel_requested, max_redirects=5,
        )
        if cancel_requested():
            raise _Cancelled()
        size = zip_path.stat().st_size
        if size <= 0:
            raise UpdateError("The downloaded update file is empty.", "download_failed")
        if isinstance(asset.get("size"), int) and asset["size"] > 0 and size != asset["size"]:
            raise UpdateError("The downloaded update does not match the size of the release asset.", "size_mismatch")

        _set(phase="verifying", progress=0.72, message="Verifying the update…")
        digest = sha256_file(zip_path)
        sums_text: str | None = None
        sums = release.get("sums")
        if isinstance(sums, dict) and sums.get("url"):
            sums_path = root / SUMS_NAME
            tools.http_download(
                sums["url"], sums_path, None, timeout=60.0,
                headers={"User-Agent": USER_AGENT, "Accept": "application/octet-stream"},
                max_bytes=MAX_SUMS_BYTES, allow_url=url_allowed, should_cancel=cancel_requested,
            )
            sums_text = sums_path.read_text(encoding="utf-8", errors="replace")
            sums_path.unlink(missing_ok=True)
        if cancel_requested():
            raise _Cancelled()
        expected = expected_sha256(asset.get("digest"), sums_text, str(asset.get("name") or ""))
        if digest.lower() != expected:
            raise UpdateError(
                "The downloaded update did not match its SHA-256 checksum, so it was not installed.", "hash_mismatch"
            )

        _set(phase="extracting", progress=0.82, message="Extracting the update…")
        manifest = extract_release_zip(zip_path, root / "new", version, cancel=cancel_requested)
        zip_path.unlink(missing_ok=True)
        if cancel_requested():
            raise _Cancelled()

        # ---- hand-over ------------------------------------------------------------------
        # From here on no new job may be queued (job_gate), so nothing can start between the
        # last busy check and the exit. The gate and the busy check are one atomic step.
        token = uuid.uuid4().hex
        port = int(config.PORT)
        abort_flag = root / ABORT_FLAG_NAME
        restore_cmd = restore_cmd_path(app)
        with _handover_lock:
            if not is_packaged_build():
                raise UpdateError(SOURCE_CHECKOUT_MESSAGE, "source_checkout")
            reason = busy_reason()
            if reason:
                raise UpdateError(reason, "busy")
            problem = _probe_install_ready(app)
            if problem:
                raise UpdateError(problem, "read_only")
            _handover.update(active=True, token=token, root=str(root))

        _set(phase="starting", progress=0.95, message="Restarting FragClip to finish the update…")
        job = {
            "mode": "swap",
            "id": token,
            "root": str(root),
            "journal": str(root / JOURNAL_NAME),
            "log": str(root / "helper.log"),
            "app_dir": str(app),
            "stage_dir": str(root / "new"),
            "backup_dir": str(root / "backup"),
            "entries": list(manifest["entries"]),
            "exe_name": manifest["exe"],
            "wait_pid": os.getpid(),
            "wait_create_time": process_create_time(os.getpid()),
            "wait_timeout_s": 90,
            "launch_args": ["--no-browser", "--port", str(port)],
            "health_url": f"http://127.0.0.1:{port}/api/health",
            "expected_version": version,
            "rollback_version": config.VERSION,
            "health_timeout_s": 60,
            "abort_flag": str(abort_flag),
            "restore_cmd": str(restore_cmd),
            "restore_job": str(root / RESTORE_JOB_NAME),
        }
        journal = {
            "id": token,
            "state": "armed",
            "app_dir": str(app),
            "old_pid": os.getpid(),
            "old_create_time": job["wait_create_time"],
            "old_version": config.VERSION,
            "new_version": version,
            "entries": list(manifest["entries"]),
            "exe_name": manifest["exe"],
            "moved": [],
            "absent": [],
            "placed": [],
            "helper_pid": None,
            "helper_create_time": 0,
            "armed_at": time.time(),
            "error": None,
            "port": port,
            "health_url": job["health_url"],
            "restore_cmd": str(restore_cmd),
            "abort_flag": str(abort_flag),
        }
        try:
            _write_journal(root, journal)
            pid = launch_helper(root, job)
            journal["helper_pid"] = pid
            journal["helper_create_time"] = process_create_time(pid) or 0
            _write_journal(root, journal)
        except Exception:
            _release_handover()
            raise
        _set(phase="restarting", progress=1.0, message="Restarting FragClip to finish the update…")

        # Give the HTTP response time to flush, then look one last time for running work
        # (for example CS2 that was opened meanwhile - new jobs are already refused by the
        # gate). If something is running, tell the waiting helper to abort and stay in the
        # app; nothing has been moved at that point.
        time.sleep(RESTART_EXIT_DELAY_S)
        reason = _exit_blocker()
        if reason:
            _abort_handover(root, abort_flag, reason)
            return
        _commit_exit()
        return
    except _Cancelled:
        _cleanup_root(root)
        _set(phase="idle", progress=0.0, message="Update cancelled.", error=None, error_code=None, target_version=None)
    except UpdateError as exc:
        _cleanup_root(root)
        _set(phase="error", progress=0.0, message="", error=str(exc), error_code=exc.code)
    except tools.ToolError as exc:
        _cleanup_root(root)
        if cancel_requested() or str(exc) == "cancelled":
            _set(phase="idle", progress=0.0, message="Update cancelled.", error=None, error_code=None, target_version=None)
        else:
            _set(
                phase="error", progress=0.0, message="", error_code="download_failed",
                error=f"The update download failed: {exc}",
            )
    except httpx.HTTPError as exc:
        _cleanup_root(root)
        _set(
            phase="error", progress=0.0, message="", error_code="download_failed",
            error=f"The update download failed: {exc}",
        )
    except Exception as exc:  # noqa: BLE001 - surface anything unexpected in the UI, never crash
        _cleanup_root(root)
        _set(phase="error", progress=0.0, message="", error_code="error",
             error=f"The update could not be installed: {exc}")


# --------------------------------------------------------------------------- #
# startup recovery (power loss / crash between swap steps)
# --------------------------------------------------------------------------- #
def _rollback_with_journal(app: Path, root: Path, journal: dict[str, Any]) -> tuple[bool, str | None]:
    """Synchronous, idempotent fallback rollback (used when the helper cannot be started).

    Same rules as the helper's Invoke-Rollback: restore every backup copy; delete an entry
    without a backup copy ONLY when the journal lists it in ``absent`` (the old version never
    had it). A restored old file is never deleted, even when rollback runs several times.
    """
    backup = root / "backup"
    entries = [str(e) for e in (journal.get("entries") or []) if isinstance(e, str) and is_program_entry(e)]
    absent = {str(e) for e in (journal.get("absent") or [])}
    try:
        for entry in entries:
            target = app / entry
            saved = backup / entry
            if saved.exists():
                if target.exists():
                    _remove_path(target)
                os.replace(saved, target)
        if backup.is_dir():
            for item in list(backup.iterdir()):
                target = app / item.name
                if target.exists():
                    _remove_path(target)
                os.replace(item, target)
        for entry in entries:
            target = app / entry
            if entry in absent and target.exists():
                _remove_path(target)
        exe_name = str(journal.get("exe_name") or EXE_NAME)
        if not (app / exe_name).is_file():
            return False, "The previous FragClip.exe is missing after restoring the backup."
        _remove_restore_cmd(app)
        return True, None
    except OSError as exc:
        return False, str(exc)


def _remove_path(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def _recover_job(root: Path, journal: dict[str, Any], wait_pid: int, wait_create_time: int) -> dict[str, Any]:
    app = Path(str(journal.get("app_dir") or ""))
    port = int(journal.get("port") or config.PORT)
    return {
        "mode": "recover",
        "id": str(journal.get("id") or ""),
        "root": str(root),
        "journal": str(root / JOURNAL_NAME),
        "log": str(root / "helper.log"),
        "app_dir": str(app),
        "stage_dir": str(root / "new"),
        "backup_dir": str(root / "backup"),
        "entries": list(journal.get("entries") or []),
        "exe_name": str(journal.get("exe_name") or EXE_NAME),
        "wait_pid": int(wait_pid),
        "wait_create_time": int(wait_create_time),
        "wait_timeout_s": 60,
        "launch_args": ["--no-browser", "--port", str(port)],
        "health_url": str(journal.get("health_url") or f"http://127.0.0.1:{port}/api/health"),
        "expected_version": str(journal.get("old_version") or ""),
        "rollback_version": str(journal.get("old_version") or ""),
        "health_timeout_s": 60,
        "abort_flag": "",
        "restore_cmd": str(restore_cmd_path(app)),
    }


def _rollback_message(journal: dict[str, Any], reason: str | None) -> str:
    new = journal.get("new_version") or "the new version"
    old = journal.get("old_version") or config.VERSION
    why = (reason or journal.get("error") or "").strip()
    if why and not why.endswith((".", "!", "?")):
        why += "."
    return ROLLED_BACK_MESSAGE.format(new=new, old=old, reason=why).strip()


def startup_recovery(app: Path | None = None) -> tuple[str, str | None]:
    """Resolve an update that was armed, interrupted or rolled back. Call once at startup.

    Returns (outcome, message). Outcomes: ``none``/``cleaned``/``supervised`` continue the
    normal start; ``waiting`` and ``handoff`` mean this process must exit now (an update is
    being installed, or the helper is about to roll back / restart).
    """
    global _startup_notice
    app = Path(app) if app is not None else app_dir()
    root = update_root(app)
    journal_path = root / JOURNAL_NAME
    if not journal_path.is_file():
        if root.exists() and not _helper_alive(root):
            _cleanup_root(root)
            _remove_restore_cmd(app)
        return "none", None
    journal = _read_journal(root) or {}
    state = str(journal.get("state") or "")
    token = os.environ.get(ENV_TOKEN)

    if state == "armed":
        if _helper_alive(root, journal):
            return "waiting", "An update is being installed. FragClip will start again by itself in a moment."
        _cleanup_root(root)
        _remove_restore_cmd(app)
        return "cleaned", None

    if state in ("swapping", "placing", "verifying", "rolling_back", "rollback_failed"):
        if (
            state in ("placing", "verifying")
            and token
            and token == journal.get("id")
            and journal.get("new_version") == config.VERSION
            and _helper_alive(root, journal)
        ):
            return "supervised", None
        backup = root / "backup"
        has_backup = backup.is_dir() and any(backup.iterdir())
        touched = has_backup or state in ("placing", "verifying", "rolling_back", "rollback_failed")
        if not touched and not journal.get("moved"):
            # Nothing was moved yet; the old files are intact.
            _cleanup_root(root)
            _remove_restore_cmd(app)
            return "cleaned", None
        if (root / HELPER_NAME).is_file():
            if config.IS_FROZEN:
                try:
                    launch_helper(root, _recover_job(root, journal, os.getpid(), process_create_time(os.getpid())))
                    return "handoff", None
                except OSError:
                    pass
        ok, error = _rollback_with_journal(app, root, journal)
        if ok:
            message = _rollback_message(journal, None)
            _startup_notice = message
            _cleanup_root(root)
            return "rolled_back", message
        return "recovery_failed", f"An interrupted update could not be rolled back yet: {error}"

    if state in ("done", "rolled_back", "aborted", "failed"):
        reason = journal.get("error") if isinstance(journal.get("error"), str) else None
        _cleanup_root(root)
        _remove_restore_cmd(app)
        if state == "rolled_back":
            message = _rollback_message(journal, reason)
            _startup_notice = message
            return "rolled_back", message
        if state == "aborted" and reason:
            _startup_notice = reason
            return "aborted", reason
        return "cleaned", None

    _cleanup_root(root)
    _remove_restore_cmd(app)
    return "cleaned", None


def reset_for_tests() -> None:
    """Reset in-memory updater state (tests only)."""
    global _install_thread, _startup_notice
    with _lock:
        _state.update(phase="idle", progress=0.0, message="", error=None, error_code=None,
                      target_version=None, release_url=None)
        _install_thread = None
        _startup_notice = None
        _cancel.clear()
        _handover.update(active=False, token=None, root=None)
