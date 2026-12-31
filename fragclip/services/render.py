"""Record clips from a CS2 demo with CS2 + HLAE + CSDM server plugin + FFmpeg.

Mechanics (same approach as CS Demo Manager, MIT):
  1. Copy the CSDM ``server.dll`` plugin into ``<cs2>/game/csgo/csdm/bin/`` and
     temporarily prepend ``Game csgo/csdm`` to ``gameinfo.gi`` (undone
     afterwards — the plugin also restores it on load).
  2. Write ``<demo>.json`` with per-tick console commands.
  3. Launch CS2 through HLAE (``-insecure``, sandboxed ``USRLOCALCSGO``).
  4. The plugin executes the commands at exact demo ticks; ``mirv_streams``
     pipes frames straight into FFmpeg (``<work>/<clip>/video.mp4``) and
     ``startMovieWav`` writes the game audio (``take*/audio.wav``).

Only run against ``-insecure`` local playback — never while connected to
VAC-secured servers.
"""
from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

from .. import config
from ..launcher import RENDER_HELPER_FLAG
from . import tools, win_job

MIN_SAFE_TICK = 96
TICKRATE = 64
GAME_PROCESS = "cs2.exe"
GAMEINFO_ORIGINAL = b"Game\tcsgo"
GAMEINFO_PLUGIN = b"Game\tcsgo/csdm"
GAMEINFO_PATCHED_RE = re.compile(rb"Game\tcsgo/csdm\r?\n\t\t\tGame\tcsgo")
GAMEINFO_PLUGIN_LINE_RE = re.compile(rb"[ \t]*Game\tcsgo/csdm[ \t]*\r?\n")

MANDATORY_COMMANDS = (
    "sv_cheats 1",
    "volume 1",
    "cl_hud_telemetry_frametime_show 0",
    "cl_hud_telemetry_net_misdelivery_show 0",
    "cl_hud_telemetry_ping_show 0",
    "cl_hud_telemetry_serverrecvmargin_graph_show 0",
    "cl_trueview_show_status 0",
    "r_show_build_info 0",
    "mirv_streams record screen enabled 1",
    "cl_demo_predict 0",
)

ProgressCb = Callable[[float, str], None] | None


class RenderError(RuntimeError):
    """User-facing recording error."""


# --------------------------------------------------------------------------- #
# tool resolution
# --------------------------------------------------------------------------- #
def resolve_render_tools() -> dict[str, Any]:
    cs2_folder = tools.find_cs2_folder()
    cs2_exe = tools.cs2_exe()
    hlae = tools.find_hlae()
    plugin = tools.find_plugin()
    ffmpeg = tools.find_ffmpeg()
    missing: list[str] = []
    if not cs2_exe:
        missing.append("CS2 instalado")
    if not hlae or not (hlae.parent / "x64" / "AfxHookSource2.dll").is_file():
        missing.append("HLAE")
    if not ffmpeg:
        missing.append("FFmpeg")
    if not plugin:
        missing.append("plugin CS2 (CSDM)")
    if missing:
        raise RenderError(
            "Ferramentas pendentes: " + ", ".join(missing) + ". Abra Ajustes e clique em “Instalar ferramentas”."
        )
    if not tools.steam_running():
        raise RenderError("A Steam precisa estar aberta e logada para o CS2 iniciar via HLAE.")
    if tools.cs2_running():
        raise RenderError("O CS2 está aberto. Feche o jogo e gere o clipe de novo — o FragClip não encerra a sua partida.")
    return {
        "cs2_folder": cs2_folder,
        "cs2_exe": cs2_exe,
        "hlae": hlae,
        "ffmpeg": ffmpeg,
        "plugin": plugin,
    }


# --------------------------------------------------------------------------- #
# CSDM plugin install / uninstall (temporary, always reverted)
# --------------------------------------------------------------------------- #
def _gameinfo_paths(cs2_folder: Path) -> tuple[Path, Path]:
    gameinfo = cs2_folder / "game" / "csgo" / "gameinfo.gi"
    backup = gameinfo.with_name("gameinfo.gi.fragclip.bak")
    return gameinfo, backup


