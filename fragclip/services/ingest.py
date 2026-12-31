"""Ingest demo files into the local library: uploads and CS2 ``replays`` folder.

Zero-credential flow: a demo dropped in the UI or already downloaded by the
CS2 client (Watch → Your Matches → Download, saved under
``<CS2>/game/csgo/replays``) becomes a match, is analyzed and appears in the UI.
Deduplication is by SHA-1 of the file content.
"""
from __future__ import annotations

import hashlib
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .. import config, db
from . import demo_io, jobs, tools

# requests run in parallel threads; the same demo twice would write the same files
_ingest_lock = threading.Lock()

SUPPORTED_SUFFIXES = (".dem", ".dem.gz", ".dem.bz2", ".dem.zst", ".zip")


def file_sha1(path: Path) -> str:
    digest = hashlib.sha1()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ingest_demo_file(src: Path, filename: str, *, source: str = "upload") -> dict[str, Any]:
    """Copy/convert a demo file into ``data/demos`` and queue its analysis.

    Returns ``{"match": row, "job": job | None, "created": bool}``.
    Raises ``demo_io.DemoDownloadError`` when the file is not a valid CS2 demo.
    """
    src = Path(src)
    filename = (filename or src.name or "demo.dem").strip()
    match_id = "up_" + file_sha1(src)[:12]
    with _ingest_lock:
        existing = db.get_match(match_id)
        if existing is not None and existing["demo_path"] and Path(existing["demo_path"]).is_file():
            return {"match": existing, "job": None, "created": False}

        dest = config.DEMOS_DIR / f"{match_id}.dem"
        config.DEMOS_DIR.mkdir(parents=True, exist_ok=True)
        demo_io.install_demo_file(src, dest)
        row = db.insert_match(
            match_id, share_code=None, source=source,
            demo_path=str(dest), demo_size=dest.stat().st_size,
            demo_downloaded_at=db.now_iso(), error=None,
        )
    label = "Analisando demo enviada" if source == "upload" else "Analisando demo do CS2"
    job = jobs.manager.submit("analyze", label, filename[:120], match_id=match_id, payload={})
    return {"match": row, "job": job, "created": True}


# --------------------------------------------------------------------------- #
# CS2 replays folder
# --------------------------------------------------------------------------- #
def cs2_replays_dir() -> Path | None:
    folder = tools.find_cs2_folder()
    if not folder:
        return None
    return folder / "game" / "csgo" / "replays"


def _is_supported(name: str) -> bool:
    low = name.lower()
    return low.endswith(SUPPORTED_SUFFIXES)


def list_cs2_replays() -> dict[str, Any]:
    folder = cs2_replays_dir()
    dir_exists = bool(folder and folder.is_dir())
    demos: list[dict[str, Any]] = []
    if dir_exists and folder is not None:
        for path in folder.iterdir():
            try:
                if not path.is_file() or not _is_supported(path.name):
                    continue
                st = path.stat()
            except OSError:
                continue
            demos.append({
                "name": path.name,
                "size_bytes": st.st_size,
                "modified_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "_mtime": st.st_mtime,
            })
        demos.sort(key=lambda d: d["_mtime"], reverse=True)
        for d in demos:
            d.pop("_mtime", None)
    return {
        "dir": str(folder) if folder else None,
        "dir_exists": dir_exists,
        "demos": demos,
    }


def import_cs2_replays(names: list[str] | None = None, *, limit: int = 25) -> dict[str, Any]:
    """Import demo files from the CS2 replays folder (newest first)."""
    folder = cs2_replays_dir()
    if folder is None or not folder.is_dir():
        raise FileNotFoundError(
            "A pasta de replays do CS2 não foi encontrada. Baixe a demo pelo jogo "
            "(Watch → Your Matches → Download) ou envie o arquivo .dem manualmente."
        )
    entries: list[Path] = []
    for path in folder.iterdir():
        try:
            if path.is_file() and _is_supported(path.name):
                entries.append(path)
        except OSError:
            continue
    entries.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    if names:
        wanted = set(names)
        entries = [p for p in entries if p.name in wanted]
    entries = entries[: max(1, int(limit))]

    imported: list[dict[str, Any]] = []
    skipped = 0
    errors: list[str] = []
    for path in entries:
        try:
            result = ingest_demo_file(path, path.name, source="cs2")
        except demo_io.DemoDownloadError as exc:
            errors.append(f"{path.name}: {exc}")
            continue
        except OSError as exc:
            errors.append(f"{path.name}: {exc}")
            continue
        if result["created"]:
            imported.append({
                "match": db.match_summary(result["match"], all_clips=db.clips_by_match()),
                "job": result["job"],
            })
        else:
            skipped += 1
    return {
        "dir": str(folder),
        "found": len(entries),
        "imported": imported,
        "skipped": skipped,
        "errors": errors,
    }
