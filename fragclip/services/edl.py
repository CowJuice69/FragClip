"""Edit Decision List: moments -> deterministic edit plan + effect presets.

The EDL is the contract between analysis, the HLAE recorder and the composer.
All effect settings live in PRESETS so they can be tuned without touching the
engine (the "juice" is data, not code).
"""
from __future__ import annotations

from typing import Any

from .. import config, db

PRESETS: dict[str, dict[str, Any]] = {
    "clean": {
        "id": "clean",
        "name": "Clean",
        "description": "Clipe cru com fade suave e título discreto. Ideal para compartilhar o momento sem distração.",
        "kill_flash": False,
        "flash_strength": 0.0,
        "flash_duration_s": 0.12,
        "vignette": False,
        "title": True,
        "title_style": "lower",
        "title_duration_s": 3.0,
        "fade_in_s": 0.25,
        "fade_out_s": 0.35,
    },
    "flash": {
        "id": "flash",
        "name": "Flash",
        "description": "Clean + flash branco rápido em cada kill do jogador em destaque.",
        "kill_flash": True,
        "flash_strength": 0.42,
        "flash_duration_s": 0.13,
        "vignette": False,
        "title": True,
        "title_style": "lower",
        "title_duration_s": 3.0,
        "fade_in_s": 0.25,
        "fade_out_s": 0.35,
    },
    "hype": {
        "id": "hype",
        "name": "Hype",
        "description": "Flash mais forte, vinheta escura nas bordas e título em destaque — energia de montagem.",
        "kill_flash": True,
        "flash_strength": 0.55,
        "flash_duration_s": 0.16,
        "vignette": True,
        "title": True,
        "title_style": "hero",
        "title_duration_s": 3.6,
        "fade_in_s": 0.2,
        "fade_out_s": 0.35,
    },
}

RESOLUTIONS: dict[str, dict[str, Any]] = {
    "1080p60": {"id": "1080p60", "label": "1080p60", "width": 1920, "height": 1080, "fps": 60},
    "720p60": {"id": "720p60", "label": "720p60", "width": 1280, "height": 720, "fps": 60},
}


def presets_payload() -> dict[str, Any]:
    return {
        "presets": [
            {"id": p["id"], "name": p["name"], "description": p["description"]}
            for p in PRESETS.values()
        ],
        "resolutions": [
            {k: r[k] for k in ("id", "label", "width", "height", "fps")} for r in RESOLUTIONS.values()
        ],
    }


def select_moments(analysis: dict[str, Any], moment_ids: list[str] | None, top_n: int) -> list[dict[str, Any]]:
    moments = list(analysis.get("moments") or [])
    moments.sort(key=lambda m: m.get("rank", 999))
    if moment_ids is None:
        return moments[: max(1, int(top_n))]
    by_id = {m["id"]: m for m in moments}
    selected: list[dict[str, Any]] = []
    for mid in moment_ids:
        if mid not in by_id:
            raise ValueError(f"Momento desconhecido: {mid}")
        if by_id[mid] not in selected:
            selected.append(by_id[mid])
    return selected


def build_edl(
    match_id: str,
    analysis: dict[str, Any],
    moment_ids: list[str] | None = None,
    preset: str | None = None,
    resolution: str | None = None,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the EDL document for a match's (selected) moments."""
    settings = settings or config.load_settings()
    preset_id = preset or settings.get("default_preset", "clean")
    res_id = resolution or settings.get("default_resolution", "1080p60")
    if preset_id not in PRESETS:
        raise ValueError(f"Preset inválido: {preset_id}")
    if res_id not in RESOLUTIONS:
        raise ValueError(f"Resolução inválida: {res_id}")
    preset_cfg = PRESETS[preset_id]
    res_cfg = RESOLUTIONS[res_id]
    tickrate = float((analysis.get("meta") or {}).get("tickrate") or 64.0)
    map_key = analysis.get("map")
    from .. import maps as maps_mod

    map_name = maps_mod.map_display_name(map_key) or "Mapa"
    featured_name = analysis.get("featured_name") or "Jogador"
    featured_steamid = analysis.get("featured_steamid")

    moments = select_moments(analysis, moment_ids, int(settings.get("top_n", 5)))
    clips: list[dict[str, Any]] = []
    for moment in moments:
        start = int(moment["start_tick"])
        end = int(moment["end_tick"])
        duration = round((end - start) / tickrate, 3)
        events = []
        for ev in moment.get("events", []):
            tick = int(ev.get("tick", 0))
            if start <= tick <= end:
                events.append({
                    "type": ev.get("type", "event"),
                    "label": ev.get("label", ""),
                    "tick": tick,
                    "clip_time_s": round((tick - start) / tickrate, 3),
                })
        events.sort(key=lambda e: e["tick"])
        kill_times = [e["clip_time_s"] for e in events if e["type"] == "kill"]
        title_end = min(duration, 0.3 + float(preset_cfg["title_duration_s"]))
        overlays = []
        if preset_cfg["title"]:
            overlays.append({
                "type": "title",
                "text": moment.get("title", "Highlight"),
                "subtitle": f"{map_name} · Round {moment.get('round')} · {featured_name}",
                "style": preset_cfg["title_style"],
                "start_s": 0.3,
                "end_s": round(title_end, 3),
            })
        clips.append({
            "moment_id": moment.get("id"),
            "rank": moment.get("rank"),
            "score": moment.get("score"),
            "title": moment.get("title"),
            "tags": moment.get("tags", []),
            "round": moment.get("round"),
            "featured_steamid": moment.get("featured_steamid") or featured_steamid,
            "featured_name": moment.get("featured_name") or featured_name,
            "max_rounds": len(analysis.get("rounds") or []),
            "start_tick": start,
            "end_tick": end,
            "duration_s": duration,
            "events": events,
            "overlays": overlays,
            "effects": {
                "kill_flash": bool(preset_cfg["kill_flash"]),
                "flash_strength": float(preset_cfg["flash_strength"]),
                "flash_duration_s": float(preset_cfg["flash_duration_s"]),
                "flash_times_s": kill_times,
                "vignette": bool(preset_cfg["vignette"]),
                "fade_in_s": float(preset_cfg["fade_in_s"]),
                "fade_out_s": float(preset_cfg["fade_out_s"]),
            },
        })

    return {
        "version": 1,
        "generator": f"FragClip {config.VERSION}",
        "created_at": db.now_iso(),
        "match_id": match_id,
        "map": map_key,
        "map_name": map_name,
        "mode": analysis.get("mode"),
        "featured": {"steamid": featured_steamid, "name": featured_name},
        "tickrate": tickrate,
        "preset": {k: preset_cfg[k] for k in ("id", "name", "description", "kill_flash", "vignette", "title_style")},
        "resolution": dict(res_cfg),
        "clips": clips,
    }
