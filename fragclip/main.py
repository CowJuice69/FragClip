"""FragClip FastAPI application: JSON API + static frontend (web/dist)."""
from __future__ import annotations

import os
import re
import shutil
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config, db, instance, maps, security
from .services import analysis, demo_io, edl, ingest, jobs, matches, render, steam, tools
from .sharecode import InvalidShareCode, decode_share_code

MAX_UPLOAD_BYTES = 600 * 1024 * 1024


@asynccontextmanager
async def lifespan(_: FastAPI):
    config.ensure_dirs()
    already_held = instance.held()
    if not instance.acquire():
        raise RuntimeError("O FragClip já está aberto usando esta pasta de dados.")
    try:
        db.init_db()
        render.recover_interrupted_render()
        jobs.manager.start()
        yield
    finally:
        jobs.manager.stop()
        if not already_held:
            instance.release()


app = FastAPI(title="FragClip", version=config.VERSION, lifespan=lifespan)
app.add_middleware(security.LocalOnlyMiddleware)


# --------------------------------------------------------------------------- #
# request models
# --------------------------------------------------------------------------- #
class CredentialsIn(BaseModel):
    api_key: str | None = None
    steamid: str | None = None
    auth_code: str | None = None
    known_share_code: str | None = None


class CodeIn(BaseModel):
    share_code: str


class AnalyzeIn(BaseModel):
    steamid: str | None = None


class DownloadIn(BaseModel):
    url: str | None = None


class RenderIn(BaseModel):
    moment_ids: list[str] | None = None
    preset: str | None = None
    resolution: str | None = None


class SettingsIn(BaseModel):
    default_preset: str | None = None
    default_resolution: str | None = None
    top_n: int | None = None
    lead_in_s: float | None = None
    lead_out_s: float | None = None


class InstallIn(BaseModel):
    tool: str = "all"
    force: bool = False


class Cs2ImportIn(BaseModel):
    names: list[str] | None = None


# --------------------------------------------------------------------------- #
# status / steam
# --------------------------------------------------------------------------- #
@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "version": config.VERSION}


@app.get("/api/status")
def api_status() -> dict[str, Any]:
    return {
        "version": config.VERSION,
        "user": steam.user_profile(),
        "steam": steam.steam_status(),
        "tools": tools.tools_status(),
        "stats": db.stats(),
    }


@app.put("/api/steam/credentials")
def api_put_credentials(body: CredentialsIn) -> dict[str, Any]:
    try:
        status = steam.update_credentials(body.model_dump())
    except steam.SteamError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if body.api_key or body.steamid:
        steam.refresh_profile()
    return {"steam": status}


@app.post("/api/steam/sync")
def api_steam_sync() -> dict[str, Any]:
    creds = config.load_credentials()
    if not config.steam_configured(creds):
        raise HTTPException(
            status_code=400,
            detail="Credenciais da Steam incompletas. Preencha API key, SteamID64 e Auth Code em Ajustes.",
        )
    try:
        codes = steam.sync_share_codes()
    except steam.SteamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    added_ids: list[str] = []
    for code in codes:
        try:
            row, created = matches.add_match_by_share_code(code, source="steam")
        except InvalidShareCode:
            continue
        if created:
            added_ids.append(row["id"])
    try:
        steam.refresh_profile()
    except Exception:  # noqa: BLE001 - profile refresh is optional
        pass
    clips = db.clips_by_match()
    by_id = {r["id"]: r for r in db.list_match_rows()}
    added = [db.match_summary(by_id[i], all_clips=clips) for i in added_ids if i in by_id]
    return {"added": len(added), "total": len(codes), "matches": added}


@app.post("/api/matches/code")
def api_add_code(body: CodeIn) -> dict[str, Any]:
    try:
        row, _created = matches.add_match_by_share_code(body.share_code, source="manual")
    except InvalidShareCode as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"match": db.match_summary(row, all_clips=db.clips_by_match())}


