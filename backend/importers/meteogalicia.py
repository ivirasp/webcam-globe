"""Importador de cámaras de MeteoGalicia (Xunta de Galicia).

Endpoint: https://servizos.meteogalicia.gal/mgrss/observacion/jsonCamaras.action
Estructura esperada: {"listaCamaras": [{identificador, nomeCamara, concello, lat, lon, imaxeCamara}, ...]}

⚠️ Estructura tomada de la especificación de la tarea, **sin verificar contra el endpoint real**
(no se pudo descargar desde el entorno de desarrollo). El parser es tolerante con mayúsculas,
coordenadas como texto o con coma decimal, y nombres de campo alternativos habituales.
Licencia: aviso legal de la Xunta de Galicia: reutilización permitida (también comercial) citando la
fuente y sin desnaturalizar la información.
"""
import httpx

from app import config
from app.models import Camera
from importers._geo import looks_like_utm, to_float, utm_to_wgs84, web_url

URL = "https://servizos.meteogalicia.gal/mgrss/observacion/jsonCamaras.action"
ATTRIBUTION = "Cámaras: © MeteoGalicia, Xunta de Galicia"


def _get(d: dict, *keys):
    lower = {k.lower(): v for k, v in d.items()}
    for k in keys:
        if lower.get(k.lower()) not in (None, ""):
            return lower[k.lower()]
    return None


def parse(data) -> list[Camera]:
    items = data.get("listaCamaras") if isinstance(data, dict) else data
    if not isinstance(items, list):  # p. ej. un mensaje de error en vez de la lista
        return []
    cams: list[Camera] = []
    for c in items:
        if not isinstance(c, dict):
            continue
        cam_id = _get(c, "identificador", "idCamara", "id")
        lat, lon = to_float(_get(c, "lat", "latitude")), to_float(_get(c, "lon", "lng", "longitude"))
        image = web_url(_get(c, "imaxeCamara", "imaxe", "urlImaxe", "imagen"))
        if cam_id is None or lat is None or lon is None or not image:
            continue
        if looks_like_utm(lat, lon):  # por si algún día publican en UTM 29N
            northing, easting = (lat, lon) if lat > lon else (lon, lat)
            lat, lon = utm_to_wgs84(easting, northing, zone=29)
        nome = str(_get(c, "nomeCamara", "nome") or "").strip()
        concello = str(_get(c, "concello") or "").strip()
        name = " · ".join(p for p in [nome, concello] if p) or f"Cámara MeteoGalicia {cam_id}"
        cams.append(Camera(
            id=f"meteogalicia:{str(cam_id).strip()}", name=name, lat=lat, lon=lon, source="meteogalicia",
            image_url=image, stream_url=None, rehost=True,
            extra={"city": concello or None, "province": None, "attribution": ATTRIBUTION,
                   "license": "Aviso legal Xunta de Galicia (reutilización citando la fuente)", "source_url": "https://www.meteogalicia.gal/"},
        ))
    return cams


def fetch() -> list[Camera]:
    r = httpx.get(URL, timeout=60, headers={"User-Agent": config.USER_AGENT}, follow_redirects=True)
    r.raise_for_status()
    return parse(r.json())
