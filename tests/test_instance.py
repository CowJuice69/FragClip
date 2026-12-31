import subprocess
import sys

from fragclip import config, db, instance, launcher

CHILD = """
import sys
from fragclip import instance
assert instance.acquire()
instance.publish_url("http://127.0.0.1:9123/")
print("ready", flush=True)
sys.stdin.readline()
"""


def test_second_launch_opens_the_running_instance(monkeypatch):
    first = subprocess.Popen(
        [sys.executable, "-c", CHILD], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
        cwd=str(config.ROOT),
    )
    opened = []
    monkeypatch.setattr(launcher.webbrowser, "open", opened.append)
    monkeypatch.setattr(launcher, "pick_port", lambda *a: (_ for _ in ()).throw(AssertionError("must not start")))
    monkeypatch.setattr(launcher, "_setup_logging", lambda cfg: None)
    try:
        assert first.stdout.readline().strip() == "ready"
        assert instance.acquire() is False
        assert launcher.main([]) == 0
        assert opened == ["http://127.0.0.1:9123/"]
        assert launcher.main(["--no-browser"]) == 1
    finally:
        first.communicate("\n", timeout=20)
    # the lock dies with its owner
    assert instance.acquire() is True
    instance.release()
    assert instance.held() is False


def test_job_can_only_be_claimed_once():
    db.init_db()
    job_id = db.insert_job("analyze", "x")
    try:
        assert db.claim_job(job_id) is True
        assert db.claim_job(job_id) is False
        assert db.get_job(job_id)["status"] == "running"
    finally:
        conn = db.connect()
        conn.execute("DELETE FROM jobs WHERE id=?", (job_id,))
        conn.commit()
        conn.close()
