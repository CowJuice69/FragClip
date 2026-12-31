"""Real end-to-end swap with the packaged portable build (dist/FragClip/FragClip.exe) in a temp copy.

Skipped when the portable build has not been built (`scripts/build_release.py`). Nothing here
touches the real FragClip data: the app runs from a temp copy with its own data/ and config/,
and every process is started by this test and stopped by it.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

import pytest

from fragclip import config
from fragclip.services import updater

REPO = Path(__file__).resolve().parents[1]
BUILD = REPO / "dist" / "FragClip"
EXE = BUILD / "FragClip.exe"
MANIFEST = BUILD / "update-manifest.json"
HELPER_IN_BUILD = BUILD / "_internal" / "fragclip" / "update_helper.ps1"

pytestmark = pytest.mark.skipif(
    not (EXE.is_file() and MANIFEST.is_file() and HELPER_IN_BUILD.is_file()),
    reason="portable build not present (run scripts/build_release.py first)",
)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_for(predicate, timeout: float = 120.0, interval: float = 0.3):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    return predicate()


def health(port: int) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=3) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None


def get_json(port: int, path: str) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=3) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None


def kill_tree(pid: int | None) -> None:
    if not pid:
        return
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=20)


def listener_pid(port: int) -> int | None:
    """PID of the process listening on a local port (started by the helper during this test)."""
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             f"(Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1).OwningProcess"],
            capture_output=True, text=True, timeout=20,
        ).stdout.strip()
        return int(out) if out.isdigit() else None
    except Exception:  # noqa: BLE001
        return None


MARKERS = {
    "data/clips/c_keep.mp4": b"user-clip-bytes",
    "data/demos/keep.dem": b"PBDEMS2-user-demo",
    "data/tools/ffmpeg/bin/ffmpeg.exe": b"MZ-user-ffmpeg-tool",
    "data/tools/hlae/HLAE.exe": b"MZ-user-hlae-tool",
    "config/settings.local.json": b'{"top_n": 3, "default_preset": "flash"}',
    "config/credentials.local.json": b'{"steam": {"api_key": "user-secret"}}',
}


def prepare_real_swap(tmp_path: Path, *, break_new_exe: bool = False) -> dict:
    base = tmp_path / "Frag Clip – tëst (ü)"
    old_app = base / "old" / "FragClip"
    new_src = base / "src-new" / "FragClip"
    old_app.parent.mkdir(parents=True)
    new_src.parent.mkdir(parents=True)
    shutil.copytree(BUILD, old_app)
    shutil.copytree(BUILD, new_src)
    manifest = json.loads((old_app / "update-manifest.json").read_text(encoding="utf-8"))
    assert manifest["version"] == config.VERSION
    # Old copy has a marker file that the new version does not ship; new copy has new readme + marker.
    (old_app / "_internal" / "old_only_probe.txt").write_bytes(b"old-only")
    (new_src / "_internal" / "new_only_probe.txt").write_bytes(b"new-only")
    (new_src / "README.txt").write_bytes(b"new build readme")
    (old_app / "PROGRAM_FREE_USER_NOTE.txt").write_bytes(b"user note next to the exe")
    for rel, data in MARKERS.items():
        target = old_app / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    if break_new_exe:
        # A broken new executable: Windows cannot start it, the helper must roll back.
        (new_src / "FragClip.exe").write_bytes(b"MZ" + b"\0" * 5000)
    old_exe_time = (old_app / "FragClip.exe").stat().st_mtime_ns
    return {
        "base": base, "old_app": old_app, "new_src": new_src, "manifest": manifest,
        "port": free_port(), "old_exe_time": old_exe_time,
    }


def start_old_app(old_app: Path, port: int, env: dict[str, str]) -> subprocess.Popen:
    proc = subprocess.Popen(
        [str(old_app / "FragClip.exe"), "--no-browser", "--port", str(port)],
        cwd=str(old_app), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    info = wait_for(lambda: health(port), timeout=90, interval=0.4)
    assert info and info.get("version") == config.VERSION, "the packaged FragClip.exe did not become healthy"
    return proc


def app_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in ("FRAGCLIP_DATA", "FRAGCLIP_CONFIG", "FRAGCLIP_UPDATE_TOKEN", "FRAGCLIP_PORT")}
    return env


def stage_and_launch(prep: dict, old_proc: subprocess.Popen) -> Path:
    old_app, new_src, port = prep["old_app"], prep["new_src"], prep["port"]
    entries = prep["manifest"]["entries"]
    root = updater.update_root(old_app)
    root.mkdir(parents=True)
    shutil.copyfile(HELPER_IN_BUILD, root / "helper.ps1")
    stage = root / "new"
    stage.mkdir()
    for entry in entries:
        src = new_src / entry
        if src.is_dir():
            shutil.copytree(src, stage / entry)
        else:
            shutil.copyfile(src, stage / entry)
    token = "real-swap-token"
    restore_cmd = str(old_app / updater.RESTORE_CMD_NAME)
    abort_flag = str(root / updater.ABORT_FLAG_NAME)
    journal = {
        "id": token, "state": "armed", "app_dir": str(old_app), "old_pid": old_proc.pid,
        "old_create_time": updater.process_create_time(old_proc.pid), "old_version": config.VERSION,
        "new_version": config.VERSION, "entries": entries, "exe_name": "FragClip.exe",
        "moved": [], "absent": [], "placed": [], "helper_pid": None, "helper_create_time": 0, "armed_at": time.time(),
        "error": None, "port": port, "health_url": f"http://127.0.0.1:{port}/api/health",
        "restore_cmd": restore_cmd, "abort_flag": abort_flag,
    }
    updater._write_journal(root, journal)
    job = {
        "mode": "swap", "id": token, "root": str(root), "journal": str(root / "journal.json"),
        "log": str(root / "helper.log"), "app_dir": str(old_app), "stage_dir": str(stage),
        "backup_dir": str(root / "backup"), "entries": entries, "exe_name": "FragClip.exe",
        "wait_pid": old_proc.pid, "wait_create_time": journal["old_create_time"], "wait_timeout_s": 30,
        "launch_args": ["--no-browser", "--port", str(port)],
        "health_url": f"http://127.0.0.1:{port}/api/health", "expected_version": config.VERSION,
        "rollback_version": config.VERSION, "health_timeout_s": 90,
        "restore_cmd": restore_cmd, "restore_job": str(root / updater.RESTORE_JOB_NAME), "abort_flag": abort_flag,
    }
    updater.launch_helper(root, job)
    # The helper is waiting for the exact old PID; the running app exits (here: the test stops
    # the process it started, which plays the part of the app's own os._exit after hand-over).
    assert wait_for(lambda: bool((j := updater._read_journal(root)) and j.get("helper_pid")), timeout=20, interval=0.1)
    old_proc.kill()
    old_proc.wait(timeout=20)
    return root


def diagnostics(root: Path) -> str:
    parts = []
    for name in ("helper.log", "journal.json"):
        path = root / name
        if path.is_file():
            parts.append(f"--- {name} ---\n" + path.read_text(encoding="utf-8", errors="replace")[-3000:])
    return "\n".join(parts)


def test_real_release_zip_passes_safe_extraction(tmp_path):
    """The zip produced by scripts/build_release.py must pass the updater's archive checks."""
    zip_path = REPO / "dist" / f"FragClip-{config.VERSION}-win64.zip"
    if not zip_path.is_file():
        pytest.skip("release zip not built")
    manifest = updater.extract_release_zip(zip_path, tmp_path / "new", config.VERSION)
    assert manifest["app"] == "FragClip" and manifest["version"] == config.VERSION and manifest["exe"] == "FragClip.exe"
    assert manifest["entries"] == json.loads(MANIFEST.read_text(encoding="utf-8"))["entries"]
    for entry in ("FragClip.exe", "_internal", "README.txt", "LICENSE", "THIRD_PARTY_NOTICES.txt", "MAP_CREDITS.md", "update-manifest.json"):
        assert entry in manifest["entries"] and (tmp_path / "new" / entry).exists()
    assert not (tmp_path / "new" / "data").exists() and not (tmp_path / "new" / "config").exists()
    assert (tmp_path / "new" / "_internal" / "fragclip" / "update_helper.ps1").is_file()
    shutil.rmtree(tmp_path / "new")


