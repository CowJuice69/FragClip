"""Steam sign-in with OpenID 2.0 (https://steamcommunity.com/openid/login).

FragClip never sees the Steam password: the user's own browser goes to Steam's
page and comes back to the local callback with a signed OpenID assertion.  The
assertion is checked locally and then confirmed by Steam itself
(``check_authentication``).  Only the SteamID64 plus the public profile name and
avatar are stored (``state.json`` -> ``steam_signin``).

Security notes:
- ``return_to``/``realm`` come from FragClip's own loopback host and port
  (never from a request header).
- The one-time random ``state`` expires quickly and is bound to the browser
  with an HttpOnly, SameSite=Lax cookie; it is consumed on first use.
- The callback query string is never logged and the redirect target is always
  a fixed local path (no user-supplied URLs).
- The public profile XML is size-limited, rejects DTD/entity declarations and
  only accepts https avatar URLs from Steam hosts.
"""
from __future__ import annotations

import hmac
import ipaddress
import re
import secrets
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Iterable
from urllib.parse import urlencode, urlsplit

import httpx

from .. import config

STEAM_OPENID_ENDPOINT = "https://steamcommunity.com/openid/login"
OPENID_NS = "http://specs.openid.net/auth/2.0"
IDENTIFIER_SELECT = "http://specs.openid.net/auth/2.0/identifier_select"
PROFILE_XML_URL = "https://steamcommunity.com/profiles/{steamid}/?xml=1"

CLAIMED_ID_RE = re.compile(r"^https?://steamcommunity\.com/openid/id/(\d{17})$")
NONCE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)([\x21-\x7e]{0,200})$")
REQUIRED_SIGNED = ("signed", "op_endpoint", "claimed_id", "identity", "return_to", "response_nonce", "assoc_handle")

STATE_COOKIE = "fragclip_steam_state"
COOKIE_PATH = "/api/steam"
STATE_TTL_S = 600
NONCE_MAX_AGE_S = 600
NONCE_FUTURE_SKEW_S = 120
MAX_PROFILE_BYTES = 256 * 1024
MAX_AVATAR_URL_LEN = 512
MAX_NAME_LEN = 64

CALLBACK_PATH = "/api/steam/login/callback"
SUCCESS_REDIRECT = "/partidas?steam=connected"

ERROR_CODES = ("state", "expired", "browser", "cancelled", "openid", "nonce", "verify", "network")


class LoginError(Exception):
    """Internal validation failure; ``code`` is a fixed, non-sensitive token."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code if code in ERROR_CODES else "openid"


_lock = threading.RLock()
_pending: dict[str, dict[str, Any]] = {}
_used_nonces: dict[str, float] = {}


def _now() -> float:
    return time.time()


def reset_login_state() -> None:
    """Forget pending logins and used nonces (used by tests)."""
    with _lock:
        _pending.clear()
        _used_nonces.clear()


# --------------------------------------------------------------------------- #
# URLs (always derived from the app's own loopback host and port)
# --------------------------------------------------------------------------- #
def loopback_origin() -> str:
    """``http://<loopback>:<port>`` of the running app; never taken from a request header."""
    host = (config.HOST or "127.0.0.1").strip().lower()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    if host == "localhost":
        pass
    else:
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            host = "127.0.0.1"
        else:
            if not ip.is_loopback:
                host = "127.0.0.1"
            elif ip.version == 6:
                host = f"[{host}]"
    return f"http://{host}:{int(config.PORT)}"


def callback_url(state: str) -> str:
    return f"{loopback_origin()}{CALLBACK_PATH}?state={state}"


def create_login() -> tuple[str, str, int]:
    """Create a one-time login state. Returns (steam_authorize_url, state, cookie_max_age)."""
    origin = loopback_origin()
    realm = f"{origin}/"
    state = secrets.token_urlsafe(32)
    return_to = callback_url(state)
    now = _now()
    with _lock:
        _prune_pending(now)
        _pending[state] = {"return_to": return_to, "realm": realm, "expires_at": now + STATE_TTL_S}
    params = {
        "openid.ns": OPENID_NS,
        "openid.mode": "checkid_setup",
        "openid.return_to": return_to,
        "openid.realm": realm,
        "openid.identity": IDENTIFIER_SELECT,
        "openid.claimed_id": IDENTIFIER_SELECT,
    }
    return f"{STEAM_OPENID_ENDPOINT}?{urlencode(params)}", state, STATE_TTL_S


