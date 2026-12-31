"""End-to-end tests of the real PowerShell swap helper (fragclip/update_helper.ps1).

Only temp folders and tiny local stand-ins are used: every "app" here is a .cmd launcher that
runs a small Python HTTP server answering /api/health with a fixed version. Nothing outside
pytest's temp folders is touched and every process started here is stopped by the test.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from fragclip import config
from fragclip.services import updater

REPO = Path(__file__).resolve().parents[1]

STANDIN_SRC = r'''
import argparse, json, os, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

p = argparse.ArgumentParser()
p.add_argument("--version", default="0.0.0")
p.add_argument("--pidfile", default="")
p.add_argument("--mode", default="serve")  # serve | fail | hang
p.add_argument("--lifetime", type=float, default=45.0)
p.add_argument("--port", type=int, default=0)
p.add_argument("--no-browser", action="store_true")
args, _unknown = p.parse_known_args()
if args.pidfile:
    with open(args.pidfile, "w", encoding="utf-8") as fh:
        fh.write(str(os.getpid()))
if args.mode == "fail":
    sys.exit(3)
if args.mode == "hang":
    import time
    time.sleep(args.lifetime)
    sys.exit(0)

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"ok": True, "version": args.version}).encode("utf-8")
        self.send_response(200 if self.path == "/api/health" else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass

server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
threading.Timer(args.lifetime, lambda: os._exit(0)).start()
server.serve_forever()
'''


@pytest.fixture(scope="module")
def standin(tmp_path_factory):
    base = tmp_path_factory.mktemp("fc_standin")
    script = base / "standin.py"
    script.write_text(STANDIN_SRC, encoding="utf-8")
    return base, script


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_for(predicate, timeout: float = 45.0, interval: float = 0.15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    return predicate()


def health(port: int) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None


def kill_pidfile(pidfile: Path) -> None:
    """Stop a stand-in started by the helper on behalf of this test (and its cmd.exe parent)."""
    try:
        pid = int(pidfile.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=15)


def write_launcher(path: Path, script: Path, *, version: str, pidfile: Path, mode: str = "serve") -> None:
    content = (
        "@echo off\r\n"
        f'"{sys.executable}" "{script}" --version {version} --pidfile "{pidfile}" --mode {mode} '
        "--lifetime 60 %*\r\n"
    )
    path.write_text(content, encoding="ascii")


def make_user_data(app: Path) -> dict[str, bytes]:
    """User data inside the app folder that an update must never touch."""
    files = {
        "data/app.db": b"SQLITE-user-database",
        "data/clips/c_1.mp4": b"clip-bytes",
        "data/clips/thumbs/c_1.jpg": b"thumb-bytes",
        "data/demos/123.dem": b"PBDEMS2-demo",
        "data/state.json": b'{"steam_signin": {"steamid": "76561198000000000"}}',
        "data/tools/hlae/HLAE.exe": b"MZ-hlae-tool",
        "data/tools/ffmpeg/bin/ffmpeg.exe": b"MZ-ffmpeg-tool",
        "data/logs/app.log": b"log line",
        "config/credentials.local.json": b'{"steam": {"api_key": "secret"}}',
        "config/settings.local.json": b'{"top_n": 3}',
        "notes.txt": b"not a program file",
    }
    for rel, data in files.items():
        target = app / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return files


def snapshot_files(folder: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(folder)).replace("\\", "/"): p.read_bytes()
        for p in sorted(folder.rglob("*")) if p.is_file()
    }


def prepare_env(tmp_path: Path, standin, *, app_name: str = "FragClip", old_mode: str = "serve") -> dict:
    """Build an app folder (old version), staged new version, update root and job description."""
    base, script = standin
    run_dir = tmp_path / "Frag Clip – tëst (ü)"  # spaces and non-ASCII in the path
    app = run_dir / app_name
    app.mkdir(parents=True)
    old_pid = base / f"old_{time.time_ns()}.pid"
    new_pid = base / f"new_{time.time_ns()}.pid"
    write_launcher(app / "FragClip.cmd", script, version="0.2.0", pidfile=old_pid, mode=old_mode)
    (app / "_internal" / "web" / "dist").mkdir(parents=True)
    (app / "_internal" / "web" / "dist" / "index.html").write_bytes(b"old-ui")
    (app / "_internal" / "old_only.dll").write_bytes(b"old-only-library")
    (app / "README.txt").write_bytes(b"old readme")
    user_data = make_user_data(app)
    root = updater.update_root(app)
    root.mkdir(parents=True)
    shutil.copyfile(REPO / "fragclip" / "update_helper.ps1", root / "helper.ps1")
    stage = root / "new"
    (stage / "_internal" / "web" / "dist").mkdir(parents=True)
    (stage / "_internal" / "web" / "dist" / "index.html").write_bytes(b"new-ui")
    (stage / "_internal" / "new_only.txt").write_bytes(b"new-only-file")
    write_launcher(stage / "FragClip.cmd", script, version="0.9.0", pidfile=new_pid)
    (stage / "README.txt").write_bytes(b"new readme")
    entries = ["FragClip.cmd", "_internal", "README.txt", "update-manifest.json"]
    (stage / "update-manifest.json").write_text(
        json.dumps({"app": "FragClip", "version": "0.9.0", "exe": "FragClip.cmd", "entries": entries}),
        encoding="utf-8",
    )
    port = free_port()
    return {
        "base": base, "script": script, "run_dir": run_dir, "app": app, "root": root, "stage": stage,
        "entries": entries, "old_pidfile": old_pid, "new_pidfile": new_pid, "port": port,
        "user_data": user_data, "wait_pidfile": new_pid, "token": "tok-" + os.urandom(8).hex(),
    }


def start_dying_process(seconds: float = 0.6) -> subprocess.Popen:
    """A process this test starts that exits by itself: stands in for the old app closing."""
    return subprocess.Popen([sys.executable, "-c", f"import time; time.sleep({seconds})"])


def swap_job(env: dict, old_proc: subprocess.Popen, *, health_timeout_s: float = 8.0) -> dict:
    return {
        "mode": "swap",
        "id": env["token"],
        "root": str(env["root"]),
        "journal": str(env["root"] / "journal.json"),
        "log": str(env["root"] / "helper.log"),
        "app_dir": str(env["app"]),
        "stage_dir": str(env["stage"]),
        "backup_dir": str(env["root"] / "backup"),
        "entries": env["entries"],
        "exe_name": "FragClip.cmd",
        "wait_pid": old_proc.pid,
        "wait_create_time": updater.process_create_time(old_proc.pid),
        "wait_timeout_s": 15,
        "launch_args": ["--no-browser", "--port", str(env["port"])],
        "health_url": f"http://127.0.0.1:{env['port']}/api/health",
        "expected_version": "0.9.0",
        "rollback_version": "0.2.0",
        "health_timeout_s": health_timeout_s,
        "abort_flag": str(env["root"] / "abort.flag"),
        "restore_cmd": str(env["app"] / "RESTORE FRAGCLIP.cmd"),
        "restore_job": str(env["root"] / "restore-job.json"),
    }


def armed_journal(env: dict, old_proc: subprocess.Popen) -> dict:
    return {
        "id": env["token"], "state": "armed", "app_dir": str(env["app"]),
        "old_pid": old_proc.pid, "old_create_time": updater.process_create_time(old_proc.pid),
        "old_version": "0.2.0", "new_version": "0.9.0", "entries": env["entries"], "exe_name": "FragClip.cmd",
        "moved": [], "absent": [], "placed": [], "helper_pid": None, "helper_create_time": 0, "armed_at": time.time(),
        "error": None, "port": env["port"], "health_url": f"http://127.0.0.1:{env['port']}/api/health",
        "restore_cmd": str(env["app"] / "RESTORE FRAGCLIP.cmd"), "abort_flag": str(env["root"] / "abort.flag"),
    }


def read_journal(root: Path) -> dict | None:
    try:
        return json.loads((root / "journal.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def assert_user_data_untouched(app: Path, expected: dict[str, bytes]) -> None:
    for rel, data in expected.items():
        assert (app / rel).read_bytes() == data, f"user data changed: {rel}"


# --------------------------------------------------------------------------- #
# real end-to-end swaps
# --------------------------------------------------------------------------- #
def test_real_swap_installs_new_version_and_removes_backup(tmp_path, standin):
    env = prepare_env(tmp_path, standin)
    old_proc = start_dying_process()
    updater._write_journal(env["root"], armed_journal(env, old_proc))
    try:
        updater.launch_helper(env["root"], swap_job(env, old_proc))
        finished = wait_for(lambda: not env["root"].exists() or (read_journal(env["root"]) or {}).get("state") in ("done", "rolled_back", "failed", "aborted"))
        assert finished
        # Success: the helper removes the journal, the backup and the whole update folder.
        assert wait_for(lambda: not env["root"].exists()), (env["root"] / "helper.log").read_text(errors="replace") if (env["root"] / "helper.log").exists() else read_journal(env["root"])
        app = env["app"]
        assert b"--version 0.9.0" in (app / "FragClip.cmd").read_bytes()
        assert (app / "_internal" / "web" / "dist" / "index.html").read_bytes() == b"new-ui"
        assert (app / "_internal" / "new_only.txt").read_bytes() == b"new-only-file"
        assert not (app / "_internal" / "old_only.dll").exists()
        assert (app / "README.txt").read_bytes() == b"new readme"
        assert (app / "update-manifest.json").is_file()
        assert env["root"].exists() is False  # backup and staging are gone
        assert_user_data_untouched(app, env["user_data"])
        info = wait_for(lambda: health(env["port"]), timeout=10)
        assert info and info["version"] == "0.9.0"
    finally:
        kill_pidfile(env["new_pidfile"])
        kill_pidfile(env["old_pidfile"])


@pytest.mark.parametrize("failure", ["new_exits", "wrong_health_version", "missing_stage_entry"])
def test_real_failed_swap_restores_backup_and_restarts_old_version(tmp_path, standin, failure):
    env = prepare_env(tmp_path, standin)
    if failure == "new_exits":
        write_launcher(env["stage"] / "FragClip.cmd", env["script"], version="0.9.0", pidfile=env["new_pidfile"], mode="fail")
    elif failure == "wrong_health_version":
        write_launcher(env["stage"] / "FragClip.cmd", env["script"], version="0.0.1", pidfile=env["new_pidfile"])
    else:
        shutil.rmtree(env["stage"] / "_internal")  # phase 2 fails after FragClip.cmd was already moved in
    old_proc = start_dying_process()
    updater._write_journal(env["root"], armed_journal(env, old_proc))
    try:
        updater.launch_helper(env["root"], swap_job(env, old_proc, health_timeout_s=6.0))
        journal = wait_for(lambda: (j := read_journal(env["root"])) and j.get("state") in ("rolled_back", "rollback_failed") and j, timeout=60)
        assert journal and journal["state"] == "rolled_back", (env["root"] / "helper.log").read_text(errors="replace")
        assert journal.get("error")
        app = env["app"]
        # Old program files are back, new-only ones are gone.
        assert b"--version 0.2.0" in (app / "FragClip.cmd").read_bytes()
        assert (app / "_internal" / "web" / "dist" / "index.html").read_bytes() == b"old-ui"
        assert (app / "_internal" / "old_only.dll").read_bytes() == b"old-only-library"
        assert not (app / "update-manifest.json").exists()
        assert not (app / "_internal" / "new_only.txt").exists()
        assert (app / "README.txt").read_bytes() == b"old readme"
        assert not (env["root"] / "backup").exists() or not any((env["root"] / "backup").iterdir())
        assert_user_data_untouched(app, env["user_data"])
        # The old version was started again and answers health.
        info = wait_for(lambda: health(env["port"]), timeout=10)
        assert info and info["version"] == "0.2.0"
        assert env["old_pidfile"].is_file()
        # The restarted old app consumes the journal: notice for the UI, leftovers removed.
        outcome, message = updater.startup_recovery(app)
        assert outcome == "rolled_back"
        assert "0.9.0" in message and "0.2.0" in message
        assert not env["root"].exists()
        status = updater.update_status()
        assert status["install"]["phase"] == "error" and status["install"]["error_code"] == "rolled_back"
        assert "restored" in status["install"]["error"]
    finally:
        kill_pidfile(env["new_pidfile"])
        kill_pidfile(env["old_pidfile"])


def test_real_swap_aborts_when_another_instance_uses_the_folder(tmp_path, standin):
    base, script = standin
    env = prepare_env(tmp_path, standin)
    # A second instance: a long-running process started from the app folder's own executable name.
    real_exe = env["app"] / "FragClip.exe"
    shutil.copyfile(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "ping.exe", real_exe)
    other = subprocess.Popen([str(real_exe), "-n", "40", "127.0.0.1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    env["entries"] = ["FragClip.exe", "_internal", "README.txt", "update-manifest.json"]
    (env["stage"] / "FragClip.exe").write_bytes(b"MZ" + b"\0" * 4096)
    old_proc = start_dying_process()
    journal = armed_journal(env, old_proc)
    journal["exe_name"] = "FragClip.exe"
    updater._write_journal(env["root"], journal)
    job = swap_job(env, old_proc)
    job["exe_name"] = "FragClip.exe"
    try:
        updater.launch_helper(env["root"], job)
        final = wait_for(lambda: (j := read_journal(env["root"])) and j.get("state") in ("aborted", "rolled_back", "failed") and j, timeout=45)
        assert final and final["state"] == "aborted", (env["root"] / "helper.log").read_text(errors="replace")
        assert "Another FragClip instance" in final["error"]
        # Nothing was moved.
        assert real_exe.is_file()
        assert (env["app"] / "_internal" / "old_only.dll").exists()
        assert env["stage"].is_dir()
        assert_user_data_untouched(env["app"], env["user_data"])
    finally:
        other.kill()
        other.wait(timeout=10)
        kill_pidfile(env["new_pidfile"])


# --------------------------------------------------------------------------- #
# interrupted swap (power loss between steps) -> recovery
# --------------------------------------------------------------------------- #
def simulate_interrupted_swap(env: dict, phase: str) -> None:
    """Put the folders in the state a power loss would leave behind and record it in the journal."""
    app, root, stage = env["app"], env["root"], env["stage"]
    backup = root / "backup"
    backup.mkdir()
    entries = env["entries"]
    # Phase 1 always finishes first: every old entry that exists goes to the backup.
    for entry in entries:
        if (app / entry).exists():
            os.replace(app / entry, backup / entry)
    if phase == "before_placing":  # backup done, nothing placed yet
        state, moved = "swapping", list(entries)
    elif phase == "placing":  # FragClip.cmd already replaced, the rest still in staging/backup
        os.replace(stage / "FragClip.cmd", app / "FragClip.cmd")
        state, moved = "placing", list(entries)
    else:  # "verifying": everything replaced, the new app had started (then power died)
        for entry in entries:
            os.replace(stage / entry, app / entry)
        state, moved = "verifying", list(entries)
    absent = ["update-manifest.json"]  # the only entry the old version never had
    journal = {
        "id": env["token"], "state": state, "app_dir": str(app), "old_pid": 1, "old_create_time": 0,
        "old_version": "0.2.0", "new_version": "0.9.0", "entries": entries, "exe_name": "FragClip.cmd",
        "moved": moved, "absent": absent, "placed": [], "helper_pid": None, "helper_create_time": 0,
        "armed_at": time.time() - 600, "error": None, "port": env["port"],
        "health_url": f"http://127.0.0.1:{env['port']}/api/health",
        "restore_cmd": str(app / "RESTORE FRAGCLIP.cmd"), "abort_flag": str(root / "abort.flag"),
    }
    updater._write_journal(root, journal)
    # The visible restore command and its job (normally written by the helper before the first move).
    (root / "restore-job.json").write_text(json.dumps(updater._recover_job(root, journal, 0, 0)), encoding="utf-8")
    (app / "RESTORE FRAGCLIP.cmd").write_text(updater._restore_cmd_text(app), encoding="ascii")


@pytest.mark.parametrize("phase", ["before_placing", "placing", "verifying"])
def test_interrupted_swap_is_recovered_by_startup_recovery(tmp_path, standin, phase, monkeypatch):
    env = prepare_env(tmp_path, standin)
    simulate_interrupted_swap(env, phase)
    # The "new app" process that starts after the power loss: a short-lived real process so the
    # recovery helper can wait for its exact PID to exit.
    driver = env["base"] / f"driver_{phase}.py"
    driver.write_text(
        "import sys\n"
        f"sys.path.insert(0, {str(REPO)!r})\n"
        "from pathlib import Path\n"
        "from fragclip import config\n"
        "config.IS_FROZEN = True\n"
        "from fragclip.services import updater\n"
        f"outcome, message = updater.startup_recovery(Path({str(env['app'])!r}))\n"
        "print(outcome)\n",
        encoding="utf-8",
    )
    env_vars = {k: v for k, v in os.environ.items() if k != updater.ENV_TOKEN}
    result = subprocess.run(
        [sys.executable, str(driver)], capture_output=True, text=True, timeout=60, env=env_vars, cwd=str(REPO),
    )
    try:
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip().splitlines()[-1] == "handoff", result.stdout + result.stderr
        journal = wait_for(lambda: (j := read_journal(env["root"])) and j.get("state") in ("rolled_back", "rollback_failed") and j, timeout=60)
        assert journal and journal["state"] == "rolled_back", (env["root"] / "helper.log").read_text(errors="replace")
        app = env["app"]
        assert b"--version 0.2.0" in (app / "FragClip.cmd").read_bytes()
        assert (app / "_internal" / "web" / "dist" / "index.html").read_bytes() == b"old-ui"
        assert (app / "_internal" / "old_only.dll").read_bytes() == b"old-only-library"
        assert not (app / "update-manifest.json").exists()
        assert not (app / "_internal" / "new_only.txt").exists()
        assert (app / "README.txt").read_bytes() == b"old readme"
        assert_user_data_untouched(app, env["user_data"])
        info = wait_for(lambda: health(env["port"]), timeout=10)
        assert info and info["version"] == "0.2.0"
        assert env["old_pidfile"].is_file()
        # The restarted old app then reports the rollback once and cleans up.
        monkeypatch.setattr(config, "IS_FROZEN", False)
        outcome, message = updater.startup_recovery(app)
        assert outcome == "rolled_back" and "restored" in message
        assert not env["root"].exists()
    finally:
        kill_pidfile(env["old_pidfile"])
        kill_pidfile(env["new_pidfile"])


def test_startup_recovery_armed_journal_with_dead_helper_changes_nothing(tmp_path, standin):
    env = prepare_env(tmp_path, standin)
    old_proc = start_dying_process(0.2)
    journal = armed_journal(env, old_proc)
    updater._write_journal(env["root"], journal)
    # A helper that is long dead (PID + creation time do not match anything alive).
    journal["helper_pid"] = 999999
    journal["helper_create_time"] = 12345
    updater._write_journal(env["root"], journal)
    old_proc.wait(timeout=10)
    outcome, message = updater.startup_recovery(env["app"])
    assert outcome == "cleaned" and message is None
    assert not env["root"].exists()
    # The old program files were never touched.
    assert b"--version 0.2.0" in (env["app"] / "FragClip.cmd").read_bytes()
    assert_user_data_untouched(env["app"], env["user_data"])


def test_startup_recovery_waits_while_helper_is_alive(tmp_path, standin):
    env = prepare_env(tmp_path, standin)
    # A real, live process plays the running helper; the journal records its exact PID and creation time.
    helper_proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"])
    try:
        journal = armed_journal(env, helper_proc)
        journal["helper_pid"] = helper_proc.pid
        journal["helper_create_time"] = updater.process_create_time(helper_proc.pid)
        updater._write_journal(env["root"], journal)
        outcome, message = updater.startup_recovery(env["app"])
        assert outcome == "waiting" and "update is being installed" in message
        assert env["root"].exists() and env["stage"].is_dir()
        # A different process with another creation time is not the helper: nothing is being installed.
        journal["helper_create_time"] = 111
        updater._write_journal(env["root"], journal)
        outcome, _ = updater.startup_recovery(env["app"])
        assert outcome == "cleaned" and not env["root"].exists()
    finally:
        helper_proc.kill()
        helper_proc.wait(timeout=10)


def test_startup_recovery_supervised_new_app_keeps_journal(tmp_path, standin, monkeypatch):
    env = prepare_env(tmp_path, standin)
    journal = armed_journal(env, start_dying_process(0.1))
    journal.update(state="verifying", id="tok-supervised", new_version=config.VERSION, moved=env["entries"], placed=[])
    helper_proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"])
    try:
        journal["helper_pid"] = helper_proc.pid
        journal["helper_create_time"] = updater.process_create_time(helper_proc.pid)
        updater._write_journal(env["root"], journal)
        monkeypatch.setenv(updater.ENV_TOKEN, "tok-supervised")
        monkeypatch.setattr(config, "IS_FROZEN", False)
        outcome, message = updater.startup_recovery(env["app"])
        assert outcome == "supervised" and message is None
        assert (env["root"] / "journal.json").is_file()
    finally:
        helper_proc.kill()
        helper_proc.wait(timeout=10)


def test_startup_recovery_without_helper_falls_back_to_synchronous_rollback(tmp_path, standin, monkeypatch):
    env = prepare_env(tmp_path, standin)
    simulate_interrupted_swap(env, "placing")
    (env["root"] / "helper.ps1").unlink()  # helper copy lost -> in-process rollback
    monkeypatch.setattr(config, "IS_FROZEN", False)
    outcome, message = updater.startup_recovery(env["app"])
    assert outcome == "rolled_back" and "restored" in message
    assert not env["root"].exists()
    assert b"--version 0.2.0" in (env["app"] / "FragClip.cmd").read_bytes()
    assert (env["app"] / "_internal" / "old_only.dll").exists()
    assert not (env["app"] / "update-manifest.json").exists()
    assert_user_data_untouched(env["app"], env["user_data"])


# --------------------------------------------------------------------------- #
# power loss at every single swap / rollback step, then recovery (item 1)
# --------------------------------------------------------------------------- #
SWAP_ENTRIES = ["FragClip.cmd", "_internal", "README.txt", "update-manifest.json"]
PLACE_ORDER = ["_internal", "README.txt", "update-manifest.json", "FragClip.cmd"]  # exe LAST
BACKED_UP = ["FragClip.cmd", "_internal", "README.txt"]  # entries the old version really had
SWAP_HALT_STEPS = [
    "swap:restore-written", "swap:swapping",
    *[f"swap:backup:{entry}" for entry in SWAP_ENTRIES],
    "swap:placing",
    *[f"swap:place:{entry}" for entry in PLACE_ORDER],
    "swap:verifying",
]
ROLLBACK_HALT_STEPS = [
    "swap:rolling_back",
    *[f"rollback:remove:{entry}" for entry in BACKED_UP],
    "rollback:remove-new:update-manifest.json",
    *[f"rollback:restore:{entry}" for entry in BACKED_UP],
    "rollback:restored",
]


def kill_standins(env: dict) -> None:
    """Stop every stand-in process this test started (launched with this test's pidfile paths)."""
    markers = sorted({str(env["old_pidfile"]), str(env["new_pidfile"])})
    cond = " -or ".join(f"$_.CommandLine.Contains('{m}')" for m in markers)
    script = (
        "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -and (" + cond + ") } "
        "| ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
    )
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, timeout=30)


