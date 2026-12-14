"""Importador de cámaras de la DGT (DATEX II v3.6).

Fuente: Punto de Acceso Nacional de la DGT (nap.dgt.es), licencia CC BY.
Cobertura: España salvo País Vasco y Cataluña.

El parser ignora los prefijos de namespace (solo usa nombres locales) para resistir cambios menores
del perfil DATEX II.
"""
import xml.etree.ElementTree as ET

import httpx

from app import config
from app.models import Camera

URL = "https://nap.dgt.es/datex2/v3/dgt/DevicePublication/camaras_datex2_v36.xml"
IMAGE_URL = "https://etraffic.dgt.es/camarasEtraffic/{id}.jpg"
ATTRIBUTION = "Cámaras: © Dirección General de Tráfico (DGT), CC BY"


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find_text(el: ET.Element, *names: str) -> str | None:
    """Primer descendiente cuyo nombre local coincide con alguno de `names`."""
    wanted = set(names)
    for d in el.iter():
        if _local(d.tag) in wanted and d.text and d.text.strip():
            return d.text.strip()
    return None


def _road_name(el: ET.Element) -> str | None:
    return _find_text(el, "roadName", "roadNumber", "road")


def parse(xml_bytes: bytes) -> list[Camera]:
    root = ET.fromstring(xml_bytes)
    cams: list[Camera] = []
    for dev in root.iter():
        if _local(dev.tag) != "device":
            continue
        dev_type = _find_text(dev, "typeOfDevice")
        if dev_type and dev_type.lower() != "camera":
            continue
        dev_id = dev.get("id")
        lat = _find_text(dev, "latitude")
        lon = _find_text(dev, "longitude")
        if not (dev_id and lat and lon):
            continue
        try:
            lat_f, lon_f = float(lat), float(lon)
        except ValueError:
            continue
        road = _road_name(dev)
        km = _find_text(dev, "kilometerPoint")
        province = _find_text(dev, "province")
        destination = _find_text(dev, "roadDestination", "destination", "directionBound", "towardsLocation")
        parts = [p for p in [road, f"km {km}" if km else None] if p]
        name = " ".join(parts) or f"Cámara DGT {dev_id}"
        if destination:
            name += f" → {destination.title()}"
        image = _find_text(dev, "deviceUrl", "urlLinkAddress") or IMAGE_URL.format(id=dev_id)
        cams.append(Camera(
            id=f"dgt:{dev_id}", name=name, lat=lat_f, lon=lon_f, source="dgt",
            image_url=image, stream_url=None, rehost=True,
            extra={"road": road, "km": km, "province": province.title() if province else None,
                   "attribution": ATTRIBUTION, "license": "CC BY",
                   "source_url": "https://nap.dgt.es/"},
        ))
    return cams


def fetch() -> list[Camera]:
    r = httpx.get(URL, timeout=60, headers={"User-Agent": config.USER_AGENT}, follow_redirects=True)
    r.raise_for_status()
    return parse(r.content)