def _prune_pending(now: float) -> None:
    for key in [k for k, entry in _pending.items() if now > float(entry.get("expires_at", 0))]:
        _pending.pop(key, None)


def _take_pending(state: str) -> tuple[dict[str, Any] | None, str]:
    """Pop the pending login (one-time). Returns (entry, status) with status ok|missing|expired."""
    if not state:
        return None, "missing"
    now = _now()
    with _lock:
        entry = _pending.pop(state, None)
        _prune_pending(now)
    if entry is None:
        return None, "missing"
    if now > float(entry.get("expires_at", 0)):
        return None, "expired"
    return entry, "ok"


# --------------------------------------------------------------------------- #
# assertion validation
# --------------------------------------------------------------------------- #
def _openid_fields(query_items: Iterable[tuple[str, str]]) -> dict[str, str]:
    fields: dict[str, str] = {}
    for key, value in query_items:
        if not key.startswith("openid."):
            continue
        if key in fields:
            raise LoginError("openid")  # duplicated openid.* parameter
        fields[key] = value
    return fields


def _single_param(query_items: Iterable[tuple[str, str]], name: str) -> str:
    values = [value for key, value in query_items if key == name]
    return values[0] if len(values) == 1 else ""


def _nonce_timestamp(nonce: str) -> float | None:
    match = NONCE_RE.fullmatch(nonce or "")
    if not match:
        return None
    try:
        stamp = datetime.strptime(match.group(1), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return stamp.timestamp()


def _check_nonce_fresh(nonce: str, now: float) -> None:
    stamp = _nonce_timestamp(nonce)
    if stamp is None:
        raise LoginError("nonce")
    if now - stamp > NONCE_MAX_AGE_S or stamp - now > NONCE_FUTURE_SKEW_S:
        raise LoginError("nonce")


def _remember_nonce(nonce: str, now: float) -> None:
    with _lock:
        for key in [k for k, seen in _used_nonces.items() if now - seen > NONCE_MAX_AGE_S * 2]:
            _used_nonces.pop(key, None)
        if nonce in _used_nonces:
            raise LoginError("nonce")
        _used_nonces[nonce] = now


def _http_client(*, timeout: float, follow_redirects: bool) -> httpx.Client:
    """HTTP client factory (tests replace this with an httpx.MockTransport client)."""
    return httpx.Client(timeout=timeout, follow_redirects=follow_redirects)


def verify_assertion(fields: dict[str, str], expected_return_to: str) -> str:
    """Validate an ``id_res`` assertion locally and with Steam; returns the SteamID64."""
    mode = fields.get("openid.mode")
    if mode != "id_res":
        raise LoginError("cancelled" if mode == "cancel" else "openid")
    if fields.get("openid.op_endpoint") != STEAM_OPENID_ENDPOINT:
        raise LoginError("openid")
    if fields.get("openid.return_to") != expected_return_to:
        raise LoginError("openid")

    claimed_id = fields.get("openid.claimed_id") or ""
    identity = fields.get("openid.identity") or ""
    if not claimed_id or claimed_id != identity:
        raise LoginError("openid")
    match = CLAIMED_ID_RE.fullmatch(claimed_id)
    if not match:
        raise LoginError("openid")

    signed = [part.strip() for part in (fields.get("openid.signed") or "").split(",")]
    if any(name not in signed for name in REQUIRED_SIGNED):
        raise LoginError("openid")
    if any(not fields.get(f"openid.{name}") for name in REQUIRED_SIGNED):
        raise LoginError("openid")

    nonce = fields.get("openid.response_nonce") or ""
    now = _now()
    _check_nonce_fresh(nonce, now)

    # Ask Steam itself to confirm the signature: all openid.* fields, mode=check_authentication.
    form = {key: value for key, value in fields.items() if key.startswith("openid.")}
    form["openid.mode"] = "check_authentication"
    try:
        with _http_client(timeout=15.0, follow_redirects=False) as http:
            resp = http.post(STEAM_OPENID_ENDPOINT, data=form)
    except httpx.HTTPError as exc:
        raise LoginError("network") from exc
    if resp.status_code != 200:
        raise LoginError("verify")
    lines = [line.strip() for line in (resp.text or "").splitlines()]
    if [line for line in lines if line.startswith("is_valid:")] != ["is_valid:true"]:
        raise LoginError("verify")

    _remember_nonce(nonce, now)  # only successful assertions consume the nonce
    return match.group(1)


# --------------------------------------------------------------------------- #
# public profile (no API key): https://steamcommunity.com/profiles/<id>/?xml=1
# --------------------------------------------------------------------------- #
def is_safe_avatar_url(url: str | None) -> bool:
    """Only https URLs hosted on Steam's avatar CDNs."""
    if not url or len(url) > MAX_AVATAR_URL_LEN:
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        return False
    try:
        parts.port  # raises ValueError on a malformed port
    except ValueError:
        return False
    host = parts.hostname.lower()
    return host.endswith(".steamstatic.com") or host == "steamcdn-a.akamaihd.net" or host.endswith(".steamcdn-a.akamaihd.net")


def _clean_name(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", value)
    cleaned = " ".join(cleaned.split()).strip()[:MAX_NAME_LEN]
    return cleaned or None


def parse_profile_xml(data: bytes, steamid: str) -> dict[str, str | None]:
    """Safely read the public XML profile: persona name + avatar (never raises)."""
    if not isinstance(data, (bytes, bytearray)) or len(data) > MAX_PROFILE_BYTES:
        return {}
    upper = bytes(data).upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper or b"<!ELEMENT" in upper:
        return {}  # DTDs/entities are never needed: refuse anything that could define entities
    try:
        root = ET.fromstring(bytes(data))
    except (ET.ParseError, ValueError):
        return {}
    if root.tag != "profile":
        return {}

    def text(tag: str) -> str:
        node = root.find(tag)
        return (node.text or "").strip() if node is not None and node.text else ""

    xml_steamid = text("steamID64")
    if xml_steamid and xml_steamid != steamid:
        return {}  # the profile does not belong to the signed-in account
    if text("privacyState").lower() == "private":
        return {}
    name = _clean_name(text("steamID"))
    avatar = None
    for tag in ("avatarFull", "avatarMedium", "avatar"):
        candidate = text(tag)
        if candidate and is_safe_avatar_url(candidate):
            avatar = candidate
            break
    if name is None and avatar is None:
        return {}
    return {"name": name, "avatar": avatar}


def fetch_profile(steamid: str) -> dict[str, str | None]:
    """Best-effort public profile lookup; failures return {} so sign-in still works."""
    if not re.fullmatch(r"\d{17}", steamid or ""):
        return {}
    try:
        with _http_client(timeout=10.0, follow_redirects=True) as http:
            with http.stream("GET", PROFILE_XML_URL.format(steamid=steamid)) as resp:
                if resp.status_code != 200:
                    return {}
                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_bytes():
                    total += len(chunk)
                    if total > MAX_PROFILE_BYTES:
                        return {}
                    chunks.append(chunk)
        return parse_profile_xml(b"".join(chunks), steamid)
    except (httpx.HTTPError, OSError, ValueError, ET.ParseError):
        return {}


# --------------------------------------------------------------------------- #
# stored sign-in identity (SteamID + public name/avatar only)
# --------------------------------------------------------------------------- #
def current_user() -> dict[str, Any]:
    data = config.get_state(config.STEAM_SIGNIN_KEY)
    if not isinstance(data, dict):
        data = {}
    steamid = str(data.get("steamid") or "")
    if not re.fullmatch(r"\d{17}", steamid):
        return {"steamid": None, "name": None, "avatar": None, "signed_in": False}
    name = _clean_name(data.get("name") if isinstance(data.get("name"), str) else None)
    avatar = data.get("avatar") if isinstance(data.get("avatar"), str) and is_safe_avatar_url(data.get("avatar")) else None
    return {"steamid": steamid, "name": name, "avatar": avatar, "signed_in": True}


def sign_in(steamid: str, name: str | None = None, avatar: str | None = None) -> dict[str, Any]:
    """Persist the signed-in identity. Never mixes another account's credentials/cursor."""
    if not re.fullmatch(r"\d{17}", steamid or ""):
        raise LoginError("openid")
    previous = config.get_state(config.STEAM_SIGNIN_KEY)
    previous_id = previous.get("steamid") if isinstance(previous, dict) else None
    profile = {
        "steamid": steamid,
        "name": _clean_name(name),
        "avatar": avatar if is_safe_avatar_url(avatar) else None,
    }
    with _lock:
        config.save_state({config.STEAM_SIGNIN_KEY: profile})
        _forget_other_account(steamid, previous_id)
    return current_user()


def _forget_other_account(steamid: str, previous_id: str | None) -> None:
    """Drop cached profile and legacy API-key credentials/cursor that belong to another account."""
    state_patch: dict[str, Any] = {}
    cached = config.get_state("user_profile")
    if isinstance(cached, dict) and cached.get("steamid") and cached.get("steamid") != steamid:
        state_patch["user_profile"] = {}
    recent = config.get_state("recent_matches")
    if isinstance(recent, dict) and recent.get("steamid") and recent.get("steamid") != steamid:
        state_patch["recent_matches"] = None  # never offer the old account's match token
    if previous_id and previous_id != steamid:
        state_patch["steam_error"] = None
        state_patch["steam_sync_error"] = None
    if state_patch:
        config.save_state(state_patch)

    creds = config.load_credentials()
    legacy_id = creds.get("steamid") or ""
    legacy_secrets = bool(creds.get("auth_code") or creds.get("cursor") or creds.get("known_share_code"))
    if legacy_id and legacy_id != steamid:
        # API key + Auth Code + share-code cursor saved for another account: do not reuse them
        config.save_credentials({"api_key": "", "steamid": "", "auth_code": "", "known_share_code": "", "cursor": ""})
        config.save_state({"steam_error": None, "steam_sync_error": None})
    elif not legacy_id and legacy_secrets and previous_id and previous_id != steamid:
        # unowned leftovers from the previous signed-in account
        config.save_credentials({"auth_code": "", "known_share_code": "", "cursor": ""})
        config.save_state({"steam_error": None})


def sign_out() -> dict[str, Any]:
    """Clear the stored SteamID, name and avatar (matches and clips are untouched)."""
    with _lock:
        config.save_state({config.STEAM_SIGNIN_KEY: {}})
        _pending.clear()
    return current_user()


# --------------------------------------------------------------------------- #
# callback orchestration
# --------------------------------------------------------------------------- #
def _redirect_error(code: str) -> str:
    return f"/partidas?steam_error={code if code in ERROR_CODES else 'openid'}"


def handle_callback(query_items: list[tuple[str, str]], cookie_state: str | None) -> str:
    """Handle the OpenID return; returns a fixed local redirect target (never user-supplied)."""
    state = _single_param(query_items, "state")
    entry, status = _take_pending(state)
    if status == "missing":
        return _redirect_error("state")
    if status == "expired" or entry is None:
        return _redirect_error("expired")
    if not cookie_state or not hmac.compare_digest(str(cookie_state), state):
        return _redirect_error("browser")
    try:
        fields = _openid_fields(query_items)
        steamid = verify_assertion(fields, str(entry["return_to"]))
    except LoginError as exc:
        return _redirect_error(exc.code)
    profile = fetch_profile(steamid)
    sign_in(steamid, profile.get("name"), profile.get("avatar"))
    return SUCCESS_REDIRECT
