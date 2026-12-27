"""Static CS2 map catalogue (display names + asset availability)."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

_DATA_FILE = Path(__file__).resolve().parent / "data" / "maps.json"

_PRETTY_FALLBACK = {
    "de_mirage": "Mirage", "de_inferno": "Inferno", "de_dust2": "Dust II", "de_nuke": "Nuke",
    "de_ancient": "Ancient", "de_anubis": "Anubis", "de_overpass": "Overpass", "de_vertigo": "Vertigo",
    "de_train": "Train", "de_cache": "Cache", "de_cbble": "Cobblestone", "de_mills": "Mills",
    "de_thera": "Thera", "de_assembly": "Assembly", "cs_office": "Office", "cs_italy": "Italy",
    "de_shortdust": "Short Dust", "de_lake": "Lake",
}


@lru_cache(maxsize=1)
def all_maps() -> list[dict[str, Any]]:
    try:
        data = json.loads(_DATA_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
    except (OSError, ValueError):
        pass
    return []


@lru_cache(maxsize=1)
def _by_key() -> dict[str, dict[str, Any]]:
    return {m["key"]: m for m in all_maps() if isinstance(m, dict) and m.get("key")}


def map_display_name(key: str | None) -> str | None:
    if not key:
        return None
    entry = _by_key().get(key)
    if entry and entry.get("name"):
        return str(entry["name"])
    if key in _PRETTY_FALLBACK:
        return _PRETTY_FALLBACK[key]
    name = re.sub(r"^(de|cs|ar|dz|mg|gd)_", "", key).replace("_", " ").strip()
    return name.title() if name else key


def map_meta(key: str | None) -> dict[str, Any]:
    if not key:
        return {"key": None, "name": "Mapa desconhecido", "thumb": False, "icon": False}
    entry = _by_key().get(key)
    return {
        "key": key,
        "name": map_display_name(key),
        "thumb": bool(entry and entry.get("thumb")),
        "icon": bool(entry and entry.get("icon")),
    }
