from fragclip.services.valve_gc import _fallback_url, parse_match_list


def _varint(value: int) -> bytes:
    out = bytearray()
    while True:
        b = value & 0x7F
        value >>= 7
        if value:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _field_varint(num: int, value: int) -> bytes:
    return _varint((num << 3) | 0) + _varint(value)


def _field_bytes(num: int, payload: bytes) -> bytes:
    return _varint((num << 3) | 2) + _varint(len(payload)) + payload


URL = "http://replay273.valve.net/730/003668537425296097309_2104686856.dem.bz2"


def _stats(url: str) -> bytes:
    return _field_varint(1, 424242) + _field_bytes(3, url.encode())


def _match(match_id: int, matchtime: int, urls: list[str], legacy: str | None = None) -> bytes:
    body = _field_varint(1, match_id) + _field_varint(2, matchtime)
    for u in urls:
        body += _field_bytes(5, _stats(u))
    if legacy:
        body += _field_bytes(4, _stats(legacy))
    return body


def test_parse_match_list_picks_last_roundstats_map():
    msg = _field_varint(1, 7) + _field_bytes(4, _match(123, 1796106830, ["http://old/1.dem.bz2", URL]))
    parsed = parse_match_list(msg, target_match_id=123)
    assert parsed["url"] == URL
    assert parsed["matchtime"] == 1796106830


def test_parse_match_list_target_match_id_and_legacy_fallback():
    m1 = _match(1, 100, ["http://a.dem.bz2"])
    m2 = _match(2, 200, [], legacy="http://legacy/2.dem.bz2")
    msg = _field_bytes(4, m1) + _field_bytes(4, m2)
    parsed = parse_match_list(msg, target_match_id=2)
    assert parsed["url"] == "http://legacy/2.dem.bz2"
    assert parsed["matchtime"] == 200
    parsed_unknown = parse_match_list(msg, target_match_id=99)
    assert parsed_unknown["url"] in ("http://a.dem.bz2", "http://legacy/2.dem.bz2")


def test_fallback_regex_finds_url_in_raw_bytes():
    raw = b"\x00\x01garbage" + URL.encode() + b"\x00\xff"
    assert _fallback_url(raw) == URL
    assert _fallback_url(b"nothing here") is None
