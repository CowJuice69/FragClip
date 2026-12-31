"""Entry point: ``python -m fragclip`` serves the local web app."""
from __future__ import annotations

import sys


def main() -> None:
    import uvicorn

    from . import config, instance

    config.ensure_dirs()
    if not instance.acquire():
        sys.exit(f"O FragClip já está aberto: {instance.running_url() or config.DATA_DIR}")
    instance.publish_url(f"http://{config.HOST}:{config.PORT}/")
    print("FragClip — CS2 highlights (local)")
    print(f"  dados:  {config.DATA_DIR}")
    print(f"  config: {config.CONFIG_DIR}")
    print(f"  abra:   http://{config.HOST}:{config.PORT}/")
    uvicorn.run("fragclip.main:app", host=config.HOST, port=config.PORT, log_level="info")


if __name__ == "__main__":
    sys.exit(main())