def _replace_file(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".fragclip.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _unpatch_gameinfo(data: bytes) -> bytes:
    data = GAMEINFO_PATCHED_RE.sub(GAMEINFO_ORIGINAL, data, count=1)
    return GAMEINFO_PLUGIN_LINE_RE.sub(b"", data)


def install_plugin(cs2_folder: Path, plugin_dll: Path) -> None:
    gameinfo, backup = _gameinfo_paths(cs2_folder)
    content = gameinfo.read_bytes()
    patched = GAMEINFO_PLUGIN in content
    if not patched:
        # always refreshed: a leftover from an older CS2 build must never be reused.
        # The file also marks the plugin as ours until uninstall_plugin() succeeds.
        shutil.copyfile(gameinfo, backup)
    bin_dir = cs2_folder / "game" / "csgo" / "csdm" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(plugin_dll, bin_dir / "server.dll")
    if not patched:
        newline = b"\r\n" if b"\r\n" in content else b"\n"
        replacement = GAMEINFO_PLUGIN + newline + b"\t\t\t" + GAMEINFO_ORIGINAL
        _replace_file(gameinfo, content.replace(GAMEINFO_ORIGINAL, replacement, 1))


def uninstall_plugin(cs2_folder: Path) -> None:
    """Undo our edit in the current gameinfo.gi (the backup may predate a CS2 update)."""
    folder = cs2_folder / "game" / "csgo" / "csdm"
    if folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
    gameinfo, backup = _gameinfo_paths(cs2_folder)
    try:
        if gameinfo.is_file():
            content = gameinfo.read_bytes()
            clean = _unpatch_gameinfo(content)
            if clean != content:
                _replace_file(gameinfo, clean)
        backup.unlink(missing_ok=True)
    except OSError:
        pass


def recover_interrupted_render() -> bool:
    """Remove the plugin left behind when FragClip died while recording."""
    cs2_folder = tools.find_cs2_folder()
    if not cs2_folder or not _gameinfo_paths(cs2_folder)[1].is_file() or tools.cs2_running():
        return False
    uninstall_plugin(cs2_folder)
    return True


# --------------------------------------------------------------------------- #
# actions file + HLAE command line (pure builders — unit tested)
# --------------------------------------------------------------------------- #
def _unix_path(path: Path | str) -> str:
    return str(path).replace("\\", "/")


def build_actions(
    plans: list[dict[str, Any]],
    work_dir: Path,
    *,
    fps: int = 60,
    crf: int = 20,
    clean_hud: bool = True,
    death_notices_duration: float = 4.0,
) -> list[dict[str, Any]]:
    """Build the sequences list written to ``<demo>.json`` for the CSDM plugin."""
    sequences: list[dict[str, Any]] = []
    total = len(plans)
    for i, plan in enumerate(plans):
        actions: list[dict[str, Any]] = []

        def add(tick: int, cmd: str) -> None:
            actions.append({"tick": max(MIN_SAFE_TICK, int(tick)), "cmd": cmd})

        start = max(int(plan["start_tick"]), MIN_SAFE_TICK + 16)
        end = max(int(plan["end_tick"]), start + 32)
        setup = max(MIN_SAFE_TICK + 4, start - TICKRATE)

        for command in MANDATORY_COMMANDS:
            add(1, command)
        add(1, f"cl_draw_only_deathnotices {1 if clean_hud else 0}")
        add(1, f"mirv_deathmsg lifetime {death_notices_duration}")
        add(1, "mirv_deathmsg filter clear")

        folder = f"{_unix_path(work_dir)}/{plan['name']}"
        preset = f"preset{i + 1}"
        add(setup, "mirv_streams record startMovieWav 1")
        add(setup, f'mirv_streams record name "{folder}"')
        add(setup, "mirv_deathmsg clear")
        add(setup, "spec_show_xray 0")
        add(setup, "mp_display_kill_assists 1")
        preset_args = f"-c:v libx264 -pix_fmt yuv420p -crf {int(crf)}"
        add(
            setup,
            f'mirv_streams settings add ffmpeg {preset} "{preset_args} '
            f'{{QUOTE}}{folder}\\\\video.mp4{{QUOTE}}"',
        )
        add(setup, f"mirv_streams record screen settings {preset}")
        add(setup, f"mirv_streams record fps {int(fps)}")
        add(setup, "spec_mode 1")
        add(setup + 1, f"spec_player {int(plan['slot'])}")
        add(setup, "mirv_deathmsg filter clear")
        add(
            setup,
            f"mirv_deathmsg filter add attackerMatch=x{plan['featured_steamid']} attackerIsLocal=1 block=0",
        )

        # pause a few ticks before the clip starts so the post-seek loading tint fades
        add(max(1, start - 4), "pause_playback")
        add(MIN_SAFE_TICK, f"demo_gototick {setup}")

        add(start, "mirv_streams record start")
        add(end, "mirv_streams record end")

        if i == total - 1:
            add(end + TICKRATE, "quit")
        else:
            add(end + TICKRATE, "go_to_next_sequence")
        # stable sort keeps same-tick commands in insertion order
        actions.sort(key=lambda a: a["tick"])
        sequences.append({"actions": actions})
    return sequences


def write_actions_file(demo_path: Path, sequences: list[dict[str, Any]]) -> Path:
    path = Path(str(demo_path) + ".json")
    path.write_text(json.dumps(sequences, indent=2), encoding="utf-8")
    return path


def build_hlae_args(hlae_exe: Path, cs2_exe: Path, demo_path: Path, width: int, height: int) -> list[str]:
    game_args = (
        f'-insecure -novid +playdemo "{_unix_path(demo_path)}"'
        f" -width {int(width)} -height {int(height)} -sw"
    )
    return [
        str(hlae_exe),
        "-noGui",
        "-autoStart",
        "-noConfig",
        "-afxDisableSteamStorage",
        "-customLoader",
        "-hookDllPath",
        str(hlae_exe.parent / "x64" / "AfxHookSource2.dll"),
        "-programPath",
        str(cs2_exe),
        "-cmdLine",
        game_args,
    ]


def build_helper_args(spec_path: Path) -> list[str]:
    """Command line of the separate-desktop launcher (source checkout or FragClip.exe)."""
    if config.IS_FROZEN:
        return [sys.executable, RENDER_HELPER_FLAG, str(spec_path)]
    return [sys.executable, "-m", "fragclip.services.win_desktop", str(spec_path)]


# --------------------------------------------------------------------------- #
# recording
# --------------------------------------------------------------------------- #
def expected_wall_seconds(plans: list[dict[str, Any]]) -> float:
    """Rough estimate: boot + per-clip seek overhead + clip duration (~realtime)."""
    return 30.0 + sum(14.0 + max(1, p["end_tick"] - p["start_tick"]) / TICKRATE * 1.1 for p in plans)


def _fmt_mmss(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def _log_tail(log_file: Path, lines: int = 6) -> str:
    try:
        text = log_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    parts = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return " | ".join(parts[-lines:])[:400]


def record(
    demo_path: Path,
    plans: list[dict[str, Any]],
    work_dir: Path,
    *,
    fps: int = 60,
    width: int = 1920,
    height: int = 1080,
    crf: int = 20,
    clean_hud: bool = True,
    progress_cb: ProgressCb = None,
    timeout_s: float | None = None,
    headless: bool = True,
) -> list[dict[str, Any]]:
    """Record the planned clips in one CS2 session. Returns [{name, video, audio}]."""
    if not plans:
        return []
    resolved = resolve_render_tools()
    cs2_folder: Path = resolved["cs2_folder"]
    cs2_exe: Path = resolved["cs2_exe"]
    hlae_exe: Path = resolved["hlae"]
    ffmpeg_exe: Path = resolved["ffmpeg"]
    plugin_dll: Path = resolved["plugin"]

    work_dir.mkdir(parents=True, exist_ok=True)
    for plan in plans:
        (work_dir / plan["name"]).mkdir(parents=True, exist_ok=True)
    sequences = build_actions(plans, work_dir, fps=fps, crf=crf, clean_hud=clean_hud)
    actions_path = write_actions_file(demo_path, sequences)
    tools.write_ffmpeg_ini(hlae_exe, ffmpeg_exe)
    log_path = work_dir / "hlae.log"

    env = dict(os.environ)
    env["USRLOCALCSGO"] = str(config.DATA_DIR / "cs2-cfg")
    (config.DATA_DIR / "cs2-cfg").mkdir(parents=True, exist_ok=True)

    args = build_hlae_args(hlae_exe, cs2_exe, demo_path, width, height)
    total_budget = expected_wall_seconds(plans)
    timeout = timeout_s or (150.0 + 40.0 * len(plans) + sum(
        max(1, p["end_tick"] - p["start_tick"]) / TICKRATE * 6.0 for p in plans
    ))
    durations = [max(1, p["end_tick"] - p["start_tick"]) / TICKRATE for p in plans]
    launch_time = time.time()

    proc: subprocess.Popen | None = None
    group: win_job.ProcessGroup | None = None
    try:
        install_plugin(cs2_folder, plugin_dll)
        with open(log_path, "wb") as log_fh:
            try:
                group = win_job.ProcessGroup()
                if headless and os.name == "nt":
                    spec = {
                        "cmd": args,
                        "cwd": str(hlae_exe.parent),
                        "desktop": f"FragClipRender-{os.getpid()}-{int(time.time()) % 100000}",
                        "log": str(log_path),
                        "env": {"USRLOCALCSGO": env["USRLOCALCSGO"]},
                    }
                    spec_path = work_dir / "launch.json"
                    spec_path.write_text(json.dumps(spec), encoding="utf-8")
                    proc = subprocess.Popen(
                        build_helper_args(spec_path),
                        env=os.environ.copy(), cwd=str(config.ROOT),
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                    )
                else:
                    proc = subprocess.Popen(
                        args, env=env, stdout=log_fh, stderr=subprocess.STDOUT,
                        stdin=subprocess.DEVNULL, cwd=str(hlae_exe.parent),
                    )
                group.assign(proc)
            except OSError as exc:
                raise RenderError(f"Não foi possível iniciar o HLAE: {exc}") from exc

            def elapsed() -> float:
                return time.time() - launch_time

            def report() -> None:
                if not progress_cb:
                    return
                e = elapsed()
                # distribute elapsed time across clips by their budget
                budgets = [14.0 + d * 1.1 for d in durations]
                acc = 0.0
                idx = 0
                for idx, b in enumerate(budgets):
                    if e < acc + b:
                        break
                    acc += b
                else:
                    idx = len(budgets) - 1
                idx = min(idx, len(budgets) - 1)
                within = min(1.0, max(0.0, (e - acc) / max(1.0, budgets[idx])))
                overall = min(0.98, (sum(budgets[:idx]) + within * budgets[idx]) / max(1.0, total_budget - 30.0) * 1.0)
                msg = f"clipe {idx + 1} de {len(plans)} · {_fmt_mmss(e)} decorridos"
                progress_cb(overall, msg)

            report()
            timed_out = False
            while True:
                rc = proc.poll()
                cs2_alive = group.is_running(GAME_PROCESS)
                if rc is not None and not cs2_alive:
                    # give CS2 a moment to fully exit if HLAE returned first
                    time.sleep(0.6)
                    if not group.is_running(GAME_PROCESS):
                        break
                if rc is not None and elapsed() > 6 and not cs2_alive:
                    break
                if elapsed() > timeout:
                    timed_out = True
                    break
                time.sleep(1.0)
                report()

        if timed_out:
            raise RenderError(
                f"Tempo esgotado ({int(timeout)}s) durante a gravação — o CS2 foi encerrado. "
                "Verifique se o jogo abriu corretamente e tente novamente."
            )

        # crash detection (CS2 writes *_accessviolation.mdmp next to cs2.exe)
        try:
            dumps = [p for p in cs2_exe.parent.glob("*.mdmp") if p.stat().st_mtime >= launch_time - 2]
        except OSError:
            dumps = []
        if dumps:
            raise RenderError(
                "O CS2 travou durante a gravação (provável incompatibilidade do HLAE com a versão atual do jogo). "
                "Reinstale o HLAE em Ajustes → Ferramentas."
            )

        outputs = _collect_outputs(plans, work_dir)
        missing = [p["name"] for p in plans if p["name"] not in {o["name"] for o in outputs}]
        if missing:
            tail = _log_tail(log_path)
            hint = "Confirme que a Steam está aberta, que o CS2 abre normalmente e tente novamente."
            raise RenderError(
                "A gravação não gerou vídeo para: " + ", ".join(missing) + ". " + hint
                + (f" Log: {tail}" if tail else "")
            )
        return outputs
    finally:
        # only what this recording started; a CS2 opened by the user is never touched
        if group is not None:
            try:
                group.terminate()
            except OSError:
                pass
            group.close()
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
        uninstall_plugin(cs2_folder)
        actions_path.unlink(missing_ok=True)


def _collect_outputs(plans: list[dict[str, Any]], work_dir: Path) -> list[dict[str, Any]]:
    outputs: list[dict[str, Any]] = []
    for plan in plans:
        folder = work_dir / plan["name"]
        video = folder / "video.mp4"
        if not video.is_file():
            candidates = sorted(glob.glob(str(folder / "**" / "*.mp4"), recursive=True))
            if candidates:
                video = Path(candidates[0])
        if not video.is_file() or video.stat().st_size < 2048:
            continue
        audio: Path | None = None
        candidates = sorted(folder.glob("take*/audio.wav")) + sorted(folder.glob("**/audio.wav"))
        for cand in candidates:
            if cand.is_file() and cand.stat().st_size > 64:
                audio = cand
                break
        outputs.append({"name": plan["name"], "video": video, "audio": audio})
    return outputs
