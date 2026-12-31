import pandas as pd
import pytest

from fragclip.services import analysis


def _sid(team, i):
    return f"{1 if team == 'a' else 2}{i:016d}"


class FakeParser:
    """Team "a" starts as CT and wins every round; sides swap at each index in ``swaps``."""

    rounds = 22
    swaps = (12,)

    def __init__(self, path):
        pass

    def side(self, team, r):
        swapped = sum(r >= s for s in self.swaps) % 2 == 1
        return "CT" if (team == "a") != swapped else "TERRORIST"

    def parse_header(self):
        return {"map_name": "de_mirage"}

    def parse_ticks(self, cols, ticks):
        return pd.DataFrame([
            {"tick": t, "steamid": _sid(team, i), "name": f"{team}{i}", "is_alive": True,
             "team_name": self.side(team, t // 10000 - 1), "user_id": i + (5 if team == "b" else 0)}
            for t in ticks for team in "ab" for i in range(5)
        ])

    def parse_event(self, name, **kwargs):
        rounds = range(self.rounds)
        if name == "round_start":
            return pd.DataFrame([{"tick": (r + 1) * 10000} for r in rounds])
        if name == "round_end":
            return pd.DataFrame([{"tick": (r + 1) * 10000 + 6000, "winner": self.side("a", r)[:2].rstrip("E")} for r in rounds])
        if name == "player_death":
            # a0 frags in the first half, a1 in the second (used to split them into different teams)
            return pd.DataFrame([
                {"tick": (r + 1) * 10000 + 3000 + v * 100, "weapon": "ak47", "headshot": False,
                 "user_steamid": _sid("b", v), "user_name": f"b{v}", "user_team_name": self.side("b", r),
                 "attacker_steamid": _sid("a", int(r >= self.swaps[0])), "attacker_name": "",
                 "attacker_team_name": self.side("a", r), "assister_steamid": None}
                for r in rounds for v in (0, 1)
            ])
        return pd.DataFrame()


@pytest.fixture
def analyze(tmp_path, monkeypatch):
    demo = tmp_path / "x.dem"
    demo.write_bytes(b"PBDEMS2")

    def run(rounds, swaps, featured=None):
        monkeypatch.setattr(FakeParser, "rounds", rounds)
        monkeypatch.setattr(FakeParser, "swaps", swaps)
        monkeypatch.setattr(analysis, "DemoParser", FakeParser)
        return analysis.analyze_demo(demo, featured_steamid=featured)

    return run


@pytest.mark.parametrize("rounds,swaps", [(16, (12,)), (22, (12,)), (30, (12, 27)), (13, (8,))])
def test_teams_stay_together_after_side_swaps(analyze, rounds, swaps):
    result = analyze(rounds, swaps)
    ct, t = result["teams"]["CT"], result["teams"]["T"]
    assert sorted(p["name"] for p in ct["players"]) == ["a0", "a1", "a2", "a3", "a4"]
    assert sorted(p["name"] for p in t["players"]) == ["b0", "b1", "b2", "b3", "b4"]
    assert (ct["score"], t["score"]) == (rounds, 0)
    assert (result["match"]["score_us"], result["match"]["score_them"]) == (rounds, 0)


@pytest.mark.parametrize("rounds,swaps,second_pistol", [
    (16, (12,), 13), (22, (12,), 13), (30, (12, 27), 13), (13, (8,), 9),
])
def test_second_pistol_is_the_first_round_after_halftime(analyze, rounds, swaps, second_pistol):
    pistols = set()
    for player in (0, 1):
        moments = analyze(rounds, swaps, featured=_sid("a", player))["moments"]
        pistols |= {m["round"] for m in moments if "PISTOL" in m["tags"]}
    assert pistols == {1, second_pistol}
