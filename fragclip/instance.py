"""One FragClip per data folder: two servers would run the same job queue twice."""
from __future__ import annotations

import msvcrt
import time
from typing import BinaryIO

from . import config

_lock_file: BinaryIO | None = None


def held() -> bool:
    return _lock_file is not None


def acquire() -> bool:
    """Lock the data folder for this process (Windows releases it even after a crash)."""
    global _lock_file
    if _lock_file is not None:
        return True
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    fh = open(config.DATA_DIR / "app.lock", "a+b")
    try:
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        fh.close()
        return False
    _lock_file = fh
    _url_path().unlink(missing_ok=True)
    return True


def release() -> None:
    global _lock_file
    if _lock_file is None:
        return
    _lock_file.seek(0)
    msvcrt.locking(_lock_file.fileno(), msvcrt.LK_UNLCK, 1)
    _lock_file.close()
    _lock_file = None


def _url_path():
    return config.DATA_DIR / "app.url"


def publish_url(url: str) -> None:
    _url_path().write_text(url, encoding="utf-8")


def running_url(timeout: float = 5.0) -> str | None:
    """Address of the instance that owns the lock (it may still be starting)."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            url = _url_path().read_text(encoding="utf-8").strip()
            if url:
                return url
        except OSError:
            pass
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.1)