def assert_old_version_complete(env: dict) -> None:
    app = env["app"]
    assert b"--version 0.2.0" in (app / "FragClip.cmd").read_bytes(), "old launcher missing"
    assert (app / "_internal" / "web" / "dist" / "index.html").read_bytes() == b"old-ui", "old _internal missing"
    assert (app / "_internal" / "old_only.dll").read_bytes() == b"old-only-library"
    assert (app / "README.txt").read_bytes() == b"old readme"
    assert not (app / "update-manifest.json").exists(), "new-only entry left behind"
    assert not (app / "_internal" / "new_only.txt").exists(), "new-only file left behind"
    assert not (app / "RESTORE FRAGCLIP.cmd").exists(), "restore command not removed"
    assert_user_data_untouched(app, env["user_data"])


def run_swap_with_halt(env: dict, old_proc: subprocess.Popen, step: str, monkeypatch, *, failing_new: bool = False) -> int:
    if failing_new:
        write_launcher(env["stage"] / "FragClip.cmd", env["script"], version="0.9.0", pidfile=env["new_pidfile"], mode="fail")
    monkeypatch.setenv("FRAGCLIP_UPDATE_TEST_HALT", step)
    updater._write_journal(env["root"], armed_journal(env, old_proc))
    updater.launch_helper(env["root"], swap_job(env, old_proc, health_timeout_s=6.0))
    return updater._helper_procs[-1].wait(timeout=60)


