"""CS2 match share code encoder/decoder (CSGO-xxxxx-xxxxx-xxxxx-xxxxx-xxxxx).

The 25 characters are base-57 digits (least significant first) of an 18-byte
payload: matchId (8 bytes LE), reservationId/outcomeId (8 bytes LE),
tvPort (2 bytes LE).  Ported from akiver/csgo-sharecode (MIT).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

DICTIONARY = "ABCDEFGHJKLMNOPQRSTUVWXYZabcdefhijkmnopqrstuvwxyz23456789"
_BASE = len(DICTIONARY)  # 57
_BYTE_LEN = 18
_CHAR_COUNT = 25

_SHARE_RE = re.compile(
    r"CSGO((?:-?[" + re.escape(DICTIONARY) + r"]{5}){5})(?![" + re.escape(DICTIONARY) + r"])"
)


class InvalidShareCode(ValueError):
    """Raised for malformed share codes."""


@dataclass(frozen=True)
class MatchShareCode:
    share_code: str          # normalized: CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX
    match_id: int
    reservation_id: int
    tv_port: int


def normalize_share_code(text: str) -> str:
    """Extract and normalize a share code from raw text (accepts full URLs too)."""
    if not text:
        raise InvalidShareCode("Share code vazio")
    raw = text.strip()
    match = _SHARE_RE.search(raw)
    if not match:
        raise InvalidShareCode("Share code inválido (esperado CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX)")
    chars = match.group(1).replace("-", "")
    if len(chars) != _CHAR_COUNT:
        raise InvalidShareCode("Share code inválido (tamanho incorreto)")
    return f"CSGO-{chars[0:5]}-{chars[5:10]}-{chars[10:15]}-{chars[15:20]}-{chars[20:25]}"


def _chars_to_bytes(chars: str) -> bytes:
    big = 0
    for ch in reversed(chars):
        idx = DICTIONARY.find(ch)
        if idx < 0:
            raise InvalidShareCode(f"Caractere inválido no share code: {ch!r}")
        big = big * _BASE + idx
    return big.to_bytes(_BYTE_LEN, "big")


def _bytes_to_chars(data: bytes) -> str:
    big = int.from_bytes(data, "big")
    out = []
    for _ in range(_CHAR_COUNT):
        big, rem = divmod(big, _BASE)
        out.append(DICTIONARY[rem])
    return "".join(out)


def decode_share_code(text: str) -> MatchShareCode:
    normalized = normalize_share_code(text)
    chars = normalized.replace("CSGO-", "").replace("-", "")
    data = _chars_to_bytes(chars)
    match_id = int.from_bytes(data[0:8], "little")
    reservation_id = int.from_bytes(data[8:16], "little")
    tv_port = int.from_bytes(data[16:18], "little")
    return MatchShareCode(normalized, match_id, reservation_id, tv_port)


def encode_share_code(match_id: int, reservation_id: int, tv_port: int) -> str:
    data = (
        int(match_id).to_bytes(8, "little")
        + int(reservation_id).to_bytes(8, "little")
        + int(tv_port).to_bytes(2, "little")
    )
    chars = _bytes_to_chars(data)
    return f"CSGO-{chars[0:5]}-{chars[5:10]}-{chars[10:15]}-{chars[15:20]}-{chars[20:25]}"
