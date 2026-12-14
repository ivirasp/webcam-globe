"""API REST. Arranque: uvicorn app.api:app --reload"""
import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, field_validator

from . import config, db

app = FastAPI(title="Webcam Globe API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["GET", "POST"],
                   allow_headers=["*"])

_conn = None


def conn():
    global _conn
    if _conn is None:
        _conn = db.connect()
    return _conn


def set_connection(c):  # para tests
    global _conn
    _conn = c


if config.THUMBS_BACKEND == "local":
    Path(config.THUMBS_DIR).mkdir(parents=True, exist_ok=True)
    app.mount("/thumbs", StaticFiles(directory=config.THUMBS_DIR), name="thumbs")


def parse_bbox(bbox: str) -> tuple[float, float, float, float]:
    try:
        parts = [float(x) for x in bbox.split(",")]
    except ValueError:
        raise HTTPException(400, "bbox debe ser minLon,minLat,maxLon,maxLat")
    if len(parts) != 4:
        raise HTTPException(400, "bbox debe tener 4 valores")
    min_lon, min_lat, max_lon, max_lat = parts
    if not (-180 <= min_lon <= 180 and -180 <= max_lon <= 180 and -90 <= min_lat <= max_lat <= 90):
        raise HTTPException(400, "bbox fuera de rango")
    return min_lon, min_lat, max_lon, max_lat


def _iso(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat() if ts else None


def feature(r, full: bool = True) -> dict:
    props = {"id": r["id"], "name": r["name"], "source": r["source"]}
    if full:
        extra = json.loads(r["extra"] or "{}")
        props.update(
            image_url=r["image_url"], stream_url=r["stream_url"], rehost=bool(r["rehost"]),
            altitude=r["altitude"], thumb_url=r["thumb_url"], thumb_updated_at=_iso(r["thumb_updated_at"]),
            attribution=extra.get("attribution"), extra=extra,
        )
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
            "properties": props}


@app.get("/api/health")
def health():
    n = conn().execute("SELECT COUNT(*) FROM cameras").fetchone()[0]
    return {"ok": True, "cameras": n}


@app.get("/api/cameras.geojson")
def all_cameras():
    rows = db.all_cameras_light(conn())
    return {"type": "FeatureCollection", "features": [feature(r, full=False) for r in rows]}


@app.get("/api/cameras")
def cameras(bbox: str = Query(...), limit: int = Query(300, ge=1, le=2000)):
    rows = db.cameras_in_bbox(conn(), parse_bbox(bbox), limit=limit)
    return {"type": "FeatureCollection", "features": [feature(r) for r in rows]}


@app.get("/api/cameras/{cam_id}")
def camera(cam_id: str):
    r = db.get_camera(conn(), cam_id)
    if not r:
        raise HTTPException(404, "cámara no encontrada")
    return feature(r)


class Heartbeat(BaseModel):
    bbox: list[float]

    @field_validator("bbox")
    @classmethod
    def check(cls, v):
        if len(v) != 4:
            raise ValueError("bbox debe tener 4 valores")
        return v


@app.post("/api/heartbeat", status_code=204)
def heartbeat(hb: Heartbeat):
    bbox = parse_bbox(",".join(str(x) for x in hb.bbox))
    # Evita que un cliente marque el mundo entero como activo
    if bbox[0] <= bbox[2] and (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]) > 400:
        return None
    for part in db._split_bbox(bbox):
        db.touch_region(conn(), part)
    return None
