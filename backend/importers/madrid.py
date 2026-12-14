"""Importador de cámaras de tráfico del Ayuntamiento de Madrid (Informo).

Dataset: https://datos.madrid.es (catálogo 202088-0 "Tráfico. Cámaras"), licencia CC BY 4.0.
Formato publicado: **KML** (la URL .csv de la especificación no responde). En KML las coordenadas son
siempre WGS84 "lon,lat[,alt]" (lo exige el estándar), así que no hace falta convertir desde UTM; aun
así, si llegaran en UTM ETRS89 30N se convierten.
Imagen: se toma la URL que venga en el registro (`<img src>` de la descripción o un dato extendido);
si no hay, se construye `https://informo.madrid.es/cameras/Camara{ID}.jpg`. La imagen se actualiza
cada ~10 min.

⚠️ La estructura interna de cada Placemark (nombres de ExtendedData, formato del id) está **sin
verificar contra el fichero real**. El parser prueba varias variantes habituales.
"""
import re
import xml.etree.ElementTree as ET

import httpx

from app import config
from app.models import Camera
from importers._geo import looks_like_utm, to_float, utm_to_wgs84, web_url

URLS = [
    "https://datos.madrid.es/egob/catalogo/202088-0-trafico-camaras.kml",
    "https://datos.madrid.es/dataset/202088-0-trafico-camaras/resource/202088-0-trafico-camaras-kml/"
    "download/202088-0-trafico-camaras-kml.kml",
]
IMAGE_URL = "https://informo.madrid.es/cameras/Camara{id}.jpg"
ATTRIBUTION = "Cámaras: © Ayuntamiento de Madrid, datos abiertos (CC BY 4.0)"
_IMG_RE = re.compile(r"""(https?://[^\s"'<>]+\.(?:jpe?g|png|gif))""", re.I)
_ID_FROM_IMG = re.compile(r"Camara([\w-]+)\.(?:jpe?g|png|gif)", re.I)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _first(el: ET.Element, name: str) -> ET.Element | None:
    return next((d for d in el.iter() if _local(d.tag) == name), None)


def _extended(pm: ET.Element) -> dict[str, str]:
    """Data name="X"><value>…</value> y SimpleData name="X">…</SimpleData> → {x_minúsculas: valor}."""
    out: dict[str, str] = {}
    for d in pm.iter():
        tag = _local(d.tag)
        if tag == "Data" and d.get("name"):
            v = _first(d, "value")
            if v is not None and v.text:
                out[d.get("name").lower()] = v.text.strip()
        elif tag == "SimpleData" and d.get("name") and d.text:
            out[d.get("name").lower()] = d.text.strip()
    return out


def parse(kml_bytes: bytes) -> list[Camera]:
    root = ET.fromstring(kml_bytes)
    cams: list[Camera] = []
    seen: set[str] = set()
    for pm in root.iter():
        if _local(pm.tag) != "Placemark":
            continue
        ext = _extended(pm)
        coords_el = _first(pm, "coordinates")
        if coords_el is None or not coords_el.text:
            continue
        parts = [p for p in re.split(r"[,\s]+", coords_el.text.strip()) if p]
        if len(parts) < 2:
            continue
        lon, lat = to_float(parts[0]), to_float(parts[1])
        if lon is None or lat is None:
            continue
        if looks_like_utm(lat, lon):
            # En UTM el northing (~4,4 M en Madrid) siempre es mayor que el easting (~0,44 M)
            northing, easting = (lat, lon) if lat > lon else (lon, lat)
            lat, lon = utm_to_wgs84(easting=easting, northing=northing, zone=30)

        desc_el = _first(pm, "description")
        desc = desc_el.text if desc_el is not None and desc_el.text else ""
        image = web_url(ext.get("url") or ext.get("imagen") or ext.get("foto"))
        if not image:
            m = _IMG_RE.search(desc)
            image = m.group(1) if m else None

        cam_id = ext.get("numero") or ext.get("id") or ext.get("codigo") or ext.get("camara")
        if not cam_id and image:
            m = _ID_FROM_IMG.search(image)
            cam_id = m.group(1) if m else None
        if not cam_id:
            cam_id = pm.get("id")
        if not cam_id:
            continue
        cam_id = str(cam_id).strip()
        if not image:
            image = IMAGE_URL.format(id=cam_id)
        image = "https://" + image[len("http://"):] if image.startswith("http://informo.madrid.es") else image

        name_el = _first(pm, "name")
        name = (ext.get("nombre") or ext.get("ubicacion") or ext.get("descripcion")
                or (name_el.text.strip() if name_el is not None and name_el.text else "")
                or f"Cámara Madrid {cam_id}")
        if f"madrid:{cam_id}" in seen:
            continue
        seen.add(f"madrid:{cam_id}")
        cams.append(Camera(
            id=f"madrid:{cam_id}", name=name, lat=lat, lon=lon, source="madrid",
            image_url=image, stream_url=None, rehost=True,
            extra={"city": "Madrid", "province": "Madrid", "attribution": ATTRIBUTION,
                   "license": "CC BY 4.0", "source_url": "https://informo.madrid.es/"},
        ))
    return cams


def fetch() -> list[Camera]:
    last_err: Exception | None = None
    with httpx.Client(timeout=60, headers={"User-Agent": config.USER_AGENT}, follow_redirects=True) as c:
        for url in URLS:  # el portal de Madrid ha cambiado de URLs; se prueba la antigua y la nueva
            try:
                r = c.get(url)
                r.raise_for_status()
                cams = parse(r.content)
                if cams:
                    return cams
                last_err = ValueError(f"{url} respondió sin cámaras válidas")
            except Exception as e:  # noqa: BLE001
                last_err = e
    raise RuntimeError(f"Madrid: ninguna URL devolvió cámaras ({last_err})")
