"""Download CS2 map thumbnails/icons from MurkyYT/cs2-map-icons and convert them to webp.

Usage:  python scripts/fetch_map_assets.py [--all]
Writes: web/public/maps/thumb/<map>.webp (640x360), web/public/maps/icon/<map>.webp (64x64),
        fragclip/data/maps.json, web/public/maps/CREDITS.md
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import httpx
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "public" / "maps"
DATA = ROOT / "fragclip" / "data"

AVAILABLE = "https://cdn.jsdelivr.net/gh/MurkyYT/cs2-map-icons@main/data/available.json"
CDN = "https://cdn.jsdelivr.net/gh/MurkyYT/cs2-map-icons@main/"
RAW = "https://raw.githubusercontent.com/MurkyYT/cs2-map-icons/main/"

# hand-picked thumb index (1-based) for the classic maps, others use the first
PREFERRED = {
    "de_mirage": 1, "de_inferno": 2, "de_ancient": 2, "de_nuke": 1,
    "de_anubis": 2, "de_dust2": 3, "de_overpass": 1, "de_train": 1,
    "de_vertigo": 1, "de_cache": 1, "de_cbble": 1,
}
SKIP = {"lobby_mapveto", "rush_001"}


def to_webp(data: bytes, size: tuple[int, int], mode: str = "cover") -> bytes:
    im = Image.open(io.BytesIO(data)).convert("RGBA")
    tw, th = size
    if mode == "cover":
        scale = max(tw / im.width, th / im.height)
        nw, nh = max(tw, round(im.width * scale)), max(th, round(im.height * scale))
        im = im.resize((nw, nh), Image.LANCZOS)
        left, top = (nw - tw) // 2, (nh - th) // 2
        im = im.crop((left, top, left + tw, top + th))
    else:  # contain
        im.thumbnail((tw, th), Image.LANCZOS)
        canvas = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
        canvas.paste(im, ((tw - im.width) // 2, (th - im.height) // 2), im)
        im = canvas
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=82, method=6)
    return buf.getvalue()


def main() -> None:
    include_all = "--all" in sys.argv
    (OUT / "thumb").mkdir(parents=True, exist_ok=True)
    (OUT / "icon").mkdir(parents=True, exist_ok=True)
    DATA.mkdir(parents=True, exist_ok=True)

    with httpx.Client(timeout=60, follow_redirects=True) as http:
        avail = http.get(AVAILABLE).json()["maps"]
        maps_meta = {}
        for key, info in avail.items():
            if key in SKIP:
                continue
            if not include_all and not (key.startswith("de_") or key.startswith("cs_") or key.startswith("ar_")):
                continue
            display = info.get("display_name") or key
            thumbs = info.get("thumb_paths") or []
            icon_url = (info.get("path") or "").replace(RAW, CDN)
            entry = {"key": key, "name": display, "thumb": False, "icon": False}

            if icon_url:
                try:
                    r = http.get(icon_url)
                    r.raise_for_status()
                    (OUT / "icon" / f"{key}.webp").write_bytes(to_webp(r.content, (64, 64), "contain"))
                    entry["icon"] = True
                except Exception as exc:  # noqa: BLE001
                    print(f"  icon fail {key}: {exc}")

            if thumbs:
                idx = PREFERRED.get(key, 1)
                idx = min(idx, len(thumbs))
                url = thumbs[idx - 1].replace(RAW, CDN)
                try:
                    r = http.get(url)
                    r.raise_for_status()
                    (OUT / "thumb" / f"{key}.webp").write_bytes(to_webp(r.content, (640, 360)))
                    entry["thumb"] = True
                except Exception as exc:  # noqa: BLE001
                    print(f"  thumb fail {key}: {exc}")
            maps_meta[key] = entry
            print(f"{key:22s} {display:14s} thumb={entry['thumb']} icon={entry['icon']}")

    maps = sorted(maps_meta.values(), key=lambda m: m["key"])
    (DATA / "maps.json").write_text(json.dumps(maps, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "CREDITS.md").write_text(
        "# Map assets\n\nMap icons and screenshots extracted from the Counter-Strike 2 game files by\n"
        "[MurkyYT/cs2-map-icons](https://github.com/MurkyYT/cs2-map-icons) and converted to WebP.\n"
        "The assets are property of Valve Corporation.\n",
        encoding="utf-8",
    )
    print(f"done: {len(maps)} maps")


if __name__ == "__main__":
    main()
