"""CS2 demo analysis: rounds, kills, stats, highlight moments (demoparser2)."""
from __future__ import annotations

import json
import math
from bisect import bisect_right
from pathlib import Path
from typing import Any

import pandas as pd
from demoparser2 import DemoParser

from .. import config, db
from .. import maps as maps_mod
from . import scoring

TICKRATE = 64.0
KILL_GAP_SECONDS = 15.0
MIN_KILLS_PER_MOMENT = 2
MAX_MOMENTS = 12


class AnalysisError(RuntimeError):
    """User-facing demo parsing error."""


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def _sid(value: Any) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    if isinstance(value, float):
        if not math.isfinite(value):
            return ""
        value = int(value)
    text = str(value).strip()
    if text in ("", "0", "None", "nan", "<NA>"):
        return ""
    if text.endswith(".0") and text[:-2].isdigit():
        text = text[:-2]
    return text


def _int(value: Any, default: int = 0) -> int:
    try:
        if value is None:
            return default
        if isinstance(value, float) and not math.isfinite(value):
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


def _float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        f = float(value)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _flag(value: Any) -> bool:
    if value is None:
        return False
    try:
        if pd.isna(value):
            return False
    except (TypeError, ValueError):
        pass
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return bool(value)


def _norm_side(value: Any) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and not math.isfinite(value):
            return ""
        return {2: "T", 3: "CT"}.get(int(value), "")
    text = str(value or "").strip().upper()
    if not text or text in ("NAN", "NONE"):
        return ""
    if "TERROR" in text or text == "T":
        return "T"
    if text == "CT" or "COUNTER" in text:
        return "CT"
    return ""


def _safe_event(parser: DemoParser, name: str, **kwargs: Any) -> pd.DataFrame:
    try:
        df = parser.parse_event(name, **kwargs)
    except Exception:  # noqa: BLE001 - optional events may be missing in some demos
        return pd.DataFrame()
    if df is None or not isinstance(df, pd.DataFrame):
        return pd.DataFrame()
    return df


def _records(df: pd.DataFrame) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []
    return df.to_dict("records")


