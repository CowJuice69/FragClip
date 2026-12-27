"""Post-production: turn a raw HLAE clip + EDL into the final highlight clip.

The title overlay is rendered with Pillow (PNG, alpha) and applied by FFmpeg;
kill flashes / vignette are generated inside one FFmpeg filter graph.  If the
rich graph fails for any reason we fall back to a plain cut (raw video +
audio + fades), so a render never gets lost because of an effect.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from .. import config
from . import tools

ACCENT = (255, 138, 42, 255)
ACCENT_TEXT = (255, 179, 92, 240)
PANEL_BG = (11, 14, 19, 205)
TITLE_TEXT = (240, 244, 250, 255)
SUBTITLE_TEXT = (206, 214, 226, 225)

_FONT_CANDIDATES_BOLD = (
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\seguisb.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
)
_FONT_CANDIDATES_REGULAR = (
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
)


class ComposeError(RuntimeError):
    """User-facing FFmpeg error."""


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = _FONT_CANDIDATES_BOLD if bold else _FONT_CANDIDATES_REGULAR
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def make_title_image(
    text: str,
    subtitle: str,
    width: int,
    height: int,
    style: str,
    out_path: Path,
) -> bool:
    """Render a transparent full-frame PNG with a lower-third title card."""
    if not text:
        return False
    scale = width / 1920.0
    hero = style == "hero"
    title_size = max(20, int((64 if hero else 46) * scale))
    sub_size = max(13, int((27 if hero else 22) * scale))
    title_font = _load_font(title_size, bold=True)
    sub_font = _load_font(sub_size, bold=False)

    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    measure = ImageDraw.Draw(Image.new("RGBA", (8, 8)))

    title_text = str(text)[:52]
    sub_text = str(subtitle or "")[:80]

    def bbox(txt: str, font: Any) -> tuple[int, int]:
        try:
            l, t, r, b = measure.textbbox((0, 0), txt, font=font)
            return r - l, b - t
        except Exception:  # noqa: BLE001
            return font.getlength(txt), font.size

    tw, th = bbox(title_text, title_font)
    sw, sh = bbox(sub_text, sub_font) if sub_text else (0, 0)

    pad_x = int(30 * scale)
    pad_y = int(18 * scale)
    bar_w = int(7 * scale)
    gap = int(10 * scale) if sub_text else 0
    inner_w = max(tw, sw)
    box_w = bar_w + pad_x * 2 + inner_w + int(16 * scale)
    box_h = pad_y * 2 + th + gap + sh
    box_w = min(box_w, width - int(80 * scale))
    x = max(int(24 * scale), (width - box_w) // 2)
    bottom_margin = int((150 if hero else 116) * scale)
    y = max(int(40 * scale), height - bottom_margin - box_h)
    radius = int(16 * scale)

    draw.rounded_rectangle(
        [x, y, x + box_w, y + box_h], radius=radius, fill=PANEL_BG,
        outline=(255, 255, 255, 34), width=max(1, int(round(1.2 * scale))),
    )
    draw.rounded_rectangle([x, y, x + bar_w, y + box_h], radius=max(2, bar_w // 2), fill=ACCENT)
    text_x = x + bar_w + pad_x
    text_y = y + pad_y
    try:
        draw.text((text_x, text_y - int(2 * scale)), title_text, font=title_font, fill=TITLE_TEXT)
        if sub_text:
            draw.text(
                (text_x, text_y + th + gap), sub_text, font=sub_font, fill=(ACCENT_TEXT if hero else SUBTITLE_TEXT)
            )
    except Exception:  # noqa: BLE001
        return False
    img.save(out_path, "PNG")
    return True


def _ffmpeg_tail(stderr: str, lines: int = 4) -> str:
    parts = [ln.strip() for ln in (stderr or "").splitlines() if ln.strip()]
    return " | ".join(parts[-lines:])[:500]


def _run_ffmpeg(args: list[str], timeout: float = 900.0) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            args, capture_output=True, text=True, timeout=timeout, creationflags=tools.NO_WINDOW,
            encoding="utf-8", errors="replace",
        )
    except subprocess.TimeoutExpired:
        return False, "ffmpeg excedeu o tempo limite"
    except OSError as exc:
        return False, str(exc)
    if proc.returncode != 0:
        return False, _ffmpeg_tail(proc.stderr or proc.stdout or "")
    return True, ""


def _build_args(
    ffmpeg: Path,
    raw_video: Path,
    audio_wav: Path | None,
    title_png: Path | None,
    clip_edl: dict[str, Any],
    out_path: Path,
    width: int,
    height: int,
    fps: int,
    *,
    rich: bool,
) -> list[str]:
    dur = max(0.5, float(clip_edl.get("duration_s") or 1.0))
    eff = clip_edl.get("effects") or {}
    fade_in = min(float(eff.get("fade_in_s", 0.25)), dur / 4.0)
    fade_out = min(float(eff.get("fade_out_s", 0.35)), dur / 4.0)

    inputs: list[str] = ["-i", str(raw_video)]
    next_input = 1
    audio_index: int | None = None
    if audio_wav is not None and Path(audio_wav).is_file():
        audio_index = next_input
        inputs += ["-i", str(audio_wav)]
        next_input += 1
    title_index: int | None = None
    overlay_cfg: dict[str, Any] | None = None
    if rich and title_png is not None and Path(title_png).is_file():
        for ov in clip_edl.get("overlays") or []:
            if ov.get("type") == "title":
                overlay_cfg = ov
                break
        if overlay_cfg is not None:
            title_index = next_input
            inputs += ["-loop", "1", "-t", f"{dur:.3f}", "-i", str(title_png)]
            next_input += 1

    parts: list[str] = []
    label_counter = 0

    def new_label(prefix: str) -> str:
        nonlocal label_counter
        label_counter += 1
        return f"{prefix}{label_counter}"

    v0 = new_label("v")
    parts.append(
        f"[0:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps={fps},format=yuv420p,"
        f"fade=t=in:st=0:d={fade_in:.3f},fade=t=out:st={max(0.0, dur - fade_out):.3f}:d={fade_out:.3f}[{v0}]"
    )
    current = v0

    if rich and title_index is not None and overlay_cfg is not None:
        ts = max(0.05, float(overlay_cfg.get("start_s", 0.3)))
        te = min(dur - 0.05, float(overlay_cfg.get("end_s", ts + 3.0)))
        if te - ts > 0.6:
            t_lbl = new_label("t")
            parts.append(
                f"[{title_index}:v]format=rgba,"
                f"fade=t=in:st={ts:.3f}:d=0.35:alpha=1,"
                f"fade=t=out:st={max(ts, te - 0.4):.3f}:d=0.4:alpha=1[{t_lbl}]"
            )
            out_lbl = new_label("v")
            parts.append(
                f"[{current}][{t_lbl}]overlay=0:0:eof_action=repeat:enable='between(t,{ts:.3f},{te:.3f})'[{out_lbl}]"
            )
            current = out_lbl

    if rich and eff.get("kill_flash"):
        times = [float(t) for t in (eff.get("flash_times_s") or []) if 0.0 <= float(t) < dur - 0.05]
        strength = max(0.0, min(0.9, float(eff.get("flash_strength", 0.42))))
        flash_dur = max(0.05, float(eff.get("flash_duration_s", 0.13)))
        if times and strength > 0.01:
            cond = "+".join(
                f"between(t,{max(0.0, t - 0.02):.3f},{min(dur, t - 0.02 + flash_dur):.3f})" for t in times
            )
            fl_lbl = new_label("fl")
            parts.append(
                f"color=c=white:s={width}x{height}:r={fps}:d={dur:.3f},format=rgba,"
                f"colorchannelmixer=aa={strength:.2f}[{fl_lbl}]"
            )
            out_lbl = new_label("v")
            parts.append(
                f"[{current}][{fl_lbl}]overlay=0:0:eof_action=pass:enable='{cond}'[{out_lbl}]"
            )
            current = out_lbl

    if rich and eff.get("vignette"):
        out_lbl = new_label("v")
        parts.append(f"[{current}]vignette=angle=PI/4.6[{out_lbl}]")
        current = out_lbl

    args: list[str] = [str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error", *inputs]
    a_out: str | None = None
    if audio_index is not None:
        a_out = new_label("a")
        a_fade = min(0.35, dur / 4.0)
        parts.append(
            f"[{audio_index}:a]afade=t=in:st=0:d=0.03,"
            f"afade=t=out:st={max(0.0, dur - a_fade):.3f}:d={a_fade:.3f}[{a_out}]"
        )
    args += ["-filter_complex", ";".join(parts), "-map", f"[{current}]"]
    if a_out is not None:
        args += ["-map", f"[{a_out}]", "-c:a", "aac", "-b:a", "192k"]
    else:
        args += ["-an"]
    args += [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(fps),
        "-t", f"{dur:.3f}", "-movflags", "+faststart", str(out_path),
    ]
    return args


def compose_clip(
    raw_video: Path,
    audio_wav: Path | None,
    clip_edl: dict[str, Any],
    out_path: Path,
    *,
    width: int,
    height: int,
    fps: int,
) -> None:
    """Compose the final clip. Raises ComposeError when FFmpeg fails."""
    ffmpeg = tools.find_ffmpeg()
    if not ffmpeg:
        raise ComposeError("FFmpeg não está instalado. Instale em Ajustes → Ferramentas.")
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    raw_video = Path(raw_video)
    if not raw_video.is_file():
        raise ComposeError("Clipe bruto não encontrado para composição.")

    assets_dir = config.WORK_DIR / "compose_tmp"
    assets_dir.mkdir(parents=True, exist_ok=True)
    title_png: Path | None = None
    title_cfg = next((ov for ov in (clip_edl.get("overlays") or []) if ov.get("type") == "title"), None)
    if title_cfg:
        candidate = assets_dir / f"title_{out_path.stem}.png"
        try:
            if make_title_image(
                str(title_cfg.get("text", "")), str(title_cfg.get("subtitle", "")),
                width, height, str(title_cfg.get("style", "lower")), candidate,
            ):
                title_png = candidate
        except Exception:  # noqa: BLE001 - a missing title image must never break the clip
            title_png = None

    errors: list[str] = []
    try:
        rich_ok = False
        has_fx = bool(title_png or (clip_edl.get("effects") or {}).get("kill_flash") or (clip_edl.get("effects") or {}).get("vignette"))
        if has_fx:
            args = _build_args(ffmpeg, raw_video, audio_wav, title_png, clip_edl, out_path,
                               width, height, fps, rich=True)
            ok, err = _run_ffmpeg(args)
            if ok and out_path.is_file() and out_path.stat().st_size > 1024:
                rich_ok = True
            else:
                errors.append("rich: " + err)
        if not rich_ok:
            args = _build_args(ffmpeg, raw_video, audio_wav, None, clip_edl, out_path,
                               width, height, fps, rich=False)
            ok, err = _run_ffmpeg(args)
            if not (ok and out_path.is_file() and out_path.stat().st_size > 1024):
                errors.append("simple: " + err)
                raise ComposeError("FFmpeg falhou ao compor o clipe. " + " / ".join(errors))
    finally:
        if title_png is not None:
            title_png.unlink(missing_ok=True)


def make_thumbnail(video: Path, out_jpg: Path, t: float = 1.5) -> bool:
    ffmpeg = tools.find_ffmpeg()
    if not ffmpeg or not Path(video).is_file():
        return False
    out_jpg = Path(out_jpg)
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    ok, _ = _run_ffmpeg(
        [str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, t):.2f}",
         "-i", str(video), "-frames:v", "1", "-q:v", "3", str(out_jpg)],
        timeout=60.0,
    )
    return ok and out_jpg.is_file() and out_jpg.stat().st_size > 256


def ffprobe_duration(video: Path) -> float | None:
    ffprobe = tools.find_ffprobe()
    if not ffprobe:
        return None
    try:
        proc = subprocess.run(
            [str(ffprobe), "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(video)],
            capture_output=True, text=True, timeout=30, creationflags=tools.NO_WINDOW,
        )
        if proc.returncode == 0:
            return round(float(proc.stdout.strip()), 2)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    return None
