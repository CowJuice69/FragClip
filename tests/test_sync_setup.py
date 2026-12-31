"""Guided full-history sync setup: form validation, one-request test, distinct errors, sync failures."""
from __future__ import annotations

from collections import deque

import httpx
import pytest
from fastapi.testclient import TestClient

from fragclip import config, db
from fragclip.main import app
from fragclip.services import steam, steam_auth, tools
from fragclip.sharecode import encode_share_code

BASE_URL = "http://127.0.0.1:8765"
STEAMID_A = "76561198000000001"
STEAMID_B = "76561198000000003"
API_KEY = "0123456789ABCDEF0123456789ABCDEF"
AUTH_CODE = "AAAA-AAAAA-AAAA"
TOKEN = encode_share_code(7700123456789012001, 7700999999999999001, 55788)
TOKEN2 = encode_share_code(7700123456789012002, 7700999999999999002, 55789)
TOKEN3 = encode_share_code(7700123456789012003, 7700999999999999003, 55790)


def next_ok(code: str) -> tuple:
    return (200, {"result": {"nextcode": code}}, None)


def next_no_more() -> tuple:
    return (202, None, None)


def raw(status: int, *, payload=None, text: str | None = None) -> tuple:
    return (status, payload, text)


class FakeSteamApi:
    """httpx.MockTransport handler for GetNextMatchSharingCode and GetPlayerSummaries."""

    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.next: deque = deque()
        self.summaries: deque = deque()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if request.url.path.endswith("GetNextMatchSharingCode/v1/"):
            item = self.next.popleft() if self.next else (599, None, "unexpected NextMatchSharingCode call")
        elif request.url.path.endswith("GetPlayerSummaries/v2/"):
            item = self.summaries.popleft() if self.summaries else (599, None, "unexpected GetPlayerSummaries call")
        else:
            return httpx.Response(404)
        if isinstance(item, Exception):
            raise item
        status, payload, text = item
        if payload is not None:
            return httpx.Response(status, json=payload)
        return httpx.Response(status, text=text or "")

    def next_calls(self) -> list[httpx.Request]:
        return [r for r in self.calls if r.url.path.endswith("GetNextMatchSharingCode/v1/")]

    def key_calls(self) -> list[httpx.Request]:
        return [r for r in self.calls if r.url.path.endswith("GetPlayerSummaries/v2/")]


@pytest.fixture
def env(tmp_path, monkeypatch):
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
    db.init_db()
    steam_auth.reset_login_state()
    fake = FakeSteamApi()

    def factory(timeout: float) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(fake), timeout=timeout)

    monkeypatch.setattr(steam, "_http_client", factory)
    yield {"api": fake, "tmp": tmp_path}
    steam_auth.sign_out()
    steam.clear_credentials()


def sign_in(steamid: str = STEAMID_A) -> None:
    steam_auth.sign_in(steamid, "CowJuice", "https://avatars.steamstatic.com/abc_full.jpg")


def client() -> TestClient:
    return TestClient(app, base_url=BASE_URL)


def setup_payload(**overrides):
    body = {"api_key": API_KEY, "auth_code": AUTH_CODE, "match_token": TOKEN}
    body.update(overrides)
    return body


# --------------------------------------------------------------------------- #
# sign-in requirement + format validation
# --------------------------------------------------------------------------- #
def test_setup_requires_steam_sign_in(env):
    with client() as c:
        r = c.post("/api/steam/sync-setup", json=setup_payload())
        assert r.status_code == 400 and "Sign in through Steam" in r.json()["detail"]
        assert env["api"].calls == []
        assert config.load_credentials()["api_key"] == ""