# --------------------------------------------------------------------------- #
# matches
# --------------------------------------------------------------------------- #
@app.get("/api/matches")
def api_matches(
    query: str | None = Query(default=None),
    mode: str | None = Query(default=None),
) -> dict[str, Any]:
    rows = db.list_match_rows(query=query, mode=mode)
    clips = db.clips_by_match()
    return {"matches": [db.match_summary(r, all_clips=clips) for r in rows]}


@app.get("/api/matches/{match_id}")
def api_match_detail(match_id: str) -> dict[str, Any]:
    row = db.get_match(match_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Partida não encontrada.")
    return matches.detail_for(row)


@app.post("/api/matches/upload")
async def api_upload_demo(file: UploadFile = File(...)) -> dict[str, Any]:
    filename = (file.filename or "demo.dem").strip()
    lower = filename.lower()
    if not lower.endswith((".dem", ".gz", ".bz2", ".zst", ".zip")):
        raise HTTPException(
            status_code=400,
            detail="Formato não suportado. Envie .dem, .dem.gz, .dem.bz2, .dem.zst ou .zip.",
        )
    config.ensure_dirs()
    tmp_path = config.DEMOS_DIR / f"upload_{uuid.uuid4().hex}.part"
    size = 0
    try:
        with open(tmp_path, "wb") as fh:
            while True:
                chunk = await file.read(1 << 20)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Arquivo muito grande (máx. 600 MB).")
                fh.write(chunk)
        if size == 0:
            raise HTTPException(status_code=400, detail="Arquivo vazio.")
        try:
            result = await run_in_threadpool(ingest.ingest_demo_file, tmp_path, filename, source="upload")
        except demo_io.DemoDownloadError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "match": db.match_summary(result["match"], all_clips=db.clips_by_match()),
            "job": result["job"],
        }
    finally:
        tmp_path.unlink(missing_ok=True)
        try:
            await file.close()
        except Exception:  # noqa: BLE001
            pass


@app.get("/api/cs2/replays")
def api_cs2_replays() -> dict[str, Any]:
    """List demo files already downloaded by the CS2 client (Watch → Your Matches)."""
    return ingest.list_cs2_replays()


@app.post("/api/cs2/import")
def api_cs2_import(body: Cs2ImportIn | None = None) -> dict[str, Any]:
    names = body.names if body else None
    try:
        return ingest.import_cs2_replays(names)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/matches/{match_id}/analyze")
