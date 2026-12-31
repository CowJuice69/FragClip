"""Resolve a Valve match demo URL through the Steam Game Coordinator.

Valve has no Web API that returns the demo URL.  Like CS Demo Manager, we run
`boiler-writter` (akiver, GPL-3.0-or-later, downloaded on demand) which talks
to the CS2 Game Coordinator using the Steam desktop client session that is
already running, and writes a raw ``CMsgGCCStrike15_v2_MatchList`` protobuf.
The demo URL lives at ``matches[] -> roundstatsall[last] -> map`` (field 3).
"""
from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from .. import config
from ..sharecode import encode_share_code
from . import tools
from .tools import ToolError

TIMEOUT_S = 30.0
URL_RE = re.compile(rb"https?://[A-Za-z0-9._\-/:%?=&]+?\.dem\.(?:bz2|zst|gz)")
# Valve demo CDN hosts (README privacy section: replay*.valve.net)
REPLAY_HOST_RE = re.compile(r"^replay\d*\.valve\.net$")
MAP_KEY_RE = re.compile(r"^[a-z0-9_]{2,32}$")
MAX_GC_FILE_BYTES = 32 * 1024 * 1024

EXIT_MESSAGES = {
    2: "boiler-writter: invalid arguments.",
    3: "Failed to talk to the Steam Game Coordinator. Check that Steam is logged in and try again.",
    4: "You are already connected to the Game Coordinator (close CS2 on any PC and try again).",
    5: "Steam needs to be restarted to continue.",
    6: "Steam is not running or not logged in.",
    7: "The Steam account is not connected (offline mode?).",
    8: "No matches found in the Game Coordinator for this account.",
    9: "Failed to write the boiler-writter temporary file.",
}

# (code, message, HTTP status) for each boiler-writter exit code of the recent-matches call
BOILER_ERRORS = {
    2: ("boiler_error", EXIT_MESSAGES[2], 422),
    3: ("gc_unreachable", EXIT_MESSAGES[3], 422),
    4: ("cs2_open", "Close Counter-Strike 2 before finding recent matches (the Game Coordinator only accepts one connection).", 422),
    5: ("steam_restart", EXIT_MESSAGES[5], 422),
    6: ("steam_closed", "Steam must be running and logged in to find your recent matches. Open Steam and try again.", 422),
    7: ("steam_offline", "The Steam account is offline. Put Steam online and try again.", 422),
    8: ("no_recent_matches", "No recent Valve matches were found for the Steam account logged in on this PC.", 404),
    9: ("boiler_error", EXIT_MESSAGES[9], 422),
}


class GcError(RuntimeError):
    """User-facing Game Coordinator / boiler-writter error."""


