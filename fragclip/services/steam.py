"""Steam Web API helpers: official matchmaking share-code walk.

Valve has no "list my matches" endpoint for CS2.  The only route is
``ICSGOPlayers_730/GetNextMatchSharingCode`` which, given the player's game
authentication code (``steamidkey``) and a previously known share code
(``knowncode``), returns the *next* share code.  We walk the chain forward and
persist the cursor locally.
"""
from __future__ import annotations

import re

import httpx

from .. import config
from ..sharecode import InvalidShareCode, decode_share_code, normalize_share_code

NEXT_CODE_URL = "https://api.steampowered.com/ICSGOPlayers_730/GetNextMatchSharingCode/v1/"
PLAYER_SUMMARIES_URL = "https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v2/"

API_KEY_RE = re.compile(r"^[0-9A-Fa-f]{32}$")
AUTH_CODE_RE = re.compile(r"^[A-Za-z0-9]{4}-[A-Za-z0-9]{5}-[A-Za-z0-9]{4}$")


class SteamError(RuntimeError):
    """User-facing Steam API error (message is shown in the UI)."""


class SyncSetupError(SteamError):
    """Guided sync setup failure: distinct code + HTTP status (and field, when applicable)."""

    def __init__(self, code: str, message: str, *, status: int = 422, field: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.field = field


def _http_client(timeout: float) -> httpx.Client:
    """HTTP client factory (tests replace this with an httpx.MockTransport client)."""
    return httpx.Client(timeout=timeout)


def credentials() -> dict[str, str]:
    return config.load_credentials()


def steam_status() -> dict:
    creds = config.load_credentials()
    state = config.load_state()
    from . import recent_matches  # local import: recent_matches does not depend on steam

    return {
        "configured": config.steam_configured(creds),
        "api_key_set": bool(creds.get("api_key")),
        "auth_code_set": bool(creds.get("auth_code")),
        "steamid": creds.get("steamid") or None,
        "known_share_code": creds.get("known_share_code") or None,
        "cursor": creds.get("cursor") or None,
        "last_sync_at": state.get("last_sync_at"),
        "error": state.get("steam_error"),
        "error_code": (state.get("steam_sync_error") or {}).get("code") if isinstance(state.get("steam_sync_error"), dict) else None,
        "error_field": (state.get("steam_sync_error") or {}).get("field") if isinstance(state.get("steam_sync_error"), dict) else None,
        # oldest share code derived from the recent matches already found for the signed-in account
        "suggested_share_code": recent_matches.suggested_share_code(),
    }


def update_credentials(patch: dict) -> dict:
    """Update only the provided credential fields ('' clears a field)."""
    current = config.load_credentials()
    changes: dict[str, str] = {}
    for field in ("api_key", "steamid", "auth_code", "known_share_code"):
        if field in patch and patch[field] is not None:
            value = str(patch[field]).strip()
            if field == "steamid" and value and not value.isdigit():
                raise SteamError("SteamID64 must contain only digits (17 digits).")
            if field == "known_share_code" and value:
                try:
                    value = normalize_share_code(value)
                except InvalidShareCode as exc:
                    raise SteamError(f"Invalid share code: {exc}") from exc
            changes[field] = value
    # Changing the account must not reuse the old account's cursor, Auth Code or starting code.
    if "steamid" in changes and changes["steamid"] != (current.get("steamid") or ""):
        changes.setdefault("cursor", "")
        changes.setdefault("auth_code", "")
        changes.setdefault("known_share_code", "")
    # if the cursor is the only known code, changing the known code resets the walk
    if "known_share_code" in changes and changes["known_share_code"] != current.get("known_share_code"):
        changes["cursor"] = ""
    config.save_credentials(changes)
    config.save_state({"steam_error": None})
    return steam_status()


def normalize_sync_inputs(api_key: str, auth_code: str, known_share_code: str) -> tuple[str, str, str]:
    """Validate the three guided-setup fields; whitespace (including pasted line breaks) is ignored."""
    key = "".join(str(api_key or "").split())
    auth = "".join(str(auth_code or "").split())
    share_raw = "".join(str(known_share_code or "").split())
    if not key:
        raise SyncSetupError("invalid_api_key", "Paste your Steam Web API key.", field="api_key")
    if not API_KEY_RE.fullmatch(key):
        raise SyncSetupError("invalid_api_key", "The Steam Web API key has 32 characters (letters a-f and digits 0-9).", field="api_key")
    if not auth:
        raise SyncSetupError("invalid_auth_code", "Paste your match history Auth Code.", field="auth_code")
    if not AUTH_CODE_RE.fullmatch(auth):
        raise SyncSetupError("invalid_auth_code", "The Auth Code format is AAAA-AAAAA-AAAA (with the hyphens).", field="auth_code")
    if not share_raw:
        raise SyncSetupError("invalid_share_code", "Paste one match share code (CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX).", field="match_token")
    try:
        share = normalize_share_code(share_raw)
    except InvalidShareCode as exc:
        raise SyncSetupError("invalid_share_code", f"Invalid share code: {exc}.", field="match_token") from exc
    return key, auth, share


def _api_key_state(api_key: str, steamid: str) -> str:
    """Ask a key-only endpoint whether Steam accepts the API key: ok | rejected | unavailable."""
    try:
        with _http_client(15.0) as http:
            resp = http.get(PLAYER_SUMMARIES_URL, params={"key": api_key, "steamids": steamid})
    except httpx.HTTPError:
        return "unavailable"
    if resp.status_code == 200:
        return "ok"
    if resp.status_code in (401, 403):
        return "rejected"
    return "unavailable"


def test_sync_setup(steamid: str, api_key: str, auth_code: str, known_share_code: str) -> dict[str, str]:
    """Validate + test the sync codes with ONE GetNextMatchSharingCode request (nothing is saved here).

    Distinct errors: wrong_api_key (403 + key check rejected), wrong_auth_code (403 + key accepted),
    wrong_share_code (412), steam_unavailable (network / 429 / 5xx / unexpected).
    """
    key, auth, share = normalize_sync_inputs(api_key, auth_code, known_share_code)
    params = {"key": key, "steamid": steamid, "steamidkey": auth, "knowncode": share}
    unavailable = "Steam is unavailable right now. Check your internet connection and try again."
    try:
        with _http_client(20.0) as http:
            resp = http.get(NEXT_CODE_URL, params=params)
    except httpx.HTTPError as exc:
        raise SyncSetupError("steam_unavailable", unavailable, status=502) from exc
    if resp.status_code in (200, 202):
        if resp.status_code == 200:
            try:
                payload = resp.json()
            except ValueError as exc:
                raise SyncSetupError("steam_unavailable", "Steam returned an unexpected response. Try again.", status=502) from exc
            if not isinstance(payload, dict):
                raise SyncSetupError("steam_unavailable", "Steam returned an unexpected response. Try again.", status=502)
        return {"api_key": key, "auth_code": auth, "known_share_code": share}
    if resp.status_code == 412:
        raise SyncSetupError(
            "wrong_share_code",
            "Steam rejected the match token (412). Paste a match token from this account â€” an older one "
            "reaches further back in your history.",
            status=422, field="match_token",
        )
    if resp.status_code == 403:
        # Steam answers 403 both for a bad API key and for a bad Auth Code: check the key alone.
        raise _credential_error(key, steamid)
    if resp.status_code == 429:
        raise SyncSetupError("steam_unavailable", "Steam is rate limiting requests (429). Wait a few minutes and try again.", status=502)
    raise SyncSetupError("steam_unavailable", f"Steam is unavailable right now (HTTP {resp.status_code}). Try again later.", status=502)


def save_sync_setup(steamid: str, api_key: str, auth_code: str, known_share_code: str) -> dict:
    """Save verified sync codes for the signed-in account (existing local credentials file) and reset the cursor."""
    config.save_credentials({
        "api_key": api_key.lstrip(),
        "steamid": steamid,
        "auth_code": auth_code,
        "known_share_code": known_share_code,
        "cursor": "",
    })
    config.save_state({"steam_error": None, "steam_sync_error": None})
    return steam_status()


def clear_credentials() -> dict:
    """Remove the API key, Auth Code, share code and cursor ("Remove codes")."""
    config.save_credentials({"api_key": "", "steamid": "", "auth_code": "", "known_share_code": "", "cursor": ""})
    config.save_state({"steam_error": None, "steam_sync_error": None})
    return steam_status()


def _credential_error(api_key: str, steamid: str) -> SyncSetupError:
    """Steam answers 403 both for a bad API key and for a bad Auth Code: check the key alone."""
    state = _api_key_state(api_key, steamid)
    if state == "ok":
        return SyncSetupError(
            "wrong_auth_code",
            "Steam rejected the Authentication code. Create or copy it again on Steam Help â†’ Access to Your Match History.",
            status=422, field="auth_code",
        )
    if state == "rejected":
        return SyncSetupError(
            "wrong_api_key",
            "Steam rejected the Web API key. Copy the full key from steamcommunity.com/dev/apikey.",
            status=422, field="api_key",
        )
    # Steam did not answer the key check: do not guess which of the two codes is wrong.
    return SyncSetupError(
        "steam_unavailable",
        "Steam rejected the request (403) and could not check the Web API key separately right now, so it is not "
        "clear which code is wrong. Try again in a moment.",
        status=502,
    )


def _remember_sync_error(exc: SyncSetupError) -> None:
    config.save_state({
        "steam_error": str(exc),
        "steam_sync_error": {"code": exc.code, "field": exc.field, "message": str(exc), "at": _now()},
    })


def _walk_share_codes(creds: dict[str, str], max_calls: int = 300) -> list[str]:
    api_key = creds.get("api_key") or ""
    steamid = creds.get("steamid") or ""
    auth_code = creds.get("auth_code") or ""
    known = creds.get("known_share_code") or ""
    cursor = creds.get("cursor") or known
    if not (api_key and steamid and auth_code and known):
        raise SyncSetupError(
            "not_configured", "Steam sync is not set up. Fill in the API key, Authentication code and match token in Settings.",
            status=400,
        )
    try:
        cursor = normalize_share_code(cursor) if cursor else normalize_share_code(known)
    except InvalidShareCode as exc:
        raise SyncSetupError(
            "wrong_share_code", "The saved match token is invalid. Paste a valid match token in Settings â†’ Sync codes.",
            field="match_token",
        ) from exc

    found: list[str] = []
    params = {"key": api_key, "steamid": steamid, "steamidkey": auth_code, "knowncode": cursor}
    try:
        with _http_client(20.0) as http:
            for _ in range(max_calls):
                params["knowncode"] = cursor
                try:
                    resp = http.get(NEXT_CODE_URL, params=params)
                except httpx.HTTPError as exc:
                    raise SyncSetupError(
                        "steam_unavailable", "Steam is unavailable right now. Check your internet connection and try again.",
                        status=502,
                    ) from exc
                if resp.status_code == 202:
                    break
                if resp.status_code == 412:
                    raise SyncSetupError(
                        "wrong_share_code",
                        "Steam rejected the match token (412). Paste a match token from this account in Settings â†’ Sync codes.",
                        field="match_token",
                    )
                if resp.status_code == 403:
                    raise _credential_error(api_key, steamid)
                if resp.status_code == 429:
                    raise SyncSetupError(
                        "steam_unavailable", "Steam is rate limiting requests (429). Wait a few minutes and try again.", status=502,
                    )
                if resp.status_code != 200:
                    raise SyncSetupError(
                        "steam_unavailable", f"Steam is unavailable right now (HTTP {resp.status_code}). Try again later.", status=502,
                    )
                try:
                    payload = resp.json()
                except ValueError as exc:
                    raise SyncSetupError("steam_unavailable", "Steam returned an unexpected response. Try again.", status=502) from exc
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
    except SyncSetupError as exc:
        _remember_sync_error(exc)
        raise
    # persist final cursor even when no new codes were found
    config.save_credentials({"cursor": cursor})
    return found


def sync_share_codes() -> list[str]:
    creds = config.load_credentials()
    if not config.steam_configured(creds):
        raise SyncSetupError(
            "not_configured", "Steam sync is not set up. Fill in the API key, Authentication code and match token in Settings.",
            status=400,
        )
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
    config.save_state({"last_sync_at": _now(), "steam_error": None, "steam_sync_error": None})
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
    """Identity shown in the UI: only the Steam sign-in (SteamID + public name/avatar)."""
    from . import steam_auth

    return steam_auth.current_user()


def effective_steamid() -> str | None:
    """Featured player for new analyses: signed-in account first, else legacy configured SteamID."""
    signed = user_profile().get("steamid")
    if signed:
        return str(signed)
    return (config.load_credentials().get("steamid") or "").strip() or None


def _now() -> str:
    from ..db import now_iso
    return now_iso()