def api_match_analyze(match_id: str, body: AnalyzeIn | None = None) -> dict[str, Any]:
    row = db.get_match(match_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Partida não encontrada.")
    if not row["demo_path"] or not Path(row["demo_path"]).is_file():
        raise HTTPException(status_code=409, detail="A demo desta partida ainda não está no disco.")
    payload: dict[str, Any] = {}
    if body and body.steamid:
        payload["steamid"] = body.steamid.strip()
    job = jobs.manager.submit(
        "analyze", f"Analisando {matches.map_name_for(row)}", "Lendo eventos e calculando momentos…",
        match_id=match_id, payload=payload,
    )
    return {"job": job}


@app.post("/api/matches/{match_id}/download")
def api_match_download(match_id: str, body: DownloadIn | None = None) -> Any:
    row = db.get_match(match_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Partida não encontrada.")
    if row["demo_path"] and Path(row["demo_path"]).is_file():
        return {"job": None, "message": "Demo já está disponível"}
    url = ((body.url if body else None) or "").strip()
    if url and not url.lower().startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Informe uma URL http(s) válida para a demo.")
    if not url:
        if row["error"] == "expired" and not row["demo_url"]:
            raise HTTPException(
                status_code=409,
                detail="O link desta demo expirou (a Valve mantém demos por cerca de 1 mês).",
            )
        if not row["demo_url"]:
            if not row["share_code"]:
                return JSONResponse(
                    status_code=422,
                    content={
                        "detail": "Esta partida não tem share code. Cole uma URL direta do demo ou envie o arquivo .dem.",
                        "needs_url": True,
                    },
                )
            if not tools.steam_running():
                return JSONResponse(
                    status_code=422,
                    content={
                        "detail": "A Steam precisa estar aberta e logada para resolver a demo automaticamente. "
                                  "Abra a Steam ou cole a URL do demo / envie o arquivo .dem.",
                        "needs_url": True,
                    },
                )
            if tools.cs2_running():
                return JSONResponse(
                    status_code=422,
                    content={
                        "detail": "Feche o Counter-Strike 2 para resolver a demo automaticamente "
                                  "(o Game Coordinator só aceita uma conexão), ou cole a URL do demo.",
                        "needs_url": True,
                    },
                )
    name = matches.map_name_for(row)
    subtitle = f"Share code {row['share_code']}" if row["share_code"] else "Demo enviada por URL"
    job = jobs.manager.submit(
        "download", f"Baixando demo — {name}", subtitle, match_id=match_id,
        payload={"url": url} if url else {},
    )
    return {"job": job}


@app.post("/api/matches/{match_id}/render")
def api_match_render(match_id: str, body: RenderIn | None = None) -> Any:
    row = db.get_match(match_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Partida não encontrada.")
    analysis_doc = analysis.analysis_from_row(row)
    if not analysis_doc or not analysis_doc.get("moments"):
        raise HTTPException(status_code=409, detail="Analise a demo antes de gerar highlights.")
    if not row["demo_path"] or not Path(row["demo_path"]).is_file():
        raise HTTPException(status_code=422, detail="A demo desta partida não está no disco.")
    body = body or RenderIn()
    settings = config.load_settings()
    preset = body.preset or settings.get("default_preset", "clean")
    resolution = body.resolution or settings.get("default_resolution", "1080p60")
    if preset not in edl.PRESETS:
        raise HTTPException(status_code=422, detail=f"Preset inválido: {preset}")
    if resolution not in edl.RESOLUTIONS:
        raise HTTPException(status_code=422, detail=f"Resolução inválida: {resolution}")

    moments = sorted(analysis_doc.get("moments", []), key=lambda m: m.get("rank", 999))
    by_id = {m["id"]: m for m in moments}
    if body.moment_ids:
        selected = []
        for mid in body.moment_ids:
            if mid not in by_id:
                raise HTTPException(status_code=422, detail=f"Momento desconhecido: {mid}")
            if by_id[mid] not in selected:
                selected.append(by_id[mid])
    else:
        selected = moments[: max(1, int(settings.get("top_n", 5)))]
    if not selected:
        raise HTTPException(status_code=422, detail="Nenhum momento selecionado.")

    map_name = matches.map_name_for(row)
    created: list[dict[str, Any]] = []
    for moment in selected:
        pov = moment.get("featured_name") or row["player_name"] or "jogador"
        title = f"{map_name} — {moment.get('title') or 'Highlight'}"
        subtitle = f"CS2 + HLAE · POV {pov} · {resolution}"
        job = jobs.manager.submit(
            "render", title, subtitle, match_id=match_id, moment_id=moment["id"],
            payload={"preset": preset, "resolution": resolution},
        )
        created.append(job)
    return JSONResponse(status_code=202, content={"jobs": created})


@app.get("/api/matches/{match_id}/edl")
def api_match_edl(
    match_id: str,
    preset: str | None = Query(default=None),
    moment_ids: str | None = Query(default=None),
) -> Response:
    row = db.get_match(match_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Partida não encontrada.")
    analysis_doc = analysis.analysis_from_row(row)
    if not analysis_doc:
        raise HTTPException(status_code=404, detail="Partida ainda não analisada.")
    ids = [m.strip() for m in moment_ids.split(",") if m.strip()] if moment_ids else None
    try:
        doc = edl.build_edl(match_id, analysis_doc, ids, preset, None, config.load_settings())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    filename = f"fragclip_{match_id}_{doc['preset']['id']}.edl.json"
    return JSONResponse(
        content=doc,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --------------------------------------------------------------------------- #
# jobs
# --------------------------------------------------------------------------- #
@app.get("/api/jobs")
def api_jobs(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
    rows = db.list_jobs(limit)
    running = db.running_job()
    return {
        "jobs": [db.job_to_dict(r) for r in rows],
        "running": db.job_to_dict(running) if running else None,
        "queued": db.count_queued_jobs(),
    }


# --------------------------------------------------------------------------- #
# library
# --------------------------------------------------------------------------- #
_RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")


def _range_response(path: Path, media_type: str, range_header: str | None) -> Response:
    size = path.stat().st_size
    if not range_header:
        return FileResponse(path, media_type=media_type)
    match = _RANGE_RE.match(range_header.strip())
    if not match:
        return FileResponse(path, media_type=media_type)
    start_s, end_s = match.groups()
    if start_s == "" and end_s == "":
        return FileResponse(path, media_type=media_type)
    if start_s == "":
        length = int(end_s)
        start = max(0, size - length)
        end = size - 1
    else:
        start = int(start_s)
        end = int(end_s) if end_s else size - 1
    end = min(end, size - 1)
    if start > end or start >= size:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
    chunk = end - start + 1

    def iterator():
        with open(path, "rb") as fh:
            fh.seek(start)
            remaining = chunk
            while remaining > 0:
                data = fh.read(min(1 << 18, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    return StreamingResponse(
        iterator(), status_code=206, media_type=media_type,
        headers={
            "Content-Range": f"bytes {start}-{end}/{size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(chunk),
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/library")
def api_library() -> dict[str, Any]:
    return {"clips": [db.clip_to_dict(r) for r in db.list_clip_rows()]}


@app.get("/api/library/{clip_id}/file")
def api_library_file(clip_id: str, request: Request) -> Response:
    row = db.get_clip(clip_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Clipe não encontrado.")
    path = Path(row["file_path"])
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo do clipe não encontrado no disco.")
    return _range_response(path, "video/mp4", request.headers.get("range"))


@app.get("/api/library/{clip_id}/thumb")
def api_library_thumb(clip_id: str) -> Response:
    row = db.get_clip(clip_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Clipe não encontrado.")
    path = Path(row["thumb_path"]) if row["thumb_path"] else None
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail="Miniatura não encontrada.")
    return FileResponse(path, media_type="image/jpeg")


@app.delete("/api/library/{clip_id}")
def api_library_delete(clip_id: str) -> Response:
    row = db.get_clip(clip_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Clipe não encontrado.")
    for key in ("file_path", "thumb_path"):
        if row[key]:
            try:
                Path(row[key]).unlink(missing_ok=True)
            except OSError:
                pass
    db.delete_clip(clip_id)
    return Response(status_code=204)


# --------------------------------------------------------------------------- #
# presets / settings / tools / maps
# --------------------------------------------------------------------------- #
@app.get("/api/presets")
def api_presets() -> dict[str, Any]:
    return edl.presets_payload()


@app.get("/api/settings")
def api_get_settings() -> dict[str, Any]:
    return config.load_settings()


@app.put("/api/settings")
def api_put_settings(body: SettingsIn) -> dict[str, Any]:
    patch = body.model_dump(exclude_unset=True)
    if "default_preset" in patch and patch["default_preset"] not in edl.PRESETS:
        raise HTTPException(status_code=422, detail="Preset inválido.")
    if "default_resolution" in patch and patch["default_resolution"] not in edl.RESOLUTIONS:
        raise HTTPException(status_code=422, detail="Resolução inválida.")
    if "top_n" in patch and patch["top_n"] is not None and not (1 <= int(patch["top_n"]) <= 10):
        raise HTTPException(status_code=422, detail="top_n deve ficar entre 1 e 10.")
    if "lead_in_s" in patch and patch["lead_in_s"] is not None and not (1.0 <= float(patch["lead_in_s"]) <= 10.0):
        raise HTTPException(status_code=422, detail="lead_in_s deve ficar entre 1 e 10.")
    if "lead_out_s" in patch and patch["lead_out_s"] is not None and not (0.5 <= float(patch["lead_out_s"]) <= 8.0):
        raise HTTPException(status_code=422, detail="lead_out_s deve ficar entre 0.5 e 8.")
    return config.save_settings(patch)


@app.post("/api/tools/install")
def api_tools_install(body: InstallIn | None = None) -> Any:
    tool = (body.tool if body else "all") or "all"
    if tool not in ("all", "hlae", "ffmpeg", "plugin"):
        raise HTTPException(status_code=422, detail="Ferramenta inválida.")
    force = bool(body and body.force)
    if not force:
        st = tools.tools_status()
        if tool == "all" and st["hlae"]["ok"] and st["ffmpeg"]["ok"] and st["plugin"]["ok"]:
            raise HTTPException(status_code=400, detail="As ferramentas já estão instaladas.")
        if tool == "hlae" and st["hlae"]["ok"]:
            raise HTTPException(status_code=400, detail="O HLAE já está instalado.")
        if tool == "ffmpeg" and st["ffmpeg"]["ok"]:
            raise HTTPException(status_code=400, detail="O FFmpeg já está instalado.")
        if tool == "plugin" and st["plugin"]["ok"]:
            raise HTTPException(status_code=400, detail="O plugin CS2 já está instalado.")
    name = {"all": "ferramentas", "hlae": "HLAE", "ffmpeg": "FFmpeg", "plugin": "plugin CS2"}[tool]
    label = f"{'Reinstalando' if force else 'Instalando'} {name}"
    job = jobs.manager.submit("tools_install", label, "Download e extração para data/tools", payload={"tool": tool, "force": force})
    return JSONResponse(status_code=202, content={"job": job})


@app.get("/api/maps")
def api_maps() -> list[dict[str, Any]]:
    return [
        {"key": m.get("key"), "name": m.get("name"), "thumb": bool(m.get("thumb")), "icon": bool(m.get("icon"))}
        for m in maps.all_maps()
    ]


# --------------------------------------------------------------------------- #
# static frontend
# --------------------------------------------------------------------------- #
_maps_dir = config.WEB_MAPS_DIST if config.WEB_MAPS_DIST.is_dir() else config.WEB_MAPS_PUBLIC
if _maps_dir.is_dir():
    app.mount("/maps", StaticFiles(directory=str(_maps_dir)), name="maps")

_NO_BUILD_HTML = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><title>FragClip</title>
<style>body{background:#0b0e13;color:#e9eef6;font:15px 'Segoe UI',sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}
main{max-width:560px;padding:32px;background:#12161d;border:1px solid rgba(255,255,255,.08);border-radius:16px}
code{background:#1b2130;padding:2px 6px;border-radius:5px}a{color:#ffb35c}</style></head><body><main>
<h1>FragClip</h1><p>O frontend ainda não foi compilado. Rode <code>npm install</code> e <code>npm run build</code> em <code>web/</code>
(ou use o Vite em <code>http://localhost:5173</code> durante o desenvolvimento).</p>
<p>A API está no ar em <a href="/api/status">/api/status</a>.</p></main></body></html>"""


@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str) -> Response:
    if full_path.startswith("api/") or full_path == "api":
        raise HTTPException(status_code=404, detail="Endpoint não encontrado.")
    index = config.WEB_DIST / "index.html"
    if not index.is_file():
        return HTMLResponse(_NO_BUILD_HTML, status_code=200)
    # "\\\\server\\share" or "C:" would make Windows leave web/dist (and contact the server) in resolve()
    if full_path.startswith("/") or any(ch in full_path for ch in "\\:\0"):
        raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
    candidate = (config.WEB_DIST / full_path).resolve()
    try:
        candidate.relative_to(config.WEB_DIST.resolve())
    except ValueError:
        raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
    if full_path and candidate.is_file():
        return FileResponse(candidate)
    return FileResponse(index)
