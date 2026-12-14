"""Importador de cámaras de Madrid Calle 30 (M-30, Madrid Calle 30 S.A. / Ayuntamiento de Madrid).

Catálogo: https://mc30.es/xml-data/camaras.xml (también publicado en datos.madrid.es,
«Tráfico Calle 30. Cámaras», CC BY 4.0). XML: <Camara><Posicion><Latitud/><Longitud/></Posicion>
<Nombre/><Fichero/><URL/></Camara>. Coordenadas WGS84. `URL` viene sin esquema y con caracteres
especiales (paréntesis, «+»), que se codifican; devuelve image/jpeg.
"""
import xml.etree.ElementTree as ET
from urllib.parse import quote

import httpx

from app import config
from app.models import Camera
from importers._geo import to_float

URL = "https://mc30.es/xml-data/camaras.xml"
ATTRIBUTION = "Cámaras: © Madrid Calle 30 / Ayuntamiento de Madrid, datos abiertos (CC BY 4.0)"


def _text(el: ET.Element, path: str) -> str:
    return (el.findtext(path) or "").strip()


def parse(xml_bytes: bytes) -> list[Camera]:
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return []
    cams: list[Camera] = []
    seen: set[str] = set()
    for c in root.iter("Camara"):
        name = _text(c, "Nombre")
        lat, lon = to_float(_text(c, "Posicion/Latitud")), to_float(_text(c, "Posicion/Longitud"))
        if not name or lat is None or lon is None or name in seen:
            continue
        seen.add(name)
        fichero = _text(c, "Fichero")
        if fichero:
            image = f"https://www.mc30.es/xml-data/imagenes_camaras/{quote(fichero, safe='()')}"
        else:
            # Alternativa: <URL> (sin esquema o con http://), normalizada a https y codificada
            url = _text(c, "URL")
            url = url.split("://", 1)[-1] if url else ""
            image = "https://" + quote(url, safe="/()") if url else None
        cams.append(Camera(
            id=f"m30:{name}", name=f"M-30 {name}", lat=lat, lon=lon, source="m30",
            image_url=image, stream_url=None, rehost=True,
            extra={"city": "Madrid", "province": "Madrid", "attribution": ATTRIBUTION,
                   "license": "CC BY 4.0", "source_url": "https://www.mc30.es/"},
        ))
    return cams


def fetch() -> list[Camera]:
    r = httpx.get(URL, timeout=60, headers={"User-Agent": config.USER_AGENT}, follow_redirects=True)
    r.raise_for_status()
    return parse(r.content)
