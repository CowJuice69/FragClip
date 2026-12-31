"""Catch version drift between the places where the version lives and the release notes."""
import json
import re
import tomllib
from pathlib import Path

import fragclip
from fragclip import config

ROOT = Path(__file__).resolve().parents[1]


def _pyproject() -> dict:
    with open(ROOT / "pyproject.toml", "rb") as fh:
        return tomllib.load(fh)


def test_version_is_consistent_everywhere():
    version = config.VERSION
    assert version == fragclip.__version__
    assert _pyproject()["project"]["version"] == version

    package = json.loads((ROOT / "web" / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((ROOT / "web" / "package-lock.json").read_text(encoding="utf-8"))
    assert package["version"] == version
    assert lock["version"] == version
    assert lock["packages"][""]["version"] == version

    api_doc = (ROOT / "docs" / "API.md").read_text(encoding="utf-8")
    assert re.search(r'"version"\s*:\s*"' + re.escape(version) + r'"', api_doc), "docs/API.md status example is stale"


def test_readme_badge_output_names_and_tag_examples_match_version():
    version = config.VERSION
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"badge/version-{version}-" in readme
    assert f"FragClip-{version}-win64.zip" in readme
    assert f"v{version}" in readme, "README has no tag/release example for the current version"
    assert f"docs/releases/v{version}.md" in readme


def test_release_notes_exist_for_current_version():
    version = config.VERSION
    notes = ROOT / "docs" / "releases" / f"v{version}.md"
    assert notes.is_file(), f"missing release notes for v{version}: {notes}"
    text = notes.read_text(encoding="utf-8")
    assert text.strip(), "release notes are empty"
    assert f"v{version}" in text


def test_release_output_names_follow_config_version(tmp_path, monkeypatch):
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import build_release
    finally:
        sys.path.pop(0)
    assert build_release.version() == config.VERSION

    dist = tmp_path / "dist"
    web_dist = tmp_path / "web-dist"
    web_dist.mkdir()
    (web_dist / "index.html").write_text("<html></html>", encoding="utf-8")
    captured: dict[str, Path] = {}

    def fake_run(args, cwd=None, shell=False):
        assert any(str(a) == "PyInstaller" for a in args)
        exe_dir = dist / "FragClip"
        exe_dir.mkdir(parents=True, exist_ok=True)
        (exe_dir / "FragClip.exe").write_bytes(b"MZ")

    def fake_zip(folder, zip_path):
        captured["zip"] = zip_path
        zip_path.write_bytes(b"zip")

    monkeypatch.setattr(build_release, "DIST", dist)
    monkeypatch.setattr(build_release, "run", fake_run)
    monkeypatch.setattr(build_release, "write_quickstart", lambda exe_dir: None)
    monkeypatch.setattr(build_release, "write_license_files", lambda exe_dir: None)
    monkeypatch.setattr(build_release, "zip_dir", fake_zip)
    monkeypatch.setattr(build_release, "sha256_file", lambda path: "0" * 64)
    monkeypatch.setattr(build_release.sys, "argv", ["build_release.py", "--skip-web"])
    monkeypatch.setattr(build_release, "ROOT", tmp_path)
    (tmp_path / "web" / "dist").mkdir(parents=True)
    (tmp_path / "web" / "dist" / "index.html").write_text("<html></html>", encoding="utf-8")

    assert build_release.main() == 0
    assert captured["zip"].name == f"FragClip-{config.VERSION}-win64.zip"
    assert (dist / "SHA256SUMS.txt").read_text(encoding="utf-8") == f"{'0' * 64}  {captured['zip'].name}\n"