@pytest.mark.parametrize("overrides, code, field", [
    ({"api_key": ""}, "invalid_api_key", "api_key"),
    ({"api_key": "nothex"}, "invalid_api_key", "api_key"),
    ({"api_key": "A" * 31}, "invalid_api_key", "api_key"),
    ({"api_key": "G" * 32}, "invalid_api_key", "api_key"),
    ({"auth_code": ""}, "invalid_auth_code", "auth_code"),
    ({"auth_code": "AAAA-AAAA-AAAA"}, "invalid_auth_code", "auth_code"),
    ({"auth_code": "AAAA-AAAAA-AAAAA"}, "invalid_auth_code", "auth_code"),
    ({"match_token": ""}, "invalid_share_code", "match_token"),
    ({"match_token": "not-a-share-code"}, "invalid_share_code", "match_token"),
    ({"match_token": "CSGO-abcde-fghij-klmno-pqrst-uvwx"}, "invalid_share_code", "match_token"),
])
def test_setup_rejects_invalid_formats_without_calling_steam(env, overrides, code, field):
    sign_in()
    with client() as c:
        r = c.post("/api/steam/sync-setup", json=setup_payload(**overrides))
        assert r.status_code == 422
        body = r.json()
        assert body["code"] == code and body["field"] == field and body["detail"]
        assert env["api"].calls == []
        assert config.steam_configured() is False


# --------------------------------------------------------------------------- #
# valid setup: exactly one test request before saving
# --------------------------------------------------------------------------- #
def test_setup_validates_pasted_whitespace_tests_with_one_request_and_saves(env):
    sign_in()
    spaced_key = "  " + API_KEY[:16] + " \n " + API_KEY[16:] + "  "
    spaced_auth = "  AAAA - AAAAA - AAAA \n"
    spaced_token = " \t" + TOKEN.replace("-", " - ") + " \n "
    env["api"].next.append(next_ok("n/a"))
    with client() as c:
        r = c.post("/api/steam/sync-setup", json={"api_key": spaced_key, "auth_code": spaced_auth, "match_token": spaced_token})
        assert r.status_code == 200, r.text
        # ONE request to Steam: the single-request test before saving
        assert len(env["api"].calls) == 1
        req = env["api"].next_calls()[0]
        assert str(req.url).startswith("https://api.steampowered.com/ICSGOPlayers_730/GetNextMatchSharingCode/v1/")
        assert req.url.params["key"] == API_KEY
        assert req.url.params["steamid"] == STEAMID_A  # comes from the sign-in, never typed
        assert req.url.params["steamidkey"] == AUTH_CODE
        assert req.url.params["knowncode"] == TOKEN

        body = r.json()
        st = body["steam"]
        assert st["configured"] is True and st["steamid"] == STEAMID_A
        assert st["api_key_set"] is True and st["auth_code_set"] is True
        assert st["known_share_code"] == TOKEN
        assert st["cursor"] is None  # a fresh setup starts the walk from the match token
        # secrets are never returned
        assert API_KEY not in r.text and AUTH_CODE not in r.text
        # ...and the status only exposes flags
        status = c.get("/api/status")
        assert status.json()["steam"]["api_key_set"] is True
        assert API_KEY not in status.text and AUTH_CODE not in status.text

    # stored only in the existing local credentials file
    raw_file = config.CREDENTIALS_PATH.read_text(encoding="utf-8")
    saved = config.load_credentials()
    assert saved == {
        "api_key": API_KEY, "steamid": STEAMID_A, "auth_code": AUTH_CODE,
        "known_share_code": TOKEN, "cursor": "",
    }
    assert API_KEY in raw_file and AUTH_CODE in raw_file


def test_setup_accepts_202_no_more_codes(env):
    sign_in()
    env["api"].next.append(next_no_more())
    with client() as c:
        r = c.post("/api/steam/sync-setup", json=setup_payload())
        assert r.status_code == 200 and r.json()["steam"]["configured"] is True
        assert len(env["api"].calls) == 1


