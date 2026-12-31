"""Build the portable FragClip release: PyInstaller onedir -> zip + SHA256SUMS.

Usage (from the repo root, venv active):
    python scripts/build_release.py            # web build + exe + zip
    python scripts/build_release.py --skip-web # reuse existing web/dist

Outputs:
    dist/FragClip/FragClip.exe (+ _internal/)
    dist/FragClip-<version>-win64.zip
    dist/SHA256SUMS.txt
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def version() -> str:
    sys.path.insert(0, str(ROOT))
    try:
        from fragclip import config

        return config.VERSION
    finally:
        sys.path.pop(0)


def run(args: list[str], cwd: Path | None = None, shell: bool = False) -> None:
    print("+", " ".join(args), flush=True)
    subprocess.run(args, cwd=str(cwd or ROOT), check=True, shell=shell)


def npm_executable() -> str:
    for name in ("npm.cmd", "npm"):
        found = shutil.which(name)
        if found:
            return found
    raise SystemExit("npm not found on PATH — install Node.js 20+ to build the frontend.")


def build_web() -> None:
    web = ROOT / "web"
    if not (web / "node_modules").is_dir():
        run([npm_executable(), "ci" if (web / "package-lock.json").is_file() else "install"], cwd=web, shell=False)
    run([npm_executable(), "run", "build"], cwd=web, shell=False)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def zip_dir(folder: Path, zip_path: Path) -> None:
    """Zip the folder so that it extracts to ``FragClip/...`` (top-level folder preserved).

    Runtime folders created by test runs next to the exe (``data/``, ``config/``) are skipped.
    """
    if zip_path.exists():
        zip_path.unlink()
    skip_top = {"data", "config"}
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in sorted(folder.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(folder)
            if rel.parts and rel.parts[0] in skip_top:
                continue
            zf.write(path, arcname=str(Path(folder.name) / rel))


QUICKSTART = """FragClip — CS2 highlights (portable)
====================================

1. Extract this folder anywhere (e.g. Documents\\FragClip).
2. Run FragClip.exe. The browser opens at http://127.0.0.1:8765
   (nothing is sent to the internet; data stays in the data\\ folder next to the exe).
3. In Settings -> Tools, click "Install tools" (HLAE, FFmpeg and CS2 plugin).
4. In Matches, use one of these options (none requires a Steam login/credentials):
   - Import from CS2: imports the demos downloaded by the game under Watch -> Your Matches -> Download;
   - Upload demo: drag a .dem/.dem.gz/.dem.bz2/.dem.zst file onto the screen;
   - Paste share code: adds the match by its CSGO-... code and downloads the demo with Steam running.
5. Pick the match, review the moments and click "Generate highlights".

Requirements: Windows 10/11 x64, Counter-Strike 2 installed through Steam, Steam running to
record clips (CS2 is launched with -insecure on a separate Windows desktop).
Demos recorded on older CS2 versions may not open in the current game version.
"""


def write_quickstart(exe_dir: Path) -> None:
    (exe_dir / "README.txt").write_text(QUICKSTART, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build portable FragClip release")
    parser.add_argument("--skip-web", action="store_true", help="do not run npm run build (use the existing web/dist)")
    parser.add_argument("--skip-zip", action="store_true", help="do not generate the .zip/SHA256")
    args = parser.parse_args()

    ver = version()
    if not args.skip_web:
        build_web()
    if not (ROOT / "web" / "dist" / "index.html").is_file():
        raise SystemExit("web/dist/index.html not found — run `npm run build` in web/ first.")

    t0 = time.time()
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "FragClip.spec"])
    exe_dir = DIST / "FragClip"
    exe = exe_dir / "FragClip.exe"
    if not exe.is_file():
        raise SystemExit(f"Build failed: {exe} was not generated.")
    print(f"PyInstaller ok in {time.time() - t0:.0f}s: {exe}")

    if args.skip_zip:
        return 0

    write_quickstart(exe_dir)
    zip_path = DIST / f"FragClip-{ver}-win64.zip"
    t1 = time.time()
    zip_dir(exe_dir, zip_path)
    digest = sha256_file(zip_path)
    sums = DIST / "SHA256SUMS.txt"
    sums.write_text(f"{digest}  {zip_path.name}\n", encoding="utf-8")
    print(f"zip:  {zip_path} ({zip_path.stat().st_size / 1e6:.1f} MB, {time.time() - t1:.0f}s)")
    print(f"sha256: {digest}")
    return 0


if __name__ == "__main__":
    if os.name != "nt":
        print("Warning: the portable build is made for Windows (PyInstaller on Windows).", file=sys.stderr)
    raise SystemExit(main())
