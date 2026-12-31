"""Updater tests: version ordering, release selection, checks, checksums, archive safety,
install blockers, cancel, API protection. Only temp folders and a fake local release server."""
from __future__ import annotations

import io
import json
import os
import stat
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fragclip import config, db
from fragclip.main import app as fastapi_app
from fragclip.services import jobs, tools, updater
from update_fakes import FakeGitHub, build_release_zip, build_zip, make_release

REPO = Path(__file__).resolve().parents[1]
REAL_START_AUTO_CHECK = updater.start_auto_check
REAL_BUSY_REASON = updater.busy_reason


@pytest.fixture(autouse=True)
def _isolate_shared_settings_and_jobs():
    """Updater tests change settings and queue jobs; leave the shared test DB/settings as found."""
    settings_before = config.SETTINGS_PATH.read_bytes() if config.SETTINGS_PATH.is_file() else None
    db.init_db()
    max_job = max((int(row["id"]) for row in db.list_jobs(1000)), default=0)
    try:
        yield
    finally:
        if settings_before is None:
            config.SETTINGS_PATH.unlink(missing_ok=True)
        else:
            config.SETTINGS_PATH.write_bytes(settings_before)
        conn = db.connect()
        try:
            conn.execute("DELETE FROM jobs WHERE id > ?", (max_job,))
            conn.commit()
        finally:
            conn.close()
BASE_URL = "http://127.0.0.1:8765"
MANIFEST_ENTRIES = ["FragClip.exe", "README.txt", "_internal", "update-manifest.json"]


# --------------------------------------------------------------------------- #
# fixtures / helpers
# --------------------------------------------------------------------------- #
@pytest.fixture
def fake_github(monkeypatch, tmp_path):
    """Fake GitHub API + asset host on 127.0.0.1, isolated updater cache."""
    server = FakeGitHub()
    # The fake releases below are 0.3.0 / 0.3.1; pretend this build is 0.2.0 so they are newer
    # than the running version (the real config.VERSION is exercised by test_version and the
    # packaged-build tests).
    monkeypatch.setattr(config, "VERSION", "0.2.0")
    monkeypatch.setattr(updater, "RELEASES_API_URL", server.url("/releases"))
    monkeypatch.setattr(updater, "TRUSTED_HOSTS", frozenset({"127.0.0.1"}))
    monkeypatch.setattr(updater, "ALLOWED_SCHEMES", frozenset({"http"}))
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "config")
    server.set_json("/releases", [])
    server.path = "/releases"
    try:
        yield server
    finally:
        server.close()


@pytest.fixture
def packaged(fake_github, monkeypatch, tmp_path):
    """A fake packaged install: portable app folder + fake helper launcher + fake exit."""
    server = fake_github
    apps = tmp_path / "apps"
    app = apps / "Frag Clip" / "FragClip"
    app.mkdir(parents=True)
    (app / "FragClip.exe").write_bytes(b"MZ" + b"old-exe" * 400)
    (app / "_internal").mkdir()
    (app / "_internal" / "old.dll").write_bytes(b"old-library")
    (app / "README.txt").write_bytes(b"old readme")
    (app / "data" / "clips").mkdir(parents=True)
    (app / "data" / "clips" / "c_1.mp4").write_bytes(b"user-clip")
    (app / "config").mkdir()
    (app / "config" / "settings.local.json").write_bytes(b'{"top_n": 4}')
    monkeypatch.setattr(updater, "is_packaged_build", lambda: True)
    monkeypatch.setattr(updater, "app_dir", lambda: app)
    monkeypatch.setattr(updater, "busy_reason", lambda: None)
    launched: list[dict] = []
    exits: list[float] = []

    def fake_launch(root: Path, job: dict) -> int:
        launched.append({"root": root, "job": job})
        return 43210

    monkeypatch.setattr(updater, "launch_helper", fake_launch)
    monkeypatch.setattr(updater, "_exit_process", lambda: exits.append(time.time()))
    yield {"server": server, "app": app, "root": updater.update_root(app), "launched": launched, "exits": exits, "tmp": tmp_path}
    updater.reset_for_tests()


def publish(server: FakeGitHub, *releases: dict) -> None:
    server.set_json("/releases", list(releases))


def wait_until(predicate, timeout: float = 20.0, interval: float = 0.04):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    return predicate()


def wait_phase(phases=("error", "idle", "restarting"), timeout: float = 20.0) -> dict:
    wait_until(lambda: updater._snapshot()["phase"] in phases, timeout=timeout)
    # On the "restarting" path the worker still checks once more for running work and then
    # leaves (in tests the exit is a no-op recorder): wait for the thread so it cannot leak
    # into the next test.
    thread = updater._install_thread
    if updater._snapshot()["phase"] == "restarting" and thread is not None:
        thread.join(timeout)
    return updater._snapshot()


def run_install(packaged: dict, version: str = "0.3.0") -> dict:
    """Check + start install, wait until the worker finished (error or staged for restart)."""
    updater.reset_for_tests()
    assert updater.check_for_update(manual=True)["ok"] is True
    updater.start_install()
    return wait_phase()


# --------------------------------------------------------------------------- #
# version ordering and release selection
# --------------------------------------------------------------------------- #
def test_version_ordering_semver_rules():
    pv = updater.parse_version
    assert pv("0.10.0") > pv("0.9.0")
    assert pv("0.3.0") > pv("0.3.0-beta.1")
    assert pv("0.3.0-beta.2") > pv("0.3.0-beta.1")
    assert pv("0.3.0-beta.10") > pv("0.3.0-beta.2")  # numeric identifiers compare numerically
    assert pv("0.3.0-rc.1") > pv("0.3.0-beta.9")  # alphanumeric identifiers compare lexically
    assert pv("0.3.0-beta.1") > pv("0.3.0-alpha.9")
    assert pv("0.3.0-alpha.1") > pv("0.3.0-alpha")
    assert pv("0.3.0+build.5") == pv("0.3.0")
    assert pv("v1.2.3") == pv("1.2.3")
    assert pv("1.0.0") > pv("0.99.99")
    for bad in ("", None, "latest", "v1.2", "1.2.3.4", "v0.3.0-beta..1", "nightly", "1.2.x"):
        assert pv(bad) is None
    assert updater.normalize_version("v0.3.0-beta.1") == "0.3.0-beta.1"
    assert updater.normalize_version("0.10.0+build.7") == "0.10.0"
    assert updater.normalize_version("nope") is None
    assert updater.is_newer("0.10.0", "0.9.0") and not updater.is_newer("0.3.0-beta.1", "0.3.0")
    assert not updater.is_newer("0.2.0", "0.2.0")


def test_release_url_allowlist_is_https_and_github_only():
    allowed = updater.url_allowed
    assert allowed("https://api.github.com/repos/CowJuice69/FragClip/releases")
    assert allowed("https://github.com/CowJuice69/FragClip/releases/download/v0.3.0/FragClip-0.3.0-win64.zip")
    assert allowed("https://objects.githubusercontent.com/github-production-release-asset/1/2")
    assert allowed("https://release-assets.githubusercontent.com/github-production-release-asset/1/2")
    for bad in (
        "http://github.com/CowJuice69/FragClip/x.zip",
        "http://api.github.com/repos/x",
        "https://evil.example/FragClip-0.3.0-win64.zip",
        "https://github.com.evil.example/x.zip",
        "https://evil.example/github.com/x.zip",
        "https://github.com@evil.example/x.zip",
        "https://user:pass@github.com/x.zip",
        "https://github.com\\@evil.example/x.zip",
        "https://raw.githubusercontent.com/CowJuice69/FragClip/main/x.zip",
        "ftp://github.com/x.zip",
        "file:///C:/Windows/win.ini",
        "//github.com/x.zip",
        "",
        None,
    ):
        assert not allowed(bad), bad


def _asset(name: str, url: str, size: int = 1000, digest: str | None = None) -> dict:
    return {"name": name, "size": size, "browser_download_url": url, "digest": digest}


def _release(tag: str, assets: list[dict], *, draft: bool = False, prerelease: bool = True) -> dict:
    return {"tag_name": tag, "name": tag, "body": f"notes {tag}", "draft": draft, "prerelease": prerelease,
            "published_at": "2026-12-01T00:00:00Z", "html_url": f"https://github.com/CowJuice69/FragClip/releases/tag/{tag}",
            "assets": assets}


def test_select_release_picks_highest_version_not_first_item():
    gh = "https://github.com/CowJuice69/FragClip/releases/download"
    releases = [
        _release("v0.9.0", [_asset("FragClip-0.9.0-win64.zip", f"{gh}/v0.9.0/FragClip-0.9.0-win64.zip")], prerelease=False),
        _release("v0.10.0", [_asset("FragClip-0.10.0-win64.zip", f"{gh}/v0.10.0/FragClip-0.10.0-win64.zip")], prerelease=False),
        _release("v0.3.0-beta.1", [_asset("FragClip-0.3.0-beta.1-win64.zip", f"{gh}/v0.3.0-beta.1/FragClip-0.3.0-beta.1-win64.zip")]),
    ]
    picked = updater.select_release(releases)
    assert picked["version"] == "0.10.0" and picked["prerelease"] is False
    # API order reversed: still the highest version.
    assert updater.select_release(list(reversed(releases)))["version"] == "0.10.0"


