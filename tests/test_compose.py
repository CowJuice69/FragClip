from pathlib import Path

from PIL import Image

from fragclip.services import compose

FF = Path(r"C:\tools\ffmpeg.exe")


def _clip_edl(preset_effects=None, overlays=None):
    return {
        "duration_s": 12.0,
        "overlays": overlays if overlays is not None else [{
            "type": "title", "text": "ACE de AWP", "subtitle": "Mirage · Round 17 · CowJuice",
            "style": "lower", "start_s": 0.3, "end_s": 3.3,
        }],
        "effects": preset_effects or {
            "kill_flash": True, "flash_strength": 0.5, "flash_duration_s": 0.12,
            "flash_times_s": [1.0, 2.5], "vignette": True, "fade_in_s": 0.25, "fade_out_s": 0.35,
        },
    }


def test_title_image_renders_transparent_png(tmp_path):
    out = tmp_path / "title.png"
    ok = compose.make_title_image("ACE de AWP", "Mirage · Round 17 · CowJuice", 1920, 1080, "lower", out)
    assert ok and out.stat().st_size > 1000
    im = Image.open(out)
    assert im.mode == "RGBA" and im.size == (1920, 1080)
    # corners are transparent, somewhere in the lower half there is opaque content
    assert im.getpixel((2, 2))[3] == 0
    bbox = im.getbbox()
    assert bbox is not None and bbox[1] > 500
    alpha = im.getchannel("A")
    assert alpha.getextrema()[1] > 150


def test_rich_args_include_overlay_flash_and_vignette(tmp_path):
    title = tmp_path / "title.png"
    title.write_bytes(b"png")
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"RIFF")
    args = compose._build_args(
        FF, tmp_path / "raw.mp4", audio, title, _clip_edl(), tmp_path / "out.mp4",
        1920, 1080, 60, rich=True,
    )
    graph = args[args.index("-filter_complex") + 1]
    assert "scale=1920:1080" in graph and "fade=t=in" in graph and "fade=t=out" in graph
    assert "overlay=0:0" in graph and "between(t,0.300,3.300)" in graph
    assert "color=c=white:s=1920x1080" in graph and "colorchannelmixer=aa=0.50" in graph
    assert "between(t,0.980,1.100)" in graph and "between(t,2.480,2.600)" in graph
    assert "vignette=angle=PI/4.6" in graph
    assert "[1:a]afade" in graph
    assert "-c:a" in args and "aac" in args
    assert args[args.index("-map") + 1].startswith("[v")
    assert str(tmp_path / "out.mp4") in args and "-t" in args


def test_simple_args_without_title_or_audio(tmp_path):
    args = compose._build_args(
        FF, tmp_path / "raw.mp4", None, None, _clip_edl(overlays=[]), tmp_path / "out.mp4",
        1280, 720, 60, rich=False,
    )
    graph = args[args.index("-filter_complex") + 1]
    assert "scale=1280:720" in graph
    assert "overlay" not in graph and "color=c=white" not in graph and "vignette" not in graph
    assert "-an" in args
    assert args[-1] == str(tmp_path / "out.mp4")


def test_no_flash_times_means_no_flash_overlay(tmp_path):
    fx = {"kill_flash": True, "flash_strength": 0.5, "flash_duration_s": 0.12,
          "flash_times_s": [], "vignette": False, "fade_in_s": 0.2, "fade_out_s": 0.3}
    args = compose._build_args(FF, tmp_path / "raw.mp4", None, None, _clip_edl(fx, overlays=[]),
                               tmp_path / "out.mp4", 1280, 720, 60, rich=True)
    graph = args[args.index("-filter_complex") + 1]
    assert "color=c=white" not in graph