# --------------------------------------------------------------------------- #
# distinct errors
# --------------------------------------------------------------------------- #
def test_setup_wrong_api_key(env):
    sign_in()
    env["api"].next.append(raw(403, text="Forbidden"))
    env["api"].summaries.append(raw(403, text="Forbidden"))  # key-only check rejects the key
    with client() as c:
        r = c.post("/api/steam/sync-setup", json=setup_payload())
        assert r.status_code == 422
        body = r.json()
        assert body["code"] == "wrong_api_key" and body["field"] == "api_key"
        assert "Web API key" in body["detail"] and "dev/apikey" in body["detail"]
        assert len(env["api"].next_calls()) == 1 and len(env["api"].key_calls()) == 1
        key_req = env["api"].key_calls()[0]
        assert key_req.url.params["key"] == API_KEY and key_req.url.params["steamids"] == STEAMID_A
        assert API_KEY not in r.text and AUTH_CODE not in r.text
        assert config.steam_configured() is False
        assert config.load_credentials()["api_key"] == ""


def test_setup_wrong_auth_code(env):
    sign_in()
    env["api"].next.append(raw(403, text="Forbidden"))
    env["api"].summaries.append(raw(200, payload={"response": {"players": []}}))  # key is fine
    with client() as c:
        r = c.post("/api/steam/sync-setup", json=setup_payload())
        assert r.status_code == 422
        body = r.json()
        assert body["code"] == "wrong_auth_code" and body["field"] == "auth_code"
        assert "Authentication code" in body["detail"] and "Access to Your Match History" in body["detail"]
        assert len(env["api"].next_calls()) == 1 and len(env["api"].key_calls()) == 1
        assert config.steam_configured() is False


@pytest.mark.parametrize("key_check", [
    raw(503, text="Service Unavailable"),
    raw(500, text="oops"),
    raw(429, text="slow down"),
    httpx.ConnectError("offline"),
])
def test_setup_403_that_cannot_be_attributed_is_reported_honestly(env, key_check):
    sign_in()
    env["api"].next.append(raw(403, text="Forbidden"))
    env["api"].summaries.append(key_check)
    with client() as c:
        r = c.post("/api/steam/sync-setup", json=setup_payload())
        assert r.status_code == 502
        body = r.json()
        assert body["code"] == "steam_unavailable"
        assert "field" not in body  # does not guess which code is wrong
        assert "not clear which code is wrong" in body["detail"]
        assert config.steam_configured() is False


def test_setup_wrong_share_code(env):
    sign_in()
    env["api"].next.append(raw(412, text="Precondition Failed"))
    with client() as c:
        r = c.post("/api/steam/sync-setup", json=setup_payload())
        assert r.status_code == 422
        body = r.json()
        assert body["code"] == "wrong_share_code" and body["field"] == "match_token"
        assert "match token" in body["detail"].lower()
        assert len(env["api"].calls) == 1
        assert config.steam_configured() is False


@pytest.mark.parametrize("next_response", [
    httpx.ConnectError("no route"),
    httpx.ReadTimeout("too slow"),
    raw(500, text="Internal Server Error"),
    raw(503, text="Service Unavailable"),
    raw(429, text="Too Many Requests"),
    raw(200, text="<html>not json</html>"),
    raw(200, payload=["unexpected", "list"]),
    raw(401, text="Unauthorized"),
])
def test_setup_steam_unavailable(env, next_response):
    sign_in()
    env["api"].next.append(next_response)
    with client() as c:
        r = c.post("/api/steam/sync-setup", json=setup_payload())
        assert r.status_code == 502
        body = r.json()
        assert body["code"] == "steam_unavailable" and "field" not in body
        assert "unavailable" in body["detail"].lower() or "unexpected" in body["detail"].lower() or "rate limiting" in body["detail"].lower()
        assert len(env["api"].calls) == 1
        assert config.steam_configured() is False


