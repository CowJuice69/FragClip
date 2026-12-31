"""Locate, install and validate the external Windows tools FragClip needs.

Everything is downloaded on demand into ``data/tools`` (never into the game
folder, except the temporary CSDM server plugin installed while recording):

    data/tools/hlae/                 HLAE.exe + x64/AfxHookSource2.dll
    data/tools/ffmpeg/bin/ffmpeg.exe FFmpeg (gyan.dev essentials / BtbN fallback)
    data/tools/cs2-plugin/server.dll CSDM CS2 server plugin (MIT)
    data/tools/boiler-writter/       akiver boiler-writter (Valve GC helper)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import winreg
import zipfile
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin

import httpx

from .. import config

CS_FOLDER_NAME = "Counter-Strike Global Offensive"
HLAE_RELEASES_API = "https://api.github.com/repos/advancedfx/advancedfx/releases/latest"
FFMPEG_URLS = (
    "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
)
PLUGIN_URL = "https://raw.githubusercontent.com/akiver/cs-demo-manager/main/static/cs2/server.dll"
PLUGIN_FROZEN = {14030, 14088, 14094, 14103, 14112, 14152, 14168, 14196}
PLUGIN_FROZEN_URL = "https://raw.githubusercontent.com/akiver/cs-demo-manager/main/static/cs2/server_{ver}.dll"
BOILER_VERSION = "1.7.0"
BOILER_ZIP_URL = (
    f"https://github.com/akiver/boiler-writter/releases/download/v{BOILER_VERSION}/"
    f"boiler-writter-win-{BOILER_VERSION}.zip"
)

ProgressCb = Callable[[float], None] | None
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ToolError(RuntimeError):
    """User-facing tool problem."""


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def http_download(
    url: str,
    dest: Path,
    progress: ProgressCb = None,
    timeout: float = 600.0,
    *,
    headers: dict[str, str] | None = None,
    max_bytes: int | None = None,
    allow_url: Callable[[str], bool] | None = None,
    should_cancel: Callable[[], bool] | None = None,
    max_redirects: int = 5,
) -> None:
    """Download ``url`` to ``dest`` through a ``.part`` file.

    Optional guards used by the updater: ``headers`` overrides the User-Agent,
    ``max_bytes`` aborts oversized files, ``should_cancel`` aborts between chunks
    and ``allow_url`` checks every redirect hop against an allowlist.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req_headers = {"User-Agent": "FragClip/0.1"}
    if headers:
        req_headers.update(headers)
    try:
        with httpx.Client(
            follow_redirects=allow_url is None,
            timeout=httpx.Timeout(connect=30.0, read=timeout, write=60.0, pool=30.0),
        ) as http:
            current = url
            hops = 0
            while True:
                with http.stream("GET", current, headers=req_headers) as resp:
                    if allow_url is not None and resp.is_redirect:
                        location = resp.headers.get("location")
                        hops += 1
                        if not location or hops > max_redirects:
                            raise ToolError("Too many or invalid redirects.")
                        current = urljoin(current, location)
                        if not allow_url(current):
                            raise ToolError("Refused a redirect to an untrusted host.")
                        continue
                    resp.raise_for_status()
                    total = int(resp.headers.get("content-length") or 0)
                    if max_bytes is not None and total > max_bytes:
                        raise ToolError("The file is larger than the allowed size limit.")
                    done = 0
                    with open(tmp, "wb") as fh:
                        for chunk in resp.iter_bytes(1 << 18):
                            if should_cancel is not None and should_cancel():
                                raise ToolError("cancelled")
                            fh.write(chunk)
                            done += len(chunk)
                            if max_bytes is not None and done > max_bytes:
                                raise ToolError("The file is larger than the allowed size limit.")
                            if progress and total:
                                try:
                                    progress(min(1.0, done / total))
                                except Exception:  # noqa: BLE001 - progress callbacks must not break downloads
                                    pass
                    break
        os.replace(tmp, dest)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def check_zip(zip_path: Path) -> None:
    """Reject a damaged download before the installed copy is removed."""
    try:
        with zipfile.ZipFile(zip_path) as zf:
            bad = zf.testzip()
    except zipfile.BadZipFile as exc:
        raise ToolError(f"Corrupted download: {zip_path.name}. Try again.") from exc
    if bad:
        raise ToolError(f"Corrupted download: {zip_path.name}. Try again.")


def extract_zip(zip_path: Path, dest_dir: Path) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(dest_dir)


def run_capture(args: list[str], timeout: float = 20.0) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            args, capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW,
            encoding="utf-8", errors="replace",
        )
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, "", str(exc)


