"""Demo file acquisition: download from Valve CDN, decompress and store."""
from __future__ import annotations

import bz2
import gzip
import os
import shutil
import zipfile
import zlib
from pathlib import Path
from typing import BinaryIO, Callable

import httpx
import zstandard

ProgressCb = Callable[[float], None] | None

MAX_DEMO_BYTES = 2 * 1024 ** 3  # long matches are ~650 MB; anything far above is not a demo
CORRUPT_MESSAGE = "O arquivo da demo está corrompido ou incompleto. Baixe a demo novamente."


class DemoDownloadError(RuntimeError):
    """Generic download failure."""


class DemoExpiredError(DemoDownloadError):
    """The demo link expired (Valve keeps demos for ~1 month)."""


def _magic(path: Path) -> bytes:
    with open(path, "rb") as fh:
        return fh.read(8)


def _copy_limited(fin: BinaryIO, fout: BinaryIO) -> int:
    total = 0
    while chunk := fin.read(1 << 20):
        total += len(chunk)
        if total > MAX_DEMO_BYTES:
            raise DemoDownloadError(f"A demo passa do limite de {MAX_DEMO_BYTES / (1 << 30):.0f} GB.")
        fout.write(chunk)
    return total


def _stream_decompress(src: Path, dst: Path) -> bool:
    """Decompress src into dst based on magic bytes. Returns False if src is not compressed."""
    magic = _magic(src)
    tmp = dst.with_suffix(dst.suffix + ".part")
    try:
        if magic.startswith(b"BZh"):
            with bz2.open(src, "rb") as fin, open(tmp, "wb") as fout:
                _copy_limited(fin, fout)
        elif magic.startswith(b"\x28\xb5\x2f\xfd"):
            with open(src, "rb") as raw, open(tmp, "wb") as fout:
                expected = zstandard.get_frame_parameters(raw.read(32)).content_size
                raw.seek(0)
                fin = zstandard.ZstdDecompressor().stream_reader(raw, read_across_frames=True)
                written = _copy_limited(fin, fout)
            # zstandard does not complain about truncated files
            if expected != zstandard.CONTENTSIZE_UNKNOWN and written < expected:
                raise EOFError("zstd truncado")
        elif magic.startswith(b"\x1f\x8b"):
            with gzip.open(src, "rb") as fin, open(tmp, "wb") as fout:
                _copy_limited(fin, fout)
        elif magic.startswith(b"PK\x03\x04"):
            with zipfile.ZipFile(src) as zf:
                member = next((m for m in zf.infolist() if m.filename.lower().endswith(".dem")), None)
                if not member:
                    raise DemoDownloadError("O arquivo .zip enviado não contém um .dem.")
                with zf.open(member) as fin, open(tmp, "wb") as fout:
                    _copy_limited(fin, fout)
        else:
            return False
        os.replace(tmp, dst)
        return True
    except DemoDownloadError:
        raise
    except (EOFError, zlib.error, zipfile.BadZipFile, zstandard.ZstdError, NotImplementedError, RuntimeError) as exc:
        raise DemoDownloadError(CORRUPT_MESSAGE) from exc
    except OSError as exc:
        if exc.errno is not None:  # disk/permission problem; gzip and bz2 report bad data without errno
            raise
        raise DemoDownloadError(CORRUPT_MESSAGE) from exc
    finally:
        tmp.unlink(missing_ok=True)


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
    try:
        shutil.copyfile(src, tmp)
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
                        if done > MAX_DEMO_BYTES:
                            raise DemoDownloadError("O arquivo da URL é grande demais para ser uma demo.")
                        if progress_cb and total:
                            progress_cb(min(1.0, done / total))
        if raw.stat().st_size < 4096:
            raise DemoDownloadError("A demo baixada está vazia ou incompleta.")
        install_demo_file(raw, dest)
    finally:
        raw.unlink(missing_ok=True)
