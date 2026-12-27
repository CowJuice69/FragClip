import pytest

from fragclip.sharecode import (
    InvalidShareCode,
    decode_share_code,
    encode_share_code,
    normalize_share_code,
)

# Cross-checked against akiver/csgo-sharecode@7 (Node) on 2026-12-27.
NPM_VECTOR = "CSGO-GADqf-jjyJ8-cSP2r-smZRo-TO2xK"
NPM_VECTOR_DECODED = (3230642215713767580, 3230647599455273103, 55788)
NPM_ENCODED = "CSGO-yHTbG-3bAa9-yww8r-SoVJb-RncWE"


def test_decode_matches_reference_library():
    sc = decode_share_code(NPM_VECTOR)
    assert (sc.match_id, sc.reservation_id, sc.tv_port) == NPM_VECTOR_DECODED
    assert sc.share_code == NPM_VECTOR


def test_encode_matches_reference_library():
    assert encode_share_code(3235662992522249285, 1234567890123456789, 55788) == NPM_ENCODED


@pytest.mark.parametrize("code", [
    "CSGO-GADqf-jjyJ8-cSP2r-smZRo-TO2xK",
    "CSGO-GADqfjjyJ8cSP2rsmZRoTO2xK",
    "steam://rungame/730/76561202255233023/+csgo_download_match%20CSGO-GADqf-jjyJ8-cSP2r-smZRo-TO2xK",
])
def test_normalize_accepts_common_inputs(code):
    assert normalize_share_code(code) == NPM_VECTOR


def test_normalize_trailing_junk_is_rejected():
    with pytest.raises(InvalidShareCode):
        normalize_share_code("CSGO-GADqf-jjyJ8-cSP2r-smZRo-TO2xKx")


@pytest.mark.parametrize("bad", ["", "hello", "CSGO-12345-12345-12345-12345-12345", "CSGO-abcde-fghij-klmno-pqrst-uvwxy"])
def test_invalid_codes(bad):
    with pytest.raises(InvalidShareCode):
        decode_share_code(bad)


def test_roundtrip_vectors():
    for mid, rid, port in [(1, 2, 3), (0, 0, 0), (2**63 + 17, 2**64 - 1, 65535), (3230642215713767580, 3230647599455273103, 55788)]:
        sc = decode_share_code(encode_share_code(mid, rid, port))
        assert (sc.match_id, sc.reservation_id, sc.tv_port) == (mid, rid, port)