def is_process_running(image_name: str) -> bool:
    code, out, _ = run_capture(["tasklist", "/fi", f"imagename eq {image_name}", "/nh"], timeout=10)
    if code != 0:
        return False
    return image_name.lower() in out.lower()


# --------------------------------------------------------------------------- #
# Steam / CS2
# --------------------------------------------------------------------------- #
def find_steam_folder() -> Path | None:
    candidates: list[Path] = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            value, _ = winreg.QueryValueEx(key, "SteamPath")
            if value:
                candidates.append(Path(str(value)))
    except OSError:
        pass
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam") as key:
            value, _ = winreg.QueryValueEx(key, "InstallPath")
            if value:
                candidates.append(Path(str(value)))
    except OSError:
        pass
    candidates += [Path(r"C:\Program Files (x86)\Steam"), Path(r"C:\Program Files\Steam")]
    for cand in candidates:
        if (cand / "steamapps").is_dir() or (cand / "steam.exe").is_file():
            return cand
    return None


def find_cs2_folder() -> Path | None:
    steam = find_steam_folder()
    if not steam:
        return None
    roots = [steam]
    vdf = steam / "steamapps" / "libraryfolders.vdf"
    if vdf.is_file():
        try:
            text = vdf.read_text(encoding="utf-8", errors="replace")
            for raw in re.findall(r'"path"\s+"([^"]+)"', text):
                roots.append(Path(raw.replace("\\\\", "\\")))
        except OSError:
            pass
    seen: set[str] = set()
    for root in roots:
        key = str(root).lower()
        if key in seen:
            continue
        seen.add(key)
        folder = root / "steamapps" / "common" / CS_FOLDER_NAME
        if (folder / "game" / "bin" / "win64" / "cs2.exe").is_file():
            return folder
    return None


def cs2_exe() -> Path | None:
    folder = find_cs2_folder()
    if not folder:
        return None
    exe = folder / "game" / "bin" / "win64" / "cs2.exe"
    return exe if exe.is_file() else None


def read_steam_inf() -> dict[str, str]:
    folder = find_cs2_folder()
    out: dict[str, str] = {}
    if not folder:
        return out
    inf = folder / "game" / "csgo" / "steam.inf"
    if not inf.is_file():
        return out
    try:
        for line in inf.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line:
                key, _, value = line.partition("=")
                out[key.strip()] = value.strip()
    except OSError:
        pass
    return out


def _plugin_protocol() -> int | None:
    patch = read_steam_inf().get("PatchVersion", "")
    parts = patch.split(".")
    if len(parts) < 3:
        return None
    try:
        return int(parts[0] + parts[1] + parts[2])
    except ValueError:
        return None


def cs2_running() -> bool:
    return is_process_running("cs2.exe")


def steam_running() -> bool:
    return is_process_running("steam.exe")


# --------------------------------------------------------------------------- #
# HLAE
# --------------------------------------------------------------------------- #
def hlae_dir() -> Path:
    return config.TOOLS_DIR / "hlae"


def find_hlae() -> Path | None:
    for name in ("HLAE.exe", "hlae.exe"):
        exe = hlae_dir() / name
        if exe.is_file():
            return exe
    return None


def hlae_info() -> dict[str, Any]:
    exe = find_hlae()
    if not exe:
        return {"ok": False, "path": None, "version": None}
    info_file = exe.parent / "install-info.json"
    version = None
    if info_file.is_file():
        try:
            version = json.loads(info_file.read_text(encoding="utf-8")).get("tag")
        except (OSError, ValueError):
            version = None
    return {"ok": True, "path": str(exe), "version": version}


def install_hlae(progress: ProgressCb = None) -> Path:
    if progress:
        progress(0.05)
    try:
        resp = httpx.get(HLAE_RELEASES_API, timeout=30.0, headers={"User-Agent": "FragClip/0.1"})
        resp.raise_for_status()
        release = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ToolError(f"Could not query the HLAE releases: {exc}") from exc
    asset_url = None
    for asset in release.get("assets", []):
        name = str(asset.get("name", "")).lower()
        if name.endswith(".zip") and "source" not in name:
            asset_url = asset.get("browser_download_url")
            break
    if not asset_url:
        raise ToolError("No HLAE release zip found on GitHub.")
    zip_path = config.TOOLS_DIR / "hlae.zip"
    http_download(asset_url, zip_path, lambda p: progress(0.1 + 0.8 * p) if progress else None)
    if progress:
        progress(0.92)
    check_zip(zip_path)
    target = hlae_dir()
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    extract_zip(zip_path, target)
    zip_path.unlink(missing_ok=True)
    exe = find_hlae()
    if not exe:
        candidates = list(target.glob("**/HLAE.exe")) + list(target.glob("**/hlae.exe"))
        if not candidates:
            raise ToolError("HLAE.exe not found after extracting the zip.")
        exe = candidates[0]
    (exe.parent / "install-info.json").write_text(
        json.dumps({"tag": release.get("tag_name"), "published_at": release.get("published_at")}),
        encoding="utf-8",
    )
    if progress:
        progress(1.0)
    return exe


