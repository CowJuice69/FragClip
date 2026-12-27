"""Demo file acquisition: download from Valve CDN, decompress and store."""
from __future__ import annotations

import bz2
import gzip
import os
import shutil
import zipfile
from pathlib import Path
from typing import Callable

import httpx

ProgressCb = Callable[[float], None] | None


class DemoDownloadError(RuntimeError):
    """Generic download failure."""


class DemoExpiredError(DemoDownloadError):
    """The demo link expired (Valve keeps demos for ~1 month)."""


def _magic(path: Path) -> bytes:
    with open(path, "rb") as fh:
        return fh.read(8)


def _stream_decompress(src: Path, dst: Path) -> bool:
    """Decompress src into dst based on magic bytes. Returns False if src is not compressed."""
    magic = _magic(src)
    tmp = dst.with_suffix(dst.suffix + ".part")
    if magic.startswith(b"BZh"):
        with bz2.open(src, "rb") as fin, open(tmp, "wb") as fout:
            shutil.copyfileobj(fin, fout, 1 << 20)
    elif magic.startswith(b"\x28\xb5\x2f\xfd"):
        import zstandard

        with open(src, "rb") as fin, open(tmp, "wb") as fout:
            zstandard.ZstdDecompressor().copy_stream(fin, fout, read_size=1 << 20)
    elif magic.startswith(b"\x1f\x8b"):
        with gzip.open(src, "rb") as fin, open(tmp, "wb") as fout:
            shutil.copyfileobj(fin, fout, 1 << 20)
    elif magic.startswith(b"PK\x03\x04"):
        with zipfile.ZipFile(src) as zf:
            member = next((m for m in zf.infolist() if m.filename.lower().endswith(".dem")), None)
            if not member:
                raise DemoDownloadError("O arquivo .zip enviado não contém um .dem.")
            with zf.open(member) as fin, open(tmp, "wb") as fout:
                shutil.copyfileobj(fin, fout, 1 << 20)
    else:
        return False
    os.replace(tmp, dst)
    return True


def looks_like_demo(path: Path) -> bool:
    try:
        head = _magic(path)
    except OSError:
        return False
    return head.startswith(b"PBDEMS2") or head.startswith(b"HL2DEMO")


def install_demo_file(src: Path, dest: Path) -> None:
    """Place src as a decompressed .dem at dest (decompressing when needed)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".raw")
    shutil.copyfile(src, tmp)
    try:
        if not _stream_decompress(tmp, dest):
            os.replace(tmp, dest)
        if not looks_like_demo(dest):
            if dest.exists():
                dest.unlink()
            raise DemoDownloadError(
                "O arquivo não parece ser uma demo do CS2 (.dem). Formatos suportados: .dem, .dem.gz, .dem.bz2, .dem.zst, .zip."
            )
    finally:
        tmp.unlink(missing_ok=True)


def download_demo(url: str, dest: Path, progress_cb: ProgressCb = None) -> None:
    """Download a demo (any compression) and store the decompressed .dem at dest."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    raw = dest.with_suffix(dest.suffix + ".download")
    headers = {"User-Agent": "FragClip/0.1 (Valve demo downloader)"}
    try:
        with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(connect=25.0, read=180.0, write=30.0, pool=25.0)) as http:
            with http.stream("GET", url, headers=headers) as resp:
                if resp.status_code in (404, 410):
                    raise DemoExpiredError("O link da demo expirou (a Valve mantém demos por cerca de 1 mês).")
                if resp.status_code != 200:
                    raise DemoDownloadError(f"O servidor de demos respondeu HTTP {resp.status_code}.")
                ctype = (resp.headers.get("content-type") or "").lower()
                if "text/html" in ctype or "application/json" in ctype:
                    raise DemoExpiredError("O link da demo não retornou um arquivo de demo (expirado?).")
                total = int(resp.headers.get("content-length") or 0)
                done = 0
                with open(raw, "wb") as fh:
                    for chunk in resp.iter_bytes(1 << 18):
                        fh.write(chunk)
                        done += len(chunk)
                        if progress_cb and total:
                            progress_cb(min(1.0, done / total))
        if raw.stat().st_size < 4096:
            raise DemoDownloadError("A demo baixada está vazia ou incompleta.")
        install_demo_file(raw, dest)
    finally:
        raw.unlink(missing_ok=True)