# --------------------------------------------------------------------------- #
# saved values, replacing a single code, removing codes
# --------------------------------------------------------------------------- #
def test_blank_fields_reuse_saved_values_for_the_same_account_only(env):
    sign_in()
    env["api"].next.append(next_ok("n/a"))
    with client() as c:
        assert c.post("/api/steam/sync-setup", json=setup_payload()).status_code == 200
        steam.save_sync_setup  # saved; now replace only the match token
        config.save_credentials({"cursor": TOKEN})
        env["api"].calls.clear()
        env["api"].next.append(next_ok("n/a"))
        r = c.post("/api/steam/sync-setup", json={"match_token": TOKEN2})
        assert r.status_code == 200, r.text
        req = env["api"].next_calls()[0]
        assert req.url.params["key"] == API_KEY and req.url.params["steamidkey"] == AUTH_CODE
        assert req.url.params["knowncode"] == TOKEN2
        st = r.json()["steam"]
        assert st["known_share_code"] == TOKEN2 and st["cursor"] is None
        assert config.load_credentials()["cursor"] == ""

        # nothing saved yet for a fresh account: blank fields are validation errors, no request
        steam.clear_credentials()
        env["api"].calls.clear()
        for field, code in (("api_key", "invalid_api_key"), ("auth_code", "invalid_auth_code"), ("match_token", "invalid_share_code")):
            r = c.post("/api/steam/sync-setup", json=setup_payload(**{field: ""}))
            assert r.status_code == 422 and r.json()["field"] == field and r.json()["code"] == code
        assert env["api"].calls == []


def test_saved_values_of_another_account_are_never_reused(env):
    sign_in(STEAMID_A)
    # leftover credentials that belong to another account
    config.save_credentials({"api_key": API_KEY, "steamid": STEAMID_B, "auth_code": AUTH_CODE, "known_share_code": TOKEN, "cursor": TOKEN})
    with client() as c:
        r = c.post("/api/steam/sync-setup", json={})
        assert r.status_code == 422 and r.json()["field"] == "api_key"
        assert env["api"].calls == []


def test_remove_codes_clears_everything_and_is_protected_from_cross_site_calls(env):
    sign_in()
    env["api"].next.append(next_ok("n/a"))
    with client() as c:
        assert c.post("/api/steam/sync-setup", json=setup_payload()).status_code == 200
        config.save_credentials({"cursor": TOKEN2})
        assert c.delete("/api/steam/credentials", headers={"Origin": "https://evil.example"}).status_code == 403
        assert config.steam_configured() is True

        r = c.delete("/api/steam/credentials")
        assert r.status_code == 200
        st = r.json()["steam"]
        assert st["configured"] is False and st["api_key_set"] is False and st["auth_code_set"] is False
        assert st["steamid"] is None and st["known_share_code"] is None and st["cursor"] is None
        assert st["error"] is None and st["error_code"] is None and st["error_field"] is None
        assert API_KEY not in r.text and AUTH_CODE not in r.text
        assert config.load_credentials() == {"api_key": "", "steamid": "", "auth_code": "", "known_share_code": "", "cursor": ""}
        # the signed-in identity stays; only the codes are gone
        assert c.get("/api/status").json()["user"]["signed_in"] is True
        # sync needs a new setup
        r = c.post("/api/steam/sync", json={})
        assert r.status_code == 400 and "credentials are incomplete" in r.json()["detail"]


# --------------------------------------------------------------------------- #
# sync later: failures point at the right field, matches are kept, no retry loop
# --------------------------------------------------------------------------- #
def save_valid(env) -> None:
    env["api"].next.append(next_ok("n/a"))
    with client() as c:
        r = c.post("/api/steam/sync-setup", json=setup_payload())
        assert r.status_code == 200, r.text
    env["api"].calls.clear()


def test_sync_failure_marks_the_field_keeps_matches_and_stops(env):
    sign_in()
    save_valid(env)
    m1 = 7700123456789012001
    db.insert_match(str(m1), share_code=TOKEN, source="steam")
    env["api"].next.append(raw(412, text="Precondition Failed"))
    with client() as c:
        r = c.post("/api/steam/sync", json={})
        assert r.status_code == 502
        assert "match token" in r.json()["detail"].lower()
        assert len(env["api"].next_calls()) == 1  # one attempt, no retry loop
        st = c.get("/api/status").json()["steam"]
        assert st["error_code"] == "wrong_share_code" and st["error_field"] == "match_token"
        assert st["error"] and "match token" in st["error"].lower()
        # matches already found are kept
        assert [m["id"] for m in c.get("/api/matches").json()["matches"]] == [str(m1)]

        # user comes back to the codes step and replaces the match token; the badge clears
        env["api"].calls.clear()
        env["api"].next.append(next_ok("n/a"))
        r = c.post("/api/steam/sync-setup", json={"match_token": TOKEN2})
        assert r.status_code == 200
        st = r.json()["steam"]
        assert st["error"] is None and st["error_code"] is None and st["error_field"] is None
        assert st["known_share_code"] == TOKEN2


