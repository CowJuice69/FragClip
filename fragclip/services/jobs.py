"""In-process job queue + worker thread for download / analyze / render / tools jobs."""
from __future__ import annotations

import json
import queue
import shutil
import threading
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .. import config, db
from . import analysis, compose, demo_io, edl, render, tools, updater, valve_gc
from ..sharecode import decode_share_code


class JobContext:
    def __init__(self, job_id: int) -> None:
        self.job_id = job_id

    def update(
        self,
        progress: float | None = None,
        phase: str | None = None,
        message: str | None = None,
        subtitle: str | None = None,
    ) -> None:
        fields: dict[str, Any] = {}
        if progress is not None:
            fields["progress"] = round(max(0.0, min(1.0, float(progress))), 4)
        if phase is not None:
            fields["phase"] = phase
        if message is not None:
            fields["message"] = message[:300]
        if subtitle is not None:
            fields["subtitle"] = subtitle[:300]
        if fields:
            db.update_job(self.job_id, **fields)


def _payload(row: Any) -> dict[str, Any]:
    try:
        data = json.loads(row["payload_json"] or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def _log_error(job_id: int, exc: BaseException) -> None:
    try:
        logs = config.DATA_DIR / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        with open(logs / "jobs.log", "a", encoding="utf-8") as fh:
            fh.write(f"\n[{db.now_iso()}] job {job_id} failed: {exc!r}\n")
            fh.write(traceback.format_exc())
    except OSError:
        pass


# --------------------------------------------------------------------------- #
# handlers
# --------------------------------------------------------------------------- #
def handle_download(job: Any, ctx: JobContext) -> dict[str, Any]:
    match_id = job["match_id"]
    payload = _payload(job)
    row = db.get_match(match_id)
    if row is None:
        raise RuntimeError("Match not found.")
    pasted_url = (payload.get("url") or "").strip()
    url = pasted_url or row["demo_url"]
    played_at = row["played_at"]
    if not url:
        if not row["share_code"]:
            raise RuntimeError("This match has no share code or demo URL.")
        ctx.update(0.02, "resolving", "Querying the Game Coordinator…")
        sc = decode_share_code(row["share_code"])
        resolved = valve_gc.resolve_demo_url(sc.match_id, sc.reservation_id, sc.tv_port)
        url = resolved["url"]
        if resolved.get("matchtime") and not played_at:
            played_at = datetime.fromtimestamp(int(resolved["matchtime"]), tz=timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
        db.update_match(match_id, demo_url=url, demo_error=None)
        if played_at:
            db.update_match(match_id, played_at=played_at)

    dest = config.DEMOS_DIR / f"{match_id}.dem"
    ctx.update(0.05, "downloading", "Downloading demo…")

    def on_progress(p: float) -> None:
        ctx.update(0.05 + 0.80 * p, "downloading", f"Downloading demo… {int(p * 100)}%")

    try:
        demo_io.download_demo(url, dest, progress_cb=on_progress)
    except demo_io.DemoExpiredError as exc:
        if pasted_url:
            # says nothing about the official link: the automatic download must stay available
            message = "The URL you entered did not return a demo. Check the link or try the automatic download."
            db.update_match(match_id, error=message, demo_error=message)
            raise RuntimeError(message) from exc
        db.update_match(match_id, error="expired", demo_error=str(exc))
        raise RuntimeError(str(exc)) from exc
    except demo_io.DemoDownloadError as exc:
        db.update_match(match_id, error=str(exc), demo_error=str(exc))
        raise RuntimeError(str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        message = f"Failed to download the demo: {exc}"
        db.update_match(match_id, error=message)
        raise RuntimeError(message) from exc

    db.update_match(
        match_id, demo_path=str(dest), demo_size=dest.stat().st_size,
        demo_downloaded_at=db.now_iso(), error=None, demo_error=None,
    )
    ctx.update(0.88, "analyzing", "Analyzing the demo…")
    result = analysis.analyze_match(match_id)
    moments = len(result["moments"])
    ctx.update(0.99, "scoring", f"{moments} moments found")
    return {"match_id": match_id, "moments": moments}


def handle_analyze(job: Any, ctx: JobContext) -> dict[str, Any]:
    match_id = job["match_id"]
    payload = _payload(job)
    row = db.get_match(match_id)
    if row is None:
        raise RuntimeError("Match not found.")
    if not row["demo_path"] or not Path(row["demo_path"]).is_file():
        raise RuntimeError("This match's demo is not on disk.")
    ctx.update(0.1, "parsing", "Reading demo events…")
    try:
        result = analysis.analyze_match(match_id, steamid=payload.get("steamid"))
    except analysis.AnalysisError as exc:
        db.update_match(match_id, error=str(exc))
        raise RuntimeError(str(exc)) from exc
    moments = len(result["moments"])
    ctx.update(0.9, "scoring", f"{moments} moments found")
    return {"match_id": match_id, "moments": moments}


def handle_render(job: Any, ctx: JobContext) -> dict[str, Any]:
    match_id = job["match_id"]
    moment_id = job["moment_id"]
    payload = _payload(job)
    row = db.get_match(match_id)
    if row is None:
        raise RuntimeError("Match not found.")
    analysis_doc = analysis.analysis_from_row(row)
    if not analysis_doc:
        raise RuntimeError("The match has not been analyzed yet.")
    moment = next((m for m in analysis_doc.get("moments", []) if m.get("id") == moment_id), None)
    if moment is None:
        raise RuntimeError("Moment not found in the match analysis.")
    if not row["demo_path"] or not Path(row["demo_path"]).is_file():
        raise RuntimeError("This match's demo is not on disk.")

    settings = config.load_settings()
    preset = payload.get("preset") or settings.get("default_preset", "clean")
    resolution = payload.get("resolution") or settings.get("default_resolution", "1080p60")
    if preset not in edl.PRESETS:
        raise RuntimeError(f"Invalid preset: {preset}")
    if resolution not in edl.RESOLUTIONS:
        raise RuntimeError(f"Invalid resolution: {resolution}")
    res_cfg = edl.RESOLUTIONS[resolution]

    featured_sid = moment.get("featured_steamid") or analysis_doc.get("featured_steamid")
    player = next(
        (p for p in analysis_doc.get("players", []) if p.get("steamid") == featured_sid), None
    )
    if player is None:
        raise RuntimeError("Featured player not found in the analysis.")
    slot = player.get("slot")
    if slot is None:
        raise RuntimeError("Could not determine the player slot in the demo (spec_player).")

    work_dir = config.WORK_DIR / f"job_{job['id']}"
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    plan = {
        "name": "clip_01",
        "start_tick": int(moment["start_tick"]),
        "end_tick": int(moment["end_tick"]),
        "slot": int(slot),
        "featured_steamid": str(featured_sid),
    }

    ctx.update(0.02, "preparing", "Preparing CS2 + HLAE…")

    def on_record(p: float, msg: str) -> None:
        ctx.update(0.05 + 0.70 * p, "recording", msg)

    try:
        outputs = render.record(
            Path(row["demo_path"]), [plan], work_dir,
            fps=int(res_cfg["fps"]), width=int(res_cfg["width"]), height=int(res_cfg["height"]),
            crf=20, clean_hud=True, progress_cb=on_record,
        )
    except render.RenderError as exc:
        raise RuntimeError(str(exc)) from exc
    if not outputs:
        raise RuntimeError("The recording produced no video.")

    raw = outputs[0]
    ctx.update(0.77, "composing", "Applying effects and title…")
    edl_doc = edl.build_edl(match_id, analysis_doc, [moment_id], preset, resolution, settings)
    clip_edl = edl_doc["clips"][0]

    clip_id = "c_" + uuid.uuid4().hex[:8]
    final_path = config.CLIPS_DIR / f"{clip_id}.mp4"
    thumb_path = config.THUMBS_DIR / f"{clip_id}.jpg"
    try:
        compose.compose_clip(
            raw["video"], raw.get("audio"), clip_edl, final_path,
            width=int(res_cfg["width"]), height=int(res_cfg["height"]), fps=int(res_cfg["fps"]),
        )
    except compose.ComposeError as exc:
        final_path.unlink(missing_ok=True)
        raise RuntimeError(str(exc)) from exc

    ctx.update(0.94, "composing", "Generating thumbnail…")
    probe_t = min(1.5, max(0.2, float(clip_edl["duration_s"]) / 3.0))
    has_thumb = compose.make_thumbnail(final_path, thumb_path, t=probe_t)
    duration = compose.ffprobe_duration(final_path) or float(clip_edl["duration_s"])
    size_bytes = final_path.stat().st_size if final_path.is_file() else None

    db.insert_clip(
        clip_id=clip_id,
        match_id=match_id,
        moment_id=moment_id,
        title=str(moment.get("title") or "Highlight"),
        map_key=row["map"],
        map_name=edl_doc.get("map_name"),
        player_name=moment.get("featured_name") or analysis_doc.get("featured_name"),
        tags=list(moment.get("tags") or []),
        score=moment.get("score"),
        preset=preset,
        resolution=resolution,
        duration_s=duration,
        size_bytes=size_bytes,
        file_path=str(final_path),
        thumb_path=str(thumb_path) if has_thumb else None,
    )
    shutil.rmtree(work_dir, ignore_errors=True)
    ctx.update(0.99, "finalizing", "Clip ready")
    return {"clip_id": clip_id, "match_id": match_id, "moment_id": moment_id}


def handle_tools(job: Any, ctx: JobContext) -> dict[str, Any]:
    payload = _payload(job)
    tool = payload.get("tool") or "all"
    if tool not in ("all", "hlae", "ffmpeg", "plugin"):
        raise RuntimeError(f"Invalid tool: {tool}")

    def on_progress(p: float) -> None:
        ctx.update(0.02 + 0.95 * p, "downloading", f"Installing tools… {int(p * 100)}%")

    ctx.update(0.02, "downloading", "Downloading tools…")
    try:
        installed = tools.install_missing(tool, on_progress, force=bool(payload.get("force")))
    except tools.ToolError as exc:
        raise RuntimeError(str(exc)) from exc
    return {"installed": installed, "tool": tool}


HANDLERS = {
    "download": handle_download,
    "analyze": handle_analyze,
    "render": handle_render,
    "tools_install": handle_tools,
}


# --------------------------------------------------------------------------- #
# manager
# --------------------------------------------------------------------------- #
class JobManager:
    def __init__(self) -> None:
        self._queue: "queue.Queue[int]" = queue.Queue()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    # -- lifecycle ---------------------------------------------------------- #
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="fragclip-jobs", daemon=True)
        self._thread.start()
        for job_id in db.recover_jobs():
            self._queue.put(job_id)

    def stop(self) -> None:
        self._stop.set()

    def join(self, timeout: float | None = None) -> None:
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout)

    # -- api ---------------------------------------------------------------- #
    def submit(
        self,
        type_: str,
        title: str,
        subtitle: str = "",
        *,
        match_id: str | None = None,
        moment_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        # The gate is held while the row is queued, so an update hand-over either sees this job
        # (and refuses to restart) or the job is refused with updater.HANDOVER_MESSAGE.
        with updater.job_gate():
            job_id = db.insert_job(type_, title, subtitle, match_id=match_id, moment_id=moment_id, payload=payload)
            self._queue.put(job_id)
        row = db.get_job(job_id)
        return db.job_to_dict(row)

    def requeue(self, job_id: int) -> None:
        self._queue.put(int(job_id))

    # -- internals ---------------------------------------------------------- #
    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                job_id = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self._run(job_id)
            except Exception:  # noqa: BLE001 - the worker thread must survive anything
                traceback.print_exc()

    def _run(self, job_id: int) -> None:
        row = db.get_job(job_id)
        if row is None or not db.claim_job(job_id):
            return
        ctx = JobContext(job_id)
        handler = HANDLERS.get(row["type"])
        try:
            if handler is None:
                raise RuntimeError(f"Unknown job type: {row['type']}")
            result = handler(row, ctx) or {}
            db.update_job(
                job_id, status="done", progress=1.0, phase="done", message="",
                finished_at=db.now_iso(), result_json=json.dumps(result, ensure_ascii=False), error=None,
            )
        except Exception as exc:  # noqa: BLE001
            _log_error(job_id, exc)
            db.update_job(
                job_id, status="error", phase="error", error=str(exc)[:1500],
                finished_at=db.now_iso(),
            )


manager = JobManager()
