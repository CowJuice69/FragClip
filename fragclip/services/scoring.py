"""Pure highlight scoring / labelling logic (no I/O, easy to unit test)."""
from __future__ import annotations

from collections import Counter
from typing import Any, Iterable

WEIGHTS: dict[str, Any] = {
    "kill": 10,
    "multikill": {2: 10, 3: 22, 4: 36, 5: 52},
    "headshot": 4,
    "awp": 6,
    "noscope": 14,
    "smoke": 8,
    "wallbang": 6,
    "flash": 3,
    "knife": 12,
    "zeus": 8,
    "clutch": {1: 10, 2: 20, 3: 32, 4: 45, 5: 60},
    "entry": 4,
    "pistol": 8,
    "round_won": 6,
    "defuse": 6,
    "plant": 4,
    "last_round": 4,
}

PISTOL_WEAPONS = {
    "glock", "usp_silencer", "hkp2000", "p2000", "p250", "deagle", "fiveseven",
    "tec9", "cz75a", "revolver", "elite",
}
KNIFE_PREFIXES = ("knife", "bayonet", "karambit")
ZEUS_WEAPONS = {"taser"}

WEAPON_LABELS = {
    "awp": "AWP", "ssg08": "Scout", "ak47": "AK-47", "m4a1_silencer": "M4A1-S", "m4a1": "M4A4",
    "deagle": "Deagle", "revolver": "R8", "usp_silencer": "USP-S", "hkp2000": "P2000",
    "p2000": "P2000", "glock": "Glock", "p250": "P250", "fiveseven": "Five-SeveN", "tec9": "Tec-9",
    "cz75a": "CZ75", "elite": "Dual Berettas", "mp9": "MP9", "mac10": "MAC-10", "mp7": "MP7",
    "mp5sd": "MP5-SD", "ump45": "UMP-45", "p90": "P90", "bizon": "PP-Bizon", "galilar": "Galil",
    "famas": "FAMAS", "sg556": "SG 553", "aug": "AUG", "m249": "M249", "negev": "Negev",
    "nova": "Nova", "xm1014": "XM1014", "mag7": "MAG-7", "sawedoff": "Sawed-Off",
    "scar20": "SCAR-20", "g3sg1": "G3SG1", "taser": "Zeus", "hegrenade": "HE",
    "molotov": "Molotov", "incgrenade": "Molotov", "flashbang": "Flash", "smokegrenade": "Smoke",
    "decoy": "Decoy", "knife": "Knife", "knife_t": "Knife",
}
SHORT_LABELS = {
    "ak47": "AK", "m4a1_silencer": "M4A1-S", "m4a1": "M4A4", "usp_silencer": "USP-S",
    "hkp2000": "P2000", "fiveseven": "Five-SeveN", "galilar": "Galil", "sg556": "SG 553",
}

MULTIKILL_LABEL = {5: "ACE", 4: "4K", 3: "3K", 2: "2K"}


def weapon_label(weapon: str | None) -> str:
    w = (weapon or "").lower()
    if not w:
        return ""
    if w.startswith(KNIFE_PREFIXES):
        return "Knife"
    return WEAPON_LABELS.get(w, w.upper()[:10])


def weapon_short(weapon: str | None) -> str:
    w = (weapon or "").lower()
    if w.startswith(KNIFE_PREFIXES):
        return "Knife"
    return SHORT_LABELS.get(w, weapon_label(w))


def is_knife(weapon: str | None) -> bool:
    return (weapon or "").lower().startswith(KNIFE_PREFIXES)


def is_zeus(weapon: str | None) -> bool:
    return (weapon or "").lower() in ZEUS_WEAPONS


def raw_score(
    kills: Iterable[dict[str, Any]],
    *,
    multikill: int = 0,
    clutch: int = 0,
    round_won: bool = False,
    is_pistol: bool = False,
    is_entry: bool = False,
    planted: bool = False,
    defused: bool = False,
    last_round: bool = False,
) -> float:
    kills = list(kills)
    w = WEIGHTS
    score = w["kill"] * len(kills)
    score += w["multikill"].get(min(5, multikill), 0) if multikill >= 2 else 0
    score += w["clutch"].get(min(5, clutch), 0) if clutch >= 1 else 0
    for k in kills:
        weapon = (k.get("weapon") or "").lower()
        if weapon == "awp":
            score += w["awp"]
        if is_knife(weapon):
            score += w["knife"]
        if is_zeus(weapon):
            score += w["zeus"]
        if k.get("noscope"):
            score += w["noscope"]
        if k.get("thrusmoke"):
            score += w["smoke"]
        if k.get("penetrated"):
            score += w["wallbang"]
        if k.get("attackerblind") or k.get("assistedflash"):
            score += w["flash"]
        if k.get("headshot"):
            score += w["headshot"]
    if is_pistol:
        score += w["pistol"]
    if is_entry:
        score += w["entry"]
    if round_won:
        score += w["round_won"]
    if planted:
        score += w["plant"]
    if defused:
        score += w["defuse"]
    if last_round:
        score += w["last_round"]
    return float(score)