def test_sync_403_points_at_api_key_or_auth_code(env):
    sign_in()
    save_valid(env)
    env["api"].next.append(raw(403, text="Forbidden"))
    env["api"].summaries.append(raw(403, text="Forbidden"))
    with client() as c:
        assert c.post("/api/steam/sync", json={}).status_code == 502
        st = c.get("/api/status").json()["steam"]
        assert st["error_code"] == "wrong_api_key" and st["error_field"] == "api_key"

    sign_in(STEAMID_A)
    save_valid(env)
    env["api"].next.append(raw(403, text="Forbidden"))
    env["api"].summaries.append(raw(200, payload={"response": {"players": []}}))
    with client() as c:
        assert c.post("/api/steam/sync", json={}).status_code == 502
        st = c.get("/api/status").json()["steam"]
        assert st["error_code"] == "wrong_auth_code" and st["error_field"] == "auth_code"


def test_sync_unavailable_is_reported_without_guessing_a_field(env):
    sign_in()
    save_valid(env)
    env["api"].next.append(httpx.ConnectError("offline"))
    with client() as c:
        assert c.post("/api/steam/sync", json={}).status_code == 502
        st = c.get("/api/status").json()["steam"]
        assert st["error_code"] == "steam_unavailable" and st["error_field"] is None
        assert "unavailable" in st["error"].lower()


def test_sync_walk_adds_matches_once_and_uses_the_cursor(env):
    sign_in()
    save_valid(env)
    env["api"].next.extend([next_ok(TOKEN2), next_ok(TOKEN3), next_no_more()])
    with client() as c:
        r = c.post("/api/steam/sync", json={})
        assert r.status_code == 200, r.text
        body = r.json()
        # the known token itself is added on the first sync, then the newer codes
        ids = [m["id"] for m in body["matches"]]
        assert ids == ["7700123456789012001", "7700123456789012002", "7700123456789012003"]
        assert {m["source"] for m in body["matches"]} == {"steam"}
        known = [req.url.params["knowncode"] for req in env["api"].next_calls()]
        assert known == [TOKEN, TOKEN2, TOKEN3]
        assert config.load_credentials()["cursor"] == TOKEN3
        assert len(env["api"].next_calls()) == 3  # 200, 200, 202: stops there

        # second sync starts from the saved cursor and does not duplicate the matches
        env["api"].calls.clear()
        env["api"].next.append(next_no_more())
        r = c.post("/api/steam/sync", json={})
        assert r.status_code == 200 and r.json()["added"] == 0
        assert [req.url.params["knowncode"] for req in env["api"].next_calls()] == [TOKEN3]
        assert len(c.get("/api/matches").json()["matches"]) == 3


def test_matches_found_by_recent_and_sync_routes_are_not_duplicated(env):
    sign_in()
    # a match added by the recent-matches route (same match id + share code TOKEN)
    db.insert_match("7700123456789012001", share_code=TOKEN, source="steam", map="de_mirage")
    save_valid(env)
    env["api"].next.extend([next_ok(TOKEN2), next_ok(TOKEN3), next_no_more()])
    with client() as c:
        r = c.post("/api/steam/sync", json={})
        assert r.status_code == 200, r.text
        body = r.json()
        # the match token was already imported by the recent-matches route: only the newer matches are added
        assert body["added"] == 2
        assert [m["id"] for m in body["matches"]] == ["7700123456789012002", "7700123456789012003"]
        all_matches = c.get("/api/matches").json()["matches"]
        assert sorted(m["id"] for m in all_matches) == [
            "7700123456789012001", "7700123456789012002", "7700123456789012003",
        ]
