import bz2
import gzip
import io
import os
import threading
import zipfile

import pytest
import zstandard
from fastapi.testclient import TestClient

from fragclip.main import app
from fragclip.services import demo_io, ingest

DEMO = b"PBDEMS2\0" + os.urandom(300_000)


def _zip(data):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("match.dem", data)
    return buf.getvalue()


CODECS = {"gz": gzip.compress, "bz2": bz2.compress, "zst": zstandard.compress, "zip": _zip}


@pytest.mark.parametrize("codec", CODECS)
def test_compressed_demos_are_installed(tmp_path, codec):
    src, dest = tmp_path / "src", tmp_path / "out" / "a.dem"
    src.write_bytes(CODECS[codec](DEMO))
    demo_io.install_demo_file(src, dest)
    assert dest.read_bytes() == DEMO
    assert os.listdir(dest.parent) == ["a.dem"]


@pytest.mark.parametrize("codec", CODECS)
@pytest.mark.parametrize("damage", ["truncated", "garbage"])
def test_damaged_archives_are_reported_and_cleaned(tmp_path, codec, damage):
    data = CODECS[codec](DEMO)
    data = data[: len(data) // 2] if damage == "truncated" else data[:40] + b"\xff" * 4000
    src, dest = tmp_path / "src", tmp_path / "out" / "a.dem"
    src.write_bytes(data)
    with pytest.raises(demo_io.DemoDownloadError):
        demo_io.install_demo_file(src, dest)
    assert os.listdir(dest.parent) == []


@pytest.mark.parametrize("codec", CODECS)
def test_decompressed_size_is_limited(tmp_path, monkeypatch, codec):
    monkeypatch.setattr(demo_io, "MAX_DEMO_BYTES", 2 << 20)
    src, dest = tmp_path / "src", tmp_path / "out" / "a.dem"
    src.write_bytes(CODECS[codec](b"PBDEMS2\0" + b"\0" * (8 << 20)))
    with pytest.raises(demo_io.DemoDownloadError, match="limite"):
        demo_io.install_demo_file(src, dest)
    assert os.listdir(dest.parent) == []


def test_one_damaged_replay_does_not_abort_the_import(tmp_path, monkeypatch):
    (tmp_path / "bad.dem.gz").write_bytes(gzip.compress(DEMO)[:1000])
    (tmp_path / "good.dem").write_bytes(DEMO + b"import")
    monkeypatch.setattr(ingest, "cs2_replays_dir", lambda: tmp_path)
    monkeypatch.setattr(ingest.jobs.manager, "submit", lambda *a, **k: None)
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        body = c.post("/api/cs2/import", json={}).json()
        assert len(body["imported"]) == 1
        assert len(body["errors"]) == 1 and body["errors"][0].startswith("bad.dem.gz")
        r = c.post("/api/matches/upload", files={"file": ("bad.dem.gz", gzip.compress(DEMO)[:1000])})
        assert r.status_code == 400 and "corrompido" in r.json()["detail"]


def test_upload_does_not_block_other_requests(monkeypatch):
    release = threading.Event()

    def slow_ingest(*args, **kwargs):
        assert release.wait(20), "the event loop was blocked"
        raise demo_io.DemoDownloadError("fim")

    monkeypatch.setattr(ingest, "ingest_demo_file", slow_ingest)
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        result = []
        upload = threading.Thread(
            target=lambda: result.append(c.post("/api/matches/upload", files={"file": ("a.dem", DEMO)}).status_code)
        )
        upload.start()
        try:
            assert c.get("/api/health").status_code == 200
        finally:
            release.set()
            upload.join(30)
        assert result == [400]
