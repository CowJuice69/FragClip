"""Fake local release server + release zip builders for the updater tests (no real network)."""
from __future__ import annotations

import hashlib
import io
import json
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit

GITHUB_RELEASES_PAGE = "https://github.com/CowJuice69/FragClip/releases/tag/"


class FakeGitHub:
    """Tiny local HTTP server that stands in for api.github.com and the asset CDN."""

    def __init__(self) -> None:
        self.routes: dict[str, tuple[int, dict[str, str], bytes, float]] = {}
        self.requests: list[tuple[str, dict[str, str]]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self) -> None:  # noqa: N802
                path = urlsplit(self.path).path
                outer.requests.append((path, {k.lower(): v for k, v in self.headers.items()}))
                entry = outer.routes.get(path)
                if entry is None:
                    body = b"not found"
                    self.send_response(404)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                status, headers, body, chunk_delay = entry
                self.send_response(status)
                for key, value in headers.items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    if chunk_delay:
                        for i in range(0, len(body), 4096):
                            time.sleep(chunk_delay)
                            self.wfile.write(body[i:i + 4096])
                            self.wfile.flush()
                    else:
                        self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    pass

            def log_message(self, *args: Any) -> None:  # keep test output clean
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.port = int(self.httpd.server_address[1])
        self.thread = threading.Thread(target=self.httpd.serve_forever, name="fake-github", daemon=True)
        self.thread.start()

    # -- routing ------------------------------------------------------------- #
    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def set_json(self, path: str, obj: Any, status: int = 200, headers: dict[str, str] | None = None) -> None:
        body = json.dumps(obj).encode("utf-8")
        self.routes[path] = (status, {"Content-Type": "application/json", **(headers or {})}, body, 0.0)

    def set_bytes(
        self, path: str, data: bytes, status: int = 200, headers: dict[str, str] | None = None,
        chunk_delay: float = 0.0,
    ) -> None:
        self.routes[path] = (status, dict(headers or {}), data, chunk_delay)

    def requests_for(self, path: str) -> list[dict[str, str]]:
        return [headers for p, headers in self.requests if p == path]

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def build_zip(entries: dict[str, bytes]) -> bytes:
    """Zip exactly the given member names (no path sanitising - used for hostile archives too)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def build_release_zip(
    version: str,
    *,
    top: str = "FragClip",
    exe_bytes: bytes | None = None,
    extra_entries: dict[str, bytes] | None = None,
    manifest: dict[str, Any] | None = None,
    manifest_version: str | None = None,
    extra_manifest_entries: list[str] | None = None,
    omit_manifest: bool = False,
    index_html: bytes | None = b"<!doctype html><html><body>FragClip test build</body></html>",
    readme: bytes | None = b"FragClip test release",
) -> bytes:
    """A miniature, valid release package (same layout as scripts/build_release.py)."""
    exe = exe_bytes if exe_bytes is not None else (b"MZ" + b"\x90" * 4096)
    files: dict[str, bytes] = {"FragClip.exe": exe}
    if index_html is not None:
        files["_internal/web/dist/index.html"] = index_html
    if readme is not None:
        files["README.txt"] = readme
    files.update(extra_entries or {})
    # A manifest lists ONLY the top-level entries of the release folder (folders are listed, not their files).
    top_level = {name.split("/", 1)[0] for name in files} | {"update-manifest.json"}
    entries = sorted(top_level | set(extra_manifest_entries or []))
    if not omit_manifest:
        doc = manifest or {
            "app": "FragClip", "version": manifest_version or version, "exe": "FragClip.exe", "entries": entries,
        }
        files["update-manifest.json"] = json.dumps(doc).encode("utf-8")
    return build_zip({f"{top}/{rel}" if top else rel: data for rel, data in files.items()})


def make_release(
    server: FakeGitHub,
    version: str,
    *,
    zip_bytes: bytes | None = None,
    zip_data: bytes | None = None,
    tag: str | None = None,
    notes: str = "Release notes for this version.",
    name: str | None = None,
    prerelease: bool = True,
    draft: bool = False,
    include_zip: bool = True,
    include_sums: bool = True,
    digest_mode: str = "both",
    asset_digest: str | None = None,
    sum_digest: str | None = None,
    sums_text: str | None = None,
    sums_asset_digest: str | None = None,
    asset_size: int | None = None,
    zip_path: str | None = None,
    chunk_delay: float = 0.0,
) -> dict[str, Any]:
    """Register a release in the API response. ``digest_mode``: both | api | sums | none | bad_api | malformed."""
    tag = tag if tag is not None else f"v{version}"
    zip_name = f"FragClip-{version}-win64.zip"
    data = zip_data if zip_data is not None else (zip_bytes if zip_bytes is not None else build_release_zip(version))
    sha = hashlib.sha256(data).hexdigest()
    base = f"/dl/{tag}"
    assets: list[dict[str, Any]] = []
    if include_zip:
        path = zip_path or f"{base}/{zip_name}"
        server.set_bytes(path, data, chunk_delay=chunk_delay)
        asset: dict[str, Any] = {
            "name": zip_name, "size": asset_size if asset_size is not None else len(data),
            "browser_download_url": server.url(path),
        }
        if digest_mode in ("both", "api"):
            asset["digest"] = asset_digest if asset_digest is not None else f"sha256:{sha}"
        elif digest_mode == "bad_api":
            asset["digest"] = f"sha256:{'0' * 64}"
        elif digest_mode == "malformed":
            asset["digest"] = "sha512:not-a-sha256"
        else:
            asset["digest"] = None
        assets.append(asset)
    if include_sums:
        text = sums_text if sums_text is not None else f"{sum_digest if sum_digest is not None else sha}  {zip_name}\n"
        sums_path = f"{base}/SHA256SUMS.txt"
        server.set_bytes(sums_path, text.encode("utf-8"))
        sums_asset: dict[str, Any] = {
            "name": "SHA256SUMS.txt", "size": len(text.encode("utf-8")),
            "browser_download_url": server.url(sums_path),
        }
        if sums_asset_digest:
            sums_asset["digest"] = sums_asset_digest
        assets.append(sums_asset)
    return {
        "tag_name": tag,
        "name": name if name is not None else f"FragClip {version}",
        "body": notes,
        "draft": draft,
        "prerelease": prerelease,
        "published_at": "2026-12-01T00:00:00Z",
        "html_url": f"{GITHUB_RELEASES_PAGE}{tag}",
        "assets": assets,
    }
