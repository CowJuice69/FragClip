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

from .. import config
from . import tools
from .tools import ToolError

TIMEOUT_S = 30.0
URL_RE = re.compile(rb"https?://[A-Za-z0-9._\-/:%?=&]+?\.dem\.(?:bz2|zst|gz)")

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


class GcError(RuntimeError):
    """User-facing Game Coordinator / boiler-writter error."""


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
    """Extract demo url(s) and match metadata from CMsgGCCStrike15_v2_MatchList."""
    matches: list[dict] = []
    for field, wire, value in _iter_fields(data):
        if field == 4 and wire == 2:
            match: dict = {"url": None, "matchtime": None, "matchid": None}
            stats_list: list[bytes] = []
            legacy: bytes | None = None
            for f2, w2, v2 in _iter_fields(value):
                if f2 == 1 and w2 == 0:
                    match["matchid"] = int(v2)
                elif f2 == 2 and w2 == 0:
                    match["matchtime"] = int(v2)
                elif f2 == 5 and w2 == 2:
                    stats_list.append(v2)
                elif f2 == 4 and w2 == 2:
                    legacy = v2
            candidates = list(reversed(stats_list)) + ([legacy] if legacy else [])
            for stats in candidates:
                for f3, w3, v3 in _iter_fields(stats):
                    if f3 == 3 and w3 == 2:
                        text = v3.decode("utf-8", "ignore")
                        if text.startswith("http") and ".dem" in text:
                            match["url"] = text
                            break
                if match["url"]:
                    break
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
        return {"url": None, "matchtime": None, "matches": matches}
    return {"url": chosen["url"], "matchtime": chosen["matchtime"], "matches": matches}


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
    if not url:
        url = _fallback_url(data)
    if not url:
        raise GcError("No demo link was found in the Game Coordinator response (the demo may have expired).")
    return {"url": url, "matchtime": matchtime}


def recent_matches_from_gc() -> list[dict]:
    """Optional helper: the last ~8 Valve matches of the logged-in account."""
    with tempfile.TemporaryDirectory(dir=str(config.TOOLS_DIR)) as tmp:
        out_file = Path(tmp) / "recent.info"
        code, output = _run_boiler([str(out_file)])
        if code != 0:
            raise GcError(EXIT_MESSAGES.get(code, f"boiler-writter exited with code {code}."))
        if not out_file.is_file():
            return []
        data = out_file.read_bytes()
    try:
        return parse_match_list(data)["matches"]
    except (ValueError, IndexError):
        return []
