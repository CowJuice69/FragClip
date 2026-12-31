import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient

from fragclip.main import app
from fragclip.services import render, tools, win_job

ORIGINAL = b"// caf\xe9 build 1\r\n\t\t\tGame_LowViolence\tcsgo_lv\r\n\t\t\tGame\tcsgo\r\n\t\t\tGame\tcore\r\n"


@pytest.fixture
def cs2(tmp_path):
    folder = tmp_path / "cs2"
    gameinfo = folder / "game" / "csgo" / "gameinfo.gi"
    gameinfo.parent.mkdir(parents=True)
    gameinfo.write_bytes(ORIGINAL)
    (tmp_path / "server.dll").write_bytes(b"dll")
    return folder, gameinfo, tmp_path / "server.dll"


def _leftovers(gameinfo):
    return sorted(p.name for p in gameinfo.parent.iterdir())


@pytest.mark.parametrize("content", [ORIGINAL, ORIGINAL.replace(b"\r\n", b"\n")])
def test_plugin_round_trip_restores_exact_bytes(cs2, content):
    folder, gameinfo, dll = cs2
    gameinfo.write_bytes(content)
    render.install_plugin(folder, dll)
    assert b"Game\tcsgo/csdm" in gameinfo.read_bytes()
    assert (folder / "game/csgo/csdm/bin/server.dll").is_file()
    render.uninstall_plugin(folder)
    assert gameinfo.read_bytes() == content
    assert _leftovers(gameinfo) == ["gameinfo.gi"]


def test_cs2_update_is_never_overwritten_by_an_old_backup(cs2):
    folder, gameinfo, dll = cs2
    render.install_plugin(folder, dll)  # FragClip dies here
    updated = ORIGINAL.replace(b"build 1", b"build 2")
    gameinfo.write_bytes(updated)
    render.uninstall_plugin(folder)
    assert gameinfo.read_bytes() == updated

    # same thing, but the next event is another recording
    gameinfo.with_name("gameinfo.gi.fragclip.bak").write_bytes(ORIGINAL)
    render.install_plugin(folder, dll)
    render.uninstall_plugin(folder)
    assert gameinfo.read_bytes() == updated


def test_startup_recovers_an_interrupted_render(cs2, monkeypatch):
    folder, gameinfo, dll = cs2
    monkeypatch.setattr(tools, "find_cs2_folder", lambda: folder)
    render.install_plugin(folder, dll)
    monkeypatch.setattr(tools, "cs2_running", lambda: True)
    assert render.recover_interrupted_render() is False
    monkeypatch.setattr(tools, "cs2_running", lambda: False)
    with TestClient(app, base_url="http://127.0.0.1:8765"):
        assert gameinfo.read_bytes() == ORIGINAL
        assert _leftovers(gameinfo) == ["gameinfo.gi"]


def test_startup_leaves_plugins_installed_by_other_apps(cs2, monkeypatch):
    folder, gameinfo, dll = cs2
    monkeypatch.setattr(tools, "find_cs2_folder", lambda: folder)
    foreign = ORIGINAL.replace(b"Game\tcsgo\r\n", b"Game\tcsgo/csdm\r\n\t\t\tGame\tcsgo\r\n")
    gameinfo.write_bytes(foreign)
    assert render.recover_interrupted_render() is False
    assert gameinfo.read_bytes() == foreign


def _fake_tools(monkeypatch, tmp_path, cs2):
    folder, _, dll = cs2
    hlae = tmp_path / "hlae" / "HLAE.exe"
    (hlae.parent / "x64").mkdir(parents=True)
    (hlae.parent / "x64" / "AfxHookSource2.dll").write_bytes(b"x")
    exe = tmp_path / "bin" / "cs2.exe"
    exe.parent.mkdir()
    monkeypatch.setattr(tools, "find_cs2_folder", lambda: folder)
    monkeypatch.setattr(tools, "cs2_exe", lambda: exe)
    monkeypatch.setattr(tools, "find_hlae", lambda: hlae)
    monkeypatch.setattr(tools, "find_plugin", lambda: dll)
    monkeypatch.setattr(tools, "find_ffmpeg", lambda: tmp_path / "ffmpeg.exe")
    monkeypatch.setattr(tools, "steam_running", lambda: True)


PLAN = {"name": "clip_01", "start_tick": 2000, "end_tick": 2100, "slot": 1, "featured_steamid": "1"}
# stands in for HLAE: starts a long-lived child (the "game") and exits
LOADER = (
    "import subprocess,sys; p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(120)']);"
    "open(sys.argv[1],'w').write(str(p.pid))"
)


def test_render_refuses_to_start_while_cs2_is_open(cs2, tmp_path, monkeypatch):
    _fake_tools(monkeypatch, tmp_path, cs2)
    monkeypatch.setattr(tools, "cs2_running", lambda: True)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not launch")))
    with pytest.raises(render.RenderError, match="Feche o jogo"):
        render.record(tmp_path / "a.dem", [PLAN], tmp_path / "work")
    assert cs2[1].read_bytes() == ORIGINAL


def test_timeout_ends_only_the_processes_of_the_recording(cs2, tmp_path, monkeypatch):
    _fake_tools(monkeypatch, tmp_path, cs2)
    pid_file = tmp_path / "pid"
    monkeypatch.setattr(render, "build_helper_args", lambda spec: [sys.executable, "-c", LOADER, str(pid_file)])
    # the stand-in game is a python process; so is the "user's game" started outside the recording
    game = win_job._image_name(__import__("os").getpid())
    monkeypatch.setattr(render, "GAME_PROCESS", game)
    outsider = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    try:
        with pytest.raises(render.RenderError, match="Tempo esgotado"):
            render.record(tmp_path / "a.dem", [PLAN], tmp_path / "work", timeout_s=4)
        assert win_job._image_name(int(pid_file.read_text())) == ""
        assert outsider.poll() is None
    finally:
        outsider.kill()
        outsider.wait()
    assert cs2[1].read_bytes() == ORIGINAL
    assert _leftovers(cs2[1]) == ["gameinfo.gi"]


def test_group_dies_with_its_owner(tmp_path):
    group = win_job.ProcessGroup()
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    try:
        group.assign(proc)
        assert proc.pid in group.pids()
        group.close()  # what Windows does when FragClip exits or crashes
        assert proc.wait(timeout=10) is not None
    finally:
        if proc.poll() is None:
            proc.kill()
