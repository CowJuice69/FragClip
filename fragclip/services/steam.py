"""Steam Web API helpers: official matchmaking share-code walk.

Valve has no "list my matches" endpoint for CS2.  The only route is
``ICSGOPlayers_730/GetNextMatchSharingCode`` which, given the player's game
authentication code (``steamidkey``) and a previously known share code
(``knowncode``), returns the *next* share code.  We walk the chain forward and
persist the cursor locally.
"""
from __future__ import annotations

import httpx

from .. import config
from ..sharecode import InvalidShareCode, decode_share_code, normalize_share_code

NEXT_CODE_URL = "https://api.steampowered.com/ICSGOPlayers_730/GetNextMatchSharingCode/v1/"
PLAYER_SUMMARIES_URL = "https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v2/"


class SteamError(RuntimeError):
    """User-facing Steam API error (message is shown in the UI)."""


def credentials() -> dict[str, str]:
    return config.load_credentials()


def steam_status() -> dict:
    creds = config.load_credentials()
    state = config.load_state()
    return {
        "configured": config.steam_configured(creds),
        "api_key_set": bool(creds.get("api_key")),
        "auth_code_set": bool(creds.get("auth_code")),
        "steamid": creds.get("steamid") or None,
        "known_share_code": creds.get("known_share_code") or None,
        "cursor": creds.get("cursor") or None,
        "last_sync_at": state.get("last_sync_at"),
        "error": state.get("steam_error"),
    }


def update_credentials(patch: dict) -> dict:
    """Update only the provided credential fields ('' clears a field)."""
    current = config.load_credentials()
    changes: dict[str, str] = {}
    for field in ("api_key", "steamid", "auth_code", "known_share_code"):
        if field in patch and patch[field] is not None:
            value = str(patch[field]).strip()
            if field == "steamid" and value and not value.isdigit():
                raise SteamError("SteamID64 deve conter apenas números (17 dígitos).")
            if field == "known_share_code" and value:
                try:
                    value = normalize_share_code(value)
                except InvalidShareCode as exc:
                    raise SteamError(f"Share code inválido: {exc}") from exc
            changes[field] = value
    # if the cursor is the only known code, changing the known code resets the walk
    if "known_share_code" in changes and changes["known_share_code"] != current.get("known_share_code"):
        changes["cursor"] = ""
    config.save_credentials(changes)
    config.save_state({"steam_error": None})
    return steam_status()


def _walk_share_codes(creds: dict[str, str], max_calls: int = 300) -> list[str]:
    api_key = creds.get("api_key") or ""
    steamid = creds.get("steamid") or ""
    auth_code = creds.get("auth_code") or ""
    known = creds.get("known_share_code") or ""
    cursor = creds.get("cursor") or known
    if not (api_key and steamid and auth_code and known):
        raise SteamError("Configure a API key, o SteamID64, o Auth Code e um share code inicial em Ajustes.")
    try:
        cursor = normalize_share_code(cursor) if cursor else normalize_share_code(known)
    except InvalidShareCode as exc:
        raise SteamError(f"Share code inválido: {exc}") from exc

    found: list[str] = []
    params = {"key": api_key, "steamid": steamid, "steamidkey": auth_code, "knowncode": cursor}
    try:
        with httpx.Client(timeout=20.0) as http:
            for _ in range(max_calls):
                params["knowncode"] = cursor
                try:
                    resp = http.get(NEXT_CODE_URL, params=params)
                except httpx.HTTPError as exc:
                    raise SteamError(f"Falha de rede ao falar com a Steam: {exc}") from exc
                if resp.status_code == 202:
                    break
                if resp.status_code == 412:
                    raise SteamError(
                        "A Steam recusou o share code inicial (412). Use um share code recente, "
                        "da sua própria conta, em Ajustes."
                    )
                if resp.status_code == 403:
                    raise SteamError("Steam recusou as credenciais (403). Verifique a API key e o Auth Code.")
                if resp.status_code != 200:
                    raise SteamError(f"Steam API respondeu {resp.status_code}: {resp.text[:200]}")
                try:
                    payload = resp.json()
                except ValueError as exc:
                    raise SteamError("Resposta inesperada da Steam API.") from exc
                next_code = ((payload or {}).get("result") or {}).get("nextcode") or "n/a"
                if not next_code or next_code == "n/a":
                    break
                try:
                    next_code = normalize_share_code(next_code)
                except InvalidShareCode:
                    break
                if next_code == cursor:
                    break
                found.append(next_code)
                cursor = next_code
                config.save_credentials({"cursor": cursor})
    except SteamError as exc:
        config.save_state({"steam_error": str(exc)})
        raise
    # persist final cursor even when no new codes were found
    config.save_credentials({"cursor": cursor})
    return found


def sync_share_codes() -> list[str]:
    creds = config.load_credentials()
    if not config.steam_configured(creds):
        raise SteamError("Credenciais da Steam incompletas. Preencha API key, SteamID64 e Auth Code em Ajustes.")
    had_cursor = bool(creds.get("cursor"))
    new_codes = _walk_share_codes(creds)
    codes: list[str] = []
    # The API never returns the known code itself: add it once on the first sync.
    if not had_cursor and creds.get("known_share_code"):
        try:
            codes.append(decode_share_code(creds["known_share_code"]).share_code)
        except InvalidShareCode:
            pass
    codes.extend(c for c in new_codes if c not in codes)
    config.save_state({"last_sync_at": _now(), "steam_error": None})
    return codes


def refresh_profile() -> dict | None:
    """Fetch persona name/avatar for the configured SteamID (best effort)."""
    creds = config.load_credentials()
    if not (creds.get("api_key") and creds.get("steamid")):
        return None
    try:
        resp = httpx.get(
            PLAYER_SUMMARIES_URL,
            params={"key": creds["api_key"], "steamids": creds["steamid"]},
            timeout=15.0,
        )
        resp.raise_for_status()
        players = ((resp.json() or {}).get("response") or {}).get("players") or []
        if not players:
            return None
        p = players[0]
        profile = {
            "steamid": str(p.get("steamid") or creds["steamid"]),
            "name": p.get("personaname") or None,
            "avatar": p.get("avatarfull") or p.get("avatarmedium") or None,
        }
        config.save_state({"user_profile": profile})
        return profile
    except (httpx.HTTPError, ValueError):
        return None


def user_profile() -> dict:
    creds = config.load_credentials()
    profile = config.get_state("user_profile") or {}
    steamid = creds.get("steamid") or profile.get("steamid")
    if profile.get("steamid") and steamid and profile.get("steamid") != steamid:
        profile = {}
    return {
        "steamid": steamid or None,
        "name": profile.get("name") or None,
        "avatar": profile.get("avatar") or None,
    }


def _now() -> str:
    from ..db import now_iso
    return now_iso()