def test_real_packaged_build_swap_in_temp_copy(tmp_path):
    prep = prepare_real_swap(tmp_path)
    old_app, port = prep["old_app"], prep["port"]
    old_proc = start_old_app(old_app, port, app_env())
    root = None
    try:
        root = stage_and_launch(prep, old_proc)
        finished = wait_for(
            lambda: not root.exists() or (updater._read_journal(root) or {}).get("state") in ("rolled_back", "failed", "aborted"),
            timeout=150, interval=0.4,
        )
        if not finished or root.exists():
            raise AssertionError("real swap did not finish cleanly:\n" + (diagnostics(root) if root.exists() else ""))
        # New program files are in place, old-only ones are gone, backup/journal are removed.
        assert (old_app / "README.txt").read_bytes() == b"new build readme"
        assert (old_app / "_internal" / "new_only_probe.txt").read_bytes() == b"new-only"
        assert not (old_app / "_internal" / "old_only_probe.txt").exists()
        assert (old_app / "FragClip.exe").stat().st_mtime_ns != prep["old_exe_time"]
        assert not (old_app / "RESTORE FRAGCLIP.cmd").exists()  # visible restore helper removed after success
        # User data inside the app folder and other user files are untouched.
        for rel, data in MARKERS.items():
            assert (old_app / rel).read_bytes() == data, f"user data changed: {rel}"
        assert (old_app / "PROGRAM_FREE_USER_NOTE.txt").read_bytes() == b"user note next to the exe"
        assert (old_app / "data" / "app.db").is_file()
        # The new version was started by the helper and answers on the same port.
        info = wait_for(lambda: health(port), timeout=30, interval=0.4)
        assert info and info.get("version") == config.VERSION
        # It is a real running FragClip.exe from the app folder.
        pid = listener_pid(port)
        assert pid
    finally:
        kill_tree(listener_pid(port))
        if old_proc.poll() is None:
            old_proc.kill()


