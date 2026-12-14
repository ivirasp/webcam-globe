"""Importador de cámaras de tráfico de Málaga (Ayuntamiento de Málaga, datos abiertos, CC BY 4.0).

Dataset: https://datosabiertos.malaga.eu/dataset/camaras-de-trafico
El recurso .gml enlazado en datos.gob.es falla (el geoserver no soporta OGR-GML); el mismo recurso
en GeoJSON (`da_camarasTrafico-4326.geojson`) funciona y ya viene en WGS84.
Campos reales: ID, NOMBRE, DESCRIPCION, URL (página), URLIMAGEN (JPEG directo, image/jpeg).
"""
import httpx

from app import config
from app.models import Camera

URL = "https://datosabiertos.malaga.eu/recursos/transporte/trafico/da_camarasTrafico-4326.geojson"
ATTRIBUTION = "Cámaras: © Ayuntamiento de Málaga, datos abiertos (CC BY 4.0)"
SOURCE_URL = "https://datosabiertos.malaga.eu/dataset/camaras-de-trafico"


def parse(data: dict) -> list[Camera]:
    cams: list[Camera] = []
    seen: set[str] = set()
    for f in (data.get("features") or []):
        if not isinstance(f, dict):
            continue
        p = f.get("properties") or {}
        cam_id = str(p["ID"]).strip() if p.get("ID") is not None else ""
        coords = (f.get("geometry") or {}).get("coordinates")
        try:
            lon, lat = float(coords[0]), float(coords[1])
        except (TypeError, ValueError, IndexError):
            continue
        if not cam_id or cam_id in seen:
            continue
        seen.add(cam_id)
        image = str(p.get("URLIMAGEN") or "").strip()
        if not image.lower().startswith(("http://", "https://")):
            image = None
        elif image.lower().startswith("http://"):
            image = "https://" + image[len("http://"):]
        name = (p.get("DESCRIPCION") or p.get("NOMBRE") or "").strip()
        cams.append(Camera(
            id=f"malaga:{cam_id}", name=name or f"Cámara Málaga {cam_id}",
            lat=lat, lon=lon, source="malaga", image_url=image, stream_url=None, rehost=True,
            extra={"city": "Málaga", "province": "Málaga", "attribution": ATTRIBUTION,
                   "license": "CC BY 4.0", "source_url": SOURCE_URL},
        ))
    return cams


def fetch() -> list[Camera]:
    r = httpx.get(URL, timeout=60, headers={"User-Agent": config.USER_AGENT}, follow_redirects=True)
    r.raise_for_status()
    return parse(r.json())
