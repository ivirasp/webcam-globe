"""Importador de cámaras de tráfico de Vigo (Concello de Vigo, datos abiertos, ODC-BY).

Dataset: https://datos-ckan.vigo.org/dataset/t-camaras
El GeoJSON ya viene en WGS84 (lon, lat). Campos reales: id, nombre, url, lat, lon.
`url` devuelve directamente un JPEG (tras una redirección http → https).
"""
import httpx

from app import config
from app.models import Camera

URL = "https://datos.vigo.org/data/trafico/camaras-trafico.geojson"
ATTRIBUTION = "Cámaras: © Concello de Vigo, datos abiertos (ODC-BY)"


def _https(url: str) -> str:
    return "https://" + url[len("http://"):] if url.startswith("http://") else url


def parse(data: dict) -> list[Camera]:
    cams: list[Camera] = []
    for f in (data.get("features") or []):
        if not isinstance(f, dict):
            continue
        p = f.get("properties") or {}
        cam_id = str(p["id"]).strip() if p.get("id") is not None else ""
        coords = (f.get("geometry") or {}).get("coordinates")
        try:
            lon, lat = float(coords[0]), float(coords[1])
        except (TypeError, ValueError, IndexError):
            try:  # respaldo: propiedades lat/lon
                lon, lat = float(p["lon"]), float(p["lat"])
            except (KeyError, TypeError, ValueError):
                continue
        if not cam_id:
            continue
        image = str(p.get("url") or "").strip()
        if not image.lower().startswith(("http://", "https://")):
            image = None  # esquema no web (p. ej. "N/A" o ruta relativa)
        cams.append(Camera(
            id=f"vigo:{cam_id}", name=(p.get("nombre") or "").strip() or f"Cámara Vigo {cam_id}",
            lat=lat, lon=lon, source="vigo",
            image_url=_https(image) if image else None, stream_url=None, rehost=True,
            extra={"city": "Vigo", "province": "Pontevedra", "attribution": ATTRIBUTION,
                   "license": "ODC-BY", "source_url": "https://datos-ckan.vigo.org/dataset/t-camaras"},
        ))
    return cams


def fetch() -> list[Camera]:
    r = httpx.get(URL, timeout=60, headers={"User-Agent": config.USER_AGENT}, follow_redirects=True)
    r.raise_for_status()
    return parse(r.json())
