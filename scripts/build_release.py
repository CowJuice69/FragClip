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
    raise SystemExit("npm não encontrado no PATH — instale o Node.js 20+ para compilar o frontend.")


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


QUICKSTART = """FragClip — CS2 highlights (portátil)
=====================================

1. Extraia esta pasta em qualquer lugar (ex.: Documentos\\FragClip).
2. Execute FragClip.exe. O navegador abre em http://127.0.0.1:8765
   (nada é enviado para a internet; os dados ficam na pasta data\\ ao lado do exe).
3. Em Ajustes -> Ferramentas, clique em "Instalar ferramentas" (HLAE, FFmpeg e plugin CS2).
4. Em Partidas, use uma destas opções (nenhuma exige login/credenciais Steam):
   - Importar do CS2: importa as demos baixadas pelo jogo em Watch -> Your Matches -> Download;
   - Enviar demo: arraste um arquivo .dem/.dem.gz/.dem.bz2/.dem.zst para a tela;
   - Colar share code: adiciona a partida pelo código CSGO-... e baixa a demo com a Steam aberta.
5. Escolha a partida, confira os momentos e clique em "Gerar highlights".

Requisitos: Windows 10/11 x64, Counter-Strike 2 instalado pela Steam, Steam aberta para
gravar clipes (o CS2 é iniciado com -insecure em um desktop separado do Windows).
Demos gravadas em versões antigas do CS2 podem não abrir na versão atual do jogo.
"""


def write_quickstart(exe_dir: Path) -> None:
    (exe_dir / "LEIA-ME.txt").write_text(QUICKSTART, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build portable FragClip release")
    parser.add_argument("--skip-web", action="store_true", help="não rodar npm run build (usa web/dist existente)")
    parser.add_argument("--skip-zip", action="store_true", help="não gerar o .zip/SHA256")
    args = parser.parse_args()

    ver = version()
    if not args.skip_web:
        build_web()
    if not (ROOT / "web" / "dist" / "index.html").is_file():
        raise SystemExit("web/dist/index.html não encontrado — rode `npm run build` em web/ primeiro.")

    t0 = time.time()
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "FragClip.spec"])
    exe_dir = DIST / "FragClip"
    exe = exe_dir / "FragClip.exe"
    if not exe.is_file():
        raise SystemExit(f"Build falhou: {exe} não foi gerado.")
    print(f"PyInstaller ok em {time.time() - t0:.0f}s: {exe}")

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
        print("Aviso: o build portátil é feito para Windows (PyInstaller no Windows).", file=sys.stderr)
    raise SystemExit(main())
