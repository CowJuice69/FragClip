from fastapi.testclient import TestClient

from fragclip.main import app
from fragclip.services import steam, tools
from fragclip.sharecode import encode_share_code

BASE_URL = "http://127.0.0.1:8765"


def test_api_flow(tmp_path, monkeypatch):
    # never hit the real Steam Web API / tasklist from unit tests
    monkeypatch.setattr(steam, "refresh_profile", lambda: None)
    monkeypatch.setattr(tools, "steam_running", lambda: False)
    monkeypatch.setattr(tools, "cs2_running", lambda: False)
    monkeypatch.setattr(tools, "gpu_name", lambda: "Test GPU")

    with TestClient(app, base_url=BASE_URL) as c:
        # health & status
        assert c.get("/api/health").json()["ok"] is True
        st = c.get("/api/status").json()
        assert st["steam"]["configured"] is False
        assert st["tools"]["agent"]["online"] is True

        # presets & settings
        presets = c.get("/api/presets").json()
        assert [p["id"] for p in presets["presets"]] == ["clean", "flash", "hype"]
        default = c.get("/api/settings").json()
        assert default["default_preset"] == "clean" and default["top_n"] == 5
        updated = c.put("/api/settings", json={"top_n": 3, "default_preset": "flash", "lead_in_s": 3.5}).json()
        assert updated["top_n"] == 3 and updated["default_preset"] == "flash" and updated["lead_in_s"] == 3.5
        assert c.put("/api/settings", json={"default_preset": "bogus"}).status_code == 422
        assert c.put("/api/settings", json={"top_n": 99}).status_code == 422

        # sync without credentials -> 400
        r = c.post("/api/steam/sync")
        assert r.status_code == 400 and "Credenciais" in r.json()["detail"]

        # credentials: only presence flags come back, never the secrets
        r = c.put("/api/steam/credentials", json={"auth_code": "AAAA-AAAAA-AAAA", "known_share_code": "not-a-code"})
        assert r.status_code == 400
        good_code = encode_share_code(3230642215713767580, 3230647599455273103, 55788)
        r = c.put("/api/steam/credentials", json={"auth_code": "AAAA-AAAAA-AAAA", "known_share_code": good_code})
        assert r.status_code == 200
        body = r.json()["steam"]
        assert body["auth_code_set"] is True and body["api_key_set"] is False and body["configured"] is False
        assert "auth_code" not in body and "api_key" not in body
        assert "AAAA-AAAAA-AAAA" not in r.text
        assert body["known_share_code"] == good_code

        # add match by share code
        code = encode_share_code(7700123456789012345, 7700999999999999999, 12345)
        assert c.post("/api/matches/code", json={"share_code": "nope"}).status_code == 400
        r = c.post("/api/matches/code", json={"share_code": code})
        assert r.status_code == 200
        m = r.json()["match"]
        assert m["id"] == "7700123456789012345" and m["status"] == "new" and m["has_demo"] is False
        assert m["share_code"] == code

        listing = c.get("/api/matches").json()["matches"]
        assert any(x["id"] == m["id"] for x in listing)

        detail = c.get(f"/api/matches/{m['id']}").json()
        assert detail["moments"] == [] and detail["teams"] is None and detail["demo"] is None

        # actions that require a demo / analysis
        assert c.post(f"/api/matches/{m['id']}/render", json={}).status_code == 409
        assert c.post(f"/api/matches/{m['id']}/analyze", json={}).status_code == 409
        assert c.get(f"/api/matches/{m['id']}/edl").status_code == 404

        # download without Steam -> needs_url 422 (UI then asks for a URL / upload)
        r = c.post(f"/api/matches/{m['id']}/download", json={})
        assert r.status_code == 422 and r.json()["needs_url"] is True
        r = c.post(f"/api/matches/{m['id']}/download", json={"url": "ftp://x"})
        assert r.status_code == 400

        # upload rejects non-demo files
        r = c.post("/api/matches/upload", files={"file": ("evil.dem", b"not a demo at all", "application/octet-stream")})
        assert r.status_code == 400
        r = c.post("/api/matches/upload", files={"file": ("notes.txt", b"hi", "text/plain")})
        assert r.status_code == 400

        # jobs / library / tools validation
        jobs = c.get("/api/jobs").json()
        assert jobs["jobs"] == [] and jobs["running"] is None and jobs["queued"] == 0
        assert c.get("/api/library").json()["clips"] == []
        assert c.delete("/api/library/c_missing").status_code == 404
        assert c.post("/api/tools/install", json={"tool": "bogus"}).status_code == 422

        # unknown match
        assert c.get("/api/matches/nope").status_code == 404
        assert c.get("/api/nope").status_code == 404


def test_cs2_replays_and_import(tmp_path, monkeypatch):
    from fragclip.services import ingest

    replays = tmp_path / "replays"
    replays.mkdir()
    fake_demo = replays / "match_demo_a.dem"
    fake_demo.write_bytes(b"PBDEMS2" + b"\x00" * 4096)
    (replays / "notes.txt").write_text("ignore me", encoding="utf-8")

    def fake_submit(*args, **kwargs):
        return {
            "id": 999, "type": "analyze", "status": "queued", "title": "", "subtitle": "", "progress": 0.0,
            "phase": "queued", "message": "", "match_id": kwargs.get("match_id"), "moment_id": None,
            "clip_id": None, "error": None, "created_at": "", "started_at": None, "finished_at": None,
        }

    monkeypatch.setattr(ingest, "cs2_replays_dir", lambda: replays)
    monkeypatch.setattr(ingest.jobs.manager, "submit", fake_submit)

    with TestClient(app, base_url=BASE_URL) as c:
        r = c.get("/api/cs2/replays")
        assert r.status_code == 200
        data = r.json()
        assert data["dir_exists"] is True
        assert [d["name"] for d in data["demos"]] == ["match_demo_a.dem"]

        r = c.post("/api/cs2/import", json={})
        assert r.status_code == 200
        body = r.json()
        assert body["found"] == 1 and len(body["imported"]) == 1 and body["skipped"] == 0
        m = body["imported"][0]["match"]
        assert m["source"] == "cs2" and m["has_demo"] is True and m["id"].startswith("up_")
        assert body["imported"][0]["job"]["id"] == 999

        # importing again skips by content hash (no duplicate match)
        r = c.post("/api/cs2/import", json={})
        body = r.json()
        assert body["imported"] == [] and body["skipped"] == 1

        # requesting a specific unknown name yields nothing
        r = c.post("/api/cs2/import", json={"names": ["other.dem"]})
        assert r.json()["found"] == 0

    # folder missing -> 404 for import, dir_exists false for listing
    monkeypatch.setattr(ingest, "cs2_replays_dir", lambda: tmp_path / "does-not-exist")
    with TestClient(app, base_url=BASE_URL) as c:
        assert c.get("/api/cs2/replays").json()["dir_exists"] is False
        r = c.post("/api/cs2/import", json={})
        assert r.status_code == 404


def test_spa_fallback_and_maps(monkeypatch):
    with TestClient(app, base_url=BASE_URL) as c:
        r = c.get("/partidas")
        assert r.status_code == 200
        assert "text/html" in r.headers["content-type"]
        # /api unknown paths must stay JSON 404
        assert c.get("/api/definitely-not-here").status_code == 404
