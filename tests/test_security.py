from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fragclip import config
from fragclip.main import app


@pytest.fixture
def client():
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        yield c


@pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost:8791", "127.0.0.1", "[::1]:8765"])
def test_own_ui_is_allowed_on_any_port(client, host):
    headers = {"Host": host, "Origin": f"http://{host}"}
    assert client.get("/api/health", headers=headers).status_code == 200
    assert client.put("/api/settings", json={"top_n": 5}, headers=headers).status_code == 200


@pytest.mark.parametrize("origin", ["http://localhost:5173", "http://127.0.0.1:5173"])
def test_vite_dev_proxy_is_allowed_only_from_source(client, monkeypatch, origin):
    # changeOrigin rewrites Host but keeps the browser Origin
    headers = {"Host": "127.0.0.1:8765", "Origin": origin}
    assert client.put("/api/settings", json={"top_n": 5}, headers=headers).status_code == 200
    monkeypatch.setattr(config, "IS_FROZEN", True)
    assert client.put("/api/settings", json={"top_n": 5}, headers=headers).status_code == 403


@pytest.mark.parametrize("host", ["evil.example:8765", "127.0.0.1.evil.example", "127.0.0.1:8765@evil.example", ""])
def test_dns_rebinding_host_is_blocked(client, host):
    assert client.get("/api/matches", headers={"Host": host}).status_code == 403


@pytest.mark.parametrize("origin", ["http://evil.example", "null", "http://127.0.0.1:9999", "https://127.0.0.1:8765"])
def test_cross_site_writes_are_blocked(client, origin):
    headers = {"Origin": origin}
    assert client.post("/api/tools/install", headers=headers).status_code == 403
    files = {"file": ("a.dem", b"PBDEMS2" + b"\0" * 5000)}
    assert client.post("/api/matches/upload", files=files, headers=headers).status_code == 403
    assert client.get("/api/jobs").json()["jobs"] == []


def test_configured_host_name_is_allowed(client, monkeypatch):
    monkeypatch.setattr(config, "HOST", "Meu-PC")
    assert client.get("/api/health", headers={"Host": "meu-pc:8765"}).status_code == 200


@pytest.mark.parametrize("path", [
    "/%5C%5Cevilhost%5Cshare%5Cx", "/%2F%2Fevilhost/share/x", "/C:/Windows/win.ini", "/a%00b",
])
def test_spa_never_resolves_paths_outside_dist(client, monkeypatch, tmp_path, path):
    (tmp_path / "index.html").write_text("ok", encoding="utf-8")
    monkeypatch.setattr(config, "WEB_DIST", tmp_path)
    resolved = []
    original = Path.resolve
    monkeypatch.setattr(Path, "resolve", lambda self, *a, **k: resolved.append(str(self)) or original(self, *a, **k))
    assert client.get(path).status_code == 404
    assert resolved == []
    assert client.get("/partidas/abc").text == "ok"