def normalize_score(raw: float) -> int:
    """Map a raw score to the 0-99 scale shown in the UI."""
    return int(max(30, min(99, round(52 + raw * 0.34))))


def build_tags(
    kills: Iterable[dict[str, Any]],
    *,
    multikill: int = 0,
    clutch: int = 0,
    is_pistol: bool = False,
    is_entry: bool = False,
    planted: bool = False,
    defused: bool = False,
    max_tags: int = 5,
) -> list[str]:
    kills = list(kills)
    tags: list[str] = []
    mk_tag = MULTIKILL_LABEL.get(min(5, multikill)) if multikill >= 2 else None
    if mk_tag:
        tags.append(mk_tag)
    if clutch >= 1:
        tags.append(f"CLUTCH 1v{clutch}")
    weapons = [(k.get("weapon") or "").lower() for k in kills]
    if any(w == "awp" for w in weapons):
        if any((k.get("noscope") and (k.get("weapon") or "").lower() == "awp") for k in kills):
            tags.append("NO-SCOPE")
        else:
            tags.append("AWP")
    if any(is_knife(w) for w in weapons):
        tags.append("KNIFE")
    if any(is_zeus(w) for w in weapons):
        tags.append("ZEUS")
    hs = sum(1 for k in kills if k.get("headshot"))
    if kills and hs == len(kills) and len(kills) >= 2:
        tags.append("ALL HS")
    elif hs >= 1:
        tags.append("HEADSHOT" if len(kills) <= 2 else f"{hs} HS")
    if any(k.get("penetrated") for k in kills):
        tags.append("WALLBANG")
    if any(k.get("thrusmoke") for k in kills):
        tags.append("SMOKE")
    if any(k.get("attackerblind") or k.get("assistedflash") for k in kills):
        tags.append("FLASH")
    if is_pistol:
        tags.append("PISTOL")
    if is_entry:
        tags.append("ENTRY")
    if planted:
        tags.append("BOMB")
    if defused:
        tags.append("DEFUSE")
    # de-duplicate preserving order
    seen: set[str] = set()
    unique = [t for t in tags if not (t in seen or seen.add(t))]
    return unique[:max_tags]


def _dominant_weapon(kills: list[dict[str, Any]]) -> str:
    counts = Counter((k.get("weapon") or "").lower() for k in kills if k.get("weapon"))
    if not counts:
        return ""
    return counts.most_common(1)[0][0]


def build_title(
    kills: Iterable[dict[str, Any]],
    *,
    multikill: int = 0,
    clutch: int = 0,
    is_pistol: bool = False,
) -> str:
    kills = list(kills)
    weapon = _dominant_weapon(kills)
    short = weapon_short(weapon) if weapon else ""
    mk_tag = MULTIKILL_LABEL.get(min(5, multikill)) if multikill >= 2 else None
    if multikill >= 2:
        if is_pistol and (weapon in PISTOL_WEAPONS or not weapon):
            return f"{mk_tag} on pistol"
        if short:
            return f"{short} {mk_tag}"
        return mk_tag
    if clutch >= 1:
        return f"Clutch 1v{clutch}"
    if short:
        return f"Kill with {short}"
    return "Highlight"


def build_reason(
    *,
    multikill: int = 0,
    clutch: int = 0,
    is_pistol: bool = False,
    last_round: bool = False,
    kills_count: int = 0,
) -> str:
    parts: list[str] = []
    if kills_count:
        parts.append(f"{kills_count} kill" + ("s" if kills_count != 1 else ""))
    if multikill >= 5:
        parts.append("ACE")
    elif multikill >= 2:
        parts.append(f"{multikill}K")
    if clutch >= 1:
        parts.append(f"clutch 1v{clutch}")
    if is_pistol:
        parts.append("pistol")
    if last_round:
        parts.append("decisive round")
    return " · ".join(parts) if parts else "highlight"