def run_recover(env: dict, monkeypatch, halt_step: str | None = None) -> tuple[int, dict]:
    root = env["root"]
    if halt_step is None:
        monkeypatch.delenv("FRAGCLIP_UPDATE_TEST_HALT", raising=False)
    else:
        monkeypatch.setenv("FRAGCLIP_UPDATE_TEST_HALT", halt_step)
    journal = read_journal(root) or {}
    job = updater._recover_job(root, journal, 0, 0)
    (root / "restore-job.json").write_text(json.dumps(job), encoding="utf-8")
    updater.launch_helper(root, job)
    rc = updater._helper_procs[-1].wait(timeout=90)
    return rc, read_journal(root) or {}


def _dead_process() -> subprocess.Popen:
    proc = start_dying_process(0.05)
    proc.wait(timeout=10)
    return proc


@pytest.mark.parametrize("step", SWAP_HALT_STEPS)
def test_power_loss_at_every_swap_step_then_recover_and_recover_again(tmp_path, standin, monkeypatch, step):
    env = prepare_env(tmp_path, standin)
    try:
        rc = run_swap_with_halt(env, _dead_process(), step, monkeypatch)
        assert rc == 99, (env["root"] / "helper.log").read_text(errors="replace")
        # First recovery: puts the old version back completely and starts it.
        rc, journal = run_recover(env, monkeypatch)
        assert rc == 0, (env["root"] / "helper.log").read_text(errors="replace")
        assert journal.get("state") == "rolled_back"
        assert_old_version_complete(env)
        info = wait_for(lambda: health(env["port"]), timeout=10)
        assert info and info["version"] == "0.2.0"
        # Recovery a second time must not destroy the restored old files.
        rc2, journal2 = run_recover(env, monkeypatch)
        assert rc2 == 0, (env["root"] / "helper.log").read_text(errors="replace")
        assert journal2.get("state") == "rolled_back"
        assert_old_version_complete(env)
        # The restarted app consumes the journal: one rollback notice, then the update folder is gone.
        outcome, message = updater.startup_recovery(env["app"])
        assert outcome == "rolled_back" and "restored" in message
        assert not env["root"].exists()
    finally:
        kill_standins(env)