def test_select_release_rules_draft_bad_tag_missing_asset_and_prerelease():
    gh = "https://github.com/CowJuice69/FragClip/releases/download"
    good = lambda v: [_asset(f"FragClip-{v}-win64.zip", f"{gh}/v{v}/FragClip-{v}-win64.zip")]  # noqa: E731
    # Draft with a higher version is ignored.
    picked = updater.select_release([_release("v9.9.9", good("9.9.9"), draft=True), _release("v0.3.0", good("0.3.0"))])
    assert picked["version"] == "0.3.0"
    # Bad tag is ignored.
    picked = updater.select_release([_release("nightly", good("9.9.9")), _release("v0.4.0-", good("0.4.0-")), _release("v0.3.0", good("0.3.0"))])
    assert picked["version"] == "0.3.0"
    # Missing exact win64 zip: wrong name, wrong version, no assets, source archive only.
    assert updater.select_release([
        _release("v0.5.0", [_asset("FragClip-0.5.0-win64.tar.gz", f"{gh}/x/a.tar.gz")]),
        _release("v0.5.1", [_asset("FragClip-0.4.0-win64.zip", f"{gh}/x/FragClip-0.4.0-win64.zip")]),
        _release("v0.5.2", []),
        _release("v0.5.3", [_asset("Source code.zip", f"{gh}/x/source.zip")]),
    ]) is None
    # Asset URL on a foreign host or plain http: ignored.
    assert updater.select_release([_release("v0.5.0", [_asset("FragClip-0.5.0-win64.zip", "https://evil.example/FragClip-0.5.0-win64.zip")])]) is None
    assert updater.select_release([_release("v0.5.0", [_asset("FragClip-0.5.0-win64.zip", "http://github.com/FragClip-0.5.0-win64.zip")])]) is None
    # Oversized asset (above the download limit) is ignored.
    huge = [_asset("FragClip-0.5.0-win64.zip", f"{gh}/v0.5.0/FragClip-0.5.0-win64.zip", size=updater.MAX_DOWNLOAD_BYTES + 1)]
    assert updater.select_release([_release("v0.5.0", huge)]) is None
    # 0.3.0 beats 0.3.0-beta.1 and pre-releases are labelled.
    picked = updater.select_release([_release("v0.3.0-beta.1", good("0.3.0-beta.1")), _release("v0.3.0", good("0.3.0"), prerelease=False)])
    assert picked["version"] == "0.3.0" and picked["prerelease"] is False
    picked = updater.select_release([_release("v0.3.0-beta.1", good("0.3.0-beta.1")), _release("v0.3.0-beta.2", good("0.3.0-beta.2"))])
    assert picked["version"] == "0.3.0-beta.2" and picked["prerelease"] is True
    picked = updater.select_release([_release("v0.4.0", good("0.4.0"), prerelease=False)])  # prerelease flag missing
    assert picked["prerelease"] is False
    # Not a list / junk entries.
    assert updater.select_release(None) is None and updater.select_release({"message": "rate limited"}) is None
    assert updater.select_release([None, "x", {"tag_name": "v0.3.0", "assets": "nope"}]) is None


def test_select_release_keeps_checksum_sources_and_release_page():
    gh = "https://github.com/CowJuice69/FragClip/releases/download"
    rel = _release("v0.3.0", [
        _asset("FragClip-0.3.0-win64.zip", f"{gh}/v0.3.0/FragClip-0.3.0-win64.zip", digest="sha256:" + "a" * 64),
        _asset("SHA256SUMS.txt", f"{gh}/v0.3.0/SHA256SUMS.txt", size=92),
    ])
    rel["html_url"] = "https://evil.example/phish"
    picked = updater.select_release([rel])
    assert picked["asset"]["digest"] == "sha256:" + "a" * 64
    assert picked["sums"]["name"] == "SHA256SUMS.txt"
    assert picked["release_url"] == "https://github.com/CowJuice69/FragClip/releases/tag/v0.3.0"


# --------------------------------------------------------------------------- #
# checks, cache, rate limit, setting, offline / rate limited messages
# --------------------------------------------------------------------------- #
def test_check_selects_highest_release_and_sends_generic_user_agent(fake_github, monkeypatch):
    server = fake_github
    publish(
        server,
        make_release(server, "0.9.0"),
        make_release(server, "0.10.0", notes="Big release"),
        make_release(server, "9.9.9", draft=True),
        make_release(server, "nightly"),
        make_release(server, "0.11.0", include_zip=False),
    )
    result = updater.check_for_update(manual=True)
    assert result["ok"] is True and result["latest"]["version"] == "0.10.0"
    status = updater.update_status()
    assert status["available"]["version"] == "0.10.0"
    assert status["available"]["prerelease"] is True  # pre-releases are included and labelled
    assert status["available"]["release_url"].endswith("/releases/tag/v0.10.0")
    assert status["latest"]["notes"] == "Big release"
    assert status["prerelease"] is True
    assert status["packaged"] is False and "source checkout" in status["install_blocked_reason"]
    # cache file on disk
    cache = json.loads((config.DATA_DIR / "update" / "cache.json").read_text(encoding="utf-8"))
    assert cache["latest"]["version"] == "0.10.0" and cache["last_check_at"] > 0
    # the request carried only the generic User-Agent and fixed API headers
    (headers,) = server.requests_for("/releases")
    assert headers["user-agent"] == "FragClip-updater"
    for header in ("host", "accept", "user-agent", "x-github-api-version"):
        assert len(str(headers[header])) < 200
    # nothing identifying the user, machine or folder is sent in any header
    for name, value in headers.items():
        low = f"{name}: {value}".lower()
        for leak in ("c:\\", "users", os.environ.get("USERNAME", "\0").lower() + "\\", "fragclip/"):
            if leak.strip("\\/") and leak in low:
                raise AssertionError(f"header leaks local data: {name}")
    assert updater.USER_AGENT == "FragClip-updater"


def test_auto_check_at_most_once_per_six_hours(fake_github, monkeypatch, tmp_path):
    server = fake_github
    publish(server, make_release(server, "0.3.0"))
    server.requests.clear()
    # automatic: first call asks GitHub, the second one uses the cache
    assert updater.check_for_update(manual=False).get("latest", {}).get("version") in (None, "0.3.0")
    assert len(server.requests_for("/releases")) == 1
    assert updater.check_for_update(manual=False).get("skipped") is True
    assert updater.check_for_update(manual=False).get("skipped") is True
    assert len(server.requests_for("/releases")) == 1
    # cache older than 6 hours: one new request
    cache_path = config.DATA_DIR / "update" / "cache.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8"))
    cache["last_check_at"] = time.time() - updater.AUTO_CHECK_INTERVAL_S - 5
    cache_path.write_text(json.dumps(cache), encoding="utf-8")
    updater.check_for_update(manual=False)
    assert len(server.requests_for("/releases")) == 2
    # a manual check is not limited by the interval
    updater.check_for_update(manual=True)
    assert len(server.requests_for("/releases")) == 3
    assert updater.check_for_update(manual=False).get("skipped") is True
    assert len(server.requests_for("/releases")) == 3
    # setting off: no automatic request, manual still works
    config.save_settings({"auto_check_updates": False})
    cache = json.loads(cache_path.read_text(encoding="utf-8"))
    cache["last_check_at"] = 0
    cache_path.write_text(json.dumps(cache), encoding="utf-8")
    assert updater.check_for_update(manual=False).get("skipped") is True
    assert len(server.requests_for("/releases")) == 3
    updater.check_for_update(manual=True)
    assert len(server.requests_for("/releases")) == 4


def test_auto_check_scheduler_respects_setting(fake_github, monkeypatch):
    server = fake_github
    publish(server, make_release(server, "0.3.0"))
    monkeypatch.setattr(updater, "start_auto_check", REAL_START_AUTO_CHECK)
    server.requests.clear()
    stop = threading.Event()
    try:
        config.save_settings({"auto_check_updates": False})
        updater.start_auto_check(delay=0.01, tick=3600, stop_event=stop)
        time.sleep(0.3)
        assert server.requests == []
        config.save_settings({"auto_check_updates": True})
        updater.start_auto_check(delay=0.01, tick=3600, stop_event=stop)
        assert wait_until(lambda: len(server.requests_for("/releases")) == 1, timeout=5)
        assert json.loads((config.DATA_DIR / "update" / "cache.json").read_text(encoding="utf-8"))["latest"]["version"] == "0.3.0"
    finally:
        stop.set()


def test_periodic_auto_check_keeps_working_for_an_app_left_open(fake_github, monkeypatch):
    server = fake_github
    publish(server, make_release(server, "0.3.0"))
    monkeypatch.setattr(updater, "start_auto_check", REAL_START_AUTO_CHECK)
    monkeypatch.setattr(updater, "AUTO_CHECK_INTERVAL_S", 0.35)
    server.requests.clear()
    stop = threading.Event()
    try:
        updater.start_auto_check(delay=0.05, tick=0.05, stop_event=stop)
        # First check shortly after start, then another one once the interval passed - no restart needed.
        assert wait_until(lambda: len(server.requests_for("/releases")) >= 1, timeout=5)
        assert wait_until(lambda: len(server.requests_for("/releases")) >= 2, timeout=5)
        time.sleep(0.25)
        stop.set()
        count = len(server.requests_for("/releases"))
        time.sleep(0.4)
        assert len(server.requests_for("/releases")) <= count + 1  # the loop stops shortly after the stop event
        assert json.loads((config.DATA_DIR / "update" / "cache.json").read_text(encoding="utf-8"))["latest"]["version"] == "0.3.0"
    finally:
        stop.set()


