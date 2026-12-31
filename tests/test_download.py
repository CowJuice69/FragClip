import json

import pytest

from fragclip import db
from fragclip.main import api_match_download
from fragclip.services import demo_io, jobs, tools
from fragclip.sharecode import encode_share_code


@pytest.fixture
def match(monkeypatch):
    db.init_db()
    monkeypatch.setattr(tools, "steam_running", lambda: True)

    def expired(*args, **kwargs):
        raise demo_io.DemoExpiredError("404")

    monkeypatch.setattr(demo_io, "download_demo", expired)
    match_id = "7700123456789012399"
    db.insert_match(match_id, share_code=encode_share_code(int(match_id), 7700999999999999999, 12345))
    yield match_id
    conn = db.connect()
    conn.execute("DELETE FROM matches WHERE id=?", (match_id,))
    conn.commit()
    conn.close()


def _download(match_id, payload):
    ctx = type("Ctx", (), {"update": lambda self, *a, **k: None})()
    with pytest.raises(RuntimeError):
        jobs.handle_download({"match_id": match_id, "payload_json": json.dumps(payload)}, ctx)
    return db.get_match(match_id)["error"]


def test_failed_pasted_url_keeps_automatic_download_available(match, monkeypatch):
    error = _download(match, {"url": "http://example.test/typo.dem"})
    assert error != "expired" and "URL you entered" in error
    monkeypatch.setattr(jobs.manager, "submit", lambda *a, **k: {"id": 1, "payload": k["payload"]})
    assert api_match_download(match, None) == {"job": {"id": 1, "payload": {}}}
    # matches already marked by older versions are not stuck either
    db.update_match(match, error="expired")
    assert api_match_download(match, None)["job"]["id"] == 1


def test_expired_valve_link_is_still_marked_expired(match):
    db.update_match(match, demo_url="http://replay1.valve.net/730/x.dem.bz2")
    assert _download(match, {}) == "expired"
