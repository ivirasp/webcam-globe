"""Importador de cámaras de tráfico de Euskadi (Open Data Euskadi / Trafikoa).

API: https://api.euskadi.eus/traffic/v1.0/cameras
- Paginada: {totalItems, totalPages, currentPage, cameras: [...]}, 20 cámaras por página
  (`_elements` no cambia el tamaño de página). Se recorre con `_page=N`.
- Coordenadas: los campos `latitude`/`longitude` vienen en **UTM ETRS89 huso 30N** (northing/easting)
  en muchas cámaras. Se detecta y se convierte a grados.
- `urlImage` solo existe en parte de las cámaras: las que no lo tienen se descartan (no hay nada que ver).
Licencia: Open Data Euskadi (CC BY 4.0) → citar a la fuente.
"""
import httpx

from app import config
from app.models import Camera
from importers._geo import looks_like_utm, to_float, utm_to_wgs84, web_url

URL = "https://api.euskadi.eus/traffic/v1.0/cameras"
ATTRIBUTION = "Cámaras: © Gobierno Vasco / Open Data Euskadi (CC BY 4.0)"
MAX_PAGES = 100  # salvaguarda ante respuestas inesperadas


def _coords(lat_raw, lon_raw) -> tuple[float, float] | None:
    lat, lon = to_float(lat_raw), to_float(lon_raw)
    if lat is None or lon is None:
        return None
    if looks_like_utm(lat, lon):
        # La API llama "latitude" al northing y "longitude" al easting
        northing, easting = (lat, lon) if lat > lon else (lon, lat)
        return utm_to_wgs84(easting, northing, zone=30)
    return lat, lon


def parse(data: dict) -> list[Camera]:
    cams: list[Camera] = []
    for c in data.get("cameras") or []:
        if not isinstance(c, dict):
            continue
        cam_id = c.get("cameraId")
        image = web_url(c.get("urlImage"))
        pos = _coords(c.get("latitude"), c.get("longitude"))
        if cam_id is None or not image or not pos:
            continue
        road, km = (c.get("road") or "").strip(), (c.get("kilometer") or "").strip()
        name = (c.get("cameraName") or "").strip()
        label = " ".join(p for p in [road, f"km {km}" if km else ""] if p)
        if label and name:
            name = f"{label} · {name}"
        cams.append(Camera(
            id=f"euskadi:{str(cam_id).strip()}", name=name or label or f"Cámara Euskadi {cam_id}",
            lat=pos[0], lon=pos[1], source="euskadi", image_url=image, stream_url=None, rehost=True,
            extra={"road": road or None, "km": km or None, "city": (c.get("address") or "").strip() or None,
                   "attribution": ATTRIBUTION, "license": "CC BY 4.0",
                   "source_url": "https://opendata.euskadi.eus/"},
        ))
    return cams


def fetch() -> list[Camera]:
    out: list[Camera] = []
    with httpx.Client(timeout=30, headers={"User-Agent": config.USER_AGENT}, follow_redirects=True) as c:
        page, total = 1, 1
        while page <= min(total, MAX_PAGES):
            r = c.get(URL, params={"_page": page})
            r.raise_for_status()
            data = r.json()
            total = int(data.get("totalPages") or 1)
            out += parse(data)
            page += 1
    seen: set[str] = set()  # una cámara puede repetirse si la lista cambia durante la paginación
    return [c for c in out if not (c.id in seen or seen.add(c.id))]
