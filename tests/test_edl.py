import pytest

from fragclip.services import edl


def _moment(mid, rank, score, title, round_no, start, end, kill_ticks, **kw):
    events = [{"tick": t, "type": "kill", "label": f"kill {i + 1}/{len(kill_ticks)}",
               "weapon": "ak47", "headshot": i == 0, "victim": "x"} for i, t in enumerate(kill_ticks)]
    events.append({"tick": end - 20, "type": "round_end", "label": "Fim da rodada"})
    base = {
        "id": mid, "rank": rank, "score": score, "title": title, "round": round_no, "side": "attack",
        "tags": ["3K"], "kills": len(kill_ticks), "start_tick": start, "end_tick": end,
        "duration_s": round((end - start) / 64.0, 1), "featured_steamid": "111", "featured_name": "CowJuice",
        "reason": "3 kills", "events": events,
    }
    base.update(kw)
    return base


ANALYSIS = {
    "map": "de_mirage",
    "mode": "Competitivo",
    "featured_steamid": "111",
    "featured_name": "CowJuice",
    "teams": {"CT": {"score": 2, "players": []}, "T": {"score": 1, "players": []}},
    "rounds": [{"index": i, "winner": "T", "result": "win", "start_tick": i * 1000, "end_tick": i * 1000 + 900,
                "has_moment": i in (3, 5)} for i in range(1, 7)],
    "moments": [
        # deliberately unsorted by rank in the list
        _moment("m_x_2", 2, 80, "3K de AK", 5, 5000, 5240, [5100, 5150, 5200]),
        _moment("m_x_1", 1, 95, "ACE de AWP", 3, 3000, 3280, [3128, 3160, 3200, 3230, 3264]),
        _moment("m_x_3", 3, 60, "Clutch 1v2", 6, 6000, 6150, [6064]),
    ],
    "meta": {"tickrate": 64.0},
}


def test_clean_preset_defaults_to_top_n():
    doc = edl.build_edl("m1", ANALYSIS, None, "clean", "1080p60",
                        {"top_n": 2, "default_preset": "clean", "default_resolution": "1080p60"})
    assert doc["map"] == "de_mirage"
    assert doc["map_name"] == "Mirage"
    assert doc["preset"]["id"] == "clean"
    assert doc["resolution"]["width"] == 1920 and doc["resolution"]["fps"] == 60
    assert [c["moment_id"] for c in doc["clips"]] == ["m_x_1", "m_x_2"]
    clip = doc["clips"][0]
    assert clip["duration_s"] == pytest.approx(280 / 64.0, abs=0.01)
    assert clip["effects"]["kill_flash"] is False
    title = clip["overlays"][0]
    assert title["text"] == "ACE de AWP"
    assert title["subtitle"] == "Mirage · Round 3 · CowJuice"
    assert title["style"] == "lower"
    ev = {e["label"]: e for e in clip["events"]}
    # kill ticks become clip-relative seconds
    assert ev["kill 1/5"]["clip_time_s"] == pytest.approx((3128 - 3000) / 64.0, abs=0.01)
    assert ev["kill 5/5"]["clip_time_s"] == pytest.approx((3264 - 3000) / 64.0, abs=0.01)


def test_flash_and_hype_presets_enable_effects():
    flash = edl.build_edl("m1", ANALYSIS, ["m_x_2"], "flash", "720p60")
    clip = flash["clips"][0]
    assert clip["effects"]["kill_flash"] is True
    assert clip["effects"]["vignette"] is False
    assert clip["effects"]["flash_times_s"] == pytest.approx([(100) / 64.0, (150) / 64.0, (200) / 64.0], abs=0.01)
    assert flash["resolution"]["width"] == 1280

    hype = edl.build_edl("m1", ANALYSIS, ["m_x_2"], "hype", "1080p60")
    c = hype["clips"][0]
    assert c["effects"]["kill_flash"] is True and c["effects"]["vignette"] is True
    assert c["overlays"][0]["style"] == "hero"


def test_unknown_preset_resolution_or_moment_raise():
    with pytest.raises(ValueError):
        edl.build_edl("m1", ANALYSIS, None, "nope", "1080p60")
    with pytest.raises(ValueError):
        edl.build_edl("m1", ANALYSIS, None, "clean", "4k120")
    with pytest.raises(ValueError):
        edl.build_edl("m1", ANALYSIS, ["missing"], "clean", "1080p60")


def test_presets_payload_lists_three_presets():
    payload = edl.presets_payload()
    assert [p["id"] for p in payload["presets"]] == ["clean", "flash", "hype"]
    assert {r["id"] for r in payload["resolutions"]} == {"1080p60", "720p60"}