# --------------------------------------------------------------------------- #
# FFmpeg
# --------------------------------------------------------------------------- #
def ffmpeg_dir() -> Path:
    return config.TOOLS_DIR / "ffmpeg"


def find_ffmpeg() -> Path | None:
    exe = ffmpeg_dir() / "bin" / "ffmpeg.exe"
    if exe.is_file():
        return exe
    on_path = shutil.which("ffmpeg")
    return Path(on_path) if on_path else None


def find_ffprobe() -> Path | None:
    exe = ffmpeg_dir() / "bin" / "ffprobe.exe"
    if exe.is_file():
        return exe
    on_path = shutil.which("ffprobe")
    return Path(on_path) if on_path else None


def ffmpeg_version(exe: Path) -> str | None:
    code, out, _ = run_capture([str(exe), "-version"], timeout=10)
    if code != 0:
        return None
    first = (out or "").splitlines()[0] if out else ""
    m = re.search(r"ffmpeg version (\S+)", first)
    return m.group(1) if m else (first[:40] or None)


def ffmpeg_info() -> dict[str, Any]:
    exe = find_ffmpeg()
    if not exe:
        return {"ok": False, "path": None, "version": None}
    return {"ok": True, "path": str(exe), "version": ffmpeg_version(exe)}


def install_ffmpeg(progress: ProgressCb = None) -> Path:
    last_error = ""
    for url in FFMPEG_URLS:
        zip_path = config.TOOLS_DIR / "ffmpeg.zip"
        try:
            http_download(url, zip_path, lambda p: progress(0.05 + 0.8 * p) if progress else None, timeout=900.0)
            check_zip(zip_path)
        except (httpx.HTTPError, OSError, ToolError) as exc:
            last_error = str(exc)
            continue
        if progress:
            progress(0.88)
        target = ffmpeg_dir()
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        extract_zip(zip_path, target)
        zip_path.unlink(missing_ok=True)
        found = list(target.glob("**/bin/ffmpeg.exe"))
        if not found:
            last_error = "ffmpeg.exe not found in the zip"
            continue
        src_bin = found[0].parent
        dest_bin = target / "bin"
        if src_bin.resolve() != dest_bin.resolve():
            dest_bin.mkdir(parents=True, exist_ok=True)
            for item in src_bin.iterdir():
                dest = dest_bin / item.name
                if not dest.exists():
                    shutil.move(str(item), str(dest))
        # drop the top-level release folder
        for child in list(target.iterdir()):
            if child.is_dir() and child.name != "bin":
                shutil.rmtree(child, ignore_errors=True)
        if progress:
            progress(1.0)
        exe = find_ffmpeg()
        if exe:
            return exe
        last_error = "ffmpeg.exe not found after extracting"
    raise ToolError(f"Failed to download FFmpeg: {last_error}")


# --------------------------------------------------------------------------- #
# CS2 server plugin (CSDM, MIT)
# --------------------------------------------------------------------------- #
def plugin_dir() -> Path:
    return config.TOOLS_DIR / "cs2-plugin"


def plugin_file() -> Path:
    return plugin_dir() / "server.dll"


def find_plugin() -> Path | None:
    exe = plugin_file()
    return exe if exe.is_file() else None


def plugin_info() -> dict[str, Any]:
    dll = find_plugin()
    return {"ok": bool(dll), "path": str(dll) if dll else None, "version": "latest"}


def install_plugin(progress: ProgressCb = None) -> Path:
    if progress:
        progress(0.05)
    proto = _plugin_protocol()
    target = plugin_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    data: bytes | None = None
    if proto in PLUGIN_FROZEN:
        try:
            resp = httpx.get(PLUGIN_FROZEN_URL.format(ver=proto), timeout=60.0, follow_redirects=True)
            if resp.status_code == 200 and len(resp.content) > 100_000:
                data = resp.content
        except httpx.HTTPError:
            data = None
    if data is None:
        try:
            resp = httpx.get(PLUGIN_URL, timeout=90.0, follow_redirects=True)
            resp.raise_for_status()
            data = resp.content
        except httpx.HTTPError as exc:
            raise ToolError(f"Failed to download the CS2 plugin (CSDM): {exc}") from exc
    target.write_bytes(data)
    (plugin_dir() / "NOTICE.txt").write_text(
        "server.dll — CS2 server plugin from CS Demo Manager (https://github.com/akiver/cs-demo-manager),\n"
        "distributed under the MIT License. It executes console commands at exact demo ticks.\n",
        encoding="utf-8",
    )
    if progress:
        progress(1.0)
    return target


