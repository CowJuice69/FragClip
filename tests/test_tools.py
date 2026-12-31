import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from fragclip import config
from fragclip.main import app
from fragclip.services import jobs, tools


def test_reinstall_needs_force(monkeypatch):
    installed = {name: {"ok": True} for name in ("hlae", "ffmpeg", "plugin")}
    monkeypatch.setattr(tools, "tools_status", lambda: installed)
    submitted = []
    monkeypatch.setattr(jobs.manager, "submit", lambda *a, **k: submitted.append((a, k)) or {"id": 1})
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        assert c.post("/api/tools/install", json={"tool": "hlae"}).status_code == 400
        assert submitted == []
        assert c.post("/api/tools/install", json={"tool": "hlae", "force": True}).status_code == 202
        assert c.post("/api/tools/install", json={"tool": "bogus", "force": True}).status_code == 422
    (args, kwargs), = submitted
    assert args[1] == "Reinstalando HLAE" and kwargs["payload"] == {"tool": "hlae", "force": True}


def test_force_reaches_only_the_requested_installer(monkeypatch):
    calls = []
    for name in ("hlae", "ffmpeg", "plugin"):
        monkeypatch.setattr(tools, f"{name}_info", lambda: {"ok": True})
        monkeypatch.setattr(tools, f"install_{name}", lambda progress=None, _n=name: calls.append(_n))
    row = {"payload_json": json.dumps({"tool": "hlae"})}
    ctx = type("Ctx", (), {"update": lambda self, *a, **k: None})()
    assert jobs.handle_tools(row, ctx)["installed"] == []
    row = {"payload_json": json.dumps({"tool": "hlae", "force": True})}
    assert jobs.handle_tools(row, ctx)["installed"] == ["hlae"]
    assert calls == ["hlae"]


@pytest.mark.parametrize("damaged", [True, False])
def test_damaged_download_keeps_the_installed_hlae(tmp_path, monkeypatch, damaged):
    monkeypatch.setattr(config, "TOOLS_DIR", tmp_path)
    current = tmp_path / "hlae" / "HLAE.exe"
    current.parent.mkdir()
    current.write_bytes(b"old")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("HLAE.exe", b"new")
    data = buf.getvalue()[:20] if damaged else buf.getvalue()

    class Release:
        def raise_for_status(self):
            pass

        def json(self):
            return {"tag_name": "v9", "assets": [{"name": "hlae.zip", "browser_download_url": "http://x/hlae.zip"}]}

    monkeypatch.setattr(tools.httpx, "get", lambda *a, **k: Release())
    monkeypatch.setattr(tools, "http_download", lambda url, dest, *a, **k: dest.write_bytes(data))
    if damaged:
        with pytest.raises(tools.ToolError):
            tools.install_hlae()
        assert current.read_bytes() == b"old"
    else:
        tools.install_hlae()
        assert current.read_bytes() == b"new"
