"""Importador de cámaras de tráfico de Vitoria-Gasteiz (Ayuntamiento, datos abiertos).

Catálogo: https://www.vitoria-gasteiz.org/c11-01w/cameras?action=list&format=GEOJSON
GeoJSON en WGS84. `imagen` es un JPEG directo (image/jpeg). `nombre` es bilingüe «castellano#euskera».
Licencia: CC BY 4.0 (condiciones del portal de datos abiertos del Ayuntamiento de Vitoria-Gasteiz).
"""
import httpx

from app import config
from app.models import Camera

URL = "https://www.vitoria-gasteiz.org/c11-01w/cameras?action=list&format=GEOJSON"
ATTRIBUTION = "Cámaras: © Ayuntamiento de Vitoria-Gasteiz, datos abiertos (CC BY 4.0)"


def parse(data: dict) -> list[Camera]:
    cams: list[Camera] = []
    seen: set[str] = set()
    for f in (data.get("features") or []):
        if not isinstance(f, dict):
            continue
        p = f.get("properties") or {}
        cam_id = str(f.get("id") or p.get("id") or p.get("ID") or "").strip()
        coords = (f.get("geometry") or {}).get("coordinates")
        try:
            lon, lat = float(coords[0]), float(coords[1])
        except (TypeError, ValueError, IndexError):
            continue
        if not cam_id or cam_id in seen:
            continue
        seen.add(cam_id)
        image = str(p.get("imagen") or "").strip()
        if not image.lower().startswith(("http://", "https://")):
            image = None
        name = str(p.get("nombre") or "").split("#")[0].strip()  # solo la parte en castellano
        cams.append(Camera(
            id=f"vitoria:{cam_id}", name=name or f"Cámara Vitoria-Gasteiz {cam_id}",
            lat=lat, lon=lon, source="vitoria", image_url=image, stream_url=None, rehost=True,
            extra={"city": "Vitoria-Gasteiz", "province": "Álava", "attribution": ATTRIBUTION,
                   "license": "CC BY 4.0", "source_url": "https://www.vitoria-gasteiz.org/"},
        ))
    return cams


def fetch() -> list[Camera]:
    r = httpx.get(URL, timeout=60, headers={"User-Agent": config.USER_AGENT}, follow_redirects=True)
    r.raise_for_status()
    return parse(r.json())
