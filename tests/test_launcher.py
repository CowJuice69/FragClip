import json
import socket
import sys

from fragclip import config, launcher
from fragclip.services import render


def test_pick_port_skips_busy_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        port = busy.getsockname()[1]
        assert launcher.port_free("127.0.0.1", port) is False
        chosen = launcher.pick_port("127.0.0.1", port)
        assert chosen != port and chosen > port
        assert launcher.port_free("127.0.0.1", chosen) is True


def test_port_free_for_unused_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    assert launcher.port_free("127.0.0.1", port) is True
    assert launcher.port_free("127.0.0.1", 0) is False


def test_render_helper_flag_runs_the_desktop_launcher(tmp_path, monkeypatch):
    # the frozen exe must reach win_desktop instead of failing in argparse
    monkeypatch.setattr(config, "IS_FROZEN", True)
    spec = tmp_path / "launch.json"
    spec.write_text(json.dumps({
        "cmd": [sys.executable, "-c", "raise SystemExit(7)"], "cwd": str(tmp_path),
        "desktop": "FragClipTest", "log": str(tmp_path / "out.log"),
    }), encoding="utf-8")
    args = render.build_helper_args(spec)
    assert args[0] == sys.executable
    assert launcher.main(args[1:]) == 7


def test_render_helper_uses_module_from_source(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "IS_FROZEN", False)
    assert render.build_helper_args(tmp_path / "s.json")[1:3] == ["-m", "fragclip.services.win_desktop"]