# --------------------------------------------------------------------------- #
# main parser
# --------------------------------------------------------------------------- #
def analyze_demo(
    demo_path: Path,
    *,
    featured_steamid: str | None = None,
    lead_in_s: float = 4.0,
    lead_out_s: float = 3.0,
) -> dict[str, Any]:
    """Parse a CS2 .dem and return stats + highlight moments for one featured player."""
    demo_path = Path(demo_path)
    if not demo_path.is_file():
        raise AnalysisError("Arquivo de demo não encontrado.")
    parser = DemoParser(str(demo_path))

    try:
        header = parser.parse_header() or {}
    except Exception:  # noqa: BLE001
        header = {}
    map_key = str(header.get("map_name") or "").strip() or "unknown"

    # ---------------- rounds ----------------
    starts_df = _safe_event(parser, "round_start")
    ends_df = _safe_event(parser, "round_end")
    freeze_df = _safe_event(parser, "round_freeze_end")
    begin_df = _safe_event(parser, "begin_new_match")

    start_ticks = sorted(_int(r.get("tick")) for r in _records(starts_df))
    freeze_ticks = sorted(_int(r.get("tick")) for r in _records(freeze_df))
    match_start_tick = max((_int(r.get("tick")) for r in _records(begin_df)), default=0)

    end_rows = sorted(_records(ends_df), key=lambda r: _int(r.get("tick")))
    if not end_rows:
        raise AnalysisError("Nenhuma rodada encontrada — o arquivo não parece ser uma demo de partida do CS2.")

    rounds: list[dict[str, Any]] = []
    for row in end_rows:
        end_tick = _int(row.get("tick"))
        if end_tick < match_start_tick - 10:
            continue  # warmup round end
        prior = [t for t in start_ticks if t <= end_tick]
        start_tick = prior[-1] if prior else max(0, end_tick - 64 * 120)
        freeze_in = [t for t in freeze_ticks if start_tick <= t <= end_tick]
        freeze_end = freeze_in[-1] if freeze_in else start_tick
        winner = _norm_side(row.get("winner"))
        rounds.append({
            "index": len(rounds) + 1,
            "start_tick": start_tick,
            "freeze_end_tick": freeze_end,
            "end_tick": end_tick,
            "winner": winner,
        })
    if not rounds:
        raise AnalysisError("Nenhuma rodada válida encontrada na demo.")

    round_starts = [r["start_tick"] for r in rounds]

    def round_index_for(tick: int) -> int:
        idx = bisect_right(round_starts, tick) - 1
        return max(0, min(len(rounds) - 1, idx))

    # ---------------- probe ticks: rosters, names, slots ----------------
    probe_ticks: list[int] = []
    for r in rounds:
        probe = min(r["start_tick"] + 10, r["end_tick"])
        probe_ticks.append(max(r["start_tick"], probe))
    tick_cols = ["steamid", "name", "team_name", "is_alive", "user_id"]
    try:
        ticks_df = parser.parse_ticks(tick_cols, ticks=probe_ticks)
    except Exception:  # noqa: BLE001 - user_id may be unavailable in some builds
        try:
            ticks_df = parser.parse_ticks(["steamid", "name", "team_name", "is_alive"], ticks=probe_ticks)
        except Exception as exc:  # noqa: BLE001
            raise AnalysisError(f"Falha ao ler os jogadores da demo: {exc}") from exc

    tick_rows = _records(ticks_df)
    rows_by_tick: dict[int, list[dict[str, Any]]] = {}
    for row in tick_rows:
        rows_by_tick.setdefault(_int(row.get("tick")), []).append(row)

    players: dict[str, dict[str, Any]] = {}

    def touch_player(sid: str, name: str, slot: int | None = None) -> None:
        if not sid:
            return
        p = players.setdefault(sid, {"steamid": sid, "name": "", "slot": None})
        if name and (not p["name"] or name != sid):
            p["name"] = name
        if slot is not None and p["slot"] is None:
            p["slot"] = slot

    rosters: dict[int, dict[str, str]] = {}
    # teams keep their identity when they swap sides: team 0 is the one that started as CT
    team_of: dict[str, int] = {}
    ct_team: dict[int, int] = {}  # round number -> team playing CT

    def join_team(sid: str, side: str, r_no: int) -> None:
        if sid and side:
            team_of.setdefault(sid, ct_team[r_no] if side == "CT" else 1 - ct_team[r_no])

    def team_side(sid: str, r_no: int) -> str:
        if sid not in team_of:
            return ""
        return "CT" if team_of[sid] == ct_team[r_no] else "T"

    probe_sorted = sorted(set(probe_ticks))
    for r in rounds:
        roster: dict[str, str] = {}
        chosen_tick = None
        for t in probe_sorted:
            if r["start_tick"] <= t <= r["end_tick"] and t in rows_by_tick:
                chosen_tick = t
                break
            if t > r["end_tick"]:
                break
        for row in rows_by_tick.get(chosen_tick, []) if chosen_tick is not None else []:
            sid = _sid(row.get("steamid"))
            if not sid:
                continue
            side = _norm_side(row.get("team_name"))
            name = str(row.get("name") or "").strip()
            user_id = row.get("user_id")
            slot = None
            try:
                if user_id is not None and not pd.isna(user_id):
                    slot = int(user_id) + 1
            except (TypeError, ValueError):
                slot = None
            touch_player(sid, name, slot)
            if side:
                roster[sid] = side
        ct_votes = sum(
            1 if (side == "CT") == (team_of[sid] == 0) else -1
            for sid, side in roster.items() if sid in team_of
        )
        ct_team[r["index"]] = (0 if ct_votes > 0 else 1) if ct_votes else ct_team.get(r["index"] - 1, 0)
        for sid, side in roster.items():
            join_team(sid, side, r["index"])
        if not roster and r["index"] > 1:
            roster = dict(rosters.get(r["index"] - 1, {}))
        rosters[r["index"]] = roster

    if not players:
        raise AnalysisError("Não foi possível identificar os jogadores da demo.")

    # ---------------- deaths & kills ----------------
    deaths_df = _safe_event(parser, "player_death", player=["team_name"], other=["is_warmup_period"])
    death_rows = sorted(_records(deaths_df), key=lambda r: _int(r.get("tick")))
    if not death_rows:
        raise AnalysisError("Nenhum evento de morte encontrado — demo inválida ou incompleta.")

    first_round_tick = rounds[0]["start_tick"]
    kills: list[dict[str, Any]] = []
    deaths: list[dict[str, Any]] = []
    for row in death_rows:
        tick = _int(row.get("tick"))
        if tick < first_round_tick - 5:
            continue
        if _flag(row.get("is_warmup_period")):
            continue
        r_idx = round_index_for(tick)
        r_no = rounds[r_idx]["index"]
        roster = rosters.get(r_no, {})
        victim = _sid(row.get("user_steamid"))
        attacker = _sid(row.get("attacker_steamid"))
        assister = _sid(row.get("assister_steamid"))
        victim_name = str(row.get("user_name") or "").strip()
        attacker_name = str(row.get("attacker_name") or "").strip()
        victim_side = _norm_side(row.get("user_team_name")) or roster.get(victim, "")
        attacker_side = _norm_side(row.get("attacker_team_name")) or roster.get(attacker, "")
        if victim:
            touch_player(victim, victim_name)
            join_team(victim, victim_side, r_no)
            deaths.append({"tick": tick, "round_index": r_idx, "victim": victim, "side": victim_side})
        if not attacker or attacker == victim:
            continue  # suicide / world
        if attacker_side and victim_side and attacker_side == victim_side:
            continue  # teamkill
        if attacker:
            touch_player(attacker, attacker_name)
            join_team(attacker, attacker_side, r_no)
        kills.append({
            "tick": tick,
            "round_index": r_idx,
            "attacker": attacker,
            "attacker_name": attacker_name,
            "attacker_side": attacker_side,
            "victim": victim,
            "victim_name": victim_name,
            "victim_side": victim_side,
            "assister": assister,
            "weapon": str(row.get("weapon") or "").strip().lower(),
            "headshot": _flag(row.get("headshot")),
            "penetrated": _flag(row.get("penetrated")),
            "thrusmoke": _flag(row.get("thrusmoke")),
            "noscope": _flag(row.get("noscope")),
            "attackerblind": _flag(row.get("attackerblind")),
            "assistedflash": _flag(row.get("assistedflash")),
        })
    kills.sort(key=lambda k: k["tick"])
    deaths.sort(key=lambda d: d["tick"])

    # ---------------- bomb events ----------------
    bomb_events: list[dict[str, Any]] = []
    for ev_name, ev_type, label in (
        ("bomb_planted", "bomb_planted", "Bomba plantada"),
        ("bomb_defused", "bomb_defused", "Bomba desarmada"),
        ("bomb_exploded", "bomb_exploded", "Bomba explodiu"),
    ):
        for row in _records(_safe_event(parser, ev_name)):
            tick = _int(row.get("tick"))
            if tick < first_round_tick - 5:
                continue
            site = str(row.get("site") or "").strip()
            bomb_events.append({
                "tick": tick,
                "type": ev_type,
                "round_index": round_index_for(tick),
                "user": _sid(row.get("user_steamid")),
                "site": site,
                "label": f"{label} ({site.upper()})" if site else label,
            })
    bomb_events.sort(key=lambda e: e["tick"])

    # ---------------- damage (ADR) ----------------
    damage_by_attacker: dict[str, float] = {}
    for row in _records(_safe_event(parser, "player_hurt")):
        tick = _int(row.get("tick"))
        if tick < first_round_tick - 5:
            continue
        attacker = _sid(row.get("attacker_steamid"))
        victim = _sid(row.get("user_steamid"))
        if not attacker or attacker == victim:
            continue
        r_idx = round_index_for(tick)
        roster = rosters.get(rounds[r_idx]["index"], {})
        if roster.get(attacker) and roster.get(victim) and roster.get(attacker) == roster.get(victim):
            continue  # team damage
        dmg = _float(row.get("dmg_health"))
        if dmg > 0:
            damage_by_attacker[attacker] = damage_by_attacker.get(attacker, 0.0) + dmg

    # ---------------- player stats ----------------
    round_count = len(rounds)
    kills_by: dict[str, list[dict[str, Any]]] = {}
    for k in kills:
        kills_by.setdefault(k["attacker"], []).append(k)
    deaths_by: dict[str, int] = {}
    for d in deaths:
        deaths_by[d["victim"]] = deaths_by.get(d["victim"], 0) + 1
    assists_by: dict[str, int] = {}
    for k in kills:
        if k["assister"] and k["assister"] not in (k["attacker"], k["victim"]):
            assists_by[k["assister"]] = assists_by.get(k["assister"], 0) + 1

    for sid, p in players.items():
        pk = kills_by.get(sid, [])
        p["kills"] = len(pk)
        p["deaths"] = deaths_by.get(sid, 0)
        p["assists"] = assists_by.get(sid, 0)
        p["hs_kills"] = sum(1 for k in pk if k["headshot"])
        p["damage"] = damage_by_attacker.get(sid, 0.0)
        p["adr"] = round(p["damage"] / round_count, 1) if round_count else 0.0
        p["hs_pct"] = round(100.0 * p["hs_kills"] / p["kills"], 1) if p["kills"] else 0.0
        p["side"] = {0: "CT", 1: "T"}.get(team_of.get(sid, -1), "")  # starting side
        p["name"] = p["name"] or f"Jogador {sid[-4:]}"

    # ---------------- featured player ----------------
    featured = ""
    if featured_steamid and featured_steamid in players:
        featured = featured_steamid
    if not featured:
        ranked = sorted(
            players.values(), key=lambda p: (p["kills"], -p["deaths"], p["assists"]), reverse=True
        )
        featured = ranked[0]["steamid"]
    fplayer = players[featured]
    featured_name = fplayer["name"]

    def feat_side_in(r_idx: int) -> str:
        roster = rosters.get(rounds[r_idx]["index"], {})
        return roster.get(featured) or team_side(featured, rounds[r_idx]["index"])

    # ---------------- team scores & round results ----------------
    team_wins = [0, 0]
    for r in rounds:
        if r["winner"]:
            ct = ct_team[r["index"]]
            team_wins[ct if r["winner"] == "CT" else 1 - ct] += 1
    feat_wins = 0
    feat_losses = 0
    for r_idx, r in enumerate(rounds):
        fside = feat_side_in(r_idx)
        r["result"] = "win" if (fside and r["winner"] == fside) else "loss"
        if r["result"] == "win":
            feat_wins += 1
        else:
            feat_losses += 1
    result = "win" if feat_wins > feat_losses else ("loss" if feat_losses > feat_wins else "tie")

    # ---------------- moments for the featured player ----------------
    gap_ticks = round(KILL_GAP_SECONDS * TICKRATE)
    lead_in_ticks = round(lead_in_s * TICKRATE)
    lead_out_ticks = round(lead_out_s * TICKRATE)
    # second pistol = first side swap (MR12, Wingman or short formats; later swaps are overtime)
    halftime = next(
        (i for i in range(1, round_count) if ct_team[rounds[i]["index"]] != ct_team[rounds[i - 1]["index"]]), 0
    )
    pistol_rounds = {0, halftime}

    # deaths per round per side, sorted by tick (for alive counts)
    deaths_in_round: dict[int, list[dict[str, Any]]] = {}
    for d in deaths:
        deaths_in_round.setdefault(d["round_index"], []).append(d)

    def alive_before(r_idx: int, side: str, tick: int) -> int:
        roster = rosters.get(rounds[r_idx]["index"], {})
        total = sum(1 for s in roster.values() if s == side)
        dead = sum(
            1 for d in deaths_in_round.get(r_idx, [])
            if d["side"] == side and d["tick"] < tick
        )
        return max(0, total - dead)

    featured_kills = [k for k in kills_by.get(featured, [])]
    kills_per_round: dict[int, list[dict[str, Any]]] = {}
    for k in featured_kills:
        kills_per_round.setdefault(k["round_index"], []).append(k)
    first_kill_tick_by_round: dict[int, int] = {}
    for k in kills:
        first_kill_tick_by_round.setdefault(k["round_index"], k["tick"])

    moments: list[dict[str, Any]] = []
    for r_idx, r in enumerate(rounds):
        rk = kills_per_round.get(r_idx, [])
        if not rk:
            continue
        clusters: list[list[dict[str, Any]]] = []
        for k in rk:
            if clusters and k["tick"] - clusters[-1][-1]["tick"] <= gap_ticks:
                clusters[-1].append(k)
            else:
                clusters.append([k])
        fside = feat_side_in(r_idx)
        enemy_side = "CT" if fside == "T" else "T"
        for cluster in clusters:
            mk = len(cluster)
            first_tick = cluster[0]["tick"]
            mates_alive = alive_before(r_idx, fside, first_tick) if fside else 0
            enemies_alive = alive_before(r_idx, enemy_side, first_tick)
            round_won = r["winner"] == fside and bool(fside)
            clutch = enemies_alive if (mates_alive == 1 and enemies_alive >= 1 and round_won) else 0
            if mk < MIN_KILLS_PER_MOMENT and clutch == 0:
                continue
            is_entry = first_kill_tick_by_round.get(r_idx) == first_tick
            is_pistol = r_idx in pistol_rounds
            is_last = r_idx == round_count - 1
            planted = any(
                e["type"] == "bomb_planted" and e["round_index"] == r_idx and e["user"] == featured
                for e in bomb_events
            )
            defused = any(
                e["type"] == "bomb_defused" and e["round_index"] == r_idx and e["user"] == featured
                for e in bomb_events
            )
            raw = scoring.raw_score(
                cluster, multikill=mk, clutch=clutch, round_won=round_won, is_pistol=is_pistol,
                is_entry=is_entry, planted=planted, defused=defused, last_round=is_last,
            )
            score = scoring.normalize_score(raw)
            tags = scoring.build_tags(
                cluster, multikill=mk, clutch=clutch, is_pistol=is_pistol, is_entry=is_entry,
                planted=planted, defused=defused,
            )
            title = scoring.build_title(cluster, multikill=mk, clutch=clutch, is_pistol=is_pistol)
            reason = scoring.build_reason(
                multikill=mk, clutch=clutch, is_pistol=is_pistol, last_round=is_last, kills_count=mk,
            )
            start_tick = max(r["start_tick"], first_tick - lead_in_ticks)
            end_tick = min(
                cluster[-1]["tick"] + lead_out_ticks,
                r["end_tick"] + lead_out_ticks,
            )
            end_tick = max(end_tick, cluster[-1]["tick"] + round(0.5 * TICKRATE))

            events: list[dict[str, Any]] = []
            for i, k in enumerate(cluster):
                events.append({
                    "tick": k["tick"],
                    "type": "kill",
                    "label": f"kill {i + 1}/{mk}",
                    "weapon": k["weapon"],
                    "headshot": bool(k["headshot"]),
                    "victim": k["victim_name"] or "inimigo",
                })
            for e in bomb_events:
                if start_tick <= e["tick"] <= end_tick and e["round_index"] == r_idx:
                    events.append({"tick": e["tick"], "type": e["type"], "label": e["label"]})
            if start_tick <= r["end_tick"] <= end_tick:
                events.append({"tick": r["end_tick"], "type": "round_end", "label": "Fim da rodada"})
            events.sort(key=lambda e: e["tick"])

            moments.append({
                "rank": 0,
                "score": int(score),
                "title": title,
                "round": r["index"],
                "side": "attack" if fside == "T" else "defense",
                "tags": tags,
                "kills": mk,
                "start_tick": int(start_tick),
                "end_tick": int(end_tick),
                "duration_s": round((end_tick - start_tick) / TICKRATE, 1),
                "lead_in_s": float(lead_in_s),
                "lead_out_s": float(lead_out_s),
                "featured_steamid": featured,
                "featured_name": featured_name,
                "reason": reason,
                "round_result": "win" if round_won else "loss",
                "events": events,
            })

    moments.sort(key=lambda m: (-m["score"], m["round"]))
    if len(moments) > MAX_MOMENTS:
        moments = moments[:MAX_MOMENTS]
    for i, m in enumerate(moments):
        m["rank"] = i + 1
    moment_rounds = {m["round"] for m in moments}

    rounds_ui = [
        {
            "index": r["index"],
            "winner": r["winner"],
            "result": r["result"],
            "start_tick": r["start_tick"],
            "end_tick": r["end_tick"],
            "has_moment": r["index"] in moment_rounds,
        }
        for r in rounds
    ]

    def _team_block(side: str, score: int) -> dict[str, Any]:
        roster_players = [
            {
                "steamid": p["steamid"],
                "name": p["name"],
                "kills": p["kills"],
                "deaths": p["deaths"],
                "assists": p["assists"],
                "adr": p["adr"],
                "hs_pct": p["hs_pct"],
                "featured": p["steamid"] == featured,
            }
            for p in players.values() if p["side"] == side
        ]
        roster_players.sort(key=lambda p: (-p["kills"], p["deaths"], p["name"]))
        return {"score": score, "players": roster_players}

    teams = {"CT": _team_block("CT", team_wins[0]), "T": _team_block("T", team_wins[1])}
    sides_present = {s for s in ("CT", "T") if teams[s]["players"]}
    max_side_size = max((len(teams[s]["players"]) for s in sides_present), default=0)
    mode = "Wingman" if max_side_size and max_side_size <= 2 else "Competitivo"

    players_out = [
        {
            "steamid": p["steamid"],
            "name": p["name"],
            "side": p["side"],
            "slot": p["slot"],
            "kills": p["kills"],
            "deaths": p["deaths"],
            "assists": p["assists"],
            "adr": p["adr"],
            "hs_pct": p["hs_pct"],
        }
        for p in players.values()
    ]

    return {
        "map": map_key,
        "map_name": maps_mod.map_display_name(map_key),
        "mode": mode,
        "tickrate": TICKRATE,
        "featured_steamid": featured,
        "featured_name": featured_name,
        "teams": teams,
        "rounds": rounds_ui,
        "moments": moments,
        "players": players_out,
        "match": {
            "result": result,
            "score_us": feat_wins,
            "score_them": feat_losses,
            "kills": fplayer["kills"],
            "deaths": fplayer["deaths"],
            "assists": fplayer["assists"],
            "adr": fplayer["adr"],
            "hs_pct": fplayer["hs_pct"],
            "player_name": featured_name,
        },
    }