def write_ffmpeg_ini(hlae_exe: Path, ffmpeg_exe: Path) -> None:
    """HLAE finds FFmpeg through <hlae>/ffmpeg/ffmpeg.ini."""
    ini_dir = hlae_exe.parent / "ffmpeg"
    ini_dir.mkdir(parents=True, exist_ok=True)
    (ini_dir / "ffmpeg.ini").write_text(f"[Ffmpeg]\nPath={ffmpeg_exe}\n", encoding="utf-8")


# --------------------------------------------------------------------------- #
# boiler-writter (Valve GC helper, downloaded on demand)
# --------------------------------------------------------------------------- #
def boiler_dir() -> Path:
    return config.TOOLS_DIR / "boiler-writter"


def find_boiler() -> Path | None:
    exe = boiler_dir() / "boiler-writter.exe"
    if exe.is_file() and (boiler_dir() / "steam_api64.dll").is_file():
        return exe
    return None


def install_boiler(progress: ProgressCb = None) -> Path:
    zip_path = config.TOOLS_DIR / "boiler-writter.zip"
    http_download(BOILER_ZIP_URL, zip_path, lambda p: progress(0.1 + 0.7 * p) if progress else None)
    with tempfile.TemporaryDirectory(dir=str(config.TOOLS_DIR)) as tmp:
        tmp_dir = Path(tmp)
        extract_zip(zip_path, tmp_dir)
        zip_path.unlink(missing_ok=True)
        exe = next(iter(tmp_dir.glob("**/boiler-writter.exe")), None)
        if not exe:
            raise ToolError("boiler-writter.exe not found in the zip.")
        target = boiler_dir()
        target.mkdir(parents=True, exist_ok=True)
        for item in exe.parent.iterdir():
            if item.is_file():
                shutil.copyfile(item, target / item.name)
    if progress:
        progress(1.0)
    found = find_boiler()
    if not found:
        raise ToolError("Failed to install boiler-writter.")
    return found


# --------------------------------------------------------------------------- #
# GPU / status
# --------------------------------------------------------------------------- #
_gpu_cache: str | None = None


def gpu_name() -> str | None:
    global _gpu_cache
    if _gpu_cache is not None:
        return _gpu_cache or None
    name = None
    code, out, _ = run_capture(
        ["powershell", "-NoProfile", "-Command",
         "(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name) -join '; '"],
        timeout=20,
    )
    if code == 0 and out.strip():
        name = out.strip().splitlines()[0].strip()
    _gpu_cache = name or ""
    return name


def tools_status() -> dict[str, Any]:
    cs2_folder = find_cs2_folder()
    exe = cs2_exe()
    inf = read_steam_inf()
    return {
        "cs2": {"ok": bool(exe), "path": str(exe) if exe else None, "version": inf.get("PatchVersion")},
        "steam_running": steam_running(),
        "hlae": hlae_info(),
        "ffmpeg": ffmpeg_info(),
        "plugin": plugin_info(),
        "gpu": {"name": gpu_name()},
        "agent": {"online": True},
    }


def install_missing(tool: str = "all", progress: ProgressCb = None, *, force: bool = False) -> list[str]:
    """Install the requested tool(s), even when present if ``force``. Returns the installed names."""
    installed: list[str] = []
    steps: list[tuple[str, Callable[[ProgressCb], Any], Callable[[], Any]]] = [
        ("hlae", install_hlae, lambda: hlae_info()["ok"]),
        ("ffmpeg", install_ffmpeg, lambda: ffmpeg_info()["ok"]),
        ("plugin", install_plugin, lambda: plugin_info()["ok"]),
    ]
    wanted = [s for s in steps if tool in ("all", s[0])]
    total = max(1, len(wanted))
    for idx, (name, installer, checker) in enumerate(wanted):
        def sub(p: float, _idx: int = idx) -> None:
            if progress:
                progress((_idx + p) / total)
        if not force and checker():
            if progress:
                progress((idx + 1) / total)
            continue
        installer(sub)
        installed.append(name)
    return installed


def reset_caches() -> None:
    global _gpu_cache
    _gpu_cache = None
