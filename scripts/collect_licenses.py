"""Assemble THIRD_PARTY_NOTICES.txt for the portable zip.

Collects the licence texts of the components bundled into FragClip.exe:
the runtime Python packages (resolved from the installed environment via
importlib.metadata), the React frontend libraries (from web/node_modules) and
the map assets credit. Tools downloaded on demand at runtime (HLAE, FFmpeg,
the CS2 plugin, boiler-writter) are NOT part of the zip and are listed only
as \"downloaded on demand\" without their texts.

Usage:
    python scripts/collect_licenses.py [output_path]
"""
from __future__ import annotations

import importlib.metadata as metadata
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Top-level runtime dependencies from pyproject.toml [project].dependencies.
# uvicorn[standard] extras (httptools, watchfiles, websockets, pyyaml, python-dotenv) are
# installed and bundled too, but pip records them behind "extra ==" markers, so list them
# explicitly.
PY_ROOTS = (
    "fastapi",
    "uvicorn",
    "httptools",
    "watchfiles",
    "websockets",
    "pyyaml",
    "python-dotenv",
    "httpx",
    "pydantic",
    "demoparser2",
    "pillow",
    "python-multipart",
    "zstandard",
)

LICENSE_FILE_RE = re.compile(r"^(LICEN[CS]E|COPYING|NOTICE|AUTHORS)", re.IGNORECASE)
MAX_LICENSE_BYTES = 512 * 1024

# Wheels that ship no licence file in their dist-info.
STATIC_LICENSES: dict[str, tuple[str, str]] = {
    "demoparser2": (
        "MIT",
        "MIT License (Copyright (c) LaihoE/demoparser; the wheel ships no licence file)\n\n"
        "Permission is hereby granted, free of charge, to any person obtaining a copy\n"
        "of this software and associated documentation files (the \"Software\"), to deal\n"
        "in the Software without restriction, including without limitation the rights\n"
        "to use, copy, modify, merge, publish, distribute, sublicense, and/or sell\n"
        "copies of the Software, and to permit persons to whom the Software is\n"
        "furnished to do so, subject to the following conditions:\n\n"
        "The above copyright notice and this permission notice shall be included in all\n"
        "copies or substantial portions of the Software.\n\n"
        "THE SOFTWARE IS PROVIDED \"AS IS\", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR\n"
        "IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,\n"
        "FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE\n"
        "AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER\n"
        "LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,\n"
        "OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE\n"
        "SOFTWARE.\n",
    ),
}


def _requirement_name(spec: str) -> str | None:
    if "extra ==" in spec or "extra==" in spec:
        return None
    match = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)", spec)
    return match.group(1) if match else None


def _python_closure(roots: tuple[str, ...]) -> list[metadata.Distribution]:
    seen: dict[str, metadata.Distribution] = {}
    queue = list(roots)
    while queue:
        name = queue.pop(0)
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        key = dist.metadata["Name"].lower()
        if key in seen:
            continue
        seen[key] = dist
        for spec in dist.requires or ():
            dep = _requirement_name(spec)
            if dep:
                queue.append(dep)
    return [seen[k] for k in sorted(seen)]


def _read_text(data: bytes) -> str:
    return data.decode("utf-8", errors="replace").strip()


def _license_expression(meta: metadata.PackageMetadata) -> str:
    expr = (meta.get("License-Expression") or "").strip()
    if expr:
        return expr
    lic = (meta.get("License") or "").strip()
    if lic and "\n" not in lic and len(lic) <= 80:
        return lic
    for classifier in meta.get_all("Classifier") or []:
        if classifier.startswith("License :: OSI Approved ::"):
            return classifier.rsplit("::", 1)[-1].strip()
    return "see license texts below"


