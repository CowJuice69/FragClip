"""Recent matches without API keys: fake boiler executable + mocked Game Coordinator payloads."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fragclip import config, db
from fragclip.main import app
from fragclip.services import demo_io, jobs, recent_matches, steam, steam_auth, tools, valve_gc
from fragclip.sharecode import decode_share_code, encode_share_code

BASE_URL = "http://127.0.0.1:8765"
STEAMID_A = "76561198000000001"
STEAMID_B = "76561198000000003"
ACCOUNT_A = int(STEAMID_A) - 76561197960265728
ACCOUNT_B = int(STEAMID_B) - 76561197960265728
REPLAY = "http://replay273.valve.net/730/003668537425296097309_2104686856.dem.bz2"


# --------------------------------------------------------------------------- #
# protobuf builders (CMsgGCCStrike15_v2_MatchList)
# --------------------------------------------------------------------------- #
def _varint(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _fv(num: int, value: int) -> bytes:
    return _varint((num << 3) | 0) + _varint(value)


def _fb(num: int, payload: bytes) -> bytes:
    return _varint((num << 3) | 2) + _varint(len(payload)) + payload


def _roundstats(reservation_id: int, map_or_url: str, round_no: int | None = None) -> bytes:
    body = _fv(1, reservation_id) + _fb(3, map_or_url.encode())
    if round_no is not None:
        body += _fv(4, round_no)
    return body


def _watch(tv_port: int, game_map: str | None = None, reservation_id: int | None = None) -> bytes:
    body = _fv(2, tv_port)
    if game_map is not None:
        body += _fb(10, game_map.encode())
    if reservation_id is not None:
        body += _fv(13, reservation_id)
    return body


def _match_info(match_id: int, matchtime: int, *, watch: bytes | None = None, legacy: bytes | None = None,
                stats_all: tuple[bytes, ...] = ()) -> bytes:
    body = _fv(1, match_id) + _fv(2, matchtime)
    if watch is not None:
        body += _fb(3, watch)
    if legacy is not None:
        body += _fb(4, legacy)
    for stats in stats_all:
        body += _fb(5, stats)
    return body


def _match_list(account_id: int | None, *matches: bytes) -> bytes:
    body = _fv(1, 1)  # msgrequestid
    if account_id is not None:
        body += _fv(2, account_id)
    body += _fv(3, 1796106830)  # servertime
    for match in matches:
        body += _fb(4, match)
    return body


def _match(match_id: int, matchtime: int, tv_port: int, reservation_id: int, map_key: str, url: str | None) -> bytes:
    stats = _roundstats(reservation_id, url or "", round_no=1)
    return _match_info(match_id, matchtime, watch=_watch(tv_port, map_key), stats_all=(stats,))


# --------------------------------------------------------------------------- #
# fake boiler-writter executable
# --------------------------------------------------------------------------- #
FAKE_BOILER = r"""@echo off
setlocal
set "OUT=%~1"
set "HERE=%~dp0"
if exist "%HERE%args.txt" del "%HERE%args.txt"
:loop
if "%~1"=="" goto done
echo %~1>>"%HERE%args.txt"
shift
goto loop
:done
if exist "%HERE%payload.bin" copy /b "%HERE%payload.bin" "%OUT%" >nul
set CODE=0
if exist "%HERE%exit.txt" set /p CODE=<"%HERE%exit.txt"
if exist "%HERE%boiler_output.txt" type "%HERE%boiler_output.txt"
exit /b %CODE%
"""


class FakeBoiler:
    def __init__(self, root: Path) -> None:
        self.dir = root / "tools" / "boiler-writter"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.exe = self.dir / "boiler-writter.cmd"
        self.exe.write_text(FAKE_BOILER, encoding="ascii")
        (self.dir / "steam_api64.dll").write_bytes(b"fake")
        self.set(0, b"")

    def set(self, code: int, payload: bytes | None = b"", output: str = "") -> None:
        (self.dir / "exit.txt").write_text(str(code), encoding="ascii")
        payload_file = self.dir / "payload.bin"
        if payload is None:
            payload_file.unlink(missing_ok=True)
        else:
            payload_file.write_bytes(payload)
        out_file = self.dir / "boiler_output.txt"
        if output:
            out_file.write_text(output, encoding="ascii")
        else:
            out_file.unlink(missing_ok=True)

    def args(self) -> list[str]:
        file = self.dir / "args.txt"
        return file.read_text(encoding="ascii").splitlines() if file.exists() else []


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "config")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "data" / "app.db")
    monkeypatch.setattr(config, "STATE_PATH", tmp_path / "data" / "state.json")
    monkeypatch.setattr(config, "DEMOS_DIR", tmp_path / "data" / "demos")
    monkeypatch.setattr(config, "CLIPS_DIR", tmp_path / "data" / "clips")
    monkeypatch.setattr(config, "WORK_DIR", tmp_path / "data" / "work")
    monkeypatch.setattr(config, "TOOLS_DIR", tmp_path / "data" / "tools")
    monkeypatch.setattr(config, "CREDENTIALS_PATH", tmp_path / "config" / "credentials.local.json")
    monkeypatch.setattr(config, "SETTINGS_PATH", tmp_path / "config" / "settings.local.json")
    monkeypatch.setattr(config, "HOST", "127.0.0.1")
    monkeypatch.setattr(config, "PORT", 8765)
    monkeypatch.setattr(steam, "refresh_profile", lambda: None)
    monkeypatch.setattr(tools, "gpu_name", lambda: "Test GPU")
    monkeypatch.setattr(tools, "steam_running", lambda: True)
    monkeypatch.setattr(tools, "cs2_running", lambda: False)
    config.ensure_dirs()
    db.init_db()
    steam_auth.reset_login_state()
    boiler = FakeBoiler(tmp_path)
    monkeypatch.setattr(tools, "find_boiler", lambda: boiler.exe)
    yield {"boiler": boiler, "tmp": tmp_path}
    steam_auth.sign_out()
    steam.clear_credentials()


def sign_in(steamid: str = STEAMID_A, name: str | None = "CowJuice") -> None:
    steam_auth.sign_in(steamid, name, "https://avatars.steamstatic.com/abc_full.jpg")


def api():  # pragma: no cover - tiny helper
    return TestClient(app, base_url=BASE_URL)


# --------------------------------------------------------------------------- #
# parsing and URL validation
# --------------------------------------------------------------------------- #
def test_parse_match_list_reads_metadata_and_derives_share_code():
    match_id, reservation_id, tv_port = 7700123456789012345, 7700999999999999999, 55788
    msg = _match_list(ACCOUNT_A, _match(match_id, 1796106830, tv_port, reservation_id, "de_mirage", REPLAY))
    parsed = valve_gc.parse_match_list(msg)
    assert parsed["accountid"] == ACCOUNT_A
    (m,) = parsed["matches"]
    assert m["matchid"] == match_id
    assert m["matchtime"] == 1796106830
    assert m["map"] == "de_mirage"
    assert m["tv_port"] == tv_port
    assert m["reservation_id"] == reservation_id
    assert m["url"] == REPLAY
    assert m["share_code"] == encode_share_code(match_id, reservation_id, tv_port)
    decoded = decode_share_code(m["share_code"])
    assert (decoded.match_id, decoded.reservation_id, decoded.tv_port) == (match_id, reservation_id, tv_port)


def test_parse_match_list_uses_last_roundstats_for_reservation_and_legacy_fallback():
    match_id = 7700123456789012346
    stats = [_roundstats(111, "http://replay1.valve.net/730/a.dem.bz2"), _roundstats(222, "http://replay2.valve.net/730/b.dem.bz2")]
    info = _match_info(match_id, 1796000000, watch=_watch(4444, "de_nuke"), stats_all=tuple(stats))
    legacy_only = _match_info(7700123456789012347, 1796000100, watch=_watch(5555, None, reservation_id=333),
                              legacy=_roundstats(999, "http://replay3.valve.net/730/c.dem.bz2"))
    no_watch = _match_info(7700123456789012348, 1796000200, stats_all=(_roundstats(777, "http://replay4.valve.net/730/d.dem.bz2"),))
    parsed = valve_gc.parse_match_list(_match_list(None, info, legacy_only, no_watch))
    assert parsed["accountid"] is None
    first, second, third = parsed["matches"]
    assert first["reservation_id"] == 222 and first["url"].endswith("b.dem.bz2") and first["tv_port"] == 4444
    assert first["share_code"] == encode_share_code(match_id, 222, 4444)
    assert second["url"].endswith("c.dem.bz2") and second["reservation_id"] == 999 and second["tv_port"] == 5555
    assert second["share_code"] == encode_share_code(7700123456789012347, 999, 5555)
    # without watchablematchinfo there is no tv port: no share code can be derived
    assert third["tv_port"] is None and third["share_code"] is None and third["url"].endswith("d.dem.bz2")


def test_parse_match_list_ignores_non_map_game_map_values():
    info = _match_info(7700123456789012349, 1796000000, watch=_watch(4444, "http://evil.example/x.dem"), stats_all=())
    m = valve_gc.parse_match_list(_match_list(ACCOUNT_A, info))["matches"][0]
    assert m["map"] is None and m["share_code"] is None


@pytest.mark.parametrize("url", [
    "http://replay273.valve.net/730/003668537425296097309_2104686856.dem.bz2",
    "https://replay1.valve.net/730/x.dem.bz2",
    "http://replay.valve.net/730/x.dem.gz",
    "https://replay12.valve.net:443/730/x.dem.zst",
])
def test_valve_replay_urls_are_accepted(url):
    assert valve_gc.is_valve_replay_url(url) is True


@pytest.mark.parametrize("url", [
    None, "", 123,
    "ftp://replay1.valve.net/730/x.dem.bz2",
    "file:///C:/x.dem",
    "javascript:alert(1)",
    "http://evil.example/730/x.dem.bz2",
    "http://replay1.valve.net.evil.example/730/x.dem.bz2",
    "http://replay1.valve.net@evil.example/730/x.dem.bz2",
    "http://user:pass@replay1.valve.net/730/x.dem.bz2",
    "http://replay1.valve.net\\@evil.example/730/x.dem.bz2",
    "http://replayX.valve.net/730/x.dem.bz2",
    "http://replay1.valve.net:notaport/730/x.dem.bz2",
    "http://replay1.valve.net/730/x.dem.bz2 ",
    "//replay1.valve.net/730/x.dem.bz2",
    "http://replay1.valve.net/" + "a" * 600,
])
def test_non_valve_or_malformed_demo_urls_are_rejected(url):
    assert valve_gc.is_valve_replay_url(url) is False


# --------------------------------------------------------------------------- #
# recent matches endpoint
# --------------------------------------------------------------------------- #
def test_recent_matches_adds_metadata_without_downloading(env):
    sign_in()
    pre_id = 7700123456789012391
    db.insert_match(str(pre_id), share_code=None, source="manual")  # already in the list, without metadata
    m_new = _match(7700123456789012401, 1796106830, 55788, 7700999999999999991, "de_mirage", REPLAY)
    m_pre = _match(pre_id, 1796106000, 55789, 7700999999999999992, "de_inferno", "https://replay7.valve.net/730/pre.dem.bz2")
    m_bad_url = _match(7700123456789012403, 1796105000, 55790, 7700999999999999993, "de_nuke", "http://evil.example/730/evil.dem.bz2")
    env["boiler"].set(0, _match_list(ACCOUNT_A, m_new, m_pre, m_bad_url))

    with api() as c:
        r = c.post("/api/steam/recent-matches", json={})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["added"] == 2 and body["already_known"] == 1 and body["expired"] == 1 and body["total"] == 3
        added_ids = [m["id"] for m in body["matches"]]
        assert added_ids == ["7700123456789012401", "7700123456789012403"]
        assert all(m["has_demo"] is False and m["source"] == "steam" for m in body["matches"])

        # boiler-writter was started with ONLY the output path (recent user games mode)
        assert len(env["boiler"].args()) == 1 and env["boiler"].args()[0].endswith("recent.info")
        # no demo file was downloaded and no job was queued
        assert c.get("/api/jobs").json()["jobs"] == []
        assert list(config.DEMOS_DIR.glob("*.dem")) == []

        # new match: metadata stored, share code derived from match id + reservation id + tv port
        row = db.get_match("7700123456789012401")
        assert row["map"] == "de_mirage" and row["played_at"] == "2026-12-01T06:33:50Z"
        assert row["demo_url"] == REPLAY
        assert row["share_code"] == encode_share_code(7700123456789012401, 7700999999999999991, 55788)
        assert row["error"] is None and row["demo_path"] is None
        # match with a demo URL outside Valve replay hosts keeps the share code but drops the URL
        bad = db.get_match("7700123456789012403")
        assert bad["demo_url"] is None and bad["share_code"] and bad["error"] is None
        # existing match is kept (deduplicated) and only missing metadata was filled in
        pre = db.get_match(str(pre_id))
        assert pre["source"] == "manual"
        assert pre["share_code"] == encode_share_code(pre_id, 7700999999999999992, 55789)
        assert pre["demo_url"] == "https://replay7.valve.net/730/pre.dem.bz2"
        assert len(db.list_match_rows()) == 3
        # the status offers the oldest share code (by date) for the optional full-history sync
        status = c.get("/api/status").json()
        oldest = encode_share_code(7700123456789012403, 7700999999999999993, 55790)
        assert status["steam"]["suggested_share_code"] == oldest

        # second click: everything is already known, nothing is duplicated
        r2 = c.post("/api/steam/recent-matches", json={})
        body2 = r2.json()
        assert body2["added"] == 0 and body2["already_known"] == 3 and body2["matches"] == []
        assert len(db.list_match_rows()) == 3


def test_recent_matches_oldest_share_code_prefill(env):
    sign_in()
    m1 = _match(7700123456789012501, 1796106830, 55788, 7700999999999999901, "de_mirage", REPLAY)   # newest
    m2 = _match(7700123456789012502, 1796100000, 55789, 7700999999999999902, "de_inferno", REPLAY)  # oldest with code
    m3 = _match_info(7700123456789012503, 1796109000, watch=_watch(55790, "de_nuke"), stats_all=())  # newest, no share code
    env["boiler"].set(0, _match_list(ACCOUNT_A, m1, m2, m3))
    with api() as c:
        assert c.get("/api/status").json()["steam"]["suggested_share_code"] is None
        assert c.post("/api/steam/recent-matches", json={}).status_code == 200
        assert c.get("/api/status").json()["steam"]["suggested_share_code"] == encode_share_code(7700123456789012502, 7700999999999999902, 55789)
        # sign out hides the suggestion; the same account signing in again still gets it
        c.post("/api/steam/logout")
        assert c.get("/api/status").json()["steam"]["suggested_share_code"] is None
        sign_in(STEAMID_A)
        expected = encode_share_code(7700123456789012502, 7700999999999999902, 55789)
        assert c.get("/api/status").json()["steam"]["suggested_share_code"] == expected
        # another account never sees it, and switching accounts drops the old account's record
        sign_in(STEAMID_B)
        assert c.get("/api/status").json()["steam"]["suggested_share_code"] is None
        sign_in(STEAMID_A)
        assert c.get("/api/status").json()["steam"]["suggested_share_code"] is None


def test_recent_matches_works_when_account_id_is_missing_from_response(env):
    sign_in()
    env["boiler"].set(0, _match_list(None, _match(7700123456789012601, 1796106000, 55788, 7700999999999999601, "de_mirage", REPLAY)))
    with api() as c:
        r = c.post("/api/steam/recent-matches", json={})
        assert r.status_code == 200 and r.json()["added"] == 1


def test_recent_matches_refuses_another_account_from_the_steam_client(env):
    sign_in(STEAMID_A)
    env["boiler"].set(0, _match_list(ACCOUNT_B, _match(7700123456789012701, 1796106000, 55788, 7700999999999999701, "de_mirage", REPLAY)))
    with api() as c:
        r = c.post("/api/steam/recent-matches", json={})
        assert r.status_code == 409
        body = r.json()
        assert body["code"] == "account_mismatch"
        assert body["steam_client_steamid"] == STEAMID_B
        assert STEAMID_B in body["detail"] and "different account" in body["detail"]
        # the other account's matches were not added and the signed-in user is unchanged
        assert db.list_match_rows() == []
        user = c.get("/api/status").json()["user"]
        assert user["steamid"] == STEAMID_A and user["signed_in"] is True
        assert c.get("/api/status").json()["steam"]["suggested_share_code"] is None


def test_recent_matches_requires_sign_in(env):
    env["boiler"].set(0, _match_list(ACCOUNT_A, _match(7700123456789012801, 1796106000, 55788, 7700999999999999801, "de_mirage", REPLAY)))
    with api() as c:
        r = c.post("/api/steam/recent-matches", json={})
        assert r.status_code == 400 and r.json()["code"] == "not_signed_in"
        assert env["boiler"].args() == []  # boiler-writter was never started


def test_recent_matches_steam_closed(env, monkeypatch):
    sign_in()
    monkeypatch.setattr(tools, "steam_running", lambda: False)
    with api() as c:
        r = c.post("/api/steam/recent-matches", json={})
        assert r.status_code == 422
        body = r.json()
        assert body["code"] == "steam_closed" and "Steam must be running" in body["detail"]
        assert env["boiler"].args() == []


def test_recent_matches_cs2_open(env, monkeypatch):
    sign_in()
    monkeypatch.setattr(tools, "cs2_running", lambda: True)
    with api() as c:
        r = c.post("/api/steam/recent-matches", json={})
        assert r.status_code == 422
        body = r.json()
        assert body["code"] == "cs2_open" and "Close Counter-Strike 2" in body["detail"]
        assert env["boiler"].args() == []


# --------------------------------------------------------------------------- #
# every boiler-writter failure
# --------------------------------------------------------------------------- #
BOILER_CASES = [
    (2, "boiler_error", 422),
    (3, "gc_unreachable", 422),
    (4, "cs2_open", 422),
    (5, "steam_restart", 422),
    (6, "steam_closed", 422),
    (7, "steam_offline", 422),
    (8, "no_recent_matches", 404),
    (9, "boiler_error", 422),
    (42, "boiler_error", 422),
]


@pytest.mark.parametrize("code, err_code, status", BOILER_CASES)
def test_each_boiler_exit_code_maps_to_a_clear_error(env, code, err_code, status):
    sign_in()
    env["boiler"].set(code, None, output="some boiler detail")
    with api() as c:
        r = c.post("/api/steam/recent-matches", json={})
        assert r.status_code == status
        body = r.json()
        assert body["code"] == err_code and body["detail"]
        if code == 8:
            assert "No recent" in body["detail"]
        if code == 6:
            assert "Steam must be running" in body["detail"]
        if code == 4:
            assert "Close Counter-Strike 2" in body["detail"]
        if code == 42:
            assert "42" in body["detail"] and "some boiler detail" in body["detail"]
        assert db.list_match_rows() == []


def test_boiler_empty_file_is_reported(env):
    sign_in()
    env["boiler"].set(0, b"")
    with api() as c:
        r = c.post("/api/steam/recent-matches", json={})
        assert r.status_code == 422 and r.json()["code"] == "empty"


def test_boiler_exit_zero_without_file_is_reported(env):
    sign_in()
    env["boiler"].set(0, None)
    with api() as c:
        r = c.post("/api/steam/recent-matches", json={})
        assert r.status_code == 422 and r.json()["code"] == "empty"


def test_boiler_garbage_payload_is_reported(env):
    sign_in()
    env["boiler"].set(0, b"\xff\xff\xff\xff\xff")
    with api() as c:
        r = c.post("/api/steam/recent-matches", json={})
        assert r.status_code == 502 and r.json()["code"] == "invalid_response"


def test_boiler_payload_without_matches_is_no_recent_matches(env):
    sign_in()
    env["boiler"].set(0, _match_list(ACCOUNT_A))
    with api() as c:
        r = c.post("/api/steam/recent-matches", json={})
        assert r.status_code == 404 and r.json()["code"] == "no_recent_matches"


def test_boiler_executable_failure_is_reported(env, monkeypatch):
    sign_in()
    missing = env["tmp"] / "does-not-exist" / "boiler-writter.exe"
    monkeypatch.setattr(tools, "find_boiler", lambda: missing)
    with api() as c:
        r = c.post("/api/steam/recent-matches", json={})
        assert r.status_code == 422 and r.json()["code"] == "boiler_error"


# --------------------------------------------------------------------------- #
# download later + expired demo errors
# --------------------------------------------------------------------------- #
def test_download_demo_after_recent_matches_uses_stored_url_and_reports_expired(env, monkeypatch):
    sign_in()
    match_id = 7700123456789012901
    env["boiler"].set(0, _match_list(ACCOUNT_A, _match(match_id, 1796106830, 55788, 7700999999999999901, "de_mirage", REPLAY)))
    with api() as c:
        assert c.post("/api/steam/recent-matches", json={}).status_code == 200

        submitted = []
        monkeypatch.setattr(jobs.manager, "submit", lambda *a, **k: submitted.append((a, k)) or {"id": 5, "status": "queued"})
        r = c.post(f"/api/matches/{match_id}/download", json={})
        assert r.status_code == 200 and r.json()["job"]["id"] == 5
        assert submitted and submitted[0][1]["payload"] == {}  # automatic download: stored demo_url
        row = db.get_match(str(match_id))
        assert row["demo_url"] == REPLAY and row["share_code"]

        # when Valve answers 410/404 for the stored link, the match is marked expired with a clear message
        seen = []

        def expired(url, dest, progress_cb=None):
            seen.append(url)
            raise demo_io.DemoExpiredError("The demo link has expired (Valve keeps demos for about 1 month).")

        monkeypatch.setattr(demo_io, "download_demo", expired)
        ctx = type("Ctx", (), {"update": lambda self, *a, **k: None})()
        with pytest.raises(RuntimeError, match="expired"):
            jobs.handle_download({"match_id": str(match_id), "payload_json": json.dumps({})}, ctx)
        assert seen == [REPLAY]
        row = db.get_match(str(match_id))
        assert row["error"] == "expired" and row["demo_error"]
        assert c.get(f"/api/matches/{match_id}").json()["status"] == "expired"


# --------------------------------------------------------------------------- #
# account changes and sign out
# --------------------------------------------------------------------------- #
def test_account_change_drops_codes_cursor_and_recent_record(env):
    sign_in(STEAMID_A)
    env["boiler"].set(0, _match_list(ACCOUNT_A, _match(7700123456789012951, 1796106830, 55788, 7700999999999999951, "de_mirage", REPLAY)))
    code = encode_share_code(7700123456789012951, 7700999999999999951, 55788)
    with api() as c:
        assert c.post("/api/steam/recent-matches", json={}).status_code == 200
        steam.save_sync_setup(STEAMID_A, "A" * 32, "AAAA-AAAAA-AAAA", code)
        config.save_credentials({"cursor": code})
        status = c.get("/api/status").json()["steam"]
        assert status["configured"] is True and status["suggested_share_code"] == code

        # the Steam client now reports another account: nothing from A is reused by B
        sign_in(STEAMID_B)
        status = c.get("/api/status").json()["steam"]
        assert status["configured"] is False
        assert status["steamid"] is None and status["auth_code_set"] is False and status["api_key_set"] is False
        assert status["cursor"] is None and status["suggested_share_code"] is None
        creds = config.load_credentials()
        assert creds == {"api_key": "", "steamid": "", "auth_code": "", "known_share_code": "", "cursor": ""}
        # a sync error from the old account is not shown for the new one
        assert status["error"] is None and status["error_code"] is None and status["error_field"] is None
        # B trying to sync cannot use A's codes (not configured at all)
        assert c.post("/api/steam/sync", json={}).status_code == 400


def test_sign_out_keeps_matches_and_clears_identity(env):
    sign_in()
    env["boiler"].set(0, _match_list(ACCOUNT_A, _match(7700123456789012961, 1796106830, 55788, 7700999999999999961, "de_mirage", REPLAY)))
    with api() as c:
        assert c.post("/api/steam/recent-matches", json={}).status_code == 200
        r = c.post("/api/steam/logout")
        assert r.json()["user"] == {"steamid": None, "name": None, "avatar": None, "signed_in": False}
        ids = [m["id"] for m in c.get("/api/matches").json()["matches"]]
        assert ids == ["7700123456789012961"]


def test_legacy_recent_helper_removed_in_favour_of_reusable_fetch():
    assert not hasattr(valve_gc, "recent_matches_from_gc")
    assert callable(valve_gc.fetch_recent_match_list) and callable(recent_matches.find_recent_matches)


def test_account_id_conversions():
    assert recent_matches.account_id_to_steamid64(ACCOUNT_A) == STEAMID_A
    assert recent_matches.steamid64_to_account_id(STEAMID_A) == ACCOUNT_A
    assert recent_matches.steamid64_to_account_id("not-a-steamid") is None
    assert recent_matches.steamid64_to_account_id("123") is None
