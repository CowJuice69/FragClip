"""Entry point: ``python -m fragclip`` serves the local web app."""
from __future__ import annotations

import sys


def main() -> None:
    import uvicorn

    from . import config, instance

    config.ensure_dirs()
    if not instance.acquire():
        sys.exit(f"FragClip is already open: {instance.running_url() or config.DATA_DIR}")
    instance.publish_url(f"http://{config.HOST}:{config.PORT}/")
    print("FragClip — CS2 highlights (local)")
    print(f"  data:   {config.DATA_DIR}")
    print(f"  config: {config.CONFIG_DIR}")
    print(f"  open:   http://{config.HOST}:{config.PORT}/")
    # access_log off: request lines can contain query strings (e.g. the Steam OpenID callback)
    uvicorn.run("fragclip.main:app", host=config.HOST, port=config.PORT, log_level="info", access_log=False)


if __name__ == "__main__":
    sys.exit(main())
