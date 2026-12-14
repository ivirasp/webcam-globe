"""Importador de Windy Webcams API v3 (esqueleto; tarea T08).

Notas importantes (ver docs/SPEC.md):
- La clave va en la cabecera `X-WINDY-API-KEY`.
- En el plan gratuito, las URLs de imagen caducan a los 10 minutos → `rehost=False`. No guardamos
  image_url; el frontend debe pedirla bajo demanda (endpoint pendiente) y enlazar a windy.com.
- El plan gratuito limita el `offset` de paginación a 10.000.
"""
import httpx

from app import config
from app.models import Camera

API = "https://api.windy.com/webcams/api/v3/webcams"
ATTRIBUTION = "Webcams: Windy.com"


def parse(payload: dict) -> list[Camera]:
    cams = []
    for w in payload.get("webcams", []):
        loc = w.get("location") or {}
        if "latitude" not in loc or "longitude" not in loc:
            continue
        wid = str(w.get("webcamId") or w.get("id"))
        cams.append(Camera(
            id=f"windy:{wid}", name=w.get("title") or f"Windy {wid}",
            lat=float(loc["latitude"]), lon=float(loc["longitude"]), source="windy",
            image_url=None, stream_url=f"https://www.windy.com/webcams/{wid}", rehost=False,
            extra={"city": loc.get("city"), "country": loc.get("country"),
                   "attribution": ATTRIBUTION, "license": "Windy API terms"},
        ))
    return cams


def fetch(limit: int = 50, max_offset: int = 1000) -> list[Camera]:
    if not config.WINDY_API_KEY:
        raise RuntimeError("Falta WINDY_API_KEY en .env")
    out: list[Camera] = []
    headers = {"X-WINDY-API-KEY": config.WINDY_API_KEY, "User-Agent": config.USER_AGENT}
    with httpx.Client(timeout=30, headers=headers) as c:
        for offset in range(0, max_offset, limit):
            r = c.get(API, params={"limit": limit, "offset": offset, "include": "location"})
            r.raise_for_status()
            batch = parse(r.json())
            if not batch:
                break
            out += batch
    return out
