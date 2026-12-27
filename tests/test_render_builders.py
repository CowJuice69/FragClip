import json
from pathlib import Path

from fragclip.services import render


def _plans():
    return [
        {"name": "clip_01", "start_tick": 2000, "end_tick": 3200, "slot": 3, "featured_steamid": "76561198000000001"},
        {"name": "clip_02", "start_tick": 5000, "end_tick": 5400, "slot": 7, "featured_steamid": "76561198000000001"},
    ]


def test_actions_sequences_have_expected_commands_and_order():
    work = Path(r"C:\tmp\frag clip\work")
    seqs = render.build_actions(_plans(), work, fps=60, crf=20)
    assert len(seqs) == 2
    s1, s2 = seqs

    # serializable JSON array of {"actions": [{"tick", "cmd"}]}
    dumped = json.dumps(seqs)
    assert json.loads(dumped)[0]["actions"][0]["cmd"] == "sv_cheats 1"

    ticks = [a["tick"] for a in s1["actions"]]
    assert ticks == sorted(ticks)
    assert min(ticks) >= render.MIN_SAFE_TICK

    def cmd_of(seq, fragment):
        return next(a for a in seq["actions"] if fragment in a["cmd"])

    def exact(seq, cmd):
        return next(a for a in seq["actions"] if a["cmd"] == cmd)

    # seek first, then record start/end at the exact plan ticks
    seek = cmd_of(s1, "demo_gototick")
    setup = int(seek["cmd"].split()[-1])
    assert seek["tick"] == render.MIN_SAFE_TICK
    assert setup == 2000 - render.TICKRATE
    assert exact(s1, "mirv_streams record start")["tick"] == 2000
    assert exact(s1, "mirv_streams record end")["tick"] == 3200
    assert cmd_of(s1, "spec_player")["cmd"] == "spec_player 3"
    assert cmd_of(s1, "spec_mode")["cmd"] == "spec_mode 1"
    assert cmd_of(s1, "pause_playback")["tick"] == 1996
    assert cmd_of(s1, "mirv_streams record fps")["cmd"] == "mirv_streams record fps 60"
    assert cmd_of(s1, "mirv_streams record startMovieWav")["cmd"].endswith("startMovieWav 1")

    name_cmd = cmd_of(s1, "mirv_streams record name")["cmd"]
    assert 'C:/tmp/frag clip/work/clip_01' in name_cmd and "\\" not in name_cmd
    ff = cmd_of(s1, "mirv_streams settings add ffmpeg")["cmd"]
    assert "{QUOTE}" in ff and "C:/tmp/frag clip/work/clip_01\\\\video.mp4" in ff
    assert "-crf 20" in ff

    # each sequence forwards to the next; the last one quits
    assert s1["actions"][-1]["cmd"] == "go_to_next_sequence"
    assert s2["actions"][-1]["cmd"] == "quit"
    assert cmd_of(s2, "spec_player")["cmd"] == "spec_player 7"


def test_early_round_ticks_are_clamped():
    plans = [{"name": "clip_01", "start_tick": 65, "end_tick": 120, "slot": 1, "featured_steamid": "1"}]
    seqs = render.build_actions(plans, Path("/tmp/w"))
    acts = seqs[0]["actions"]
    start = next(a for a in acts if a["cmd"] == "mirv_streams record start")
    end = next(a for a in acts if a["cmd"] == "mirv_streams record end")
    assert start["tick"] == render.MIN_SAFE_TICK + 16
    assert end["tick"] >= start["tick"] + 32
    pause = next(a for a in acts if a["cmd"] == "pause_playback")
    assert pause["tick"] < start["tick"]


def test_hlae_command_line():
    args = render.build_hlae_args(
        Path(r"C:\tools\hlae\HLAE.exe"), Path(r"C:\CS2\cs2.exe"),
        Path(r"C:\work\demo.dem"), 1920, 1080,
    )
    assert args[0].endswith("HLAE.exe")
    assert args[1] == "-noGui" and "-autoStart" in args and "-customLoader" in args
    assert "-afxDisableSteamStorage" in args
    hook = args[args.index("-hookDllPath") + 1]
    assert hook.endswith(r"x64\AfxHookSource2.dll")
    assert args[args.index("-programPath") + 1].endswith("cs2.exe")
    cmdline = args[args.index("-cmdLine") + 1]
    assert cmdline.startswith("-insecure -novid +playdemo ")
    assert '"C:/work/demo.dem"' in cmdline
    assert "-width 1920 -height 1080 -sw" in cmdline


def test_ffmpeg_ini(tmp_path):
    hlae = tmp_path / "HLAE.exe"
    hlae.write_bytes(b"x")
    ff = tmp_path / "ffmpeg" / "bin" / "ffmpeg.exe"
    render.tools.write_ffmpeg_ini(hlae, ff)
    ini = (tmp_path / "ffmpeg" / "ffmpeg.ini").read_text(encoding="utf-8")
    assert "[Ffmpeg]" in ini and f"Path={ff}" in ini