@pytest.mark.parametrize("step", ROLLBACK_HALT_STEPS)
def test_power_loss_at_every_rollback_step_then_recover_and_recover_again(tmp_path, standin, monkeypatch, step):
    env = prepare_env(tmp_path, standin)
    try:
        # The new version fails its health check -> the helper starts rolling back and "loses power" at `step`.
        rc = run_swap_with_halt(env, _dead_process(), step, monkeypatch, failing_new=True)
        assert rc == 99, (env["root"] / "helper.log").read_text(errors="replace")
        interrupted = read_journal(env["root"]) or {}
        assert interrupted.get("state") == "rolling_back"
        rc, journal = run_recover(env, monkeypatch)
        assert rc == 0, (env["root"] / "helper.log").read_text(errors="replace")
        assert journal.get("state") == "rolled_back"
        assert_old_version_complete(env)
        info = wait_for(lambda: health(env["port"]), timeout=10)
        assert info and info["version"] == "0.2.0"
        # Recovery again: the old files that were already restored must stay.
        rc2, journal2 = run_recover(env, monkeypatch)
        assert rc2 == 0, (env["root"] / "helper.log").read_text(errors="replace")
        assert journal2.get("state") == "rolled_back"
        assert_old_version_complete(env)
        outcome, message = updater.startup_recovery(env["app"])
        assert outcome == "rolled_back" and "restored" in message
        assert not env["root"].exists()
    finally:
        kill_standins(env)