def test_offline_auto_check_is_silent_and_manual_check_explains(fake_github, monkeypatch):
    # make the API unreachable: nothing listens on this port
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        dead_port = sock.getsockname()[1]
    monkeypatch.setattr(updater, "RELEASES_API_URL", f"http://127.0.0.1:{dead_port}/releases")
    auto = updater.check_for_update(manual=False)
    assert auto.get("ok") is True and auto.get("latest") is None  # silent, no error raised
    status = updater.update_status()
    assert status["available"] is None and status["last_check_error"]
    # automatic is now rate limited for 6 hours even though it failed
    assert updater.check_for_update(manual=False).get("skipped") is True
    manual = updater.check_for_update(manual=True)
    assert manual["ok"] is False and manual["error_code"] == "offline"
    assert "Could not reach GitHub" in manual["error"]
    assert "internet connection" in manual["error"]
    via_api = updater.manual_check()
    assert via_api["check"]["ok"] is False and via_api["check"]["error_code"] == "offline"


def test_manual_check_reports_rate_limit_http_error_and_bad_json(fake_github):
    server = fake_github
    # GitHub rate limit (403 with x-ratelimit-remaining: 0)
    server.set_json("/releases", {"message": "API rate limit exceeded"}, status=403, headers={"X-RateLimit-Remaining": "0"})
    res = updater.check_for_update(manual=True)
    assert res["ok"] is False and res["error_code"] == "rate_limited" and "rate-limiting" in res["error"]
    # 429 is a rate limit too
    server.set_json("/releases", {"message": "slow down"}, status=429)
    assert updater.check_for_update(manual=True)["error_code"] == "rate_limited"
    # automatic stays silent on rate limits
    assert updater.check_for_update(manual=False).get("ok") is True
    # other 403 (not a rate limit) is a plain HTTP error
    server.set_json("/releases", {"message": "forbidden"}, status=403, headers={"X-RateLimit-Remaining": "55"})
    res = updater.check_for_update(manual=True)
    assert res["ok"] is False and res["error_code"] == "http_error" and "HTTP 403" in res["error"]
    # server error
    server.set_bytes("/releases", b"boom", status=500)
    res = updater.check_for_update(manual=True)
    assert res["error_code"] == "http_error" and "HTTP 500" in res["error"]
    # invalid JSON / unexpected shape
    server.set_bytes("/releases", b"<html>not json</html>", status=200)
    assert updater.check_for_update(manual=True)["error_code"] == "bad_response"
    server.set_json("/releases", {"message": "not a list"})
    assert updater.check_for_update(manual=True)["error_code"] == "bad_response"


def test_manual_check_reports_timeout(fake_github):
    server = fake_github
    server.routes["/releases"] = (200, {"Content-Type": "application/json"}, b"[]", 1.0)
    with pytest.raises(updater.UpdateCheckError) as err:
        updater.fetch_releases(timeout=0.25)
    assert err.value.code == "timeout" and "did not answer in time" in str(err.value)


def test_no_releases_yet_is_reported_by_manual_check(fake_github):
    res = updater.check_for_update(manual=True)
    assert res["ok"] is True and res["latest"] is None
    status = updater.update_status()
    assert status["available"] is None and status["latest"] is None
    assert "No FragClip release" in status["last_check_error"]


# --------------------------------------------------------------------------- #
# checksum expectations
# --------------------------------------------------------------------------- #
GOOD = "a" * 64
OTHER = "b" * 64


def test_expected_sha256_needs_agreement_and_at_least_one_source():
    name = "FragClip-0.3.0-win64.zip"
    sums = f"{GOOD}  {name}\n{'c' * 64}  FragClip-0.2.0-win64.zip\n"
    assert updater.expected_sha256(f"sha256:{GOOD}", sums, name) == GOOD
    assert updater.expected_sha256(f"SHA256:{GOOD.upper()}", None, name) == GOOD
    assert updater.expected_sha256(None, sums + f"{GOOD} *other-dir/{name}\n", name) == GOOD
    # neither source
    with pytest.raises(updater.UpdateError) as err:
        updater.expected_sha256(None, None, name)
    assert err.value.code == "no_checksum"
    with pytest.raises(updater.UpdateError) as err:
        updater.expected_sha256(None, "", name)  # SHA256SUMS.txt exists but is empty: not a usable checksum
    assert err.value.code == "bad_sums"
    # both exist but disagree
    with pytest.raises(updater.UpdateError) as err:
        updater.expected_sha256(f"sha256:{GOOD}", sums.replace(GOOD, OTHER), name)
    assert err.value.code == "checksum_disagreement"
    # sums present without our file
    with pytest.raises(updater.UpdateError) as err:
        updater.expected_sha256(f"sha256:{GOOD}", f"{GOOD}  other.zip\n", name)
    assert err.value.code == "bad_sums"
    # malformed API digest
    with pytest.raises(updater.UpdateError) as err:
        updater.expected_sha256("md5:abc", None, name)
    assert err.value.code == "bad_digest"
    with pytest.raises(updater.UpdateError) as err:
        updater.expected_sha256("sha256:xyz", None, name)
    assert err.value.code == "bad_digest"
    # conflicting digests inside SHA256SUMS.txt
    with pytest.raises(updater.UpdateError) as err:
        updater.expected_sha256(None, f"{GOOD}  {name}\n{OTHER}  {name}\n", name)
    assert err.value.code == "checksum_disagreement"


def test_parse_sums_handles_binary_marker_comments_and_crlf():
    text = f"# comment\r\n\r\n{GOOD} *FragClip-0.3.0-win64.zip\r\n{OTHER}  dist\\FragClip-0.3.0-win64.zip\r\nnot a line\r\n"
    assert updater.parse_sums(text, "FragClip-0.3.0-win64.zip") == {GOOD, OTHER}


# --------------------------------------------------------------------------- #
# archive extraction safety
# --------------------------------------------------------------------------- #
def _extract(data: bytes, tmp_path: Path, version: str = "0.3.0", new_dir: Path | None = None, **kwargs):
    zip_path = tmp_path / "update.zip"
    zip_path.write_bytes(data)
    new_dir = new_dir or (tmp_path / "new")
    return updater.extract_release_zip(zip_path, new_dir, version, **kwargs), new_dir


def test_extract_valid_release_returns_manifest(tmp_path):
    manifest, new_dir = _extract(build_release_zip("0.3.0"), tmp_path)
    assert manifest["version"] == "0.3.0"
    assert manifest["exe"] == "FragClip.exe"
    assert manifest["entries"] == sorted(MANIFEST_ENTRIES)
    assert (new_dir / "FragClip.exe").is_file()
    assert (new_dir / "_internal" / "web" / "dist" / "index.html").is_file()
    # nested folder inside the release root is fine
    extra = build_release_zip("0.3.0", extra_entries={"_internal/locales/de-DE.pak": b"x", "licenses/LICENSE": b"MIT"})
    manifest, new_dir = _extract(extra, tmp_path, new_dir=tmp_path / "new2")
    assert "licenses" in manifest["entries"] and (new_dir / "licenses" / "LICENSE").is_file()


@pytest.mark.parametrize("member", [
    "../evil.txt",
    "FragClip/../../evil.txt",
    "FragClip/sub/../../../evil.txt",
    "/evil-abs.txt",
    "FragClip//evil.txt",
    "C:/Windows/Temp/evil.txt",
    "FragClip/C:/evil.txt",
    "FragClip\\..\\..\\evil.txt",
    "\\\\server\\share\\evil.txt",
    "//server/share/evil.txt",
    "FragClip/README.txt:stream",
    "FragClip/./evil.txt",
    "FragClip/evil.txt.",
    "FragClip/evil.txt ",
    "FragClip/CON",
    "FragClip/nul.txt",
])
def test_extract_rejects_zip_slip_absolute_and_odd_paths(tmp_path, member):
    data = build_zip({member: b"evil", "FragClip/FragClip.exe": b"MZ" + b"\0" * 4096})
    with pytest.raises(updater.UpdateError) as err:
        _extract(data, tmp_path)
    assert err.value.code == "unsafe_archive"
    assert not (tmp_path / "new").exists()
    assert not (tmp_path / "evil.txt").exists()
    assert not list(tmp_path.parent.glob("evil*"))


def test_extract_rejects_wrong_root_folder_user_data_and_duplicates(tmp_path):
    # wrong top-level folder
    for top in ("Other", "", "FragClip-old", "FragClip0"):
        with pytest.raises(updater.UpdateError) as err:
            _extract(build_release_zip("0.3.0", top=top), tmp_path)
        assert err.value.code == "unsafe_archive"
    # user data inside the release archive: refused before anything is written
    for entry in ("data/app.db", "config/settings.local.json", "logs/app.log", "demos/x.dem", "clips/c.mp4", "work/tmp.bin", "tools/ffmpeg/bin/ffmpeg.exe", "settings.local.json", "credentials.local.json", "app.db"):
        data = build_release_zip("0.3.0", extra_entries={entry: b"user-data"}, extra_manifest_entries=[entry])
        with pytest.raises(updater.UpdateError) as err:
            _extract(data, tmp_path)
        assert err.value.code == "unsafe_archive", entry
        assert not (tmp_path / "new").exists()
    # duplicate entry (also with different case, which collides on Windows)
    payload = {
        "FragClip/FragClip.exe": b"MZ" + b"\0" * 4096,
        "FragClip/README.txt": b"one",
        "FragClip/readme.txt": b"two",
    }
    with pytest.raises(updater.UpdateError) as err:
        _extract(build_zip(payload), tmp_path)
    assert err.value.code == "unsafe_archive"