# --------------------------------------------------------------------------- #
# persistence helper
# --------------------------------------------------------------------------- #
def analysis_from_row(row: Any) -> dict[str, Any] | None:
    raw = row["analysis_json"] if row is not None else None
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def analyze_match(match_id: str, *, steamid: str | None = None) -> dict[str, Any]:
    """Analyze the demo of a match row and persist metadata + moments."""
    row = db.get_match(match_id)
    if row is None:
        raise AnalysisError("Partida não encontrada.")
    if not row["demo_path"] or not Path(row["demo_path"]).is_file():
        raise AnalysisError("A demo desta partida ainda não está disponível no disco.")
    settings = config.load_settings()
    target = (steamid or config.load_credentials().get("steamid") or "").strip() or None
    # an upload may already be configured for another steamid; keep override only when it exists in the demo
    result = analyze_demo(
        Path(row["demo_path"]),
        featured_steamid=target,
        lead_in_s=float(settings.get("lead_in_s", 4.0)),
        lead_out_s=float(settings.get("lead_out_s", 3.0)),
    )
    moments = result["moments"]
    for i, moment in enumerate(moments):
        moment["id"] = f"m_{match_id}_{i + 1}"

    analysis_doc = {
        "map": result["map"],
        "mode": result["mode"],
        "featured_steamid": result["featured_steamid"],
        "featured_name": result["featured_name"],
        "teams": result["teams"],
        "rounds": result["rounds"],
        "moments": moments,
        "players": result["players"],
        "meta": {
            "tickrate": result["tickrate"],
            "parsed_at": db.now_iso(),
            "lead_in_s": float(settings.get("lead_in_s", 4.0)),
            "lead_out_s": float(settings.get("lead_out_s", 3.0)),
        },
    }
    m = result["match"]
    db.update_match(
        match_id,
        map=result["map"],
        mode=result["mode"],
        result=m["result"],
        score_us=m["score_us"],
        score_them=m["score_them"],
        kills=m["kills"],
        deaths=m["deaths"],
        assists=m["assists"],
        adr=m["adr"],
        hs_pct=m["hs_pct"],
        player_name=m["player_name"],
        featured_steamid=result["featured_steamid"],
        tickrate=result["tickrate"],
        analysis_json=json.dumps(analysis_doc, ensure_ascii=False),
        error=None,
        demo_error=None,
    )
    return result