class RecentMatchesError(GcError):
    """Structured error of the recent-matches lookup (code + HTTP status for the API)."""

    def __init__(self, code: str, message: str, *, status: int = 422, extra: dict | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.extra = extra or {}


def is_valve_replay_url(url: object) -> bool:
    """Only http(s) demo URLs hosted on Valve's replay CDN (replay*.valve.net) are accepted."""
    if not isinstance(url, str) or not url or len(url) > 512:
        return False
    if any(ch.isspace() or ord(ch) < 32 or ch == "\\" for ch in url):
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or parts.username or parts.password:
        return False
    host = (parts.hostname or "").lower()
    if not REPLAY_HOST_RE.fullmatch(host):
        return False
    try:
        parts.port  # raises ValueError on a malformed port
    except ValueError:
        return False
    return True


def _share_code_for(match_id: int | None, reservation_id: int | None, tv_port: int | None) -> str | None:
    if not match_id or not reservation_id or not tv_port:
        return None
    if not (0 < match_id < 1 << 64 and 0 < reservation_id < 1 << 64 and 0 < tv_port < 1 << 16):
        return None
    try:
        return encode_share_code(match_id, reservation_id, tv_port)
    except (OverflowError, ValueError):
        return None


# --------------------------------------------------------------------------- #
# minimal protobuf wire decoding (only what we need)
# --------------------------------------------------------------------------- #
def _read_varint(buf: bytes, i: int) -> tuple[int, int]:
    result = 0
    shift = 0
    n = len(buf)
    while i < n:
        b = buf[i]
        i += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, i
        shift += 7
        if shift > 70:
            break
    raise ValueError("truncated varint")


def _iter_fields(buf: bytes):
    i = 0
    n = len(buf)
    while i < n:
        key, i = _read_varint(buf, i)
        field, wire = key >> 3, key & 7
        if wire == 0:
            value, i = _read_varint(buf, i)
            yield field, wire, value
        elif wire == 1:
            yield field, wire, buf[i:i + 8]
            i += 8
        elif wire == 2:
            length, i = _read_varint(buf, i)
            yield field, wire, buf[i:i + length]
            i += length
        elif wire == 5:
            yield field, wire, buf[i:i + 4]
            i += 4
        else:
            raise ValueError(f"unexpected wire type: {wire}")


def parse_match_list(data: bytes, target_match_id: int | None = None) -> dict:
    """Extract demo url(s) and match metadata from CMsgGCCStrike15_v2_MatchList.

    CMsgGCCStrike15_v2_MatchList: accountid = 2, matches = 4 (CDataGCCStrike15_v2_MatchInfo).
    CDataGCCStrike15_v2_MatchInfo: matchid = 1, matchtime = 2, watchablematchinfo = 3,
    roundstats_legacy = 4, roundstatsall = 5 (repeated).
    WatchableMatchInfo: tv_port = 2, game_map = 10, reservation_id = 13.
    ServerRoundStats: reservationid = 1, map = 3 (the last round stats carries the demo URL there).
    """
    matches: list[dict] = []
    accountid: int | None = None
    for field, wire, value in _iter_fields(data):
        if field == 2 and wire == 0:
            accountid = int(value)
        elif field == 4 and wire == 2:
            match: dict = {
                "url": None, "matchtime": None, "matchid": None, "map": None,
                "reservation_id": None, "tv_port": None, "share_code": None,
            }
            stats_list: list[bytes] = []
            legacy: bytes | None = None
            watch: bytes | None = None
            for f2, w2, v2 in _iter_fields(value):
                if f2 == 1 and w2 == 0:
                    match["matchid"] = int(v2)
                elif f2 == 2 and w2 == 0:
                    match["matchtime"] = int(v2)
                elif f2 == 3 and w2 == 2:
                    watch = v2
                elif f2 == 5 and w2 == 2:
                    stats_list.append(v2)
                elif f2 == 4 and w2 == 2:
                    legacy = v2
            watch_reservation: int | None = None
            if watch:
                for f3, w3, v3 in _iter_fields(watch):
                    if f3 == 2 and w3 == 0:
                        match["tv_port"] = int(v3)
                    elif f3 == 10 and w3 == 2:
                        name = v3.decode("ascii", "ignore").strip().lower()
                        if MAP_KEY_RE.fullmatch(name):
                            match["map"] = name
                    elif f3 == 13 and w3 == 0:
                        watch_reservation = int(v3)
            candidates = list(reversed(stats_list)) + ([legacy] if legacy else [])
            round_reservation: int | None = None
            for stats in candidates:
                for f3, w3, v3 in _iter_fields(stats):
                    if f3 == 1 and w3 == 0 and round_reservation is None:
                        round_reservation = int(v3)
                    elif f3 == 3 and w3 == 2 and match["url"] is None:
                        text = v3.decode("utf-8", "ignore")
                        if text.startswith("http") and ".dem" in text:
                            match["url"] = text
            match["reservation_id"] = round_reservation or watch_reservation
            if not match["tv_port"]:
                match["tv_port"] = None
            match["share_code"] = _share_code_for(match["matchid"], match["reservation_id"], match["tv_port"])
            matches.append(match)
    chosen = None
    if target_match_id is not None:
        for m in matches:
            if m["matchid"] == target_match_id and m["url"]:
                chosen = m
                break
    if chosen is None:
        for m in reversed(matches):
            if m["url"]:
                chosen = m
                break
    if chosen is None:
        return {"url": None, "matchtime": None, "matches": matches, "accountid": accountid}
    return {"url": chosen["url"], "matchtime": chosen["matchtime"], "matches": matches, "accountid": accountid}


def _fallback_url(data: bytes) -> str | None:
    match = URL_RE.search(data)
    if match:
        return match.group(0).decode("ascii", "ignore")
    for chunk in re.findall(rb"https?://[\x21-\x7e]{10,200}", data):
        text = chunk.decode("ascii", "ignore").rstrip("\x00")
        if ".dem" in text:
            return text
    return None


# --------------------------------------------------------------------------- #
# boiler-writter
# --------------------------------------------------------------------------- #
def _run_boiler(args: list[str]) -> tuple[int, str]:
    exe = tools.find_boiler()
    if not exe:
        try:
            exe = tools.install_boiler()
        except (ToolError, OSError) as exc:
            raise GcError(f"Could not download boiler-writter: {exc}") from exc
    try:
        proc = subprocess.run(
            [str(exe), *args], cwd=str(exe.parent), capture_output=True, text=True,
            timeout=TIMEOUT_S, creationflags=tools.NO_WINDOW, encoding="utf-8", errors="replace",
        )
    except subprocess.TimeoutExpired as exc:
        raise GcError("The Game Coordinator did not respond in time. Try again.") from exc
    except OSError as exc:
        raise GcError(f"Failed to run boiler-writter: {exc}") from exc
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def resolve_demo_url(match_id: int, reservation_id: int, tv_port: int) -> dict:
    """Ask the Game Coordinator for the match info; returns {url, matchtime}."""
    if not tools.steam_running():
        raise GcError("Steam must be running and logged in to resolve the demo link.")
    if tools.cs2_running():
        raise GcError("Close Counter-Strike 2 before resolving the demo (the Game Coordinator only accepts one connection).")

    with tempfile.TemporaryDirectory(dir=str(config.TOOLS_DIR)) as tmp:
        out_file = Path(tmp) / "match.info"
        code, output = _run_boiler([str(out_file), str(int(match_id)), str(int(reservation_id)), str(int(tv_port))])
        if code != 0:
            msg = EXIT_MESSAGES.get(code, f"boiler-writter exited with code {code}.")
            tail = output.strip().splitlines()[-1] if output.strip() else ""
            raise GcError(f"{msg}" + (f" ({tail[:160]})" if tail and code not in EXIT_MESSAGES else ""))
        if not out_file.is_file() or out_file.stat().st_size == 0:
            raise GcError("The Game Coordinator returned no match data (empty file).")
        data = out_file.read_bytes()

    url: str | None = None
    matchtime: int | None = None
    try:
        parsed = parse_match_list(data, target_match_id=match_id)
        url = parsed.get("url")
        matchtime = parsed.get("matchtime")
    except (ValueError, IndexError):
        url = None
    if not url or not is_valve_replay_url(url):
        url = _fallback_url(data)
    if not url or not is_valve_replay_url(url):
        raise GcError("No demo link was found in the Game Coordinator response (the demo may have expired).")
    return {"url": url, "matchtime": matchtime}


def _boiler_failure(code: int, output: str) -> RecentMatchesError:
    if code in BOILER_ERRORS:
        err_code, message, status = BOILER_ERRORS[code]
        return RecentMatchesError(err_code, message, status=status)
    tail = output.strip().splitlines()[-1] if output.strip() else ""
    message = f"boiler-writter exited with code {code}."
    if tail:
        message += f" ({tail[:160]})"
    return RecentMatchesError("boiler_error", message, status=422)


def fetch_recent_match_list() -> bytes:
    """Ask the Game Coordinator for the recent matches of the Steam client account (no API key).

    boiler-writter is started with ONLY the output path: it requests the recent user games
    of the account logged in to the local Steam client and writes CMsgGCCStrike15_v2_MatchList.
    Reusable by future automatic flows; the API currently calls it only on user action.
    """
    if not tools.steam_running():
        raise RecentMatchesError(
            "steam_closed",
            "Steam must be running and logged in to find your recent matches. Open Steam and try again.",
        )
    if tools.cs2_running():
        raise RecentMatchesError(
            "cs2_open",
            "Close Counter-Strike 2 before finding recent matches (the Game Coordinator only accepts one connection).",
        )
    config.ensure_dirs()
    with tempfile.TemporaryDirectory(dir=str(config.TOOLS_DIR)) as tmp:
        out_file = Path(tmp) / "recent.info"
        try:
            code, output = _run_boiler([str(out_file)])
        except GcError as exc:
            raise RecentMatchesError("boiler_error", str(exc), status=422) from exc
        if code != 0:
            raise _boiler_failure(code, output)
        if not out_file.is_file() or out_file.stat().st_size == 0:
            raise RecentMatchesError("empty", "The Game Coordinator returned no match data (empty file).")
        if out_file.stat().st_size > MAX_GC_FILE_BYTES:
            raise RecentMatchesError("invalid_response", "The Game Coordinator response was larger than expected.")
        return out_file.read_bytes()