def test_safe_member_parts_rejects_raw_nul_tilde_and_empty_segments():
    for bad in ("", "FragClip/evil\x00.txt", "FragClip//x", "FragClip/./x", "../x", "FragClip/..", "C:FragClip/x"):
        with pytest.raises(updater.UpdateError) as err:
            updater.safe_member_parts(bad)
        assert err.value.code == "unsafe_archive"
    assert updater.safe_member_parts("FragClip/_internal/web/dist/index.html") == ("FragClip", "_internal", "web", "dist", "index.html")


def test_extract_rejects_symlink_entries(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("FragClip/FragClip.exe", b"MZ" + b"\0" * 4096)
        info = zipfile.ZipInfo("FragClip/link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, b"C:\\Windows\\System32")
    with pytest.raises(updater.UpdateError) as err:
        _extract(buf.getvalue(), tmp_path)
    assert err.value.code == "unsafe_archive"
    assert "symbolic link" in str(err.value)
    assert not (tmp_path / "new").exists()


def test_extract_rejects_encrypted_entries(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("FragClip/FragClip.exe", b"MZ" + b"\0" * 4096)
        zf.writestr("FragClip/secret.txt", b"data")
    patched = bytearray(buf.getvalue())
    # Set the "encrypted" general-purpose flag bit of the second central directory entry.
    first = patched.find(b"PK\x01\x02")
    second = patched.find(b"PK\x01\x02", first + 4)
    assert second > 0
    patched[second + 8] |= 0x1
    with pytest.raises(updater.UpdateError) as err:
        _extract(bytes(patched), tmp_path)
    assert err.value.code == "unsafe_archive" and "encrypted" in str(err.value)
    assert not (tmp_path / "new").exists()


def test_extract_size_and_count_limits(tmp_path):
    data = build_release_zip("0.3.0", extra_entries={"big.bin": b"x" * 20000, "big2.bin": b"y" * 20000}, extra_manifest_entries=["big.bin", "big2.bin"])
    with pytest.raises(updater.UpdateError) as err:
        _extract(data, tmp_path, max_entry=5000)
    assert err.value.code == "archive_too_large"
    with pytest.raises(updater.UpdateError) as err:
        _extract(data, tmp_path, max_total=10000)
    assert err.value.code == "archive_too_large"
    with pytest.raises(updater.UpdateError) as err:
        _extract(data, tmp_path, max_entries=2)
    assert err.value.code == "unsafe_archive"
    assert not (tmp_path / "new").exists()
    # lying zip header: the declared size is small but the real data is larger -> streaming limit still applies
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("FragClip/bomb.bin", b"\0" * 200_000)
    with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as zf:
        entry = zf.infolist()[0]
        entry.file_size = 10  # pretend it is tiny; the real streamed bytes are counted
    with pytest.raises(updater.UpdateError) as err:
        _extract(buf.getvalue(), tmp_path, max_entry=50_000)
    assert err.value.code == "archive_too_large"


def test_extract_validates_manifest_package_and_version(tmp_path):
    cases = {
        "no manifest": (build_release_zip("0.3.0", omit_manifest=True), {"bad_manifest"}),
        "wrong version inside": (build_release_zip("0.3.0", manifest_version="0.2.0"), {"version_mismatch"}),
        "manifest not json": (build_release_zip("0.3.0", omit_manifest=True, extra_entries={"update-manifest.json": b"{not json"}), {"bad_manifest"}),
    }
    for label, (data, codes) in cases.items():
        with pytest.raises(updater.UpdateError) as err:
            _extract(data, tmp_path)
        assert err.value.code in codes, label
        assert not (tmp_path / "new").exists()
    # manifest listing user data / path separators
    bad_manifest = {"app": "FragClip", "version": "0.3.0", "exe": "FragClip.exe", "entries": ["FragClip.exe", "data", "x/y"]}
    with pytest.raises(updater.UpdateError) as err:
        _extract(build_release_zip("0.3.0", manifest=bad_manifest), tmp_path)
    assert err.value.code == "bad_manifest"
    # manifest that does not match the archive content (extra file or missing entry)
    mismatch = {"app": "FragClip", "version": "0.3.0", "exe": "FragClip.exe", "entries": ["FragClip.exe"]}
    with pytest.raises(updater.UpdateError) as err:
        _extract(build_release_zip("0.3.0", manifest=mismatch), tmp_path)
    assert err.value.code == "bad_package"
    # wrong app name
    other_app = {"app": "Other", "version": "0.3.0", "exe": "FragClip.exe", "entries": MANIFEST_ENTRIES}
    with pytest.raises(updater.UpdateError) as err:
        _extract(build_release_zip("0.3.0", manifest=other_app), tmp_path)
    assert err.value.code == "bad_manifest"
    # missing executable / not a Windows program / too small
    for exe_bytes in (None, b"not-a-pe" * 400, b"MZ"):
        data = build_release_zip("0.3.0", exe_bytes=exe_bytes) if exe_bytes is not None else None
        if data is None:
            data = build_zip({
                "FragClip/_internal/web/dist/index.html": b"<html></html>",
                "FragClip/README.txt": b"r",
                "FragClip/update-manifest.json": json.dumps({"app": "FragClip", "version": "0.3.0", "exe": "FragClip.exe", "entries": ["_internal", "README.txt", "update-manifest.json"]}).encode(),
            })
        with pytest.raises(updater.UpdateError) as err:
            _extract(data, tmp_path)
        assert err.value.code == "bad_package", exe_bytes
    # missing bundled UI
    with pytest.raises(updater.UpdateError) as err:
        _extract(build_release_zip("0.3.0", index_html=None), tmp_path)
    assert err.value.code == "bad_package"
    # wrong launcher name in the manifest
    bad_exe_manifest = {"app": "FragClip", "version": "0.3.0", "exe": "Other.exe", "entries": MANIFEST_ENTRIES}
    with pytest.raises(updater.UpdateError) as err:
        _extract(build_release_zip("0.3.0", manifest=bad_exe_manifest), tmp_path)
    assert err.value.code == "bad_manifest"


def test_extract_cancel_removes_partial_files(tmp_path):
    data = build_release_zip("0.3.0", extra_entries={"big.bin": b"x" * 100_000}, extra_manifest_entries=["big.bin"])
    calls = {"n": 0}

    def cancel() -> bool:
        calls["n"] += 1
        return calls["n"] > 3

    zip_path = tmp_path / "update.zip"
    zip_path.write_bytes(data)
    with pytest.raises(updater._Cancelled):
        updater.extract_release_zip(zip_path, tmp_path / "new", "0.3.0", cancel=cancel)
    assert not (tmp_path / "new").exists()


def test_program_entry_rules():
    for ok in ("FragClip.exe", "_internal", "README.txt", "LICENSE", "THIRD_PARTY_NOTICES.txt", "MAP_CREDITS.md", "update-manifest.json"):
        assert updater.is_program_entry(ok), ok
    for bad in ("data", "DATA", "config", "logs", "demos", "clips", "work", "tools", "settings.local.json", "credentials.local.json",
                "app.db", "state.json", "clip.mp4", "demo.dem", "app.log", "x.zip", "../FragClip.exe", "a/b", "C:evil", ".hidden", "x.", " x", ""):
        assert not updater.is_program_entry(bad), bad


# --------------------------------------------------------------------------- #
# HTTP API: CSRF / Host / Origin protection and no client-supplied URLs/paths
# --------------------------------------------------------------------------- #
def test_update_endpoints_in_source_checkout_only_show_notice_and_link(fake_github, monkeypatch):
    server = fake_github
    publish(server, make_release(server, "0.3.0", notes="Faster renders"))
    monkeypatch.setattr(config, "IS_FROZEN", False)
    monkeypatch.setattr(updater, "busy_reason", lambda: None)
    server.requests.clear()
    with TestClient(fastapi_app, base_url=BASE_URL) as client:
        status = client.get("/api/update").json()
        assert status["current_version"] == config.VERSION
        assert status["packaged"] is False and status["install_supported"] is False
        assert "source checkout" in status["install_blocked_reason"]
        assert status["install"]["phase"] == "idle"
        checked = client.post("/api/update/check").json()
        assert checked["check"]["ok"] is True
        assert checked["available"]["version"] == "0.3.0"
        assert checked["available"]["release_url"] == "https://github.com/CowJuice69/FragClip/releases/tag/v0.3.0"
        assert checked["available"]["prerelease"] is True
        # Notice + link are shown, but installing never replaces files from a checkout.
        refused = client.post("/api/update/install", json={"url": server.url("/dl/v0.3.0/FragClip-0.3.0-win64.zip"), "path": "C:\\Windows"})
        assert refused.status_code == 409
        body = refused.json()
        assert body["code"] == "source_checkout" and "source checkout" in body["detail"]
        assert body["update"]["available"]["version"] == "0.3.0"
        assert updater._snapshot()["phase"] == "idle"
        assert not [p for p, _ in server.requests if p.startswith("/dl/")]
        # nothing was created beside the repository or inside it
        assert not (config.ROOT / ".FragClip.update").exists() and not updater.update_root(config.ROOT).exists()


def test_update_write_endpoints_are_protected_by_host_and_origin_checks(fake_github, monkeypatch):
    server = fake_github
    publish(server, make_release(server, "0.3.0"))
    server.requests.clear()
    with TestClient(fastapi_app, base_url=BASE_URL) as client:
        for origin in ("http://evil.example", "null", "http://127.0.0.1:9999", "https://127.0.0.1:8765"):
            for path, payload in (
                ("/api/update/check", None),
                ("/api/update/install", {"url": server.url("/dl/x.zip")}),
                ("/api/update/cancel", None),
                ("/api/update/dismiss", {"version": "0.3.0"}),
            ):
                res = client.post(path, headers={"Origin": origin}, json=payload)
                assert res.status_code == 403, (origin, path)
        for host in ("evil.example:8765", "127.0.0.1.evil.example", "127.0.0.1:8765@evil.example", ""):
            assert client.get("/api/update", headers={"Host": host}).status_code == 403
            assert client.post("/api/update/check", headers={"Host": host}).status_code == 403
        # None of the blocked requests reached GitHub or changed anything.
        assert server.requests == []
        own = {"Host": "127.0.0.1:8765", "Origin": "http://127.0.0.1:8765"}
        assert client.get("/api/update", headers=own).status_code == 200
        assert client.post("/api/update/check", headers=own).status_code == 200
        assert len(server.requests_for("/releases")) == 1


def test_update_routes_accept_no_url_or_path_and_dismiss_hides_only_that_version(fake_github):
    server = fake_github
    publish(server, make_release(server, "0.3.0"))
    with TestClient(fastapi_app, base_url=BASE_URL) as client:
        assert client.post("/api/update/check").json()["available"]["version"] == "0.3.0"
        assert client.post("/api/update/dismiss", json={"version": "0.9.9"}).json()["update"]["available"]["version"] == "0.3.0"
        after = client.post("/api/update/dismiss", json={"version": "0.3.0"}).json()["update"]
        assert after["available"] is None and after["dismissed_version"] == "0.3.0"
        assert after["latest"]["version"] == "0.3.0"
        # hidden survives a fresh status read / manual re-check
        assert client.get("/api/update").json()["available"] is None
        assert client.post("/api/update/check").json()["available"] is None
        # a newer version shows up again
        publish(server, make_release(server, "0.3.0"), make_release(server, "0.3.1"))
        newer = client.post("/api/update/check").json()
        assert newer["available"]["version"] == "0.3.1" and newer["dismissed_version"] == "0.3.0"
        # cancel with nothing in progress
        res = client.post("/api/update/cancel")
        assert res.status_code == 409 and res.json()["code"] == "not_downloading"


def test_auto_check_setting_over_api():
    with TestClient(fastapi_app, base_url=BASE_URL) as client:
        assert client.get("/api/settings").json()["auto_check_updates"] is True
        res = client.put("/api/settings", json={"auto_check_updates": False})
        assert res.status_code == 200 and res.json()["auto_check_updates"] is False
        assert client.get("/api/settings").json()["auto_check_updates"] is False
        assert client.get("/api/update").json()["auto_check"] is False
        assert client.put("/api/settings", json={"auto_check_updates": "yes"}).status_code == 422
        assert client.put("/api/settings", json={"auto_check_updates": True}).json()["auto_check_updates"] is True
        # sanitize also ignores non-boolean values in the file
        config.SETTINGS_PATH.write_text(json.dumps({"auto_check_updates": "false", "top_n": 4}), encoding="utf-8")
        assert config.load_settings()["auto_check_updates"] is True
        config.SETTINGS_PATH.write_text(json.dumps({"auto_check_updates": False, "top_n": 4}), encoding="utf-8")
        assert config.load_settings()["auto_check_updates"] is False


# --------------------------------------------------------------------------- #
# install flow (fake packaged build + fake helper): blockers
# --------------------------------------------------------------------------- #
def test_busy_reason_names_running_job_queued_jobs_and_cs2(monkeypatch):
    db.init_db()
    for row in db.list_jobs(200):
        if row["status"] in ("queued", "running"):
            db.update_job(row["id"], status="error", finished_at=db.now_iso())
    monkeypatch.setattr(tools, "cs2_running", lambda: False)
    assert updater.busy_reason() is None
    render = db.insert_job("render", "Dust2 — 3K entry", "", payload={})
    assert db.claim_job(render)
    reason = updater.busy_reason()
    assert reason == "A recording/render job is running (Dust2 — 3K entry). Wait for it to finish before installing the update."
    db.update_job(render, status="done", finished_at=db.now_iso())
    queued = db.insert_job("download", "Downloading demo — Mirage", "", payload={})
    assert "1 job is waiting in the queue. Wait for the queue to finish before installing the update." == updater.busy_reason()
    db.update_job(queued, status="done", finished_at=db.now_iso())
    monkeypatch.setattr(tools, "cs2_running", lambda: True)
    assert updater.busy_reason() == "Counter-Strike 2 is running. Close the game before installing the update."
    monkeypatch.setattr(tools, "cs2_running", lambda: False)
    assert updater.busy_reason() is None


def test_install_refused_while_busy_and_says_why(packaged, monkeypatch):
    server, app = packaged["server"], packaged["app"]
    publish(server, make_release(server, "0.3.0"))
    with TestClient(fastapi_app, base_url=BASE_URL) as client:
        assert client.post("/api/update/check").json()["available"]["version"] == "0.3.0"
        monkeypatch.setattr(updater, "busy_reason", lambda: "A recording/render job is running (Clip). Wait for it to finish before installing the update.")
        res = client.post("/api/update/install")
        assert res.status_code == 409
        body = res.json()
        assert body["code"] == "busy" and "A recording/render job is running (Clip)." in body["detail"]
        assert updater._snapshot()["phase"] == "idle" and not packaged["launched"]
        assert not [p for p, _ in server.requests if p.startswith("/dl/")]
        monkeypatch.setattr(updater, "busy_reason", lambda: "Counter-Strike 2 is running. Close the game before installing the update.")
        res = client.post("/api/update/install")
        assert res.status_code == 409 and res.json()["code"] == "busy" and "Counter-Strike 2 is running" in res.json()["detail"]
        assert not updater.update_root(app).exists()


def test_install_refused_when_folder_is_read_only(packaged, monkeypatch):
    server, app = packaged["server"], packaged["app"]
    publish(server, make_release(server, "0.3.0"))
    # the writable probe itself works on a normal temp folder (and fails on a missing one)
    assert updater._probe_writable(app) is True
    assert updater._probe_writable(app / "does-not-exist") is False
    with TestClient(fastapi_app, base_url=BASE_URL) as client:
        assert client.post("/api/update/check").json()["available"]["version"] == "0.3.0"
        monkeypatch.setattr(updater, "_probe_writable", lambda folder: Path(folder) != app)
        res = client.post("/api/update/install")
        assert res.status_code == 409
        body = res.json()
        assert body["code"] == "read_only"
        assert "read-only" in body["detail"] and "GitHub Releases" in body["detail"]
        assert body["update"]["available"]["release_url"].startswith("https://github.com/CowJuice69/FragClip/releases/")
        assert updater._snapshot()["phase"] == "idle" and not packaged["launched"]
        assert not updater.update_root(app).exists()
        assert (app / "FragClip.exe").read_bytes().startswith(b"MZ")
    # the folder becomes read-only while the update is being prepared: the worker re-checks
    # right before hand-over and refuses with the same message instead of swapping.
    probe_calls = {"n": 0}

    def probe_then_readonly(folder):
        probe_calls["n"] += 1
        return probe_calls["n"] <= 2  # the two probes of the initial check succeed

    monkeypatch.setattr(updater, "_probe_writable", probe_then_readonly)
    updater.reset_for_tests()
    updater.start_install()
    state = wait_phase()
    assert state["phase"] == "error" and state["error_code"] == "read_only", state
    assert "read-only" in state["error"]
    assert not packaged["launched"] and not packaged["exits"] and not updater.update_root(app).exists()


def test_install_refused_when_busy_appears_while_downloading(packaged, monkeypatch):
    server = packaged["server"]
    publish(server, make_release(server, "0.3.0"))
    updater.check_for_update(manual=True)
    calls = {"n": 0}

    def busy_later():
        calls["n"] += 1
        if calls["n"] <= 2:  # start_install + the worker's first check are fine
            return None
        return "A recording/render job is running (Late clip). Wait for it to finish before installing the update."

    monkeypatch.setattr(updater, "busy_reason", busy_later)
    updater.start_install()
    state = wait_phase()
    assert state["phase"] == "error" and state["error_code"] == "busy"
    assert "Late clip" in state["error"]
    assert not packaged["launched"] and not packaged["exits"]
    assert not packaged["root"].exists()


def test_install_requires_a_known_newer_release(packaged):
    with pytest.raises(updater.UpdateError) as err:
        updater.start_install()
    assert err.value.code == "no_update"
    publish(packaged["server"], make_release(packaged["server"], config.VERSION))
    updater.check_for_update(manual=True)
    assert updater.update_status()["available"] is None
    with pytest.raises(updater.UpdateError) as err:
        updater.start_install()
    assert err.value.code == "no_update"


# --------------------------------------------------------------------------- #
# install flow: success and failure modes
# --------------------------------------------------------------------------- #
def test_install_success_stages_new_version_and_hands_over_to_helper(packaged):
    server, app, root = packaged["server"], packaged["app"], packaged["root"]
    publish(server, make_release(server, "0.3.0", notes="Notes"))
    with TestClient(fastapi_app, base_url=BASE_URL) as client:
        checked = client.post("/api/update/check").json()
        assert checked["available"]["version"] == "0.3.0"
        started = client.post("/api/update/install")
        assert started.status_code == 202
        assert started.json()["update"]["install"]["phase"] in ("starting", "downloading", "verifying", "extracting", "restarting")
        state = wait_phase()
        assert state["phase"] == "restarting", state
        # the fake helper got the swap job; no URL or path came from the client
        assert len(packaged["launched"]) == 1
        job = packaged["launched"][0]["job"]
        assert job["mode"] == "swap" and job["app_dir"] == str(app)
        assert job["entries"] == sorted(MANIFEST_ENTRIES)
        assert job["exe_name"] == "FragClip.exe"
        assert job["wait_pid"] == updater.os.getpid()
        assert job["wait_create_time"] == updater.process_create_time(updater.os.getpid())
        assert job["launch_args"] == ["--no-browser", "--port", str(config.PORT)]
        assert job["health_url"] == f"http://127.0.0.1:{config.PORT}/api/health"
        assert job["expected_version"] == "0.3.0" and job["rollback_version"] == config.VERSION
        assert "url" not in job and "path" not in job  # no client-supplied URL or path, the helper gets names only
        # journal: armed, exact old PID, helper PID, explicit program entries only
        journal = json.loads((root / "journal.json").read_text(encoding="utf-8"))
        assert journal["state"] == "armed" and journal["new_version"] == "0.3.0" and journal["old_version"] == config.VERSION
        assert journal["old_pid"] == updater.os.getpid() and journal["helper_pid"] == 43210
        assert journal["entries"] == sorted(MANIFEST_ENTRIES)
        # staging beside the app (outside the app folder) contains the extracted new version
        stage = root / "new"
        assert (stage / "FragClip.exe").read_bytes().startswith(b"MZ")
        assert (stage / "_internal" / "web" / "dist" / "index.html").is_file()
        assert (stage / "update-manifest.json").is_file()
        assert not (root / "update.zip").exists() and not (root / "backup").exists()
        # the app folder itself is untouched until the old process has exited
        assert (app / "FragClip.exe").read_bytes() == b"MZ" + b"old-exe" * 400
        assert (app / "_internal" / "old.dll").read_bytes() == b"old-library"
        assert (app / "data" / "clips" / "c_1.mp4").read_bytes() == b"user-clip"
        assert (app / "config" / "settings.local.json").read_bytes() == b'{"top_n": 4}'
        # exit is requested shortly after the hand-over
        assert wait_until(lambda: len(packaged["exits"]) == 1, timeout=4)
        status = client.get("/api/update").json()
        assert status["install"]["phase"] == "restarting"
        # no second install / cancel while restarting
        assert client.post("/api/update/install").status_code == 409
        assert client.post("/api/update/cancel").status_code == 409
    assert len(packaged["launched"]) == 1


def _install_error(packaged: dict, version: str = "0.3.0") -> dict:
    state = run_install(packaged, version)
    assert state["phase"] == "error", state
    assert not packaged["launched"], "helper must not be launched on a rejected update"
    assert not packaged["exits"], "the app must not restart on a rejected update"
    # the staging folder beside the app is cleaned up and the old install is intact
    assert not packaged["root"].exists()
    assert (packaged["app"] / "FragClip.exe").read_bytes() == b"MZ" + b"old-exe" * 400
    assert (packaged["app"] / "data" / "clips" / "c_1.mp4").read_bytes() == b"user-clip"
    return state


def test_install_refused_without_any_checksum(packaged):
    server = packaged["server"]
    publish(server, make_release(server, "0.3.0", digest_mode="none", include_sums=False))
    state = _install_error(packaged)
    assert state["error_code"] == "no_checksum" and "no checksum" in state["error"].lower()


def test_install_refused_when_digest_and_sums_disagree(packaged):
    server = packaged["server"]
    zip_data = build_release_zip("0.3.0")
    publish(server, make_release(server, "0.3.0", zip_data=zip_data, digest_mode="both", sum_digest="c" * 64))
    state = _install_error(packaged)
    assert state["error_code"] == "checksum_disagreement"
    assert "disagree" in state["error"] and "not installed" in state["error"]


def test_install_refused_when_api_digest_is_wrong(packaged):
    server = packaged["server"]
    # API digest says another valid-looking hash; SHA256SUMS.txt is absent -> verified against API only -> mismatch
    publish(server, make_release(server, "0.3.0", digest_mode="bad_api", include_sums=False))
    state = _install_error(packaged)
    assert state["error_code"] == "hash_mismatch" and "SHA-256" in state["error"]


def test_install_refused_when_sums_hash_is_wrong_or_zip_not_listed(packaged):
    server = packaged["server"]
    zip_data = build_release_zip("0.3.0")
    publish(server, make_release(server, "0.3.0", zip_data=zip_data, digest_mode="sums", sums_text=f"{'d' * 64}  FragClip-0.3.0-win64.zip\n"))
    state = _install_error(packaged)
    assert state["error_code"] == "hash_mismatch"
    publish(server, make_release(server, "0.3.0", zip_data=zip_data, digest_mode="api", include_sums=True, sums_text=f"{'d' * 64}  something-else.zip\n"))
    state = _install_error(packaged)
    assert state["error_code"] == "bad_sums" and "does not list" in state["error"]
    # API digest and SHA256SUMS.txt agree with each other, but not with the downloaded bytes
    publish(server, make_release(server, "0.3.0", zip_data=zip_data, digest_mode="both", asset_digest="sha256:" + "a" * 64, sum_digest="a" * 64))
    state = _install_error(packaged)
    assert state["error_code"] == "hash_mismatch"


def test_install_refused_when_asset_size_differs(packaged):
    server = packaged["server"]
    zip_data = build_release_zip("0.3.0")
    publish(server, make_release(server, "0.3.0", zip_data=zip_data, asset_size=len(zip_data) + 5))
    state = _install_error(packaged)
    assert state["error_code"] == "size_mismatch"


def test_install_refused_for_archive_without_manifest_or_with_unsafe_entry(packaged):
    server = packaged["server"]
    publish(server, make_release(server, "0.3.0", zip_data=build_release_zip("0.3.0", omit_manifest=True)))
    state = _install_error(packaged)
    assert state["error_code"] == "bad_manifest"
    # release built for another version number than the tag
    publish(server, make_release(server, "0.3.0", zip_data=build_release_zip("0.3.0", manifest_version="0.2.0")))
    state = _install_error(packaged)
    assert state["error_code"] == "version_mismatch" and "0.3.0" in state["error"]
    # hostile archive from the "release"
    evil = build_zip({"FragClip/../../evil.txt": b"x", "FragClip/FragClip.exe": b"MZ" + b"\0" * 4096})
    publish(server, make_release(server, "0.3.0", zip_data=evil))
    state = _install_error(packaged)
    assert state["error_code"] == "unsafe_archive"
    assert not (packaged["app"].parent / "evil.txt").exists() and not (packaged["app"].parent.parent / "evil.txt").exists()
    # archive that ships user data
    with_data = build_release_zip("0.3.0", extra_entries={"data/app.db": b"x"}, extra_manifest_entries=["data/app.db"])
    publish(server, make_release(server, "0.3.0", zip_data=with_data))
    state = _install_error(packaged)
    assert state["error_code"] == "unsafe_archive"


def test_install_refused_for_corrupted_zip(packaged):
    server = packaged["server"]
    publish(server, make_release(server, "0.3.0", zip_data=b"this is not a zip file at all"))
    state = _install_error(packaged)
    assert state["error_code"] == "bad_zip"


def test_install_refused_when_download_redirects_to_foreign_host(packaged):
    server = packaged["server"]
    rel = make_release(server, "0.3.0")
    asset = rel["assets"][0]
    server.set_bytes("/dl/v0.3.0/redirect", b"", status=302, headers={"Location": "http://evil.example/FragClip-0.3.0-win64.zip"})
    asset["browser_download_url"] = server.url("/dl/v0.3.0/redirect")
    publish(server, rel)
    state = _install_error(packaged)
    assert state["error_code"] == "download_failed" and "untrusted host" in state["error"]


def test_install_refused_when_helper_cannot_start(packaged, monkeypatch):
    server = packaged["server"]
    publish(server, make_release(server, "0.3.0"))

    def broken_launch(root, job):
        raise OSError("cannot start powershell")

    monkeypatch.setattr(updater, "launch_helper", broken_launch)
    state = run_install(packaged)
    assert state["phase"] == "error" and "cannot start powershell" in state["error"]
    assert not packaged["root"].exists() and not packaged["exits"]


def test_install_cancel_during_download_leaves_nothing_behind(packaged):
    server = packaged["server"]
    big = build_release_zip("0.3.0", extra_entries={"big.bin": os.urandom(320_000)}, extra_manifest_entries=["big.bin"])
    publish(server, make_release(server, "0.3.0", zip_data=big, chunk_delay=0.02))
    with TestClient(fastapi_app, base_url=BASE_URL) as client:
        assert client.post("/api/update/check").json()["available"]["version"] == "0.3.0"
        started = client.post("/api/update/install")
        assert started.status_code == 202
        assert wait_until(lambda: updater._snapshot()["phase"] == "downloading" and updater._snapshot()["progress"] > 0.02, timeout=10)
        res = client.post("/api/update/cancel")
        assert res.status_code == 200
        state = wait_phase(phases=("idle", "error", "restarting"))
        assert state["phase"] == "idle" and state["message"] == "Update cancelled."
        assert state["error"] is None and state["target_version"] is None
        assert not packaged["launched"] and not packaged["exits"]
        assert not packaged["root"].exists()
        assert (packaged["app"] / "FragClip.exe").read_bytes() == b"MZ" + b"old-exe" * 400
        # an update can be started again afterwards
        publish(server, make_release(server, "0.3.0"))
        assert client.post("/api/update/check").json()["check"]["ok"] is True
        again = client.post("/api/update/install")
        assert again.status_code == 202
        state = wait_phase()
        assert state["phase"] == "restarting" and len(packaged["launched"]) == 1


def test_install_clears_previous_error_when_retried(packaged):
    server = packaged["server"]
    publish(server, make_release(server, "0.3.0", digest_mode="none", include_sums=False))
    state = _install_error(packaged)
    assert state["error_code"] == "no_checksum"
    status = updater.update_status()
    assert status["install"]["phase"] == "error" and status["install"]["error"]
    # fix the release and retry: the error is cleared and the download starts fresh
    publish(server, make_release(server, "0.3.0"))
    updater.reset_for_tests()
    updater.check_for_update(manual=True)
    started = updater.start_install()
    assert started["install"]["phase"] == "starting"
    assert started["install"]["error"] is None and started["install"]["error_code"] is None
    state = wait_phase()
    assert state["phase"] == "restarting"


# --------------------------------------------------------------------------- #
# tools.http_download guards (reused by the updater)
# --------------------------------------------------------------------------- #
def test_http_download_size_limit_cancel_and_redirect_allowlist(fake_github, tmp_path):
    server = fake_github
    server.set_bytes("/dl/ok.zip", b"x" * 8000)
    server.set_bytes("/dl/redirect-ok", b"", status=302, headers={"Location": server.url("/dl/ok.zip")})
    server.set_bytes("/dl/redirect-evil", b"", status=302, headers={"Location": "http://evil.example/x.zip"})
    dest = tmp_path / "file.zip"
    tools.http_download(server.url("/dl/ok.zip"), dest, headers={"User-Agent": "FragClip-updater"}, max_bytes=8000, allow_url=updater.url_allowed)
    assert dest.read_bytes() == b"x" * 8000 and not dest.with_suffix(".zip.part").exists()
    headers = server.requests_for("/dl/ok.zip")[0]
    assert headers["user-agent"] == "FragClip-updater"
    # size limit
    dest2 = tmp_path / "big.zip"
    with pytest.raises(tools.ToolError) as err:
        tools.http_download(server.url("/dl/ok.zip"), dest2, max_bytes=4096, allow_url=updater.url_allowed)
    assert "size limit" in str(err.value)
    assert not dest2.exists() and not dest2.with_suffix(".zip.part").exists()
    # allowed redirect is followed and checked
    dest3 = tmp_path / "redirected.zip"
    tools.http_download(server.url("/dl/redirect-ok"), dest3, max_bytes=8000, allow_url=updater.url_allowed)
    assert dest3.read_bytes() == b"x" * 8000
    # redirect to a non-GitHub host is refused before any request is made to it
    dest4 = tmp_path / "evil.zip"
    with pytest.raises(tools.ToolError) as err:
        tools.http_download(server.url("/dl/redirect-evil"), dest4, allow_url=updater.url_allowed)
    assert "untrusted host" in str(err.value)
    # only the first hop (our redirector) was requested; the foreign target was never contacted
    assert [p for p, _ in server.requests].count("/dl/redirect-evil") == 1
    assert not dest4.exists()
    # cancel between chunks (bigger than one httpx chunk so progress is reported before the end)
    server.set_bytes("/dl/slow.zip", os.urandom(620_000), chunk_delay=0.01)
    flag = threading.Event()
    seen: list[float] = []

    def on_progress(p: float) -> None:
        seen.append(p)
        if p > 0.05:
            flag.set()

    dest5 = tmp_path / "slow.zip"
    with pytest.raises(tools.ToolError) as err:
        tools.http_download(server.url("/dl/slow.zip"), dest5, on_progress, allow_url=updater.url_allowed, should_cancel=flag.is_set)
    assert str(err.value) == "cancelled" and not dest5.exists() and not dest5.with_suffix(".zip.part").exists()


# --------------------------------------------------------------------------- #
# rollback fallback (item 1), PowerShell path (item 5)
# --------------------------------------------------------------------------- #
def test_python_fallback_rollback_only_deletes_absent_entries_and_survives_a_second_run(tmp_path):
    app = tmp_path / "app"
    (app / "_internal").mkdir(parents=True)
    (app / "data" / "clips").mkdir(parents=True)
    (app / "data" / "clips" / "c.mp4").write_bytes(b"user-clip")
    root = tmp_path / ".fragclip-update-x"
    backup = root / "backup"
    backup.mkdir(parents=True)
    # Old version: FragClip.exe, _internal, README.txt. New version: FragClip.exe, _internal, README.txt, update-manifest.json.
    entries = ["FragClip.exe", "_internal", "README.txt", "update-manifest.json"]
    for entry, old in (("FragClip.exe", b"MZ-old-exe"), ("_internal", b"old-dir"), ("README.txt", b"old readme")):
        target = backup / entry
        if isinstance(old, bytes) and entry == "_internal":
            (target / "web").mkdir(parents=True)
            (target / "old_only.dll").write_bytes(b"old-library")
        else:
            target.write_bytes(old)
    # "New" files currently placed in the app folder.
    (app / "FragClip.exe").write_bytes(b"MZ-new-exe")
    (app / "_internal").mkdir(exist_ok=True)
    (app / "_internal" / "new_only.txt").write_bytes(b"new")
    (app / "README.txt").write_bytes(b"new readme")
    (app / "update-manifest.json").write_text("{}", encoding="utf-8")
    (app / "RESTORE FRAGCLIP.cmd").write_text(updater._restore_cmd_text(app), encoding="ascii")
    journal = {"state": "verifying", "entries": entries, "absent": ["update-manifest.json"], "moved": entries,
               "exe_name": "FragClip.exe"}
    ok, error = updater._rollback_with_journal(app, root, journal)
    assert ok and error is None
    assert (app / "FragClip.exe").read_bytes() == b"MZ-old-exe"
    assert (app / "_internal" / "old_only.dll").read_bytes() == b"old-library"
    assert (app / "README.txt").read_bytes() == b"old readme"
    assert not (app / "update-manifest.json").exists() and not (app / "_internal" / "new_only.txt").exists()
    assert not (app / "RESTORE FRAGCLIP.cmd").exists()
    assert (app / "data" / "clips" / "c.mp4").read_bytes() == b"user-clip"
    # A second rollback (journal still lists the entries in `moved`, backup is already empty) must NOT
    # treat the restored old files as new-only files.
    ok2, error2 = updater._rollback_with_journal(app, root, journal)
    assert ok2 and error2 is None
    assert (app / "FragClip.exe").read_bytes() == b"MZ-old-exe"
    assert (app / "_internal" / "old_only.dll").read_bytes() == b"old-library"
    assert (app / "README.txt").read_bytes() == b"old readme"
    assert (app / "data" / "clips" / "c.mp4").read_bytes() == b"user-clip"


def test_powershell_exe_comes_from_the_real_system_directory_only(tmp_path, monkeypatch):
    real = updater.system32_dir()
    assert real == Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" or real.is_dir()
    assert (real / "WindowsPowerShell" / "v1.0" / "powershell.exe").is_file()
    # A fake powershell.exe in the current folder, early on PATH and under a poisoned SystemRoot is ignored.
    fake = tmp_path / "fake-bin"
    (fake / "WindowsPowerShell" / "v1.0").mkdir(parents=True)
    (fake / "powershell.exe").write_bytes(b"MZ-fake")
    (fake / "WindowsPowerShell" / "v1.0" / "powershell.exe").write_bytes(b"MZ-fake")
    monkeypatch.setenv("PATH", str(fake) + os.pathsep + os.environ.get("PATH", ""))
    monkeypatch.setenv("SystemRoot", str(fake))
    monkeypatch.setenv("windir", str(fake))
    monkeypatch.chdir(fake)

    def forbidden_which(*args, **kwargs):
        raise AssertionError("shutil.which must never be used to locate powershell.exe")

    monkeypatch.setattr(updater.shutil, "which", forbidden_which)
    exe = updater._powershell_exe()
    assert exe == str(real / "WindowsPowerShell" / "v1.0" / "powershell.exe")
    assert str(fake) not in exe
    restore = updater._restore_cmd_text(tmp_path / "FragClip")
    assert exe in restore and "%~dp0" in restore and "start \"\" /b" in restore
    assert restore.isascii()


def test_restore_cmd_name_is_never_a_program_entry():
    assert not updater.is_program_entry("RESTORE FRAGCLIP.cmd")
    assert not updater.is_program_entry("restore fragclip.cmd")
    assert updater.RESTORE_CMD_NAME == "RESTORE FRAGCLIP.cmd"
    assert updater.update_root(Path("C:/x/FragClip")).name.isascii()


# --------------------------------------------------------------------------- #
# packaged folder vs data fallback (item 6)
# --------------------------------------------------------------------------- #
def test_packaged_app_dir_and_startup_recovery_use_the_exe_folder_even_with_localappdata_fallback(tmp_path):
    app = tmp_path / "Portable FragClip"
    app.mkdir()
    (app / "FragClip.exe").write_bytes(b"MZ")
    (app / "data").write_text("a file where the data folder would be", encoding="utf-8")
    (app / "config").write_text("a file where the config folder would be", encoding="utf-8")
    local = tmp_path / "localappdata"
    driver = tmp_path / "frozen_driver.py"
    driver.write_text(
        "import json, sys\n"
        f"sys.path.insert(0, {str(REPO)!r})\n"
        "sys.frozen = True\n"
        f"sys.executable = {str(app / 'FragClip.exe')!r}\n"
        f"sys._MEIPASS = {str(app / '_internal')!r}\n"
        "from fragclip import config\n"
        "from fragclip.services import updater\n"
        "root = updater.update_root(config.ROOT)\n"
        "outcome, message = updater.startup_recovery(config.ROOT)\n"
        "print(json.dumps({'root': str(config.ROOT), 'data': str(config.DATA_DIR), 'config': str(config.CONFIG_DIR),"
        " 'app_dir': str(updater.app_dir()), 'packaged': updater.is_packaged_build(), 'recovery_root': str(root),"
        " 'outcome': outcome, 'message': message}))\n",
        encoding="utf-8",
    )
    env = {k: v for k, v in os.environ.items() if k not in ("FRAGCLIP_DATA", "FRAGCLIP_CONFIG")}
    env["LOCALAPPDATA"] = str(local)
    result = subprocess.run([sys.executable, str(driver)], capture_output=True, text=True, timeout=60, env=env)
    assert result.returncode == 0, result.stderr
    info = json.loads(result.stdout.strip().splitlines()[-1])
    assert info["packaged"] is True
    assert info["root"] == str(app.resolve())  # the folder of FragClip.exe
    # Data and config fell back to %LOCALAPPDATA%, but the app folder and recovery folder did not move.
    assert info["data"] == str(local / "FragClip" / "data")
    assert info["config"] == str(local / "FragClip" / "config")
    assert info["app_dir"] == info["root"]
    assert info["recovery_root"] == str(updater.update_root(app))
    assert info["outcome"] == "none"


# --------------------------------------------------------------------------- #
# legacy %TEMP%\fragclip-update-helper-* cleanup (item 7)
# --------------------------------------------------------------------------- #
def test_cleanup_removes_only_old_real_legacy_helper_folders(tmp_path, monkeypatch):
    import _winapi

    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(updater.tempfile, "gettempdir", lambda: str(temp))
    now = time.time()
    old_time = now - updater.TEMP_HELPER_MAX_AGE_S - 60
    old = temp / "fragclip-update-helper-old1"
    old.mkdir()
    (old / "helper.ps1").write_text("old", encoding="utf-8")
    fresh = temp / "fragclip-update-helper-fresh"
    fresh.mkdir()
    other = temp / "fragclip-update-helperX-old"
    other.mkdir()
    prefix_only = temp / "fragclip-update-helper-"
    prefix_only.mkdir()
    file_entry = temp / "fragclip-update-helper-file"
    file_entry.write_text("x", encoding="utf-8")
    for path in (old, other, prefix_only, file_entry):
        os.utime(path, (old_time, old_time))
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "keep.txt").write_text("keep", encoding="utf-8")
    junction = temp / "fragclip-update-helper-junction"
    _winapi.CreateJunction(str(victim), str(junction))
    # 1) only the old real folder with the exact pattern is removed
    assert updater.cleanup_old_helper_dirs(now=now) == ["fragclip-update-helper-old1"]
    assert not old.exists() and fresh.is_dir() and other.is_dir() and prefix_only.is_dir() and file_entry.is_file()
    assert junction.exists() and (victim / "keep.txt").is_file()
    # 2) even when "older than a day", a junction with that name is never followed or deleted
    fresh.rmdir()
    assert updater.cleanup_old_helper_dirs(now=now + 2 * updater.TEMP_HELPER_MAX_AGE_S) == []
    assert junction.exists() and (victim / "keep.txt").read_text(encoding="utf-8") == "keep"
    assert other.is_dir() and prefix_only.is_dir() and file_entry.is_file()


def test_start_auto_check_runs_legacy_cleanup_even_when_auto_check_is_off(tmp_path, monkeypatch):
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(updater.tempfile, "gettempdir", lambda: str(temp))
    old = temp / "fragclip-update-helper-old9"
    old.mkdir()
    os.utime(old, (time.time() - 2 * 86400, time.time() - 2 * 86400))
    config.save_settings({"auto_check_updates": False})
    monkeypatch.setattr(updater, "start_auto_check", REAL_START_AUTO_CHECK)
    stop = threading.Event()
    try:
        updater.start_auto_check(delay=0.01, tick=3600, stop_event=stop)
        assert not old.exists()
    finally:
        stop.set()


# --------------------------------------------------------------------------- #
# hand-over gate: no new jobs, last check before exit, clean shutdown (item 4)
# --------------------------------------------------------------------------- #
def _fake_abort_helper(monkeypatch, packaged, records: list):
    def fake_launch(root: Path, job: dict) -> int:
        packaged["launched"].append({"root": root, "job": job})

        def watcher() -> None:
            flag = Path(job["abort_flag"])
            deadline = time.time() + 15
            while time.time() < deadline:
                if flag.exists():
                    journal = updater._read_journal(root) or {}
                    journal["state"] = "aborted"
                    journal["error"] = "The update was cancelled before FragClip closed. Nothing was changed."
                    updater._write_journal(root, journal)
                    records.append(dict(journal))
                    return
                time.sleep(0.03)
        threading.Thread(target=watcher, daemon=True).start()
        return 54321

    monkeypatch.setattr(updater, "launch_helper", fake_launch)


def test_handover_refuses_new_jobs_and_cancels_safely_when_work_starts(packaged, monkeypatch):
    server, app = packaged["server"], packaged["app"]
    publish(server, make_release(server, "0.3.0"))
    records: list[dict] = []
    _fake_abort_helper(monkeypatch, packaged, records)
    monkeypatch.setattr(updater, "RESTART_EXIT_DELAY_S", 1.0)
    # The packaged fixture stubs busy_reason(); use the real one here so the final check really runs.
    monkeypatch.setattr(updater, "busy_reason", REAL_BUSY_REASON)
    # CS2 "starts" the moment the hand-over gate is active: only the last check before exit sees it.
    monkeypatch.setattr(tools, "cs2_running", lambda: updater.handover_active())
    # Do not let the accepted job after the cancelled hand-over touch the network: it completes at once.
    monkeypatch.setitem(jobs.HANDLERS, "tools_install", lambda job, ctx: {"installed": [], "tool": "hlae"})
    db.init_db()
    with TestClient(fastapi_app, base_url=BASE_URL) as client:
        assert client.post("/api/update/check").json()["available"]["version"] == "0.3.0"
        assert client.post("/api/update/install").status_code == 202
        assert wait_until(lambda: updater._snapshot()["phase"] == "restarting", timeout=15)
        assert updater.handover_active() is True and len(packaged["launched"]) == 1
        # From the hand-over on, new jobs are refused with a clear message ...
        refused = client.post("/api/tools/install", json={"tool": "hlae", "force": True})
        assert refused.status_code == 409
        assert refused.json()["code"] == "update_restarting"
        assert refused.json()["detail"] == updater.HANDOVER_MESSAGE
        with pytest.raises(updater.HandoverInProgress) as err:
            jobs.manager.submit("analyze", "Late job", "should never run")
        assert str(err.value) == updater.HANDOVER_MESSAGE
        assert db.count_queued_jobs() == 0 and db.running_job() is None
        # ... and the last check before exit finds work: the waiting helper is told to abort.
        state = wait_phase(("error",))
        assert state["phase"] == "error" and state["error_code"] == "busy"
        assert "cancelled before restarting" in state["error"] and "Counter-Strike 2 is running" in state["error"]
        assert "Nothing was changed" in state["error"]
        assert packaged["exits"] == [], "the app must not exit when work is running"
        assert records and records[0]["state"] == "aborted"  # helper saw abort flag instead of the app exiting
        assert updater.handover_active() is False
        assert not packaged["root"].exists()
        assert (app / "FragClip.exe").read_bytes() == b"MZ" + b"old-exe" * 400
        assert not (app / "RESTORE FRAGCLIP.cmd").exists()
        # The app is still alive and accepts jobs again (the job is queued and finishes right away).
        again = client.post("/api/tools/install", json={"tool": "hlae", "force": True})
        assert again.status_code == 202 and again.json()["job"]["status"] in ("queued", "running", "done")
        job_id = again.json()["job"]["id"]
        assert wait_until(lambda: (db.get_job(job_id)["status"] == "done") if db.get_job(job_id) else False, timeout=10)


def test_handover_stops_job_worker_and_flushes_database_before_exit(packaged, monkeypatch):
    server = packaged["server"]
    publish(server, make_release(server, "0.3.0"))
    events: list[str] = []
    original_stop = jobs.manager.stop
    original_checkpoint = db.checkpoint

    def stop_probe() -> None:
        events.append("stop")
        original_stop()

    def checkpoint_probe() -> None:
        events.append("checkpoint")
        thread = jobs.manager._thread
        assert thread is None or not thread.is_alive(), "job worker must be stopped before the database is flushed"
        original_checkpoint()

    def exit_probe() -> None:
        events.append("exit")
        packaged["exits"].append(time.time())

    monkeypatch.setattr(jobs.manager, "stop", stop_probe)
    monkeypatch.setattr(db, "checkpoint", checkpoint_probe)
    monkeypatch.setattr(updater, "_exit_process", exit_probe)
    db.init_db()
    with TestClient(fastapi_app, base_url=BASE_URL) as client:
        assert client.post("/api/update/check").json()["available"]["version"] == "0.3.0"
        assert client.post("/api/update/install").status_code == 202
        state = wait_phase()
        assert state["phase"] == "restarting"
        # Order on the way out: stop the job worker -> flush the database -> leave the process.
        assert events[:3] == ["stop", "checkpoint", "exit"]
        assert len(packaged["exits"]) == 1
        # The gate stays closed until the process is gone; cancelling is no longer possible.
        assert updater.handover_active() is True
        refused = client.post("/api/tools/install", json={"tool": "hlae", "force": True})
        assert refused.status_code == 409 and refused.json()["code"] == "update_restarting"
        assert client.post("/api/update/cancel").status_code == 409