def _python_notices() -> tuple[list[str], list[str]]:
    entries: list[str] = []
    summary: list[str] = []
    seen_texts: set[str] = set()
    for dist in _python_closure(PY_ROOTS):
        name = dist.metadata["Name"]
        version = dist.version
        expr = _license_expression(dist.metadata)
        files: list[str] = []
        texts: list[str] = []
        dist_path = Path(dist._path)  # type: ignore[attr-defined]  # dist-info directory
        if dist_path.is_dir():
            candidates = sorted(
                p for p in dist_path.rglob("*")
                if p.is_file() and LICENSE_FILE_RE.match(p.name) and p.stat().st_size <= MAX_LICENSE_BYTES
            )
            for path in candidates:
                text = _read_text(path.read_bytes())
                if not text:
                    continue
                files.append(path.relative_to(dist_path).as_posix())
                texts.append(f"--- {path.relative_to(dist_path).as_posix()} ---\n{text}")
        if not texts and name.lower() in STATIC_LICENSES:
            expr, text = STATIC_LICENSES[name.lower()]
            files.append("(bundled notice)")
            texts.append(text)
        if not texts:
            texts.append("(No licence file was shipped in the package metadata; see the project's license: " + expr + ")")
        summary.append(f"- {name} {version} ({expr})")
        entries.append(
            f"""================================================================================
{name} {version} - {expr}
================================================================================
""" + "\n\n".join(texts)
        )
    return summary, entries


def _node_package_dir(name: str, from_dir: Path) -> Path | None:
    current = from_dir
    while True:
        candidate = current / "node_modules" / name
        if (candidate / "package.json").is_file():
            return candidate
        if current.parent == current:
            return None
        current = current.parent


def _frontend_notices() -> tuple[list[str], list[str]]:
    web = ROOT / "web"
    package_json = json.loads((web / "package.json").read_text(encoding="utf-8"))
    seen: dict[str, tuple[str, str, list[str]]] = {}
    queue: list[tuple[str, Path]] = [(name, web) for name in package_json.get("dependencies", {})]
    while queue:
        name, from_dir = queue.pop(0)
        pkg_dir = _node_package_dir(name, from_dir)
        if pkg_dir is None or name in seen:
            continue
        data = json.loads((pkg_dir / "package.json").read_text(encoding="utf-8"))
        version = str(data.get("version", ""))
        license_field = data.get("license")
        if isinstance(license_field, dict):
            license_field = license_field.get("type")
        expr = str(license_field or "see license texts below")
        texts: list[str] = []
        for path in sorted(pkg_dir.iterdir()):
            if path.is_file() and LICENSE_FILE_RE.match(path.name) and path.stat().st_size <= MAX_LICENSE_BYTES:
                text = _read_text(path.read_bytes())
                if text:
                    texts.append(f"--- {path.name} ---\n{text}")
        seen[name] = (version, expr, texts)
        for dep in data.get("dependencies", {}):
            queue.append((dep, pkg_dir))
    summary: list[str] = []
    entries: list[str] = []
    for name in sorted(seen):
        version, expr, texts = seen[name]
        summary.append(f"- {name} {version} ({expr})")
        body = "\n\n".join(texts) if texts else f"(No licence file was shipped in the package; see the project's license: {expr})"
        entries.append(
            f"""================================================================================
{name} {version} - {expr}
================================================================================
{body}"""
        )
    return summary, entries


def collect_notices() -> str:
    py_summary, py_entries = _python_notices()
    js_summary, js_entries = _frontend_notices()
    credits = ROOT / "web" / "public" / "maps" / "CREDITS.md"
    credits_text = credits.read_text(encoding="utf-8").strip() if credits.is_file() else ""
    parts: list[str] = [
        "FragClip - THIRD-PARTY NOTICES",
        "==============================",
        "",
        "FragClip itself is distributed under the MIT License (see LICENSE in this folder).",
        "This file lists the third-party components bundled in the portable zip and reproduces",
        "their licence texts. Tools that FragClip downloads on demand at runtime (HLAE, FFmpeg,",
        "the CS2 plugin server.dll and boiler-writter) are not included in the zip and follow",
        "their own licenses (see the Credits and licenses section of the README).",
        "",
        "Bundled Python packages:",
        *py_summary,
        "",
        "Bundled frontend libraries:",
        *js_summary,
        "",
        "Map assets:",
        credits_text if credits_text else "- Map icons and screenshots are property of Valve Corporation.",
        "",
        "Python packages - licence texts",
        "===============================",
        "",
        "\n\n".join(py_entries),
        "",
        "Frontend libraries - licence texts",
        "==================================",
        "",
        "\n\n".join(js_entries),
        "",
    ]
    return "\n".join(parts)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    out = Path(args[0]) if args else ROOT / "THIRD_PARTY_NOTICES.txt"
    text = collect_notices()
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out} ({len(text.encode('utf-8')) / 1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
