"""Importador de las cámaras web de la CRTVG (G24) — SOLO ENLACE.

El aviso legal de g24.gal reserva todo el contenido a la CRTVG y no permite reproducirlo ni
publicarlo sin permiso previo y por escrito (permiso pedido; si llega, será otra tarea).
Por eso solo se guardan nombre, posición y un enlace al visor oficial: NO se usa el vídeo (HLS),
ni la miniatura, ni las descripciones. Esos campos del JSON de origen se ignoran a propósito.

Fuente: config.json con `id`, `name`, `location.lat/lon`, `active`, `error_status`.
"""
import httpx

from app import config
from app.models import Camera

URL = "https://camarasweb.g24.gal/assets/camarasweb.g24.gal/config.json"
VIEWER = "https://camarasweb.g24.gal/camviewer/?camera={id}"
ATTRIBUTION = "Cámaras: © CRTVG · G24 (solo enlace al visor oficial)"
LICENSE = "Todos los derechos reservados — solo enlace"
SOURCE_URL = "https://camarasweb.g24.gal/"


def _cameras(data) -> list:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("cameras", "camaras"):
            if isinstance(data.get(key), list):
                return data[key]
    return []


def parse(data) -> list[Camera]:
    cams: list[Camera] = []
    seen: set[str] = set()
    for c in _cameras(data):
        if not isinstance(c, dict) or c.get("active") is False:
            continue
        cam_id = str(c["id"]).strip() if c.get("id") is not None else ""
        loc = c.get("location") or {}
        try:
            lat, lon = float(loc["lat"]), float(loc["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        if not cam_id or cam_id in seen:
            continue
        seen.add(cam_id)
        cams.append(Camera(
            id=f"crtvg:{cam_id}", name=str(c.get("name") or "").strip() or f"Cámara CRTVG {cam_id}",
            lat=lat, lon=lon, source="crtvg",
            image_url=None, stream_url=VIEWER.format(id=cam_id), rehost=False,
            extra={"attribution": ATTRIBUTION, "license": LICENSE, "source_url": SOURCE_URL},
        ))
    return cams


def fetch() -> list[Camera]:
    r = httpx.get(URL, timeout=60, headers={"User-Agent": config.USER_AGENT}, follow_redirects=True)
    r.raise_for_status()
    return parse(r.json())
