"""Runtime paths, settings and credential storage for FragClip.

Everything that lives on disk is derived from the repository root unless
overridden with environment variables (useful for tests):

    FRAGCLIP_DATA    -> runtime data dir   (default: <repo>/data)
    FRAGCLIP_CONFIG  -> local config dir   (default: <repo>/config)
    FRAGCLIP_PORT    -> HTTP port          (default: 8765)
"""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

VERSION = "0.3.0"
IS_FROZEN = bool(getattr(sys, "frozen", False))

# In a PyInstaller build the app lives next to FragClip.exe; bundled read-only
# files (web/dist, package data) are under sys._MEIPASS (_internal/ in onedir).
if IS_FROZEN:
    ROOT = Path(sys.executable).resolve().parent
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", ROOT))
else:
    ROOT = Path(__file__).resolve().parents[1]
    BUNDLE_DIR = ROOT


def _path_env(name: str, default: Path) -> Path:
    return Path(os.environ.get(name, str(default)))


def _portable_dir(kind: str) -> Path:
    """Runtime dir next to the exe (portable); falls back to %LOCALAPPDATA%\\FragClip."""
    if not IS_FROZEN:
        return ROOT / kind
    portable = ROOT / kind
    try:
        portable.mkdir(parents=True, exist_ok=True)
        probe = portable / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return portable
    except OSError:
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "FragClip"
        return base / kind


DATA_DIR = _path_env("FRAGCLIP_DATA", _portable_dir("data"))
CONFIG_DIR = _path_env("FRAGCLIP_CONFIG", _portable_dir("config"))
WEB_DIR = BUNDLE_DIR / "web"
WEB_DIST = WEB_DIR / "dist"
WEB_PUBLIC = WEB_DIR / "public"
WEB_MAPS_PUBLIC = WEB_PUBLIC / "maps"
WEB_MAPS_DIST = WEB_DIST / "maps"

DEMOS_DIR = DATA_DIR / "demos"
CLIPS_DIR = DATA_DIR / "clips"
THUMBS_DIR = CLIPS_DIR / "thumbs"
WORK_DIR = DATA_DIR / "work"
TOOLS_DIR = DATA_DIR / "tools"
DB_PATH = DATA_DIR / "app.db"
STATE_PATH = DATA_DIR / "state.json"
CREDENTIALS_PATH = CONFIG_DIR / "credentials.local.json"
SETTINGS_PATH = CONFIG_DIR / "settings.local.json"

HOST = os.environ.get("FRAGCLIP_HOST", "127.0.0.1")
PORT = int(os.environ.get("FRAGCLIP_PORT", "8765"))

PRESET_IDS = ("clean", "flash", "hype")
RESOLUTION_IDS = ("1080p60", "720p60")

# Non-secret state.json keys (the Steam sign-in identity: SteamID + public name/avatar).
STEAM_SIGNIN_KEY = "steam_signin"

DEFAULT_SETTINGS: dict[str, Any] = {
    "default_preset": "clean",
    "default_resolution": "1080p60",
    "top_n": 5,
    "lead_in_s": 4.0,
    "lead_out_s": 3.0,
    # Automatic update check at start (at most one GitHub request per 6 hours). "Later" on the
    # update banner is stored separately in data/update/cache.json, not in settings.
    "auto_check_updates": True,
}

_lock = threading.RLock()


def ensure_dirs() -> None:
    for folder in (DATA_DIR, CONFIG_DIR, DEMOS_DIR, CLIPS_DIR, THUMBS_DIR, WORK_DIR, TOOLS_DIR):
        folder.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------- #