def test_power_loss_while_recovery_itself_is_rolling_back(tmp_path, standin, monkeypatch):
    env = prepare_env(tmp_path, standin)
    try:
        dead = _dead_process()
        assert run_swap_with_halt(env, dead, "swap:verifying", monkeypatch) == 99
        # Recovery starts rolling back and is interrupted before it restores anything.
        rc, journal = run_recover(env, monkeypatch, halt_step="recover:rolling_back")
        assert rc == 99, (env["root"] / "helper.log").read_text(errors="replace")
        assert journal.get("state") == "rolling_back"
        # Next recovery finishes the job; running it once more keeps the old version complete.
        rc, journal = run_recover(env, monkeypatch)
        assert rc == 0 and journal.get("state") == "rolled_back"
        assert_old_version_complete(env)
        rc2, journal2 = run_recover(env, monkeypatch)
        assert rc2 == 0 and journal2.get("state") == "rolled_back"
        assert_old_version_complete(env)
        info = wait_for(lambda: health(env["port"]), timeout=10)
        assert info and info["version"] == "0.2.0"
        assert updater.startup_recovery(env["app"])[0] == "rolled_back"
        assert not env["root"].exists()
    finally:
        kill_standins(env)


def test_restore_cmd_text_matches_what_the_helper_writes(tmp_path, standin, monkeypatch):
    env = prepare_env(tmp_path, standin)
    try:
        assert run_swap_with_halt(env, _dead_process(), "swap:swapping", monkeypatch) == 99
        restore_cmd = env["app"] / "RESTORE FRAGCLIP.cmd"
        assert restore_cmd.is_file()
        written = restore_cmd.read_text(encoding="ascii").replace("\r\n", "\n").strip()
        assert written == updater._restore_cmd_text(env["app"]).replace("\r\n", "\n").strip()
        assert str(updater.system32_dir()) in written and "helper.ps1" in written and "restore-job.json" in written
        assert env["root"].name in written and env["root"].name.isascii()
        job = json.loads((env["root"] / "restore-job.json").read_text(encoding="utf-8"))
        assert job["mode"] == "recover" and job["wait_pid"] == 0 and job["restore_cmd"] == str(restore_cmd)
        assert job["expected_version"] == "0.2.0" and job["rollback_version"] == "0.2.0"
    finally:
        kill_standins(env)