def test_real_packaged_build_failed_swap_restores_old_version(tmp_path):
    prep = prepare_real_swap(tmp_path, break_new_exe=True)
    old_app, port = prep["old_app"], prep["port"]
    old_proc = start_old_app(old_app, port, app_env())
    root = None
    try:
        root = stage_and_launch(prep, old_proc)

        def settled() -> str | None:
            # Either the journal still shows the finished rollback, or the restarted old app has
            # already consumed it (it reads the journal at startup and removes the update folder).
            if not root.exists():
                return "gone"
            state = (updater._read_journal(root) or {}).get("state")
            return state if state in ("rolled_back", "rollback_failed") else None

        result = wait_for(settled, timeout=150, interval=0.25)
        if result == "rollback_failed":
            raise AssertionError("rollback did not complete:\n" + (diagnostics(root) if root.exists() else ""))
        assert result in ("gone", "rolled_back"), f"rollback did not complete: {result!r}"
        # The broken new exe was removed and the original program files are back.
        assert (old_app / "FragClip.exe").stat().st_mtime_ns == prep["old_exe_time"]
        assert (old_app / "_internal" / "old_only_probe.txt").read_bytes() == b"old-only"
        assert not (old_app / "_internal" / "new_only_probe.txt").exists()
        assert (old_app / "README.txt").read_bytes() != b"new build readme"
        assert not (old_app / "RESTORE FRAGCLIP.cmd").exists()  # removed after the completed rollback
        for rel, data in MARKERS.items():
            assert (old_app / rel).read_bytes() == data, f"user data changed: {rel}"
        # The previous version was started again by the helper and answers health.
        info = wait_for(lambda: health(port), timeout=40, interval=0.4)
        assert info and info.get("version") == config.VERSION
        pid = listener_pid(port)
        assert pid and pid != old_proc.pid
        # The restarted old app itself consumed the rolled-back journal: it cleaned the update
        # folder beside the app and reports the rollback over its own API (shown in the UI).
        assert wait_for(lambda: not root.exists(), timeout=20, interval=0.2), diagnostics(root)
        status = get_json(port, "/api/update")
        assert status and status["install"]["phase"] == "error" and status["install"]["error_code"] == "rolled_back", status
        assert "restored" in status["install"]["error"] and config.VERSION in status["install"]["error"], status
    finally:
        kill_tree(listener_pid(port))
        if old_proc.poll() is None:
            old_proc.kill()