# settings
# --------------------------------------------------------------------------- #
def _sanitize_settings(raw: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    if "default_preset" in raw and raw["default_preset"] in PRESET_IDS:
        out["default_preset"] = raw["default_preset"]
    if "default_resolution" in raw and raw["default_resolution"] in RESOLUTION_IDS:
        out["default_resolution"] = raw["default_resolution"]
    if isinstance(raw.get("auto_check_updates"), bool):
        out["auto_check_updates"] = raw["auto_check_updates"]
    try:
        if "top_n" in raw and raw["top_n"] is not None:
            out["top_n"] = max(1, min(10, int(raw["top_n"])))
        if "lead_in_s" in raw and raw["lead_in_s"] is not None:
            out["lead_in_s"] = max(1.0, min(10.0, float(raw["lead_in_s"])))
        if "lead_out_s" in raw and raw["lead_out_s"] is not None:
            out["lead_out_s"] = max(0.5, min(8.0, float(raw["lead_out_s"])))
    except (TypeError, ValueError):
        pass
    return out


def load_settings() -> dict[str, Any]:
    with _lock:
        base = dict(DEFAULT_SETTINGS)
        if SETTINGS_PATH.is_file():
            try:
                base = _sanitize_settings(json.loads(SETTINGS_PATH.read_text(encoding="utf-8")), base)
            except (OSError, ValueError):
                pass
        return base


def save_settings(patch: dict[str, Any]) -> dict[str, Any]:
    with _lock:
        merged = _sanitize_settings({k: v for k, v in patch.items() if v is not None}, load_settings())
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS_PATH.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8")
        return merged


# --------------------------------------------------------------------------- #
# Steam credentials (secrets — never returned by the API)
# --------------------------------------------------------------------------- #
SECRET_FIELDS = ("api_key", "steamid", "auth_code", "known_share_code", "cursor")
ENV_FALLBACK = {
    "api_key": "FRAGCLIP_STEAM_API_KEY",
    "steamid": "FRAGCLIP_STEAMID",
    "auth_code": "FRAGCLIP_STEAM_AUTH_CODE",
    "known_share_code": "FRAGCLIP_STEAM_KNOWN_CODE",
}


def _read_credentials_file() -> dict[str, str]:
    out = {field: "" for field in SECRET_FIELDS}
    if CREDENTIALS_PATH.is_file():
        try:
            data = json.loads(CREDENTIALS_PATH.read_text(encoding="utf-8"))
            steam = data.get("steam", data) if isinstance(data, dict) else {}
            if isinstance(steam, dict):
                for field in SECRET_FIELDS:
                    value = steam.get(field)
                    if isinstance(value, (str, int)):
                        out[field] = str(value).strip()
        except (OSError, ValueError):
            pass
    for field, env_name in ENV_FALLBACK.items():
        if not out[field] and os.environ.get(env_name):
            out[field] = os.environ[env_name].strip()
    return out


def load_credentials() -> dict[str, str]:
    with _lock:
        return _read_credentials_file()


def save_credentials(steam: dict[str, str]) -> dict[str, str]:
    with _lock:
        current = _read_credentials_file()
        for field in SECRET_FIELDS:
            if field in steam and steam[field] is not None:
                current[field] = str(steam[field]).strip()
        CREDENTIALS_PATH.parent.mkdir(parents=True, exist_ok=True)
        CREDENTIALS_PATH.write_text(
            json.dumps({"steam": {k: current[k] for k in SECRET_FIELDS}}, indent=2),
            encoding="utf-8",
        )
        return current


def steam_configured(creds: dict[str, str] | None = None) -> bool:
    creds = creds or load_credentials()
    return bool(creds.get("api_key") and creds.get("steamid") and creds.get("auth_code"))


# --------------------------------------------------------------------------- #
# misc state (cursor timestamps etc. stored outside the secrets file)
# --------------------------------------------------------------------------- #
def load_state() -> dict[str, Any]:
    with _lock:
        if STATE_PATH.is_file():
            try:
                data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except (OSError, ValueError):
                pass
        return {}


def save_state(patch: dict[str, Any]) -> dict[str, Any]:
    with _lock:
        data = load_state()
        data.update(patch)
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return data


def get_state(key: str, default: Any = None) -> Any:
    return load_state().get(key, default)


def set_state(key: str, value: Any) -> None:
    save_state({key: value})