# --------------------------------------------------------------------------- #
# visible RESTORE FRAGCLIP.cmd (item 2)
# --------------------------------------------------------------------------- #
def test_restore_cmd_recovers_half_swapped_copy_when_launcher_is_missing(tmp_path, standin, monkeypatch):
    env = prepare_env(tmp_path, standin)
    app = env["app"]
    try:
        # Power loss after _internal / README / manifest were placed and BEFORE the exe (moved last):
        # the app folder has no FragClip.cmd at all right now, so nothing in it can be started.
        rc = run_swap_with_halt(env, _dead_process(), "swap:place:update-manifest.json", monkeypatch)
        assert rc == 99, (env["root"] / "helper.log").read_text(errors="replace")
        assert not (app / "FragClip.cmd").exists()
        journal = read_journal(env["root"]) or {}
        assert journal["placed"] == ["_internal", "README.txt", "update-manifest.json"]  # exe not placed yet
        restore_cmd = app / "RESTORE FRAGCLIP.cmd"
        assert restore_cmd.is_file() and (env["root"] / "helper.ps1").is_file() and (env["root"] / "restore-job.json").is_file()
        monkeypatch.delenv("FRAGCLIP_UPDATE_TEST_HALT", raising=False)
        # Really run the visible command, the way a user double-clicks it (cmd.exe runs it and
        # returns at once; the helper the batch file starts works hidden in the background).
        cmd_exe = str(updater.system32_dir() / "cmd.exe")
        result = subprocess.run(
            [cmd_exe, "/d", "/c", str(restore_cmd)], cwd=str(app),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60,
        )
        assert result.returncode == 0
        journal = wait_for(
            lambda: (j := read_journal(env["root"])) and j.get("state") in ("rolled_back", "rollback_failed") and j,
            timeout=90, interval=0.2,
        )
        assert journal and journal.get("state") == "rolled_back", (env["root"] / "helper.log").read_text(errors="replace")
        assert_old_version_complete(env)
        info = wait_for(lambda: health(env["port"]), timeout=10)
        assert info and info["version"] == "0.2.0"
        assert env["old_pidfile"].is_file()
        outcome, message = updater.startup_recovery(app)
        assert outcome == "rolled_back" and "restored" in message
        assert not env["root"].exists()
    finally:
        kill_standins(env)


