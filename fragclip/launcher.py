"""FragClip desktop launcher: starts the local server and opens the browser.

This is the entry point of the portable build (``FragClip.exe``) as well as the
``fragclip-app`` console script.  It never exposes the app beyond localhost.
"""
from __future__ import annotations

import argparse
import logging
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

RENDER_HELPER_FLAG = "--render-helper"


def port_free(host: str, port: int) -> bool:
    if not (0 < port < 65536):
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
            return True
        except OSError:
            return False


def pick_port(host: str, preferred: int) -> int:
    """Prefer ``preferred``; if busy, take the next free port nearby."""
    for candidate in range(preferred, preferred + 40):
        if port_free(host, candidate):
            return candidate
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def _setup_logging(config) -> None:
    try:
        logs = config.DATA_DIR / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            filename=str(logs / "app.log"),
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
            encoding="utf-8",
        )
    except OSError:
        pass


def _safe_print(text: str) -> None:
    try:
        if sys.stdout is not None:
            print(text, flush=True)
    except Exception:  # noqa: BLE001 - windowed builds have no stdout
        pass


def _error_dialog(message: str) -> None:
    if not getattr(sys, "frozen", False):
        return
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, "FragClip", 0x10)
    except Exception:  # noqa: BLE001
        pass


def _open_running_instance(url: str | None, no_browser: bool) -> int:
    """FragClip is already open: show it instead of starting a second job queue."""
    if url is None or no_browser:
        _safe_print(f"FragClip is already open{f' at {url}' if url else ''}.")
        return 1
    _safe_print(f"FragClip is already open; opening {url}")
    webbrowser.open(url)
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == [RENDER_HELPER_FLAG]:
        # FragClip.exe has no "python -m": the recorder re-runs the exe with this flag
        from .services import win_desktop

        return win_desktop.main(argv[1:])

    parser = argparse.ArgumentParser(prog="fragclip", description="FragClip — CS2 highlights (local)")
    parser.add_argument("--port", type=int, default=None, help="preferred port (default 8765)")
    parser.add_argument("--host", default=None, help="listen address (default 127.0.0.1)")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser automatically")
    args = parser.parse_args(argv)

    try:
        from . import config, instance
        from .services import updater

        config.ensure_dirs()
        _setup_logging(config)
        if getattr(sys, "frozen", False):
            # An update may have been armed or interrupted (e.g. power loss) between swap steps.
            outcome, message = updater.startup_recovery(config.ROOT)
            if outcome == "waiting":
                _safe_print(message or "An update is being installed. FragClip will start again by itself in a moment.")
                return 0
            if outcome == "handoff":
                _safe_print("Finishing an interrupted update…")
                return 0
            if message:
                logging.getLogger("fragclip.launcher").warning("update recovery: %s", message)
        if not instance.acquire():
            return _open_running_instance(instance.running_url(), args.no_browser)
        host = config.HOST = args.host or config.HOST
        preferred = args.port or config.PORT
        port = pick_port(host, preferred)
        config.PORT = port  # Steam sign-in builds return_to/realm from the port actually in use
        display_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
        url = f"http://{display_host}:{port}/"
        if port != preferred:
            _safe_print(f"Port {preferred} is in use; using {port}.")

        instance.publish_url(url)

        import uvicorn

        from .main import app

        if not args.no_browser:
            def _open() -> None:
                time.sleep(0.9)
                try:
                    webbrowser.open(url)
                except Exception:  # noqa: BLE001
                    pass

            threading.Thread(target=_open, name="fragclip-browser", daemon=True).start()

        _safe_print("FragClip — CS2 highlights (local)")
        _safe_print(f"  open:  {url}")
        _safe_print(f"  data:  {config.DATA_DIR}")
        _safe_print("  (close this window or press Ctrl+C to exit)")
        uvicorn.run(app, host=host, port=port, log_level="info", log_config=None, access_log=False)
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception as exc:  # noqa: BLE001
        logging.getLogger("fragclip.launcher").exception("Failed to start FragClip")
        _safe_print(f"Failed to start FragClip: {exc}")
        _error_dialog(f"Could not start FragClip:\n\n{exc}\n\nDetails in data\\logs\\app.log")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
