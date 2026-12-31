"""Recent Valve matches of the Steam account logged in on this PC — no API key needed.

``boiler-writter <out_file>`` asks the Game Coordinator for the recent user games
of the local Steam client session and writes ``CMsgGCCStrike15_v2_MatchList``.
The matches are added with their metadata (date, map when available, demo URL and
share code derived from match id + reservation id + tv port) but the demos are
only downloaded later, when the user clicks **Download demo**.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .. import config, db
from ..sharecode import InvalidShareCode, normalize_share_code
from . import steam_auth, valve_gc

STEAMID64_BASE = 76561197960265728
RECENT_STATE_KEY = "recent_matches"


def account_id_to_steamid64(account_id: int) -> str:
    return str(STEAMID64_BASE + int(account_id))


def steamid64_to_account_id(steamid: str | None) -> int | None:
    try:
        value = int(str(steamid or "").strip())
    except ValueError:
        return None
    if not (STEAMID64_BASE < value < STEAMID64_BASE + (1 << 32)):
        return None
    return value - STEAMID64_BASE


def _played_at(matchtime: Any) -> str | None:
    try:
        stamp = int(matchtime)
    except (TypeError, ValueError):
        return None
    if stamp <= 0:
        return None
    try:
        return datetime.fromtimestamp(stamp, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (OverflowError, OSError, ValueError):
        return None


def _sort_key(match: dict[str, Any]) -> tuple[bool, str, int]:
    try:
        match_id = int(match.get("id") or 0)
    except (TypeError, ValueError):
        match_id = 0
    played = match.get("played_at") if isinstance(match.get("played_at"), str) else None
    return (played is None, played or "", match_id)


def _record_recent(steamid: str, cleaned: list[dict[str, Any]]) -> None:
    """Remember which share codes the recent-matches lookup produced for this account."""
    entries = [
        {"id": m["id"], "share_code": m["share_code"], "played_at": m["played_at"]}
        for m in cleaned if m.get("share_code")
    ]
    config.save_state({
        RECENT_STATE_KEY: {"steamid": steamid, "found_at": db.now_iso(), "matches": entries},
    })


def suggested_share_code() -> str | None:
    """Oldest share code derived from the recent matches already found for the signed-in account.

    Used as the starting "match token" of the optional full-history sync so the share-code
    chain walks forward without a gap; the user can replace it with an older token.
    """
    user = steam_auth.current_user()
    steamid = user.get("steamid") if user.get("signed_in") else None
    if not steamid:
        return None
    record = config.get_state(RECENT_STATE_KEY)
    if not isinstance(record, dict) or record.get("steamid") != steamid:
        return None
    matches = [
        m for m in (record.get("matches") or [])
        if isinstance(m, dict) and isinstance(m.get("share_code"), str) and m.get("share_code")
    ]
    if not matches:
        return None
    oldest = min(matches, key=_sort_key)
    try:
        return normalize_share_code(oldest["share_code"])
    except InvalidShareCode:
        return None


def _usable_match(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Normalize one parsed match; drop unusable ids and demo URLs outside Valve's replay hosts."""
    try:
        match_id = int(raw.get("matchid") or 0)
    except (TypeError, ValueError):
        return None
    if not (0 < match_id < 1 << 64):
        return None
    demo_url = raw.get("url") if valve_gc.is_valve_replay_url(raw.get("url")) else None
    share_code = raw.get("share_code") if isinstance(raw.get("share_code"), str) and raw.get("share_code") else None
    map_key = raw.get("map") if isinstance(raw.get("map"), str) and raw.get("map") else None
    return {
        "id": str(match_id),
        "share_code": share_code,
        "demo_url": demo_url,
        "map": map_key,
        "played_at": _played_at(raw.get("matchtime")),
    }


def find_recent_matches() -> dict[str, Any]:
    """Read the Steam client's recent matches and add the new ones (no demo is downloaded).

    Reusable building block for future automatic flows: it does not depend on HTTP or jobs.
    Raises ``valve_gc.RecentMatchesError`` (code + message + HTTP status) for every expected
    failure: not signed in, Steam closed, CS2 open, no recent matches, account mismatch, ...
    """
    user = steam_auth.current_user()
    signed_in = user.get("steamid") if user.get("signed_in") else None
    if not signed_in:
        raise valve_gc.RecentMatchesError(
            "not_signed_in", "Sign in through Steam to find your recent matches.", status=400,
        )

    data = valve_gc.fetch_recent_match_list()
    try:
        parsed = valve_gc.parse_match_list(data)
    except (ValueError, IndexError) as exc:
        raise valve_gc.RecentMatchesError(
            "invalid_response", "The Game Coordinator response could not be read. Try again.", status=502,
        ) from exc

    # The account the Game Coordinator answered for: never attribute another account's
    # matches to the signed-in user.
    account_id = parsed.get("accountid") or 0
    if account_id:
        client_steamid = account_id_to_steamid64(account_id)
        if client_steamid != signed_in:
            raise valve_gc.RecentMatchesError(
                "account_mismatch",
                f"Steam on this PC is logged in to a different account (SteamID64 {client_steamid}). "
                "Sign in with that account, or switch to your account in Steam and try again.",
                status=409,
                extra={"steam_client_steamid": client_steamid},
            )

    cleaned = [m for m in (_usable_match(raw) for raw in parsed.get("matches", [])) if m is not None]
    if not cleaned:
        raise valve_gc.RecentMatchesError(
            "no_recent_matches",
            "No recent Valve matches were found for the Steam account logged in on this PC.",
            status=404,
        )

    _record_recent(signed_in, cleaned)
    added_rows: list[Any] = []
    already_known = 0
    skipped = 0
    without_demo = 0
    for match in cleaned:
        row = db.get_match(match["id"])
        if row is not None:
            # Deduplicate: keep the existing match, only fill in metadata it was missing.
            patch: dict[str, Any] = {}
            if not row["share_code"] and match["share_code"]:
                patch["share_code"] = match["share_code"]
            if not row["demo_url"] and match["demo_url"]:
                patch["demo_url"] = match["demo_url"]
            if not row["played_at"] and match["played_at"]:
                patch["played_at"] = match["played_at"]
            if not row["map"] and match["map"]:
                patch["map"] = match["map"]
            if patch:
                db.update_match(match["id"], **patch)
            already_known += 1
            continue
        if not match["share_code"] and not match["demo_url"]:
            skipped += 1  # no share code and no usable demo link: nothing could download it later
            continue
        row = db.insert_match(
            match["id"],
            share_code=match["share_code"],
            source="steam",
            demo_url=match["demo_url"],
            map=match["map"],
            played_at=match["played_at"],
            error=None,
            demo_error=None,
        )
        added_rows.append(row)
        if not match["demo_url"]:
            without_demo += 1

    clips = db.clips_by_match()
    return {
        "added": len(added_rows),
        "already_known": already_known,
        "skipped": skipped,
        "expired": without_demo,
        "total": len(cleaned),
        "matches": [db.match_summary(r, all_clips=clips) for r in added_rows],
    }