# --------------------------------------------------------------------------- #
# abort request from the app, fake SystemRoot env (items 4 and 5)
# --------------------------------------------------------------------------- #
def test_helper_aborts_on_request_before_the_app_exits(tmp_path, standin, monkeypatch):
    env = prepare_env(tmp_path, standin)
    dummy = start_dying_process(30)
    try:
        updater._write_journal(env["root"], armed_journal(env, dummy))
        updater.launch_helper(env["root"], swap_job(env, dummy))
        proc = updater._helper_procs[-1]
        assert wait_for(lambda: bool((j := read_journal(env["root"])) and j.get("helper_pid")), timeout=25, interval=0.1)
        (env["root"] / "abort.flag").write_text("abort\n", encoding="ascii")
        assert proc.wait(timeout=30) == 3
        journal = read_journal(env["root"]) or {}
        assert journal["state"] == "aborted" and "cancelled" in journal["error"]
        # Nothing was touched: old files, staging, no backup, no restore command, no process started.
        assert b"--version 0.2.0" in (env["app"] / "FragClip.cmd").read_bytes()
        assert (env["stage"] / "FragClip.cmd").is_file() and not (env["root"] / "backup").exists()
        assert not (env["app"] / "RESTORE FRAGCLIP.cmd").exists()
        assert not env["old_pidfile"].exists() and not env["new_pidfile"].exists()
        assert_user_data_untouched(env["app"], env["user_data"])
    finally:
        dummy.kill()
        dummy.wait(timeout=10)


