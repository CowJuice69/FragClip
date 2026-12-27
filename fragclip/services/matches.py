"""Match helpers bridging share codes, DB rows and API payloads."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .. import config, db
from .. import maps as maps_mod
from ..sharecode import InvalidShareCode, decode_share_code, normalize_share_code


def add_match_by_share_code(share_code: str, *, source: str = "manual") -> tuple[Any, bool]:
    """Insert a match row from a share code. Returns (row, created)."""
    sc = decode_share_code(share_code)  # raises InvalidShareCode
    match_id = str(sc.match_id)
    existing = db.get_match(match_id)
    if existing is not None:
        if not existing["share_code"]:
            existing = db.update_match(match_id, share_code=sc.share_code)
        return existing, False
    row = db.insert_match(match_id, share_code=sc.share_code, source=source)
    return row, True


def detail_for(row: Any) -> dict[str, Any]:
    clips = db.clips_by_match()
    summary = db.match_summary(row, all_clips=clips)
    analysis = None
    if row["analysis_json"]:
        try:
            analysis = json.loads(row["analysis_json"])
        except ValueError:
            analysis = None
    demo = None
    if row["demo_path"]:
        try:
            display_path = os.path.relpath(row["demo_path"], config.ROOT).replace("\\", "/")
            if display_path.startswith(".."):
                display_path = row["demo_path"]
        except ValueError:
            display_path = row["demo_path"]
        demo = {
            "path": display_path,
            "size_bytes": row["demo_size"],
            "tickrate": row["tickrate"] or 64.0,
            "downloaded_at": row["demo_downloaded_at"],
        }
    detail = dict(summary)
    detail.update({
        "teams": (analysis or {}).get("teams"),
        "featured_steamid": (analysis or {}).get("featured_steamid") or row["featured_steamid"],
        "rounds": (analysis or {}).get("rounds") or [],
        "moments": (analysis or {}).get("moments") or [],
        "demo": demo,
    })
    return detail


def ensure_valid_share_code(text: str) -> str:
    try:
        return normalize_share_code(text)
    except InvalidShareCode as exc:
        raise ValueError(str(exc)) from exc


def map_name_for(row: Any) -> str:
    return maps_mod.map_display_name(row["map"]) or "Partida"
