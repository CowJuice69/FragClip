"""SQLite persistence for matches, jobs and clips."""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Iterable

from . import config

MATCH_COLUMNS = (
    "share_code", "source", "demo_url", "demo_error", "error", "map", "mode", "played_at",
    "result", "score_us", "score_them", "kills", "deaths", "assists", "adr", "hs_pct",
    "player_name", "featured_steamid", "demo_path", "demo_size", "tickrate",
    "demo_downloaded_at", "analysis_json",
)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect() -> sqlite3.Connection:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(config.DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS matches (
  id TEXT PRIMARY KEY,
  share_code TEXT,
  source TEXT NOT NULL DEFAULT 'steam',
  demo_url TEXT,
  demo_error TEXT,
  error TEXT,
  map TEXT,
  mode TEXT,
  played_at TEXT,
  result TEXT,
  score_us INTEGER,
  score_them INTEGER,
  kills INTEGER,
  deaths INTEGER,
  assists INTEGER,
  adr REAL,
  hs_pct REAL,
  player_name TEXT,
  featured_steamid TEXT,
  demo_path TEXT,
  demo_size INTEGER,
  tickrate REAL,
  demo_downloaded_at TEXT,
  analysis_json TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_matches_share ON matches(share_code);

CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  type TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued',
  title TEXT NOT NULL DEFAULT '',
  subtitle TEXT NOT NULL DEFAULT '',
  progress REAL NOT NULL DEFAULT 0,
  phase TEXT NOT NULL DEFAULT '',
  message TEXT NOT NULL DEFAULT '',
  match_id TEXT,
  moment_id TEXT,
  payload_json TEXT,
  result_json TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT
);

CREATE TABLE IF NOT EXISTS clips (
  id TEXT PRIMARY KEY,
  match_id TEXT,
  moment_id TEXT,
  title TEXT NOT NULL DEFAULT '',
  map TEXT,
  map_name TEXT,
  player_name TEXT,
  tags_json TEXT,
  score REAL,
  preset TEXT,
  resolution TEXT,
  duration_s REAL,
  size_bytes INTEGER,
  file_path TEXT NOT NULL,
  thumb_path TEXT,
  created_at TEXT NOT NULL
);
"""


def init_db() -> None:
    conn = connect()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# matches
# --------------------------------------------------------------------------- #
def insert_match(match_id: str, *, share_code: str | None = None, source: str = "steam", **fields: Any) -> sqlite3.Row:
    now = now_iso()
    allowed = {k: v for k, v in fields.items() if k in MATCH_COLUMNS}
    cols = ["id", "share_code", "source", "created_at", "updated_at", *allowed.keys()]
    vals = [match_id, share_code, source, now, now, *allowed.values()]
    placeholders = ",".join("?" for _ in cols)
    conn = connect()
    try:
        conn.execute(f"INSERT OR IGNORE INTO matches ({','.join(cols)}) VALUES ({placeholders})", vals)
        if allowed:
            sets = ",".join(f"{k}=?" for k in allowed) + ", updated_at=?"
            conn.execute(
                f"UPDATE matches SET {sets} WHERE id=?",
                [*allowed.values(), now_iso(), match_id],
            )
        conn.commit()
        row = conn.execute("SELECT * FROM matches WHERE id=?", (match_id,)).fetchone()
        return row
    finally:
        conn.close()


def update_match(match_id: str, **fields: Any) -> sqlite3.Row | None:
    allowed = {k: v for k, v in fields.items() if k in MATCH_COLUMNS}
    if not allowed:
        return get_match(match_id)
    conn = connect()
    try:
        sets = ",".join(f"{k}=?" for k in allowed) + ", updated_at=?"
        conn.execute(
            f"UPDATE matches SET {sets} WHERE id=?",
            [*allowed.values(), now_iso(), match_id],
        )
        conn.commit()
        return conn.execute("SELECT * FROM matches WHERE id=?", (match_id,)).fetchone()
    finally:
        conn.close()


def get_match(match_id: str) -> sqlite3.Row | None:
    conn = connect()
    try:
        return conn.execute("SELECT * FROM matches WHERE id=?", (match_id,)).fetchone()
    finally:
        conn.close()


def find_match_by_share_code(share_code: str) -> sqlite3.Row | None:
    conn = connect()
    try:
        return conn.execute("SELECT * FROM matches WHERE share_code=?", (share_code,)).fetchone()
    finally:
        conn.close()


def _match_counts(conn: sqlite3.Connection) -> tuple[dict[str, int], dict[str, str]]:
    clip_counts: dict[str, int] = {}
    for row in conn.execute("SELECT match_id, COUNT(*) AS n FROM clips GROUP BY match_id"):
        clip_counts[row["match_id"]] = int(row["n"])
    return clip_counts, {}


def list_match_rows(query: str | None = None, mode: str | None = None) -> list[sqlite3.Row]:
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT * FROM matches ORDER BY COALESCE(played_at, created_at) DESC, created_at DESC"
        ).fetchall()
    finally:
        conn.close()
    if query:
        q = query.strip().lower()
        rows = [
            r for r in rows
            if q in (r["map"] or "").lower()
            or q in (r["share_code"] or "").lower()
            or q in (r["player_name"] or "").lower()
            or q in (r["mode"] or "").lower()
            or q in r["id"].lower()
        ]
    if mode and mode.lower() not in ("todas", "all"):
        rows = [r for r in rows if (r["mode"] or "").lower() == mode.lower()]
    return rows


def _status_for(row: sqlite3.Row, clips_count: int, moments_count: int) -> str:
    if clips_count > 0:
        return "rendered"
    if row["analysis_json"]:
        return "analyzed"
    if row["demo_path"]:
        return "demo_ready"
    if row["error"] == "expired":
        return "expired"
    if row["error"]:
        return "error"
    return "new"


def match_summary(row: sqlite3.Row, clips_count: int | None = None, all_clips: dict[str, int] | None = None) -> dict[str, Any]:
    analysis = None
    if row["analysis_json"]:
        try:
            analysis = json.loads(row["analysis_json"])
        except ValueError:
            analysis = None
    moments_count = len(analysis.get("moments", [])) if analysis else 0
    if clips_count is None:
        clips_count = (all_clips or {}).get(row["id"], 0)
    status = _status_for(row, clips_count, moments_count)
    from . import maps as _maps
    return {
        "id": row["id"],
        "share_code": row["share_code"],
        "map": row["map"],
        "map_name": _maps.map_display_name(row["map"]),
        "mode": row["mode"],
        "played_at": row["played_at"],
        "result": row["result"],
        "score_us": row["score_us"],
        "score_them": row["score_them"],
        "kills": row["kills"],
        "deaths": row["deaths"],
        "assists": row["assists"],
        "adr": round(row["adr"], 1) if row["adr"] is not None else None,
        "hs_pct": round(row["hs_pct"], 1) if row["hs_pct"] is not None else None,
        "player_name": row["player_name"],
        "status": status,
        "source": row["source"],
        "has_demo": bool(row["demo_path"]),
        "moments_count": moments_count,
        "clips_count": clips_count,
        "error": row["error"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def clips_by_match() -> dict[str, int]:
    conn = connect()
    try:
        return {
            r["match_id"]: int(r["n"])
            for r in conn.execute("SELECT match_id, COUNT(*) AS n FROM clips GROUP BY match_id")
        }
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# jobs
# --------------------------------------------------------------------------- #
def insert_job(
    type_: str,
    title: str,
    subtitle: str = "",
    *,
    match_id: str | None = None,
    moment_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> int:
    conn = connect()
    try:
        cur = conn.execute(
            "INSERT INTO jobs (type, status, title, subtitle, match_id, moment_id, payload_json, created_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (type_, "queued", title, subtitle, match_id, moment_id,
             json.dumps(payload or {}), now_iso()),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def update_job(job_id: int, **fields: Any) -> None:
    allowed = {"status", "title", "subtitle", "progress", "phase", "message", "error",
               "result_json", "started_at", "finished_at", "payload_json"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return
    conn = connect()
    try:
        sets = ",".join(f"{k}=?" for k in updates)
        conn.execute(f"UPDATE jobs SET {sets} WHERE id=?", [*updates.values(), job_id])
        conn.commit()
    finally:
        conn.close()


def claim_job(job_id: int) -> bool:
    """Atomically move a queued job to running; False when it is no longer queued."""
    conn = connect()
    try:
        cur = conn.execute(
            "UPDATE jobs SET status='running', started_at=?, phase='starting', progress=0.01, error=NULL"
            " WHERE id=? AND status='queued'",
            (now_iso(), job_id),
        )
        conn.commit()
        return cur.rowcount == 1
    finally:
        conn.close()


def get_job(job_id: int) -> sqlite3.Row | None:
    conn = connect()
    try:
        return conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    finally:
        conn.close()


def list_jobs(limit: int = 50) -> list[sqlite3.Row]:
    conn = connect()
    try:
        return conn.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
    finally:
        conn.close()


def running_job() -> sqlite3.Row | None:
    conn = connect()
    try:
        return conn.execute(
            "SELECT * FROM jobs WHERE status='running' ORDER BY id ASC LIMIT 1"
        ).fetchone()
    finally:
        conn.close()


def count_queued_jobs() -> int:
    conn = connect()
    try:
        row = conn.execute("SELECT COUNT(*) AS n FROM jobs WHERE status='queued'").fetchone()
        return int(row["n"])
    finally:
        conn.close()


def job_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    clip_id = None
    if row["result_json"]:
        try:
            clip_id = json.loads(row["result_json"]).get("clip_id")
        except ValueError:
            clip_id = None
    return {
        "id": row["id"],
        "type": row["type"],
        "status": row["status"],
        "title": row["title"],
        "subtitle": row["subtitle"],
        "progress": round(float(row["progress"] or 0.0), 4),
        "phase": row["phase"] or row["status"],
        "message": row["message"] or "",
        "match_id": row["match_id"],
        "moment_id": row["moment_id"],
        "clip_id": clip_id,
        "error": row["error"],
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
    }


def checkpoint() -> None:
    """Flush the WAL into the main database file (called before the updater restarts the app)."""
    if not config.DB_PATH.is_file():
        return
    conn = connect()
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.commit()
    finally:
        conn.close()


def recover_jobs() -> list[int]:
    """Mark interrupted running jobs as error; return the ids of queued jobs to re-enqueue."""
    conn = connect()
    try:
        conn.execute(
            "UPDATE jobs SET status='error', error=?, finished_at=? WHERE status='running'",
            ("Interrupted: the server restarted during the job.", now_iso()),
        )
        conn.commit()
        rows = conn.execute("SELECT id FROM jobs WHERE status='queued' ORDER BY id ASC").fetchall()
        return [int(r["id"]) for r in rows]
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# clips
# --------------------------------------------------------------------------- #
def insert_clip(
    *,
    match_id: str,
    moment_id: str | None,
    title: str,
    map_key: str | None,
    map_name: str | None,
    player_name: str | None,
    tags: Iterable[str],
    score: float | None,
    preset: str,
    resolution: str,
    duration_s: float | None,
    size_bytes: int | None,
    file_path: str,
    thumb_path: str | None,
    clip_id: str | None = None,
) -> str:
    clip_id = clip_id or ("c_" + uuid.uuid4().hex[:8])
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO clips (id, match_id, moment_id, title, map, map_name, player_name, tags_json,"
            " score, preset, resolution, duration_s, size_bytes, file_path, thumb_path, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                clip_id, match_id, moment_id, title, map_key, map_name, player_name,
                json.dumps(list(tags), ensure_ascii=False), score, preset, resolution,
                duration_s, size_bytes, file_path, thumb_path, now_iso(),
            ),
        )
        conn.commit()
        return clip_id
    finally:
        conn.close()


def list_clip_rows() -> list[sqlite3.Row]:
    conn = connect()
    try:
        return conn.execute("SELECT * FROM clips ORDER BY created_at DESC, id DESC").fetchall()
    finally:
        conn.close()


def get_clip(clip_id: str) -> sqlite3.Row | None:
    conn = connect()
    try:
        return conn.execute("SELECT * FROM clips WHERE id=?", (clip_id,)).fetchone()
    finally:
        conn.close()


def delete_clip(clip_id: str) -> bool:
    conn = connect()
    try:
        cur = conn.execute("DELETE FROM clips WHERE id=?", (clip_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def clip_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    try:
        tags = json.loads(row["tags_json"] or "[]")
    except ValueError:
        tags = []
    return {
        "id": row["id"],
        "match_id": row["match_id"],
        "moment_id": row["moment_id"],
        "title": row["title"],
        "map": row["map"],
        "map_name": row["map_name"],
        "player_name": row["player_name"],
        "tags": tags,
        "score": row["score"],
        "preset": row["preset"],
        "resolution": row["resolution"],
        "duration_s": row["duration_s"],
        "size_bytes": row["size_bytes"],
        "created_at": row["created_at"],
        "url": f"/api/library/{row['id']}/file",
        "thumb_url": f"/api/library/{row['id']}/thumb",
    }


def stats() -> dict[str, int]:
    conn = connect()
    try:
        return {
            "matches": int(conn.execute("SELECT COUNT(*) AS n FROM matches").fetchone()["n"]),
            "demos": int(conn.execute("SELECT COUNT(*) AS n FROM matches WHERE demo_path IS NOT NULL").fetchone()["n"]),
            "clips": int(conn.execute("SELECT COUNT(*) AS n FROM clips").fetchone()["n"]),
        }
    finally:
        conn.close()