def test_helper_uses_the_real_system_directory_not_env_or_path(tmp_path, standin, monkeypatch):
    env = prepare_env(tmp_path, standin)
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    # A fake taskkill.exe early on PATH: if the helper trusted PATH or %SystemRoot%, it would not
    # stop the new version, which keeps holding the port and would block the old version.
    system32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    shutil.copyfile(system32 / "timeout.exe", fake_bin / "taskkill.exe")
    try:
        monkeypatch.setenv("PATH", str(fake_bin) + os.pathsep + os.environ.get("PATH", ""))
        monkeypatch.setenv("windir", str(tmp_path / "fake-windows"))
        monkeypatch.setenv("ComSpec", str(tmp_path / "fake-windows" / "cmd.exe"))
        # The new version serves the WRONG version and never exits on its own.
        write_launcher(env["stage"] / "FragClip.cmd", env["script"], version="0.0.1", pidfile=env["new_pidfile"])
        dead = _dead_process()
        monkeypatch.delenv("FRAGCLIP_UPDATE_TEST_HALT", raising=False)
        updater._write_journal(env["root"], armed_journal(env, dead))
        updater.launch_helper(env["root"], swap_job(env, dead, health_timeout_s=5.0))
        assert updater._helper_procs[-1].wait(timeout=90) == 0
        journal = read_journal(env["root"]) or {}
        assert journal["state"] == "rolled_back"
        assert_old_version_complete(env)
        info = wait_for(lambda: health(env["port"]), timeout=10)
        assert info and info["version"] == "0.2.0"
        helper_src = (REPO / "fragclip" / "update_helper.ps1").read_text(encoding="utf-8")
        assert "GetSystemDirectoryW" in helper_src
        assert "SystemRoot" not in helper_src and "ComSpec" not in helper_src and "shutil" not in helper_src
    finally:
        kill_standins(env)
