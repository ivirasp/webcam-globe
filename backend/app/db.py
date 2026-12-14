"""Acceso a datos. SQLite + R*Tree (incluido en SQLite) para consultas por bbox.

Toda la SQL vive aquí, para que migrar a PostGIS solo toque este archivo.
"""
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from . import config
from .models import Camera

SCHEMA = """
CREATE TABLE IF NOT EXISTS cameras (
    rowid INTEGER PRIMARY KEY,
    id TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    source TEXT NOT NULL,
    image_url TEXT,
    stream_url TEXT,
    rehost INTEGER NOT NULL DEFAULT 0,
    altitude REAL,
    extra TEXT NOT NULL DEFAULT '{}',
    thumb_url TEXT,
    thumb_updated_at REAL,
    fail_count INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS cameras_rtree USING rtree(rowid, min_lon, max_lon, min_lat, max_lat);
CREATE TABLE IF NOT EXISTS active_regions (
    id INTEGER PRIMARY KEY,
    min_lon REAL, min_lat REAL, max_lon REAL, max_lat REAL,
    seen_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_active_seen ON active_regions(seen_at);
"""


def connect(path: str | None = None) -> sqlite3.Connection:
    path = path or config.DB_PATH
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


@contextmanager
def tx(conn: sqlite3.Connection):
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def upsert_cameras(conn: sqlite3.Connection, cams: list[Camera]) -> int:
    now = time.time()
    n = 0
    with tx(conn):
        for c in cams:
            if not c.is_valid():
                continue
            conn.execute(
                """INSERT INTO cameras (id,name,lat,lon,source,image_url,stream_url,rehost,altitude,extra,updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET name=excluded.name, lat=excluded.lat, lon=excluded.lon,
                     image_url=excluded.image_url, stream_url=excluded.stream_url, rehost=excluded.rehost,
                     altitude=excluded.altitude, extra=excluded.extra, updated_at=excluded.updated_at""",
                (c.id, c.name, c.lat, c.lon, c.source, c.image_url, c.stream_url, int(c.rehost),
                 c.altitude, json.dumps(c.extra, ensure_ascii=False), now),
            )
            rowid = conn.execute("SELECT rowid FROM cameras WHERE id=?", (c.id,)).fetchone()[0]
            conn.execute("INSERT OR REPLACE INTO cameras_rtree VALUES (?,?,?,?,?)",
                         (rowid, c.lon, c.lon, c.lat, c.lat))
            n += 1
    return n


def _split_bbox(bbox):
    """Divide un bbox que cruza el antimeridiano (min_lon > max_lon) en dos."""
    min_lon, min_lat, max_lon, max_lat = bbox
    if min_lon <= max_lon:
        return [bbox]
    return [(min_lon, min_lat, 180.0, max_lat), (-180.0, min_lat, max_lon, max_lat)]


def cameras_in_bbox(conn, bbox, limit: int = 500, only_rehost: bool = False) -> list[sqlite3.Row]:
    rows: list[sqlite3.Row] = []
    for b in _split_bbox(bbox):
        q = """SELECT c.* FROM cameras_rtree r JOIN cameras c ON c.rowid = r.rowid
               WHERE r.min_lon >= ? AND r.max_lon <= ? AND r.min_lat >= ? AND r.max_lat <= ?"""
        if only_rehost:
            q += " AND c.rehost = 1"
        q += " LIMIT ?"
        rows += conn.execute(q, (b[0], b[2], b[1], b[3], limit - len(rows))).fetchall()
        if len(rows) >= limit:
            break
    return rows


def all_cameras_light(conn) -> list[sqlite3.Row]:
    return conn.execute("SELECT id, name, lat, lon, source FROM cameras").fetchall()


def get_camera(conn, cam_id: str):
    return conn.execute("SELECT * FROM cameras WHERE id=?", (cam_id,)).fetchone()


def touch_region(conn, bbox) -> None:
    now = time.time()
    with tx(conn):
        conn.execute("DELETE FROM active_regions WHERE seen_at < ?", (now - config.ACTIVE_REGION_TTL,))
        conn.execute("INSERT INTO active_regions (min_lon,min_lat,max_lon,max_lat,seen_at) VALUES (?,?,?,?,?)",
                     (*bbox, now))


def active_regions(conn) -> list[tuple]:
    since = time.time() - config.ACTIVE_REGION_TTL
    return [tuple(r) for r in conn.execute(
        "SELECT min_lon,min_lat,max_lon,max_lat FROM active_regions WHERE seen_at >= ?", (since,))]


def cameras_due_for_refresh(conn, limit: int = 500) -> list[sqlite3.Row]:
    """Cámaras re-alojables en regiones activas cuya miniatura está caducada."""
    cutoff = time.time() - config.THUMB_MAX_AGE
    seen: dict[str, sqlite3.Row] = {}
    for bbox in active_regions(conn):
        for r in cameras_in_bbox(conn, bbox, limit=limit, only_rehost=True):
            if r["id"] in seen:
                continue
            # backoff: si falla mucho, espaciar reintentos
            stale_after = cutoff - min(r["fail_count"], 6) * config.THUMB_MAX_AGE
            if r["thumb_updated_at"] is None or r["thumb_updated_at"] < stale_after:
                seen[r["id"]] = r
            if len(seen) >= limit:
                return list(seen.values())
    return list(seen.values())


def set_thumb(conn, cam_id: str, url: str) -> None:
    with tx(conn):
        conn.execute("UPDATE cameras SET thumb_url=?, thumb_updated_at=?, fail_count=0 WHERE id=?",
                     (url, time.time(), cam_id))


def mark_failed(conn, cam_id: str) -> None:
    with tx(conn):
        conn.execute("UPDATE cameras SET fail_count=fail_count+1, thumb_updated_at=? WHERE id=?",
                     (time.time(), cam_id))
