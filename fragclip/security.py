"""Keep other websites away from the local API (DNS rebinding and cross-site requests)."""
from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from . import config

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# Vite dev/preview servers proxy /api keeping their own Origin (web/vite.config.ts)
DEV_ORIGINS = {f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (5173, 4173)}


def host_allowed(host: str) -> bool:
    """Accept localhost, the configured host and IP literals (rebinding always needs a domain name)."""
    try:
        name = urlsplit(f"//{host}").hostname or ""
    except ValueError:
        return False
    if name in ("localhost", config.HOST.lower()):
        return bool(name)
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


def origin_allowed(origin: str, host: str) -> bool:
    origin = origin.lower()
    if origin == f"http://{host.lower()}":
        return True
    return not config.IS_FROZEN and origin in DEV_ORIGINS


class LocalOnlyMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http":
            headers = Headers(scope=scope)
            host = headers.get("host", "")
            origin = headers.get("origin")
            blocked = not host_allowed(host) or (
                scope["method"] not in SAFE_METHODS and origin is not None and not origin_allowed(origin, host)
            )
            if blocked:
                response = JSONResponse(
                    {"detail": "Requisição bloqueada: o FragClip só aceita acesso pela própria interface local."},
                    status_code=403,
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
