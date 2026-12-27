from fragclip.services import scoring


def kill(weapon="ak47", **kw):
    base = {"weapon": weapon, "headshot": False, "penetrated": False, "thrusmoke": False,
            "noscope": False, "attackerblind": False, "assistedflash": False}
    base.update(kw)
    return base


def test_ace_awp_title_and_tags():
    kills = [kill("awp", headshot=True) for _ in range(4)] + [kill("awp", noscope=True)]
    tags = scoring.build_tags(kills, multikill=5, clutch=3, is_entry=True)
    assert tags[0] == "ACE"
    assert "CLUTCH 1v3" in tags
    assert "NO-SCOPE" in tags
    assert scoring.build_title(kills, multikill=5, clutch=3) == "ACE de AWP"


def test_pistol_round_title():
    kills = [kill("usp_silencer", headshot=True) for _ in range(4)]
    assert scoring.build_title(kills, multikill=4, is_pistol=True) == "4K no pistol"
    assert "PISTOL" in scoring.build_tags(kills, multikill=4, is_pistol=True)


def test_clutch_only_title():
    kills = [kill("m4a1_silencer")]
    assert scoring.build_title(kills, multikill=1, clutch=2) == "Clutch 1v2"
    assert "CLUTCH 1v2" in scoring.build_tags(kills, multikill=1, clutch=2)


def test_scores_are_monotonic_and_clamped():
    k1 = [kill()]
    k2 = [kill(), kill()]
    k3 = [kill(), kill(), kill()]
    k5 = [kill() for _ in range(5)]
    s1 = scoring.normalize_score(scoring.raw_score(k1))
    s2 = scoring.normalize_score(scoring.raw_score(k2, multikill=2, round_won=True))
    s3 = scoring.normalize_score(scoring.raw_score(k3, multikill=3, round_won=True))
    s5 = scoring.normalize_score(scoring.raw_score(k5, multikill=5, clutch=3, round_won=True, is_entry=True))
    assert 30 <= s1 < s2 < s3 < s5 <= 99
    assert s5 == 99


def test_special_kills_add_score():
    plain = scoring.raw_score([kill("ak47")])
    special = scoring.raw_score([kill("ak47", headshot=True, penetrated=True, thrusmoke=True, attackerblind=True)])
    assert special > plain + 15


def test_knife_and_zeus():
    assert scoring.weapon_label("knife_karambit") == "Faca"
    tags = scoring.build_tags([kill("knife_karambit"), kill("knife_karambit")], multikill=2)
    assert "KNIFE" in tags
    assert "ZEUS" in scoring.build_tags([kill("taser")], multikill=1)


def test_reason_text():
    assert scoring.build_reason(multikill=5, clutch=3, kills_count=5) == "5 kills · ACE · clutch 1v3"
