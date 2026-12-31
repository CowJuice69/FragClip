"""Steam sign-in (OpenID 2.0) tests: mocked Steam HTTP, no real account or network."""
from __future__ import annotations

import logging
import secrets
from contextlib import contextmanager
from datetime import datetime, timezone
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from fragclip import config
from fragclip.main import app
from fragclip.services import steam, steam_auth, tools

BASE_URL = "http://127.0.0.1:8765"
STEAMID_A = "76561198000000001"
STEAMID_B = "76561198000000002"
GOOD_AVATAR = "https://avatars.steamstatic.com/abc123_full.jpg"

def profile_xml_for(steamid: str, name: str = "CowJuice", avatar: str = GOOD_AVATAR) -> bytes:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<profile>
  <steamID64>{steamid}</steamID64>
  <steamID><![CDATA[{name}]]></steamID>
  <privacyState>public</privacyState>
  <avatarFull><![CDATA[{avatar}]]></avatarFull>
  <avatarMedium><![CDATA[https://avatars.steamstatic.com/abc123_medium.jpg]]></avatarMedium>
</profile>""".encode()


PROFILE_XML = profile_xml_for(STEAMID_A)


class FakeSteam:
    """httpx.MockTransport handler for Steam's OpenID endpoint and public profile XML."""

    def __init__(self, *, valid: bool = True, verify_body: str | None = None, verify_error: Exception | None = None,
                 profile_xml: bytes | None = None, profile_status: int = 200, verify_status: int = 200,
                 profile_error: Exception | None = None, profile_chunks: list[bytes] | None = None):
        self.valid = valid
        self.verify_body = verify_body
        self.verify_error = verify_error
        self.profile_xml = PROFILE_XML if profile_xml is None else profile_xml
        self.profile_status = profile_status
        self.verify_status = verify_status
        self.profile_error = profile_error
        self.profile_chunks = profile_chunks
        self.verify_calls: list[dict[str, str]] = []
        self.profile_calls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.host == "steamcommunity.com" and request.url.path == "/openid/login":
            body = {k: v[0] for k, v in parse_qs(request.content.decode("utf-8"), keep_blank_values=True).items()}
            self.verify_calls.append(body)
            if self.verify_error is not None:
                raise self.verify_error
            if self.verify_body is not None:
                return httpx.Response(self.verify_status, text=self.verify_body)
            text = "ns:http://specs.openid.net/auth/2.0\nis_valid:true\n" if self.valid else "ns:http://specs.openid.net/auth/2.0\nis_valid:false\n"
            return httpx.Response(self.verify_status, text=text)
        if request.method == "GET" and request.url.host == "steamcommunity.com" and request.url.path.startswith("/profiles/"):
            self.profile_calls.append(str(request.url))
            if self.profile_error is not None:
                raise self.profile_error
            if self.profile_chunks is not None:
                return httpx.Response(self.profile_status, content=b"".join(self.profile_chunks))
            return httpx.Response(self.profile_status, content=self.profile_xml)
        return httpx.Response(404, text="unexpected request")


@contextmanager
def fake_steam(monkeypatch, fake: FakeSteam):
    def factory(*, timeout: float, follow_redirects: bool) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(fake), timeout=timeout, follow_redirects=follow_redirects)
    monkeypatch.setattr(steam_auth, "_http_client", factory)
    yield fake


@contextmanager
def client():
    with TestClient(app, base_url=BASE_URL) as c:
        yield c


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Own data/config dirs per test so sign-in state and credentials never leak."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "config")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "data" / "app.db")
    monkeypatch.setattr(config, "STATE_PATH", tmp_path / "data" / "state.json")
    monkeypatch.setattr(config, "DEMOS_DIR", tmp_path / "data" / "demos")
    monkeypatch.setattr(config, "TOOLS_DIR", tmp_path / "data" / "tools")
    monkeypatch.setattr(config, "CREDENTIALS_PATH", tmp_path / "config" / "credentials.local.json")
    monkeypatch.setattr(config, "SETTINGS_PATH", tmp_path / "config" / "settings.local.json")
    monkeypatch.setattr(config, "HOST", "127.0.0.1")
    monkeypatch.setattr(config, "PORT", 8765)
    monkeypatch.setattr(steam, "refresh_profile", lambda: None)
    monkeypatch.setattr(tools, "gpu_name", lambda: "Test GPU")
    config.ensure_dirs()
    steam_auth.reset_login_state()
    yield
    steam_auth.reset_login_state()


def start_login(c, headers: dict | None = None):
    r = c.get("/api/steam/login", follow_redirects=False, headers=headers or {})
    assert r.status_code == 302
    loc = urlsplit(r.headers["location"])
    assert f"{loc.scheme}://{loc.netloc}{loc.path}" == steam_auth.STEAM_OPENID_ENDPOINT
    q = dict(parse_qsl(loc.query))
    return_to = q["openid.return_to"]
    state = parse_qs(urlsplit(return_to).query)["state"][0]
    set_cookie = r.headers.get("set-cookie", "")
    return q, return_to, state, set_cookie


def make_assertion(return_to: str, steamid: str = STEAMID_A, nonce: str | None = None, **overrides) -> dict[str, str]:
    if nonce is None:
        stamp = datetime.fromtimestamp(steam_auth._now(), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        nonce = f"{stamp}{secrets.token_hex(8)}"
    claimed = f"http://steamcommunity.com/openid/id/{steamid}"
    fields = {
        "openid.ns": steam_auth.OPENID_NS,
        "openid.mode": "id_res",
        "openid.op_endpoint": steam_auth.STEAM_OPENID_ENDPOINT,
        "openid.claimed_id": claimed,
        "openid.identity": claimed,
        "openid.return_to": return_to,
        "openid.response_nonce": nonce,
        "openid.assoc_handle": "1234567890",
        "openid.signed": "signed,op_endpoint,claimed_id,identity,return_to,response_nonce,assoc_handle",
        "openid.sig": "fakesig",
        "state": parse_qs(urlsplit(return_to).query)["state"][0],
    }
    for key, value in overrides.items():
        if value is None:
            fields.pop(key, None)
        else:
            fields[key] = value
    return fields


def hit_callback(c, fields: dict[str, str], headers: dict | None = None):
    return c.get(f"/api/steam/login/callback?{urlencode(fields)}", follow_redirects=False, headers=headers or {})


def error_code(response) -> str:
    assert response.status_code in (302, 303)
    loc = urlsplit(response.headers["location"])
    assert loc.path == "/partidas"
    q = parse_qs(loc.query)
    return q.get("steam_error", ["<none>"])[0]


def sign_in_via_callback(c, monkeypatch, fake: FakeSteam | None = None, steamid: str = STEAMID_A, nonce: str | None = None):
    fake = fake or FakeSteam(profile_xml=profile_xml_for(steamid))
    with fake_steam(monkeypatch, fake):
        _q, return_to, _state, _cookie = start_login(c)
        response = hit_callback(c, make_assertion(return_to, steamid=steamid, nonce=nonce))
    return response, fake


# --------------------------------------------------------------------------- #
# redirect to Steam
# --------------------------------------------------------------------------- #
def test_login_redirects_to_steam_with_loopback_return_and_state_cookie():
    with client() as c:
        q, return_to, state, set_cookie = start_login(c)
        assert q["openid.mode"] == "checkid_setup"
        assert q["openid.ns"] == steam_auth.OPENID_NS
        assert q["openid.identity"] == steam_auth.IDENTIFIER_SELECT
        assert q["openid.claimed_id"] == steam_auth.IDENTIFIER_SELECT
        assert q["openid.realm"] == "http://127.0.0.1:8765/"
        assert return_to == f"http://127.0.0.1:8765/api/steam/login/callback?state={state}"
        assert len(state) >= 32
        lowered = set_cookie.lower()
        assert f"{steam_auth.STATE_COOKIE}={state}".lower() in lowered
        assert "httponly" in lowered and "samesite=lax" in lowered and "path=/api/steam" in lowered
        assert "max-age=600" in lowered
        # another login gets a different one-time state
        q2, return_to2, state2, _ = start_login(c)
        assert state2 != state and return_to2 != return_to


def test_return_to_realm_and_port_ignore_request_headers(monkeypatch):
    monkeypatch.setattr(config, "HOST", "0.0.0.0")
    monkeypatch.setattr(config, "PORT", 8799)
    with client() as c:
        q, return_to, state, _ = start_login(
            c, headers={"Host": "localhost:8799", "X-Forwarded-Host": "evil.example", "X-Forwarded-Proto": "https"},
        )
        assert q["openid.realm"] == "http://127.0.0.1:8799/"
        assert return_to == f"http://127.0.0.1:8799/api/steam/login/callback?state={state}"
        assert "evil" not in return_to


# --------------------------------------------------------------------------- #
# happy path
# --------------------------------------------------------------------------- #
def test_happy_path_signs_in_and_stores_only_steamid_name_avatar(monkeypatch):
    c = TestClient(app, base_url=BASE_URL)
    with c:
        fake = FakeSteam()
        with fake_steam(monkeypatch, fake):
            _q, return_to, state, _cookie = start_login(c)
            assertion = make_assertion(return_to)
            r = hit_callback(c, assertion)
        assert r.status_code == 303
        assert r.headers["location"] == "/partidas?steam=connected"
        assert r.headers.get("cache-control") == "no-store"
        # state cookie removed on use
        cleared = r.headers.get("set-cookie", "").lower()
        assert steam_auth.STATE_COOKIE in cleared and ("max-age=0" in cleared or "expires=" in cleared)
        # check_authentication was POSTed back to Steam with every openid.* field and mode override
        assert len(fake.verify_calls) == 1
        posted = fake.verify_calls[0]
        assert posted["openid.mode"] == "check_authentication"
        for key, value in assertion.items():
            if key.startswith("openid.") and key != "openid.mode":
                assert posted[key] == value
        # public profile fetched without API key
        assert fake.profile_calls == [f"https://steamcommunity.com/profiles/{STEAMID_A}/?xml=1"]
        # stored identity: only SteamID, public name and avatar
        saved = config.get_state(config.STEAM_SIGNIN_KEY)
        assert saved == {"steamid": STEAMID_A, "name": "CowJuice", "avatar": GOOD_AVATAR}
        assert set(saved) == {"steamid", "name", "avatar"}
        # no credentials were created by signing in
        assert not config.CREDENTIALS_PATH.exists()
        status = c.get("/api/status").json()
        assert status["user"] == {"steamid": STEAMID_A, "name": "CowJuice", "avatar": GOOD_AVATAR, "signed_in": True}
        assert status["steam"]["steamid"] is None and status["steam"]["configured"] is False


def test_callback_works_as_cross_site_top_level_get_but_host_check_stays(monkeypatch):
    with client() as c:
        fake = FakeSteam()
        with fake_steam(monkeypatch, fake):
            _q, return_to, _state, _cookie = start_login(c)
            cross_site = {
                "Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document",
                "Referer": "https://steamcommunity.com/", "Origin": "https://steamcommunity.com",
            }
            r = hit_callback(c, make_assertion(return_to), headers=cross_site)
            assert r.status_code == 303 and r.headers["location"] == "/partidas?steam=connected"
            assert c.get("/api/status").json()["user"]["signed_in"] is True


def test_callback_with_foreign_host_is_still_blocked(monkeypatch):
    fake = FakeSteam()
    with fake_steam(monkeypatch, fake):
        with TestClient(app, base_url="http://evil.example") as evil:
            r = evil.get("/api/steam/login/callback?state=x&openid.mode=id_res", follow_redirects=False)
            assert r.status_code == 403
            assert fake.verify_calls == []


def test_callback_query_string_is_never_logged(monkeypatch, caplog):
    with caplog.at_level(logging.DEBUG):
        with client() as c:
            fake = FakeSteam()
            with fake_steam(monkeypatch, fake):
                _q, return_to, state, _cookie = start_login(c)
                assertion = make_assertion(return_to)
                r = hit_callback(c, assertion)
                assert r.headers["location"] == "/partidas?steam=connected"
    # httpx logs the TestClient's own outgoing request line (the test harness, not FragClip;
    # the real server disables uvicorn's access log too). FragClip itself must log nothing.
    logged = "\n".join(
        f"{rec.name}:{rec.getMessage()}" for rec in caplog.records
        if not rec.name.startswith(("httpx", "httpcore"))
    )
    assert state not in logged
    assert assertion["openid.response_nonce"] not in logged
    assert STEAMID_A not in logged
    assert "openid.sig" not in logged


# --------------------------------------------------------------------------- #
# forged / invalid assertions (no check_authentication call expected)
# --------------------------------------------------------------------------- #
def _assert_rejected(monkeypatch, fields_fn, expected_code: str, fake: FakeSteam | None = None, extra_headers=None):
    fake = fake or FakeSteam()
    with client() as c:
        with fake_steam(monkeypatch, fake):
            _q, return_to, _state, _cookie = start_login(c)
            r = hit_callback(c, fields_fn(return_to), headers=extra_headers)
            assert error_code(r) == expected_code
            assert fake.verify_calls == []
            assert config.get_state(config.STEAM_SIGNIN_KEY) in (None, {})
            assert c.get("/api/status").json()["user"]["signed_in"] is False
    return fake


@pytest.mark.parametrize("claimed, identity", [
    (f"http://steamcommunity.com/openid/id/{STEAMID_B}", f"http://steamcommunity.com/openid/id/{STEAMID_A}"),
    (f"http://steamcommunity.com/openid/id/{STEAMID_B}", None),
    ("http://steamcommunity.com/openid/id/12345", "http://steamcommunity.com/openid/id/12345"),
    (f"http://steamcommunity.com.evil.example/openid/id/{STEAMID_A}", f"http://steamcommunity.com.evil.example/openid/id/{STEAMID_A}"),
    (f"https://evil.example/openid/id/{STEAMID_A}", f"https://evil.example/openid/id/{STEAMID_A}"),
    (f"http://steamcommunity.com/openid/id/{STEAMID_A}x", f"http://steamcommunity.com/openid/id/{STEAMID_A}x"),
    ("javascript:alert(1)", "javascript:alert(1)"),
])
def test_forged_claimed_id_is_rejected(monkeypatch, claimed, identity):
    def fields(return_to):
        out = make_assertion(return_to)
        out["openid.claimed_id"] = claimed
        if identity is None:
            out.pop("openid.identity")
        else:
            out["openid.identity"] = identity
        return out
    _assert_rejected(monkeypatch, fields, "openid")


@pytest.mark.parametrize("endpoint", [
    "https://steamcommunity.com/openid/login/",
    "http://steamcommunity.com/openid/login",
    "https://steamcommunity.com.evil.example/openid/login",
    "https://evil.example/openid/login",
    "",
])
def test_wrong_op_endpoint_is_rejected(monkeypatch, endpoint):
    def fields(return_to):
        out = make_assertion(return_to)
        out["openid.op_endpoint"] = endpoint
        return out
    _assert_rejected(monkeypatch, fields, "openid")


@pytest.mark.parametrize("mutate", [
    lambda rt: rt.replace("127.0.0.1", "localhost"),
    lambda rt: rt.replace("8765", "9999"),
    lambda rt: rt.rsplit("state=", 1)[0] + "state=other",
    lambda rt: rt.split("?")[0],
    lambda rt: rt + "&extra=1",
    lambda rt: "https://evil.example/api/steam/login/callback?state=" + parse_qs(urlsplit(rt).query)["state"][0],
])
def test_wrong_return_to_is_rejected(monkeypatch, mutate):
    def fields(return_to):
        out = make_assertion(return_to)
        out["openid.return_to"] = mutate(return_to)
        return out
    _assert_rejected(monkeypatch, fields, "openid")


def test_return_to_from_another_pending_state_is_rejected(monkeypatch):
    # An assertion issued for login #1 cannot be replayed against login #2, even in the same browser.
    fake = FakeSteam()
    with client() as c:
        with fake_steam(monkeypatch, fake):
            _q, return_to1, state1, _c1 = start_login(c)
            _q2, _return_to2, _s2, _c2 = start_login(c)
            # login #2 is the pending one (state + cookie); the assertion still carries login #1's return_to
            fields = make_assertion(return_to1)
            fields["state"] = _s2
            r = hit_callback(c, fields)
            assert error_code(r) == "openid"
            assert fake.verify_calls == []


@pytest.mark.parametrize("signed, removed", [
    ("op_endpoint,claimed_id,identity,return_to,response_nonce,assoc_handle", "signed"),
    ("signed,claimed_id,identity,return_to,response_nonce,assoc_handle", "op_endpoint"),
    ("signed,op_endpoint,identity,return_to,response_nonce,assoc_handle", "claimed_id"),
    ("signed,op_endpoint,claimed_id,return_to,response_nonce,assoc_handle", "identity"),
    ("signed,op_endpoint,claimed_id,identity,response_nonce,assoc_handle", "return_to"),
    ("signed,op_endpoint,claimed_id,identity,return_to,assoc_handle", "response_nonce"),
    ("signed,op_endpoint,claimed_id,identity,return_to,response_nonce", "assoc_handle"),
    ("", "all"),
])
def test_unsigned_fields_are_rejected(monkeypatch, signed, removed):
    def fields(return_to):
        out = make_assertion(return_to)
        out["openid.signed"] = signed
        return out
    _assert_rejected(monkeypatch, fields, "openid")


def test_missing_signed_field_value_is_rejected(monkeypatch):
    def fields(return_to):
        out = make_assertion(return_to)
        out["openid.assoc_handle"] = ""
        return out
    _assert_rejected(monkeypatch, fields, "openid")


def test_duplicated_openid_parameter_is_rejected(monkeypatch):
    with client() as c:
        fake = FakeSteam()
        with fake_steam(monkeypatch, fake):
            _q, return_to, _s, _c = start_login(c)
            query = urlencode(make_assertion(return_to)) + "&openid.op_endpoint=https%3A%2F%2Fevil.example%2F"
            r = c.get(f"/api/steam/login/callback?{query}", follow_redirects=False)
            assert error_code(r) == "openid"
            assert fake.verify_calls == []


def test_cancelled_login_is_reported(monkeypatch):
    def fields(return_to):
        return {"openid.ns": steam_auth.OPENID_NS, "openid.mode": "cancel", "state": parse_qs(urlsplit(return_to).query)["state"][0]}
    _assert_rejected(monkeypatch, fields, "cancelled")


# --------------------------------------------------------------------------- #
# state / cookie lifecycle
# --------------------------------------------------------------------------- #
def test_missing_state_is_rejected(monkeypatch):
    fake = FakeSteam()
    with client() as c:
        with fake_steam(monkeypatch, fake):
            _q, return_to, _s, _cookie = start_login(c)
            fields = make_assertion(return_to)
            fields.pop("state")
            r = hit_callback(c, fields)
            assert error_code(r) == "state"
            assert fake.verify_calls == []


def test_reused_state_is_rejected(monkeypatch):
    fake = FakeSteam()
    with client() as c:
        with fake_steam(monkeypatch, fake):
            _q, return_to, state, cookie = start_login(c)
            fields = make_assertion(return_to)
            first = hit_callback(c, fields)
            assert first.headers["location"] == "/partidas?steam=connected"
            second = hit_callback(c, fields, headers={"Cookie": f"{steam_auth.STATE_COOKIE}={cookie}"})
            assert error_code(second) == "state"
            assert len(fake.verify_calls) == 1
            assert c.get("/api/status").json()["user"]["signed_in"] is True


def test_expired_state_is_rejected(monkeypatch):
    fake = FakeSteam()
    with client() as c:
        with fake_steam(monkeypatch, fake):
            _q, return_to, _state, _cookie = start_login(c)
            real_now = steam_auth._now
            monkeypatch.setattr(steam_auth, "_now", lambda: real_now() + steam_auth.STATE_TTL_S + 1)
            r = hit_callback(c, make_assertion(return_to))
            assert error_code(r) == "expired"
            assert fake.verify_calls == []
            assert c.get("/api/status").json()["user"]["signed_in"] is False
            monkeypatch.setattr(steam_auth, "_now", real_now)
            assert error_code(hit_callback(c, make_assertion(return_to))) == "state"
            assert fake.verify_calls == []


def test_missing_cookie_is_rejected_and_consumes_state(monkeypatch):
    fake = FakeSteam()
    with client() as c:
        with fake_steam(monkeypatch, fake):
            _q, return_to, _state, _cookie = start_login(c)
            fields = make_assertion(return_to)
            # a different browser (no state cookie) tries to finish this login
            with client() as other:
                r = hit_callback(other, fields)
                assert error_code(r) == "browser"
            assert fake.verify_calls == []
            assert config.get_state(config.STEAM_SIGNIN_KEY) in (None, {})
            # the original browser can no longer use the consumed state
            assert error_code(hit_callback(c, fields)) == "state"


def test_wrong_cookie_value_is_rejected(monkeypatch):
    fake = FakeSteam()
    with client() as c:
        with fake_steam(monkeypatch, fake):
            _q, return_to, _state, _cookie = start_login(c)
            with client() as other:
                r = hit_callback(other, make_assertion(return_to), headers={"Cookie": f"{steam_auth.STATE_COOKIE}=wrong"})
                assert error_code(r) == "browser"
            assert fake.verify_calls == []


# --------------------------------------------------------------------------- #
# nonce freshness / reuse
# --------------------------------------------------------------------------- #
def test_reused_nonce_is_rejected(monkeypatch):
    fake = FakeSteam()
    with client() as c:
        with fake_steam(monkeypatch, fake):
            stamp = datetime.fromtimestamp(steam_auth._now(), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            nonce = f"{stamp}{secrets.token_hex(8)}"
            _q, return_to, _state, _cookie = start_login(c)
            assert hit_callback(c, make_assertion(return_to, nonce=nonce)).headers["location"] == "/partidas?steam=connected"
            # a second, legitimate login (new state + cookie) replaying the same response_nonce
            _q2, return_to2, _state2, _cookie2 = start_login(c)
            r = hit_callback(c, make_assertion(return_to2, steamid=STEAMID_B, nonce=nonce))
            assert error_code(r) == "nonce"
            assert c.get("/api/status").json()["user"]["steamid"] == STEAMID_A
            assert c.get("/api/status").json()["user"]["signed_in"] is True


@pytest.mark.parametrize("offset_s", [-3600, -(steam_auth.NONCE_MAX_AGE_S + 5), steam_auth.NONCE_FUTURE_SKEW_S + 60])
def test_stale_or_future_nonce_is_rejected(monkeypatch, offset_s):
    fake = FakeSteam()
    with client() as c:
        with fake_steam(monkeypatch, fake):
            _q, return_to, _state, _cookie = start_login(c)
            stamp = datetime.fromtimestamp(steam_auth._now() + offset_s, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            r = hit_callback(c, make_assertion(return_to, nonce=f"{stamp}abcdef"))
            assert error_code(r) == "nonce"
            assert fake.verify_calls == []


@pytest.mark.parametrize("nonce, expected", [
    ("", "openid"),
    ("not-a-timestamp", "nonce"),
    ("2026-13-40T99:99:99Zabc", "nonce"),
    ("2026-12-31T12:00:00Z" + "a" * 300, "nonce"),
    ("2026-12-31T12:00:00Zabc def", "nonce"),
])
def test_malformed_nonce_is_rejected(monkeypatch, nonce, expected):
    fake = FakeSteam()
    with client() as c:
        with fake_steam(monkeypatch, fake):
            _q, return_to, _state, _cookie = start_login(c)
            r = hit_callback(c, make_assertion(return_to, nonce=nonce))
            assert error_code(r) == expected
            assert fake.verify_calls == []


# --------------------------------------------------------------------------- #
# check_authentication result
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("body", [
    "ns:http://specs.openid.net/auth/2.0\nis_valid:false\n",
    "is_valid:false\n",
    "",
    "is_valid:true-ish\n",
    "is_valid: true\n",
    "is_valid:trueX\n",
    "<html>is_valid:true</html>",
    "ns:http://specs.openid.net/auth/2.0\nis_valid:false\nis_valid:true\n",
])
def test_is_valid_must_be_exact_and_true(monkeypatch, body):
    def fields(return_to):
        return make_assertion(return_to)
    fake = FakeSteam(verify_body=body)
    with client() as c:
        with fake_steam(monkeypatch, fake):
            _q, return_to, _state, _cookie = start_login(c)
            r = hit_callback(c, fields(return_to))
            assert error_code(r) == "verify"
            assert len(fake.verify_calls) == 1
            assert config.get_state(config.STEAM_SIGNIN_KEY) in (None, {})
            assert c.get("/api/status").json()["user"]["signed_in"] is False


def test_check_authentication_non_200_is_rejected(monkeypatch):
    fake = FakeSteam(verify_body="is_valid:true\n", verify_status=503)
    with client() as c:
        with fake_steam(monkeypatch, fake):
            _q, return_to, _state, _cookie = start_login(c)
            assert error_code(hit_callback(c, make_assertion(return_to))) == "verify"
            assert len(fake.verify_calls) == 1
            assert c.get("/api/status").json()["user"]["signed_in"] is False


def test_network_failure_during_verification_is_reported_and_does_not_sign_in(monkeypatch):
    fake = FakeSteam(verify_error=httpx.ConnectError("no route to Steam"))
    with client() as c:
        with fake_steam(monkeypatch, fake):
            _q, return_to, _state, _cookie = start_login(c)
            r = hit_callback(c, make_assertion(return_to))
            assert error_code(r) == "network"
            assert c.get("/api/status").json()["user"]["signed_in"] is False
            assert config.get_state(config.STEAM_SIGNIN_KEY) in (None, {})


def test_network_timeout_during_verification_is_reported(monkeypatch):
    fake = FakeSteam(verify_error=httpx.ReadTimeout("slow Steam"))
    with client() as c:
        with fake_steam(monkeypatch, fake):
            _q, return_to, _state, _cookie = start_login(c)
            assert error_code(hit_callback(c, make_assertion(return_to))) == "network"


# --------------------------------------------------------------------------- #
# public profile XML
# --------------------------------------------------------------------------- #
def test_profile_failure_still_signs_in_with_steamid(monkeypatch):
    for fake in (
        FakeSteam(profile_status=500),
        FakeSteam(profile_error=httpx.ConnectError("offline")),
        FakeSteam(profile_xml=b"<html>not xml</html>"),
        FakeSteam(profile_chunks=[b"x" * 300_000]),
    ):
        with client() as c:
            r, _ = sign_in_via_callback(c, monkeypatch, fake=fake)
            assert r.headers["location"] == "/partidas?steam=connected"
            user = c.get("/api/status").json()["user"]
            assert user["signed_in"] is True and user["steamid"] == STEAMID_A
            assert user["name"] is None and user["avatar"] is None
        steam_auth.sign_out()


MALICIOUS_XML_CASES = [
    # external entity (XXE): must not be parsed and must not leak anything
    b'<?xml version="1.0"?><!DOCTYPE profile [<!ENTITY xxe SYSTEM "file:///C:/Windows/win.ini">]><profile><steamID64>' + STEAMID_A.encode() + b'</steamID64><steamID>&xxe;</steamID></profile>',
    # billion laughs (internal entity expansion)
    b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">]><profile><steamID64>' + STEAMID_A.encode() + b'</steamID64><steamID>&lol2;</steamID><avatarFull>https://avatars.steamstatic.com/a_full.jpg</avatarFull></profile>',
    # parameter entity / DTD
    b'<!DOCTYPE profile SYSTEM "http://evil.example/x.dtd"><profile><steamID64>' + STEAMID_A.encode() + b'</steamID64><steamID>Evil</steamID></profile>',
    b"<profile><steamID64>" + STEAMID_A.encode() + b"</steamID64><steamID>Name</steamID><avatarFull>https://avatars.steamstatic.com/" + b"a" * 300_000 + b"</avatarFull></profile>",
]


@pytest.mark.parametrize("xml", MALICIOUS_XML_CASES)
def test_malicious_profile_xml_is_never_trusted(xml):
    parsed = steam_auth.parse_profile_xml(xml, STEAMID_A)
    assert parsed == {}


def test_malicious_profile_xml_still_signs_in_without_name_or_avatar(monkeypatch):
    fake = FakeSteam(profile_xml=MALICIOUS_XML_CASES[1])
    with client() as c:
        r, _ = sign_in_via_callback(c, monkeypatch, fake=fake)
        assert r.headers["location"] == "/partidas?steam=connected"
        user = c.get("/api/status").json()["user"]
        assert user["steamid"] == STEAMID_A and user["name"] is None and user["avatar"] is None


@pytest.mark.parametrize("avatar", [
    "http://avatars.steamstatic.com/abc_full.jpg",              # not https
    "https://evil.example/abc_full.jpg",                         # wrong host
    "https://avatars.steamstatic.com.evil.example/abc.jpg",      # suffix trick
    "https://avatars.steamstatic.com@evil.example/abc.jpg",      # userinfo trick
    "https://evil.example/?u=https://avatars.steamstatic.com/a.jpg",
    "javascript:alert(1)",
    "//avatars.steamstatic.com/abc.jpg",
    "https://avatars.steamstatic.com:99999/abc.jpg",
])
def test_avatar_must_be_https_on_steam_hosts(avatar):
    assert steam_auth.is_safe_avatar_url(avatar) is False
    xml = (
        f"<profile><steamID64>{STEAMID_A}</steamID64><steamID>CowJuice</steamID>"
        f"<avatarFull>{avatar.replace('&', '&amp;')}</avatarFull></profile>"
    ).encode()
    parsed = steam_auth.parse_profile_xml(xml, STEAMID_A)
    assert parsed.get("avatar") is None
    assert parsed.get("name") == "CowJuice"


@pytest.mark.parametrize("avatar", [
    GOOD_AVATAR,
    "https://avatars.fastly.steamstatic.com/abc_full.jpg",
    "https://avatars.akamai.steamstatic.com/abc_full.jpg",
    "https://cdn.cloudflare.steamstatic.com/steamcommunity/public/images/avatars/abc_full.jpg",
    "https://steamcdn-a.akamaihd.net/steamcommunity/public/images/avatars/abc_full.jpg",
])
def test_avatar_accepts_steam_cdn_hosts(avatar):
    assert steam_auth.is_safe_avatar_url(avatar) is True
    xml = f"<profile><steamID64>{STEAMID_A}</steamID64><steamID>CowJuice</steamID><avatarFull>{avatar}</avatarFull></profile>".encode()
    assert steam_auth.parse_profile_xml(xml, STEAMID_A) == {"name": "CowJuice", "avatar": avatar}


def test_profile_for_another_steamid_is_ignored():
    assert steam_auth.parse_profile_xml(PROFILE_XML, STEAMID_B) == {}


def test_private_profile_gives_no_name_or_avatar():
    xml = f"<profile><steamID64>{STEAMID_A}</steamID64><privacyState>private</privacyState></profile>".encode()
    assert steam_auth.parse_profile_xml(xml, STEAMID_A) == {}


def test_profile_name_is_sanitized():
    xml = f"<profile><steamID64>{STEAMID_A}</steamID64><steamID>  CowJuice \n\t  &amp;  co </steamID></profile>".encode()
    parsed = steam_auth.parse_profile_xml(xml, STEAMID_A)
    assert parsed == {"name": "CowJuice & co", "avatar": None}
    # control characters and very long names are cleaned before being stored
    assert steam_auth._clean_name("  Cow\x00Juice\x1f \n ") == "Cow Juice"
    assert len(steam_auth._clean_name("A" * 500) or "") == steam_auth.MAX_NAME_LEN


# --------------------------------------------------------------------------- #
# sign out and account changes
# --------------------------------------------------------------------------- #
def test_sign_out_clears_steamid_name_avatar_and_keeps_matches(monkeypatch):
    from fragclip import db

    with client() as c:
        r, _ = sign_in_via_callback(c, monkeypatch)
        assert r.headers["location"] == "/partidas?steam=connected"
        assert db.get_match("7700123456789012345") is None
        db.insert_match("7700123456789012345", share_code=None, source="manual", map="de_mirage")
        out = c.post("/api/steam/logout")
        assert out.status_code == 200
        assert out.json()["user"] == {"steamid": None, "name": None, "avatar": None, "signed_in": False}
        assert config.get_state(config.STEAM_SIGNIN_KEY) == {}
        status = c.get("/api/status").json()
        assert status["user"]["steamid"] is None and status["user"]["name"] is None and status["user"]["avatar"] is None
        # matches stay
        assert [m["id"] for m in c.get("/api/matches").json()["matches"]] == ["7700123456789012345"]


def test_cross_site_sign_out_is_blocked(monkeypatch):
    with client() as c:
        sign_in_via_callback(c, monkeypatch)
        r = c.post("/api/steam/logout", headers={"Origin": "https://evil.example"})
        assert r.status_code == 403
        assert c.get("/api/status").json()["user"]["signed_in"] is True


def test_signing_in_as_another_account_drops_old_credentials_and_cursor(monkeypatch):
    from fragclip.sharecode import encode_share_code

    code = encode_share_code(7700123456789012345, 7700999999999999999, 12345)
    config.save_credentials({
        "api_key": "KEY", "steamid": STEAMID_A, "auth_code": "AAAA-AAAAA-AAAA",
        "known_share_code": code, "cursor": code,
    })
    config.save_state({"user_profile": {"steamid": STEAMID_A, "name": "Old", "avatar": None}, "steam_error": "old"})
    with client() as c:
        r, _ = sign_in_via_callback(c, monkeypatch, steamid=STEAMID_B)
        assert r.headers["location"] == "/partidas?steam=connected"
        creds = config.load_credentials()
        assert creds["steamid"] == "" and creds["auth_code"] == "" and creds["known_share_code"] == "" and creds["cursor"] == ""
        assert creds["api_key"] == ""  # the old account's API key is not kept either
        assert config.get_state("user_profile") == {}
        user = c.get("/api/status").json()["user"]
        assert user["steamid"] == STEAMID_B and user["signed_in"] is True
        assert c.get("/api/status").json()["steam"]["configured"] is False


def test_signing_in_with_the_same_account_keeps_advanced_credentials(monkeypatch):
    from fragclip.sharecode import encode_share_code

    code = encode_share_code(7700123456789012345, 7700999999999999999, 12345)
    config.save_credentials({
        "api_key": "KEY", "steamid": STEAMID_A, "auth_code": "AAAA-AAAAA-AAAA",
        "known_share_code": code, "cursor": code,
    })
    with client() as c:
        sign_in_via_callback(c, monkeypatch, steamid=STEAMID_A)
        creds = config.load_credentials()
        assert creds["steamid"] == STEAMID_A and creds["auth_code"] == "AAAA-AAAAA-AAAA" and creds["cursor"] == code
        assert c.get("/api/status").json()["steam"]["configured"] is True


def test_switching_signed_in_account_does_not_reuse_previous_identity(monkeypatch):
    with client() as c:
        sign_in_via_callback(c, monkeypatch, steamid=STEAMID_A)
        assert c.get("/api/status").json()["user"]["steamid"] == STEAMID_A
        sign_in_via_callback(c, monkeypatch, steamid=STEAMID_B)
        user = c.get("/api/status").json()["user"]
        assert user["steamid"] == STEAMID_B and user["name"] == "CowJuice"
        assert config.get_state(config.STEAM_SIGNIN_KEY)["steamid"] == STEAMID_B


def test_changing_credential_account_resets_cursor_and_auth_code():
    from fragclip.sharecode import encode_share_code

    code = encode_share_code(7700123456789012345, 7700999999999999999, 12345)
    steam.update_credentials({"api_key": "KEY", "steamid": STEAMID_A, "auth_code": "AAAA-AAAAA-AAAA", "known_share_code": code})
    config.save_credentials({"cursor": code})
    assert config.load_credentials()["cursor"] == code
    # same account, unrelated field: cursor stays
    steam.update_credentials({"api_key": "KEY2"})
    assert config.load_credentials()["cursor"] == code and config.load_credentials()["auth_code"] == "AAAA-AAAAA-AAAA"
    # different account: old cursor, Auth Code and starting code are cleared
    steam.update_credentials({"steamid": STEAMID_B})
    creds = config.load_credentials()
    assert creds["steamid"] == STEAMID_B
    assert creds["auth_code"] == "" and creds["cursor"] == "" and creds["known_share_code"] == ""
    assert creds["api_key"] == "KEY2"


def test_legacy_credentials_still_work_without_sign_in(monkeypatch):
    with client() as c:
        r = c.put("/api/steam/credentials", json={"auth_code": "AAAA-AAAAA-AAAA", "steamid": STEAMID_A})
        assert r.status_code == 200 and r.json()["steam"]["auth_code_set"] is True
        user = c.get("/api/status").json()["user"]
        # signed-out UI identity stays empty; advanced credentials live in status.steam
        assert user == {"steamid": None, "name": None, "avatar": None, "signed_in": False}
        assert c.get("/api/status").json()["steam"]["steamid"] == STEAMID_A
