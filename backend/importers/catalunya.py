"""Importador de cámaras del Servei Català de Trànsit (SCT).

Fuente: https://www.gencat.cat/transit/opendata/cameres.xml
Formato real: **no es DATEX II**, es un WFS `FeatureCollection` en GML:
  gml:featureMember > cite:cameres(fid) > cite:geom/gml:Point/gml:coordinates ("lon,lat"),
  cite:carretera, cite:municipi, cite:pk (opcional), cite:link (imagen), cite:font.
El `fid` parece generado por el servidor (puede cambiar), así que el id estable se saca del
parámetro `sctidcam` de la URL de la imagen (p. ej. `nc85.gif` → `nc85`).
Por si el SCT migra a DATEX II, también se aceptan registros `cctvCameraMetadataRecord`.
Licencia: «Llicència oberta d'ús d'informació – Catalunya» (reutilización libre citando la fuente).
"""
import re
import xml.etree.ElementTree as ET
from urllib.parse import parse_qs, urlparse

import httpx

from app import config
from app.models import Camera
from importers._geo import to_float, web_url

URL = "https://www.gencat.cat/transit/opendata/cameres.xml"
ATTRIBUTION = "Cámaras: © Servei Català de Trànsit, Generalitat de Catalunya (Llicència oberta d'ús d'informació)"


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(el: ET.Element, *names: str) -> str | None:
    wanted = set(names)
    for d in el.iter():
        if _local(d.tag) in wanted and d.text and d.text.strip():
            return d.text.strip()
    return None


def _stable_id(image: str | None, fallback: str | None) -> str | None:
    if image:
        q = parse_qs(urlparse(image).query).get("sctidcam")
        if q and q[0]:
            return re.sub(r"\.(gif|jpe?g|png)$", "", q[0], flags=re.I)
    return fallback


def _gml_record(rec: ET.Element) -> Camera | None:
    coords = _child_text(rec, "coordinates", "pos")
    if not coords:
        return None
    parts = [p for p in re.split(r"[,\s]+", coords.strip()) if p]
    if len(parts) < 2:
        return None
    a, b = to_float(parts[0]), to_float(parts[1])
    if a is None or b is None:
        return None
    # gml:coordinates = "lon,lat"; gml:pos (EPSG:4326 moderno) suele ser "lat lon"
    lon, lat = (a, b) if _child_text(rec, "coordinates") else (b, a)
    if abs(lon) > abs(lat):  # ejes invertidos (p. ej. gml:pos en orden CRS84): en Cataluña lat > lon
        lat, lon = lon, lat
    image = web_url(_child_text(rec, "link", "urlLinkAddress"))
    cam_id = _stable_id(image, rec.get("fid"))
    if not cam_id or not image:
        return None
    road, town, pk = _child_text(rec, "carretera"), _child_text(rec, "municipi"), _child_text(rec, "pk")
    name = " ".join(p for p in [road, f"km {pk}" if pk else None] if p) or f"Càmera SCT {cam_id}"
    if town:
        name += f" ({town.title()})"
    return Camera(
        id=f"catalunya:{cam_id}", name=name, lat=lat, lon=lon, source="catalunya",
        image_url=image, stream_url=None, rehost=True,
        extra={"road": road, "km": pk, "city": town.title() if town else None,
               "attribution": ATTRIBUTION, "license": "Llicència oberta d'ús d'informació – Catalunya",
               "source_url": "https://transit.gencat.cat/"},
    )


def _datex_record(rec: ET.Element) -> Camera | None:
    ident = _child_text(rec, "cctvCameraIdentification")
    lat, lon = to_float(_child_text(rec, "latitude")), to_float(_child_text(rec, "longitude"))
    image = web_url(_child_text(rec, "urlLinkAddress"))
    if not ident or lat is None or lon is None or not image:
        return None
    return Camera(
        id=f"catalunya:{ident}", name=ident, lat=lat, lon=lon, source="catalunya",
        image_url=image, stream_url=None, rehost=True,
        extra={"attribution": ATTRIBUTION, "license": "Llicència oberta d'ús d'informació – Catalunya", "source_url": "https://transit.gencat.cat/"},
    )


def parse(xml_bytes: bytes) -> list[Camera]:
    root = ET.fromstring(xml_bytes)
    cams: list[Camera] = []
    seen: set[str] = set()
    for el in root.iter():
        tag = _local(el.tag)
        cam = _gml_record(el) if tag == "cameres" else _datex_record(el) if tag == "cctvCameraMetadataRecord" else None
        if cam and cam.id not in seen:
            seen.add(cam.id)
            cams.append(cam)
    return cams


def fetch() -> list[Camera]:
    r = httpx.get(URL, timeout=60, headers={"User-Agent": config.USER_AGENT}, follow_redirects=True)
    r.raise_for_status()
    return parse(r.content)
