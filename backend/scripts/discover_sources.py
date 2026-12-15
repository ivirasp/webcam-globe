"""Descubrimiento automático de webcams públicas y oficiales en España → bandeja de revisión.

NADA de lo que encuentra este script pasa a producción solo: escribe candidatos para que una persona
los revise y, si son válidos, se convierta la fuente en un importador (`backend/importers/`).

Salidas (por defecto en backend/data/, que no se sube al repo):
  - candidates.geojson        Cámaras sueltas encontradas en webs (FeatureCollection, compatible con el
                              frontend: lleva `image_url`/`stream_url` además de los campos de revisión).
  - candidate_datasets.json   Datasets de datos.gob.es que parecen catálogos de cámaras (sin coordenadas
                              por cámara: sirven para decidir qué importadores crear).

Fuentes (sin buscadores, que bloquean las IPs de servidores):
  - datos.gob.es → catálogos de cámaras (cada 7 días).
  - OpenStreetMap → objetos con `contact:webcam`/`webcam`, con su posición exacta (cada 7 días).
  - Wikidata → webs oficiales de estaciones de esquí, playas, puertos, provincias/CCAA y municipios;
    se rastrean POR TANDAS (`--sites`, 300 por defecto): portada → enlaces «webcam», «en directo»… →
    páginas de cámaras. El estado (`data/discover_state.json`) recuerda por dónde va.
  - Páginas semilla (`scripts/seed_urls.txt`) y, opcional, búsqueda web (`--search`).

Uso:
  python -m scripts.discover_sources --sites 5 --dry-run       # prueba rápida, no escribe nada
  python -m scripts.discover_sources                           # una tanda normal (≈1 h)
  python -m scripts.discover_sources --full --sites 0          # fuerza datos.gob.es + OSM + semillas

Cron en el VPS (cada noche a las 04:23, prioridad mínima, máx. 3 h):
  23 4 * * * cd $HOME/webcam-globe/backend && timeout 3h nice -n 19 ionice -c3 .venv/bin/python -m scripts.discover_sources >> $HOME/discover.log 2>&1

Buenas prácticas que aplica:
  - Respeta robots.txt (urllib.robotparser) de cada dominio antes de pedir nada.
  - Pausa de 2,5 s entre peticiones HTTP y 1 s entre geocodificaciones (política de Nominatim).
  - User-Agent identificable del proyecto (config.USER_AGENT).
  - Lista de bloqueo de plataformas comerciales que prohíben el scraping.
"""
from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
import re
import socket
import sys
import time
import urllib.robotparser
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup

from app import config

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BACKEND_DIR.parent
DEFAULT_OUT = BACKEND_DIR / "data" / "candidates.geojson"
DEFAULT_DATASETS_OUT = BACKEND_DIR / "data" / "candidate_datasets.json"
# El catálogo se genera al publicar la web (no está en el repo): se lee de la web publicada.
CATALOG_URL = os.getenv("CATALOG_URL", "https://ivirasp.github.io/webcam-globe/data/cameras.geojson")
DEFAULT_CATALOGS = [str(REPO_DIR / "frontend" / "data" / "cameras.geojson"), CATALOG_URL]
DEFAULT_SEEDS = Path(__file__).resolve().parent / "seed_urls.txt"
DEFAULT_STATE = BACKEND_DIR / "data" / "discover_state.json"
# Fuentes que ya tienen importador: si un dataset apunta aquí, se marca como integrado.
INTEGRATED_HINTS = [
    "nap.dgt.es/datex2", "camaras_datex2", "datos.vigo.org/data/trafico/camaras-trafico",
    "opendata.euskadi.eus/contenidos/ds_localizaciones/camaras_trafico", "api.euskadi.eus/traffic",
    "gencat.cat/transit/opendata/cameres", "jsoncamaras.action", "202088-0-trafico-camaras",
    "informo.madrid.es/informo/tmadrid/cctv", "json-camaras-meteogalicia",
    "malaga.eu/recursos/transporte/trafico/da_camarastrafico", "vitoria-gasteiz.org/c11-01w/cameras",
    "mc30.es/xml-data/camaras.xml", "camarasweb.g24.gal",
]

REQUEST_DELAY = 2.5          # segundos entre peticiones HTTP
DYNAMIC_WAIT = 8.0           # segundos entre las dos descargas de una imagen para ver si cambia
MIN_IMAGE_BYTES = 8_000      # por debajo suele ser un icono o un logo
MAX_IMAGE_BYTES = 8_000_000
MAX_PAGE_BYTES = 3_000_000

# Plataformas privadas/comerciales que prohíben el scraping o la reutilización de sus imágenes.
BLOCKED_DOMAINS = {
    "camaramar.com", "webcamsdeasturias.com", "skylinewebcams.com", "surfline.com",
    "windy.com", "webcamtaxi.com", "earthcam.com", "webcams.travel", "worldcam.eu",
    "meteoblue.com", "infocamaras.com", "webcamsdemexico.com", "lookr.com", "roundshot.com",
    "panomax.com", "feratel.com",
}
# No son webcams aunque aparezcan etiquetadas así en OSM: fotos archivadas de cámaras de vigilancia
# (StreetComplete vía archive.org) e imágenes publicitarias de fabricantes.
IRRELEVANT_DOMAINS = {"web.archive.org", "archive.org", "streetcomplete.app", "static.tp-link.com"}
# Dominios que no tiene sentido inspeccionar como "página con webcam" (buscadores, redes, wikis…).
SKIP_PAGE_DOMAINS = {
    "google.com", "google.es", "bing.com", "duckduckgo.com", "facebook.com", "instagram.com",
    "twitter.com", "x.com", "tiktok.com", "wikipedia.org", "tripadvisor.es", "tripadvisor.com",
    "booking.com", "youtube.com", "youtu.be",
}

SEARCH_QUERIES = [
    'site:.es "webcam" ("ayuntamiento" OR "concello" OR "ajuntament" OR "udala")',
    'site:.es "webcam" ("diputación" OR "diputació" OR "cabildo" OR "consell")',
    'site:.es "webcam" ("puerto" OR "port" OR "autoridad portuaria")',
    'site:.es "webcam" ("playa" OR "praia" OR "platja" OR "hondartza")',
    'site:.es "webcam" ("estación de esquí" OR "pistas" OR "nieve")',
    'site:.es "cámara en directo" ("ayuntamiento" OR "turismo")',
    'site:.gob.es "webcam"',
    'site:.gal OR site:.cat OR site:.eus "webcam"',
]
DATOS_GOB_API = "https://datos.gob.es/apidata/catalog/dataset"
# Búsqueda por palabra clave (funciona) y por título (ruidosa: hay que filtrar por relevancia).
# Nota: `dataset.json?title=...` ignora el filtro y devuelve 0 resultados; por eso se usa la ruta.
DATOS_GOB_QUERIES = [("keyword", "cámaras"), ("keyword", "webcam"), ("keyword", "videocámaras"),
                     ("title", "webcam"), ("title", "cámaras de tráfico"), ("title", "cámaras")]
# La cámara tiene que aparecer en el TÍTULO: en las palabras clave se cuelan estadísticas del INE
# (índices de precios de «cámaras fotográficas»…). Excepción: título de tráfico + palabra clave de cámaras.
DATASET_RELEVANT = re.compile(r"\b(c[aá]maras?|webcams?|cctv|kamera[ks]?|c[aà]meres|videoc[aá]maras?)\b", re.I)
DATASET_TRAFFIC_TITLE = re.compile(r"\b(tr[aá]fico|trafikoa|tr[aà]nsit|webcams?)\b", re.I)
DATASET_IRRELEVANT = re.compile(r"(huevo|egg|frigor[ií]fic|fotovoltaic|radar|multas?|sanci[oó]n|"
                                r"lectora|\blpr\b|\bocr\b|matr[ií]cula|videovigilancia|seguridad|seguretat|"
                                r"security|suports|soportes|bajas emisiones|\bzbe|\bapr\b|foto-?rojo|"
                                r"sem[aá]foros|identificador api|api identifier|comercio|comer[cç]|cambres)", re.I)
MACHINE_FORMATS = re.compile(r"(json|geojson|csv|xml|kml|kmz|rss|datex|api|wfs)", re.I)

SNAPSHOT_HINT = re.compile(r"(webcam|cam(era|ara)?[\W_]?\d*|snapshot|current|ultima|actual|live|"
                           r"directo|imagen?\.jpe?g|image\.jpe?g|foto\.jpe?g|refresh)", re.I)
NOT_SNAPSHOT = re.compile(r"(logo|icon|sprite|banner|avatar|favicon|placeholder|thumb_|cookie|"
                          r"escudo|bandera|social|whatsapp|facebook|twitter|instagram)", re.I)
MJPEG_HINT = re.compile(r"(mjpe?g|video\.cgi|axis-cgi/mjpg|faststream|nphMotionJpeg|nph-zms|"
                        r"zm/cgi-bin|snapshot\.cgi|image\.cgi|mode=jpeg)", re.I)
IFRAME_HOSTS = re.compile(r"(youtube\.com/embed|youtube-nocookie\.com/embed|player\.vimeo\.com|"
                          r"ipcamlive\.com|rtsp\.me|g0\.ipcamlive|player\.twitch\.tv|dailymotion\.com/embed)", re.I)
IFRAME_HINT = re.compile(r"(webcam|cam|live|directo|stream|camara|c%C3%A1mara)", re.I)
CACHE_BUSTERS = {"t", "ts", "_", "rand", "random", "time", "timestamp", "nocache", "v", "cb"}

TITLE_NOISE = re.compile(r"\s*[|·\-–—:]\s*(webcam|c[aá]mara|en directo|live|inicio|home|"
                         r"p[aá]gina oficial|web oficial).*$", re.I)


# ---------------------------------------------------------------------------
# Utilidades puras (sin red): son las que cubren los tests
# ---------------------------------------------------------------------------

def domain_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _matches(host: str, domains: set[str]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def is_blocked(url: str) -> bool:
    """True si la URL pertenece a una plataforma comercial bloqueada o a un dominio irrelevante."""
    return _matches(domain_of(url), BLOCKED_DOMAINS | IRRELEVANT_DOMAINS)


def host_problem(url: str, resolve: bool = True) -> str | None:
    """Protección SSRF: motivo por el que NO se debe pedir esta URL, o None si el host es público.
    Rechaza localhost, IPs privadas, loopback, link-local (p. ej. 169.254.169.254, metadatos cloud),
    reservadas y multicast, también tras resolver el DNS."""
    try:
        host = (urlparse(url).hostname or "").strip("[]").lower()
    except ValueError:
        return "URL mal formada"
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return "host local"
    try:
        addrs = [ipaddress.ip_address(host)]
        literal = True
    except ValueError:
        if not resolve:
            return None
        literal = False
        try:
            addrs = [ipaddress.ip_address(ai[4][0].split("%")[0]) for ai in socket.getaddrinfo(host, None)]
        except (socket.gaierror, UnicodeError, ValueError):
            return "el dominio no existe o no resuelve (DNS)"
    if not addrs or not all(a.is_global and not a.is_multicast for a in addrs):
        return "IP privada o reservada" if literal else "el dominio apunta a una IP privada"
    return None


def is_public_host(url: str, resolve: bool = True) -> bool:
    return host_problem(url, resolve) is None


def should_skip_page(url: str) -> bool:
    return is_blocked(url) or _matches(domain_of(url), SKIP_PAGE_DOMAINS) or \
        not url.startswith(("http://", "https://")) or not is_public_host(url, resolve=False)


def normalize_url(url: str) -> str:
    """Forma canónica para deduplicar: sin esquema, host en minúsculas, sin parámetros anti-caché."""
    p = urlparse(url.strip())
    q = [(k, v) for k, vs in sorted(parse_qs(p.query, keep_blank_values=True).items())
         for v in vs if k.lower() not in CACHE_BUSTERS]
    host = (p.hostname or "").lower().removeprefix("www.")
    port = f":{p.port}" if p.port and p.port not in (80, 443) else ""
    return urlunparse(("", host + port, p.path.rstrip("/") or "/", "", urlencode(q), ""))


def _valid_latlon(lat: float, lon: float, spain_only: bool = True) -> bool:
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return False
    # España peninsular, Baleares, Canarias, Ceuta y Melilla (caja amplia)
    return not spain_only or (27.0 <= lat <= 44.5 and -18.6 <= lon <= 4.6)


def _pair(a, b) -> tuple[float, float] | None:
    try:
        lat, lon = float(str(a).replace(",", ".")), float(str(b).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return (lat, lon) if _valid_latlon(lat, lon) else None


def _jsonld_geo(node) -> tuple[float, float] | None:
    if isinstance(node, list):
        for n in node:
            if (r := _jsonld_geo(n)):
                return r
    elif isinstance(node, dict):
        if "latitude" in node and "longitude" in node:
            if (r := _pair(node["latitude"], node["longitude"])):
                return r
        for v in node.values():
            if isinstance(v, (dict, list)) and (r := _jsonld_geo(v)):
                return r
    return None


_MAP_PATTERNS = [
    re.compile(r"google\.[a-z.]+/maps[^\"'\s]*?@(-?\d+\.\d+),(-?\d+\.\d+)"),
    re.compile(r"google\.[a-z.]+/maps[^\"'\s]*?[?&](?:q|ll|query|center)=(-?\d+\.\d+)(?:,|%2C)(-?\d+\.\d+)"),
    re.compile(r"google\.[a-z.]+/maps/embed[^\"'\s]*?!3d(-?\d+\.\d+)!(?:2d|4d)(-?\d+\.\d+)"),
    re.compile(r"openstreetmap\.org[^\"'\s]*?mlat=(-?\d+\.\d+)&(?:amp;)?mlon=(-?\d+\.\d+)"),
    re.compile(r"openstreetmap\.org[^\"'\s]*?#map=\d+/(-?\d+\.\d+)/(-?\d+\.\d+)"),
]
_EMBED_2D3D = re.compile(r"google\.[a-z.]+/maps/embed[^\"'\s]*?!2d(-?\d+\.\d+)!3d(-?\d+\.\d+)")
_OSM_BBOX = re.compile(r"openstreetmap\.org/export/embed\.html\?bbox=(-?\d+\.\d+)(?:,|%2C)(-?\d+\.\d+)"
                       r"(?:,|%2C)(-?\d+\.\d+)(?:,|%2C)(-?\d+\.\d+)")


def extract_coords(html: str) -> tuple[float, float] | None:
    """Coordenadas explícitas de la página: meta geo, JSON-LD, enlaces/iframes de Google Maps u OSM."""
    soup = BeautifulSoup(html, "html.parser")
    for name in ("geo.position", "ICBM"):
        m = soup.find("meta", attrs={"name": re.compile(f"^{re.escape(name)}$", re.I)})
        if m and m.get("content"):
            parts = re.split(r"[;,\s]+", m["content"].strip())
            if len(parts) >= 2 and (r := _pair(parts[0], parts[1])):
                return r
    lat_m = soup.find("meta", attrs={"property": re.compile(r"(place:location:latitude|og:latitude)", re.I)})
    lon_m = soup.find("meta", attrs={"property": re.compile(r"(place:location:longitude|og:longitude)", re.I)})
    if lat_m and lon_m and (r := _pair(lat_m.get("content"), lon_m.get("content"))):
        return r
    for s in soup.find_all("script", attrs={"type": re.compile("ld\\+json", re.I)}):
        try:
            data = json.loads(s.get_text() or "")
        except (json.JSONDecodeError, TypeError):
            continue
        if (r := _jsonld_geo(data)):
            return r
    # Enlaces e iframes de mapas (en el HTML crudo, incluye href, src y scripts)
    for pat in _MAP_PATTERNS:
        for m in pat.finditer(html):
            if (r := _pair(m.group(1), m.group(2))):
                return r
    for m in _EMBED_2D3D.finditer(html):  # embed de Google: !2d = lon, !3d = lat
        if (r := _pair(m.group(2), m.group(1))):
            return r
    for m in _OSM_BBOX.finditer(html):  # bbox = minlon,minlat,maxlon,maxlat → centro
        x1, y1, x2, y2 = map(float, m.groups())
        if (r := _pair((y1 + y2) / 2, (x1 + x2) / 2)):
            return r
    return None


def extract_place_name(html: str) -> str | None:
    """Nombre del lugar para geocodificar: og:title, <title> o <h1>, sin coletillas tipo «| Webcam»."""
    soup = BeautifulSoup(html, "html.parser")
    for cand in (soup.find("meta", attrs={"property": "og:title"}), soup.title, soup.find("h1")):
        text = cand.get("content") if cand is not None and cand.name == "meta" else \
            (cand.get_text(" ", strip=True) if cand is not None else None)
        if text:
            text = re.sub(r"\s+", " ", TITLE_NOISE.sub("", text)).strip(" -|·")
            text = re.sub(r"^(webcam|c[aá]mara( web)?|live cam)\s+(de|en|del)?\s*", "", text, flags=re.I)
            if 3 <= len(text) <= 120:
                return text
    return None


@dataclass
class Media:
    url: str
    media_type: str            # image | hls | iframe
    stream_format: str | None = None   # mjpeg, youtube…
    title: str | None = None
    updates: str | None = None         # «sí» | «sin comprobar» (imágenes) — lo decide check_media


def extract_media(html: str, base_url: str) -> list[Media]:
    """Candidatos multimedia en el HTML: snapshots (.jpg/.png), MJPEG, HLS (.m3u8) e iframes en directo."""
    soup = BeautifulSoup(html, "html.parser")
    found: dict[str, Media] = {}

    def add(raw: str | None, kind: str, fmt: str | None = None, title: str | None = None):
        if not raw or raw.startswith("data:"):
            return
        url = urljoin(base_url, raw.strip())
        if not url.startswith(("http://", "https://")) or is_blocked(url):
            return
        found.setdefault(normalize_url(url), Media(url, kind, fmt, title))

    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src") or img.get("data-lazy-src")
        if not src:
            continue
        hint_text = " ".join(filter(None, [src, img.get("alt"), img.get("id"), " ".join(img.get("class", []))]))
        if MJPEG_HINT.search(src):
            add(src, "image", "mjpeg", img.get("alt"))
        elif re.search(r"\.(jpe?g|png)(\?|$)", src, re.I) and SNAPSHOT_HINT.search(hint_text) \
                and not NOT_SNAPSHOT.search(src):
            add(src, "image", None, img.get("alt"))
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if re.search(r"\.(jpe?g|png)(\?|$)", href, re.I) and SNAPSHOT_HINT.search(href) \
                and not NOT_SNAPSHOT.search(href):
            add(href, "image", None, a.get_text(" ", strip=True) or None)
        elif re.search(r"\.m3u8(\?|$)", href, re.I):
            add(href, "hls")
    for tag in soup.find_all(["video", "source"]):
        src = tag.get("src") or tag.get("data-src")
        if src and re.search(r"\.m3u8(\?|$)", src, re.I):
            add(src, "hls")
    for m in re.finditer(r"""["'](https?://[^"'\s]+?\.m3u8[^"'\s]*)["']""", html):  # m3u8 en scripts
        add(m.group(1), "hls")
    for fr in soup.find_all("iframe"):
        src = fr.get("src") or fr.get("data-src")
        if not src:
            continue
        if IFRAME_HOSTS.search(src):
            add(src, "iframe", "youtube" if "youtu" in src else None, fr.get("title"))
        elif IFRAME_HINT.search(src) or IFRAME_HINT.search(fr.get("title") or ""):
            add(src, "iframe", None, fr.get("title"))
    return list(found.values())


def candidate_id(media_url: str) -> str:
    return "cand:" + hashlib.sha1(normalize_url(media_url).encode()).hexdigest()[:12]


OFFICIAL_HOST = re.compile(
    r"(\.gob\.es$|\.gov(\.|$)|ayuntamiento|\bayto|aytes?\b|concello|ajuntament|udala|diputaci|cabildo|"
    r"consell|(^|\.)(gencat\.cat|xunta\.gal|euskadi\.eus|gipuzkoa\.eus|bizkaia\.eus|araba\.eus|navarra\.es|"
    r"juntadeandalucia\.es|jcyl\.es|carm\.es|gva\.es|madrid\.es|dgt\.es|aemet\.es|meteogalicia\.gal|"
    r"puertos\.es|portsdebalears\.com|caib\.es|larioja\.org|asturias\.es|cantabria\.es|aragon\.es|"
    r"castillalamancha\.es|juntaex\.es|gobiernodecanarias\.org)$)", re.I)


def owner_hint(url: str, official_domains: set[str] | frozenset = frozenset()) -> str:
    """«oficial» si el dominio es de una administración (patrones conocidos o web oficial de un
    municipio/provincia según Wikidata); si no, «privado o desconocido». Es una pista para revisar."""
    from scripts.discover_sites import _site_key

    host = domain_of(url)
    if not host:
        return "privado o desconocido"
    if OFFICIAL_HOST.search(host) or _site_key(host) in official_domains:
        return "oficial"
    return "privado o desconocido"


def build_feature(media: Media, source_url: str, lat: float, lon: float, confidence: str,
                  name: str | None, now: str | None = None, origin: str = "seed",
                  entity: str | None = None, owner: str | None = None) -> dict:
    """Feature GeoJSON para la bandeja de revisión. Lleva también `image_url`/`stream_url` para que el
    frontend la pueda pintar tal cual (ver contrato `Camera` en AGENTS.md)."""
    name = (media.title or name or domain_of(source_url)).strip()[:120]
    is_image = media.media_type == "image"
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [round(lon, 6), round(lat, 6)]},
        "properties": {
            "id": candidate_id(media.url),
            "name": name,
            "source": "candidate",
            "source_url": source_url,
            "media_url": media.url,
            "media_type": media.media_type,
            "stream_format": media.stream_format,
            "updates": media.updates,             # imagen: «sí» | «sin comprobar»
            "owner": owner or owner_hint(source_url),   # «oficial» | «privado o desconocido»
            "confidence": confidence,
            "discovered_at": now or datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "image_url": media.url if is_image else None,
            "stream_url": None if is_image else media.url,
            "origin": origin,      # seed | search | wikidata | osm
            "entity": entity,      # p. ej. «wikidata:Q15682 · Cádiz» u «osm:node/123»
            "rehost": False,       # regla 6 de AGENTS.md: sin licencia verificada no se re-aloja
            "status": "pending",   # la persona revisora lo cambia a approved / rejected
        },
    }


def _text_values(v) -> list[str]:
    """datos.gob.es devuelve textos como str o como [{"_value": …, "_lang": …}, …]."""
    if v is None:
        return []
    if isinstance(v, str):
        return [v]
    if isinstance(v, dict):
        return [str(v.get("_value") or v.get("value") or "")]
    if isinstance(v, list):
        return [t for x in v for t in _text_values(x)]
    return [str(v)]


def _format_str(fmt) -> str:
    if isinstance(fmt, dict):
        return str(fmt.get("value") or fmt.get("_value") or "")
    return str(fmt or "")


def parse_datos_gob(payload: dict) -> list[dict]:
    """Datasets relevantes de una respuesta de la API de datos.gob.es, con sus distribuciones legibles
    por máquina. Filtra el ruido de la búsqueda por título (p. ej. «cámaras de huevo»)."""
    items = (payload.get("result") or {}).get("items") or []
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        titles = _text_values(it.get("title"))
        title_es = next((t for t in titles if t), "")
        keywords = _text_values(it.get("keyword"))
        title_text = " ".join(titles)
        relevant = DATASET_RELEVANT.search(title_text) or (
            DATASET_TRAFFIC_TITLE.search(title_text) and DATASET_RELEVANT.search(" ".join(keywords)))
        if not relevant or DATASET_IRRELEVANT.search(title_text):
            continue
        dists = it.get("distribution") or []
        dists = dists if isinstance(dists, list) else [dists]
        links = []
        for d in dists:
            if not isinstance(d, dict):
                continue
            url = d.get("accessURL") or d.get("downloadURL")
            url = url if isinstance(url, str) else next(iter(_text_values(url)), "")
            fmt = _format_str(d.get("format"))
            if url and (MACHINE_FORMATS.search(fmt) or MACHINE_FORMATS.search(url.rsplit(".", 1)[-1])):
                links.append({"url": url, "format": fmt.rsplit("/", 1)[-1] or None})
        if not links:
            continue
        integrated = any(h in d["url"].lower() for d in links for h in INTEGRATED_HINTS)
        out.append({"title": title_es, "about": it.get("_about"), "publisher": it.get("publisher"),
                    "integrated": integrated, "keywords": keywords[:15], "distributions": links})
    return out


def known_urls_from_geojson(path, fetch=None, log=None) -> set[str]:
    """URLs ya conocidas (catálogo oficial o candidatos previos), normalizadas. `path` puede ser un
    fichero o una URL http(s) (p. ej. el catálogo publicado en GitHub Pages)."""
    try:
        if str(path).startswith(("http://", "https://")):
            if fetch is None:
                import httpx

                def fetch(u):
                    r = httpx.get(u, timeout=20, follow_redirects=True,
                                  headers={"User-Agent": config.USER_AGENT})
                    r.raise_for_status()
                    return r.text
            data = json.loads(fetch(str(path)))
        else:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return set()
    except Exception as e:  # noqa: BLE001 (red caída, JSON roto…): se sigue, pero se avisa
        if log:
            log(f"  aviso: no se pudo leer el catálogo {path}: {e}")
        return set()
    urls = set()
    for f in data.get("features", []):
        p = f.get("properties") or {}
        for k in ("image_url", "stream_url", "media_url"):
            if isinstance(p.get(k), str):
                urls.add(normalize_url(p[k]))
    return urls


def read_seeds(path: Path) -> list[str]:
    """URLs de páginas semilla: una por línea, `#` para comentarios; sin duplicados ni bloqueadas."""
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out: list[str] = []
    for line in lines:
        u = line.split("#", 1)[0].strip()
        if u and not should_skip_page(u) and u not in out:
            out.append(u)
    return out


def known_urls_from_db(db_path: str) -> set[str]:
    import sqlite3
    if not Path(db_path).exists():
        return set()
    try:
        con = sqlite3.connect(f"file:{Path(db_path).resolve().as_posix()}?mode=ro", uri=True)
        rows = con.execute("SELECT image_url, stream_url FROM cameras").fetchall()
        con.close()
    except sqlite3.Error:
        return set()
    return {normalize_url(u) for r in rows for u in r if u}


def image_looks_dynamic(first: bytes, second: bytes, headers: dict[str, str], now: datetime | None = None) -> bool:
    """¿Es un snapshot que se actualiza? Cambia el contenido entre dos descargas, o las cabeceras indican
    que no se cachea / se modificó hace poco (muchas cámaras refrescan cada 5–10 min, más que la espera)."""
    if hashlib.sha256(first).digest() != hashlib.sha256(second).digest():
        return True
    h = {k.lower(): v for k, v in headers.items()}
    cc = h.get("cache-control", "").lower()
    if "no-cache" in cc or "no-store" in cc or re.search(r"max-age=(\d{1,3})\b", cc):
        return True
    if h.get("last-modified"):
        try:
            age = (now or datetime.now(timezone.utc)) - parsedate_to_datetime(h["last-modified"])
            return age.total_seconds() < 3 * 3600
        except (TypeError, ValueError):
            pass
    return False


# ---------------------------------------------------------------------------
# Red: cliente educado (robots.txt + pausas)
# ---------------------------------------------------------------------------

class PoliteClient:
    def __init__(self, delay: float = REQUEST_DELAY, timeout: float = 20.0, verbose: bool = True,
                 transport=None):
        import httpx

        self.delay, self.verbose = delay, verbose
        self.http = httpx.Client(timeout=timeout, follow_redirects=False,  # se siguen a mano (SSRF)
                                 transport=transport,
                                 headers={"User-Agent": config.USER_AGENT, "Accept-Language": "es-ES,es;q=0.9"})
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self.last_reason: str | None = None
        self._last = 0.0

    def log(self, *a):
        if self.verbose:
            print(*a, file=sys.stderr)

    def _wait(self):
        dt = time.monotonic() - self._last
        if dt < self.delay:
            time.sleep(self.delay - dt)
        self._last = time.monotonic()

    def allowed(self, url: str) -> bool:
        """¿Se puede pedir? Si no, deja el motivo en `self.last_reason`."""
        self.last_reason = host_problem(url)
        if self.last_reason:
            return False
        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                self._wait()
                r = self.http.get(base + "/robots.txt", follow_redirects=False)
                if r.is_redirect:  # robots.txt redirigido: se sigue solo dentro del mismo esquema/host
                    loc = urljoin(base + "/", r.headers.get("location", ""))
                    if urlparse(loc).netloc == p.netloc and is_public_host(loc):
                        r = self.http.get(loc, follow_redirects=False)
                if r.status_code in (401, 403):
                    rp.disallow_all = True
                elif r.status_code >= 500:
                    rp = None          # servidor con problemas: mejor no tocarlo
                elif r.status_code >= 400:
                    rp.allow_all = True
                else:
                    rp.parse(r.text.splitlines())
            except Exception:  # noqa: BLE001
                rp = None
            self._robots[base] = rp
        rp = self._robots[base]
        if rp is None:
            self.last_reason = ("robots.txt inaccesible (servidor caído o sin respuesta"
                                + (f" en el puerto {p.port}" if p.port else "") + "); por prudencia no se toca")
            return False
        if not rp.can_fetch(config.USER_AGENT, url):
            self.last_reason = "robots.txt lo prohíbe"
            return False
        return True

    def get(self, url: str, max_bytes: int, stream_check: bool = False, max_redirects: int = 5,
            api: bool = False, timeout: float | None = None):
        """GET respetando robots y la pausa. Sigue redirecciones a mano validando cada salto (host
        público + robots.txt). Devuelve (status, headers, cuerpo) o None.
        `api=True`: para APIs públicas pensadas para uso automático (Wikidata, Overpass); no consulta
        robots.txt (es para rastreadores de páginas), pero sí exige host público y respeta la pausa."""
        for _ in range(max_redirects + 1):
            if api:
                self.last_reason = host_problem(url)
                ok = self.last_reason is None
            else:
                ok = self.allowed(url)
            if not ok:
                self.log(f"  descartado ({self.last_reason}): {url}")
                return None
            self._wait()
            try:
                kw = {"timeout": timeout} if timeout else {}
                with self.http.stream("GET", url, **kw) as r:
                    if r.is_redirect:
                        url = urljoin(url, r.headers.get("location", ""))
                        continue
                    return self._read(r, max_bytes, stream_check)
            except Exception as e:  # noqa: BLE001
                self.log(f"  error {url}: {e}")
                return None
        self.log(f"  demasiadas redirecciones: {url}")
        return None

    @staticmethod
    def _read(r, max_bytes: int, stream_check: bool):
        ctype = r.headers.get("content-type", "")
        buf = bytearray()
        for chunk in r.iter_bytes():
            buf += chunk
            # MJPEG: es un flujo infinito, basta con el primer trozo
            if len(buf) > max_bytes or (stream_check and "multipart/x-mixed-replace" in ctype):
                break
        return r.status_code, dict(r.headers), bytes(buf[:max_bytes])

    def close(self):
        self.http.close()


def check_media(client: PoliteClient, m: Media, wait: float, require_dynamic: bool = True) -> bool:
    """Validación técnica del candidato: responde 200, es lo que dice ser y (si es imagen) se actualiza.
    `require_dynamic=False` para URLs etiquetadas explícitamente como webcam (OSM): muchas cámaras de
    tráfico refrescan cada 5–10 min y en la espera parecen fijas; se aceptan con `updates: sin comprobar`."""
    if m.media_type == "iframe":
        return True   # no se descarga el reproductor ajeno; lo valida la persona revisora
    if m.media_type == "hls":
        res = client.get(m.url, 200_000)
        return bool(res and res[0] == 200 and res[2].lstrip().startswith(b"#EXTM3U"))
    first = client.get(m.url, MAX_IMAGE_BYTES, stream_check=True)
    if not first or first[0] != 200:
        return False
    ctype = {k.lower(): v for k, v in first[1].items()}.get("content-type", "")
    if "multipart/x-mixed-replace" in ctype:
        m.stream_format, m.updates = "mjpeg", "sí"
        return True
    if not ctype.startswith("image/") or len(first[2]) < MIN_IMAGE_BYTES:
        return False
    time.sleep(max(0.0, wait - client.delay))
    second = client.get(m.url, MAX_IMAGE_BYTES)
    if not second or second[0] != 200:
        return False
    if image_looks_dynamic(first[2], second[2], first[1]):
        m.updates = "sí"
        return True
    if not require_dynamic:
        m.updates = "sin comprobar"
        return True
    client.log(f"  descartada: la imagen no cambia y nada indica que se actualice: {m.url}")
    return False


# ---------------------------------------------------------------------------
# Fuentes de descubrimiento
# ---------------------------------------------------------------------------

def search_web(queries: list[str], per_query: int, log=print) -> list[str]:
    try:
        from ddgs import DDGS
    except ImportError:  # nombre antiguo del paquete
        from duckduckgo_search import DDGS  # type: ignore
    urls: list[str] = []
    with DDGS() as ddg:
        for q in queries:
            try:
                kw = {"region": "es-es", "max_results": per_query, "safesearch": "moderate"}
                try:
                    results = ddg.text(q, backend="duckduckgo", **kw)
                except TypeError:  # duckduckgo_search antiguo no tiene `backend`
                    results = ddg.text(q, **kw)
            except Exception as e:  # noqa: BLE001
                log(f"  búsqueda fallida «{q}»: {e}")
                results = []
            for r in results or []:
                u = r.get("href") or r.get("url")
                if u and not should_skip_page(u) and u not in urls:
                    urls.append(u)
            time.sleep(REQUEST_DELAY)
    return urls


def discover_datasets(client: PoliteClient, max_pages: int = 3) -> list[dict]:
    seen, out = set(), []
    for kind, term in DATOS_GOB_QUERIES:
        url = f"{DATOS_GOB_API}/{kind}/{quote(term)}.json?_pageSize=50"
        for _ in range(max_pages):
            res = client.get(url, 5_000_000)
            if not res or res[0] != 200:
                break
            try:
                payload = json.loads(res[2])
            except json.JSONDecodeError:
                break
            for d in parse_datos_gob(payload):
                if d["about"] not in seen:
                    seen.add(d["about"])
                    out.append(d)
            nxt = (payload.get("result") or {}).get("next")
            if not nxt:
                break
            url = nxt.replace("http://", "https://", 1)
    return out


@dataclass
class Geocoder:
    enabled: bool = True
    _geocode: object = field(default=None, init=False)

    def __call__(self, place: str) -> tuple[float, float] | None:
        if not self.enabled or not place:
            return None
        if self._geocode is None:
            from geopy.extra.rate_limiter import RateLimiter
            from geopy.geocoders import Nominatim

            geo = Nominatim(user_agent=config.USER_AGENT, timeout=15)
            # Política de Nominatim: máx. 1 petición/segundo
            self._geocode = RateLimiter(geo.geocode, min_delay_seconds=1.0, max_retries=1,
                                        swallow_exceptions=True)
        loc = self._geocode(place, country_codes="es", exactly_one=True)
        return _pair(loc.latitude, loc.longitude) if loc else None


# ---------------------------------------------------------------------------
# Orquestación
# ---------------------------------------------------------------------------

def fetch_html(client: PoliteClient, url: str) -> str | None:
    res = client.get(url, MAX_PAGE_BYTES)
    if not res or res[0] != 200:
        return None
    ctype = {k.lower(): v for k, v in res[1].items()}.get("content-type", "")
    return res[2].decode("utf-8", errors="replace") if "html" in ctype else None


def inspect_html(client: PoliteClient, url: str, html: str, known: set[str], geocode: Geocoder, wait: float,
                 fallback: tuple[float, float] | None = None, force: tuple[float, float] | None = None,
                 origin: str = "seed", entity: str | None = None, name: str | None = None,
                 owner: str | None = None) -> list[dict]:
    """Busca cámaras en un HTML ya descargado. Coordenadas, por orden:
    `force` (posición exacta conocida, p. ej. OSM) → la página → `fallback` (p. ej. el municipio en
    Wikidata) → geocodificar el título con Nominatim."""
    media = [m for m in extract_media(html, url) if normalize_url(m.url) not in known]
    if not media:
        return []
    place = extract_place_name(html) or name
    if force:
        coords, confidence = force, "high"
    else:
        coords, confidence = extract_coords(html), "high"
        if not coords and fallback:
            coords, confidence = fallback, "medium"
        if not coords:
            coords, confidence = geocode(place) if place else None, "medium"
    if not coords:
        client.log(f"  sin coordenadas: {url}")
        return []
    feats = []
    for m in media[:5]:   # tope por página: evita galerías enteras
        if check_media(client, m, wait):
            feats.append(build_feature(m, url, coords[0], coords[1], confidence, place or name,
                                       origin=origin, entity=entity, owner=owner))
            known.add(normalize_url(m.url))
            client.log(f"  ✓ {m.media_type}: {m.url}")
    return feats


def inspect_page(client: PoliteClient, url: str, known: set[str], geocode: Geocoder, wait: float,
                 **kw) -> list[dict]:
    html = fetch_html(client, url)
    return inspect_html(client, url, html, known, geocode, wait, **kw) if html else []


def load_previous(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("type") == "FeatureCollection" and isinstance(data.get("features"), list):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"type": "FeatureCollection", "features": []}


def main(argv: list[str] | None = None) -> int:
    from datetime import timedelta

    from scripts import discover_sites as dsites

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sites", type=int, default=300,
                    help="webs oficiales (Wikidata) a rastrear en esta ejecución (0 = ninguna). Por defecto 300")
    ap.add_argument("--limit", type=int, default=0, help="máximo de páginas semilla/búsqueda a inspeccionar")
    ap.add_argument("--dry-run", action="store_true", help="no escribe ficheros ni estado; muestra el resultado")
    ap.add_argument("--full", action="store_true",
                    help="ignora los plazos (datos.gob.es, OSM y semillas cada 7 días; lista de webs cada 30)")
    ap.add_argument("--refresh-sites", action="store_true", help="vuelve a pedir la lista de webs a Wikidata")
    ap.add_argument("--output", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--datasets-output", type=Path, default=DEFAULT_DATASETS_OUT)
    ap.add_argument("--state", type=Path, default=DEFAULT_STATE, help="fichero de estado del rastreo")
    ap.add_argument("--catalog", action="append", default=None,
                    help="GeoJSON del catálogo oficial (fichero o URL) para no duplicar; repetible. "
                         "Por defecto: frontend/data/cameras.geojson y el publicado en GitHub Pages")
    ap.add_argument("--urls", type=Path, default=DEFAULT_SEEDS,
                    help="fichero de páginas semilla, una URL por línea (por defecto scripts/seed_urls.txt)")
    ap.add_argument("--search", action="store_true",
                    help="añade búsqueda web con ddgs (suele estar bloqueada desde VPS/centros de datos)")
    ap.add_argument("--per-query", type=int, default=15, help="resultados por consulta de búsqueda")
    ap.add_argument("--wait", type=float, default=DYNAMIC_WAIT, help="segundos entre las 2 descargas de cada imagen")
    ap.add_argument("--skip-search", action="store_true", help=argparse.SUPPRESS)  # compatibilidad
    ap.add_argument("--skip-datos", action="store_true", help="no consulta datos.gob.es")
    ap.add_argument("--skip-osm", action="store_true", help="no consulta OpenStreetMap")
    ap.add_argument("--skip-wikidata", action="store_true", help="no rastrea webs oficiales de Wikidata")
    ap.add_argument("--no-geocode", action="store_true", help="no usa Nominatim")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    WEEK, MONTH = timedelta(days=7), timedelta(days=30)
    client = PoliteClient(verbose=not a.quiet)
    log = client.log
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    previous = load_previous(a.output)
    state = dsites.load_json(a.state, {})
    visited: dict[str, str] = state.setdefault("visited", {})
    known = known_urls_from_geojson(a.output) | known_urls_from_db(config.DB_PATH)
    for cat in a.catalog or DEFAULT_CATALOGS:
        known |= known_urls_from_geojson(cat, log=log)
    log(f"URLs ya conocidas: {len(known)}")

    new_feats: list[dict] = []
    stats: dict[str, int] = {}
    geocode = Geocoder(enabled=not a.no_geocode)

    def checkpoint(final: bool = False):
        """Guarda bandeja y estado (también a mitad: si `timeout` corta el proceso, no se pierde nada)."""
        if a.dry_run:
            return
        merged = {"type": "FeatureCollection", "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "features": previous["features"] + new_feats}
        dsites.save_json(a.output, merged)
        dsites.save_json(a.state, state)
        if final:
            log(f"Guardado: {a.output} ({len(merged['features'])} en la bandeja) y {a.state}")

    def add(origin: str, feats: list[dict]):
        new_feats.extend(feats)
        stats[origin] = stats.get(origin, 0) + len(feats)

    # 1) datos.gob.es (cada 7 días)
    datasets: list[dict] | None = None
    if not a.skip_datos and (a.full or dsites.is_due(state.get("last_datasets"), WEEK)):
        log("datos.gob.es…")
        datasets = sorted(discover_datasets(client), key=lambda d: d["integrated"])  # nuevos primero
        n_int = sum(d["integrated"] for d in datasets)
        log(f"  {len(datasets)} datasets relevantes: {len(datasets) - n_int} nuevos, {n_int} ya integrados")
        state["last_datasets"] = started
    elif not a.skip_datos:
        log("datos.gob.es: revisado hace menos de 7 días, se salta (usa --full para forzar)")

    # 2) Lista de webs oficiales de Wikidata (cada 30 días); también sirve para saber qué dominios son oficiales
    sites: list = []
    if not a.skip_wikidata:
        sites_path = a.state.with_name("sites_cache.json")
        cache = dsites.load_json(sites_path, {})
        if a.refresh_sites or a.full or dsites.is_due(cache.get("fetched_at"), MONTH):
            log("Wikidata: lista de webs oficiales…")
            fetched: dict[str, list] = {}
            failed: list[str] = []
            for cat in dsites.WIKIDATA_CATEGORIES:
                res = client.get(dsites.wikidata_url(cat), 50_000_000, api=True, timeout=120)  # SPARQL: hasta 60 s
                try:
                    if not res or res[0] != 200:
                        raise ValueError(res[0] if res else "sin respuesta")
                    fetched[cat] = dsites.parse_wikidata(json.loads(res[2]), cat)
                    log(f"  {cat}: {len(fetched[cat])} webs")
                except (ValueError, json.JSONDecodeError) as e:
                    failed.append(cat)
                    log(f"  {cat}: fallo ({e}); se conserva la lista anterior y se reintentará")
            if fetched:
                cache = dsites.merge_sites_cache(cache, fetched, failed)
                if not a.dry_run:
                    dsites.save_json(sites_path, cache)
        sites = dsites.sites_from_cache(cache)
    official_domains = {dsites._site_key(domain_of(s_.url)) for s_ in sites
                        if s_.category in ("municipio", "provincia_ccaa") and domain_of(s_.url)}

    # 3) OpenStreetMap (cada 7 días)
    if not a.skip_osm and (a.full or dsites.is_due(state.get("last_osm"), WEEK)):
        log("OpenStreetMap (Overpass)…")
        res = client.get(dsites.OVERPASS_API + "?" + urlencode({"data": dsites.OVERPASS_QUERY}), 50_000_000,
                         api=True, timeout=200)   # la consulta declara [timeout:180]
        cams, osm_ok = [], False
        if res and res[0] == 200:
            try:
                cams, osm_ok = dsites.parse_overpass(json.loads(res[2])), True
            except json.JSONDecodeError:
                log("  respuesta de Overpass no válida (saturado o cortado); se reintentará")
        else:
            log(f"  Overpass no responde ({res[0] if res else 'sin respuesta'})")
        cams = [c for c in cams if normalize_url(c.url) not in known]
        log(f"  {len(cams)} webcams etiquetadas en OSM que no conocemos")
        for i, c in enumerate(cams, 1):
            log(f"[osm {i}/{len(cams)}] {c.url}")
            entity, kind = f"osm:{c.osm_id}" + (f" · {c.name}" if c.name else ""), dsites.looks_like_media_url(c.url)
            owner = owner_hint(c.url, official_domains)
            if kind:
                media_url = dsites.player_url(c.url)
                fmt = "mjpeg" if kind == "image" and MJPEG_HINT.search(media_url) else None
                m = Media(media_url, kind, fmt, c.name or None)
                # Etiquetada como webcam por una persona: no se exige que la imagen cambie en la espera
                if check_media(client, m, a.wait, require_dynamic=False):
                    add("osm", [build_feature(m, c.url, c.lat, c.lon, "high", c.name, origin="osm",
                                              entity=entity, owner=owner)])
                    known.add(normalize_url(c.url))
                    log(f"  ✓ {kind}" + (f" (actualización {m.updates})" if m.updates else "") + f": {media_url}")
            else:
                add("osm", inspect_page(client, c.url, known, geocode, a.wait, force=(c.lat, c.lon),
                                        origin="osm", entity=entity, name=c.name or None, owner=owner))
            if i % 20 == 0:
                checkpoint()
        if osm_ok:   # solo si se leyó bien; si no, se reintenta en la siguiente ejecución
            state["last_osm"] = started
        checkpoint()

    # 4) Páginas semilla y búsqueda web opcional (cada semilla, como mucho cada 7 días)
    pages = [u for u in read_seeds(a.urls)
             if a.full or dsites.is_due(visited.get(normalize_url(u)), WEEK)]
    log(f"Páginas semilla pendientes: {len(pages)} ({a.urls})")
    if a.search and not a.skip_search:
        log("Búsqueda web…")
        found = search_web(SEARCH_QUERIES, a.per_query, log=log)
        if not found:
            log("  0 resultados: probablemente el buscador bloquea esta IP.")
        pages += [u for u in found if u not in pages]
    if a.limit:
        pages = pages[: a.limit]
    for i, url in enumerate(pages, 1):
        log(f"[semilla {i}/{len(pages)}] {url}")
        add("seed", inspect_page(client, url, known, geocode, a.wait))
        visited[normalize_url(url)] = started

    # 5) Webs oficiales de Wikidata, por tandas
    if not a.skip_wikidata and a.sites > 0:
        todo = dsites.pick_sites(sites, visited, a.sites)
        n_seen = sum(1 for s_ in sites if normalize_url(s_.url) in visited)
        log(f"Webs oficiales: {len(sites)} en total, {n_seen} ya visitadas alguna vez; hoy {len(todo)}")
        for i, site in enumerate(todo, 1):
            log(f"[web {i}/{len(todo)}] {site.category} · {site.name} · {site.url}")
            owner = ("oficial" if site.category in ("municipio", "provincia_ccaa")
                     else owner_hint(site.url, official_domains))
            kw = dict(fallback=site.coords, origin="wikidata", entity=f"wikidata:{site.entity} · {site.name}",
                      name=site.name, owner=owner)
            html = fetch_html(client, site.url)
            if html:
                add("wikidata", inspect_html(client, site.url, html, known, geocode, a.wait, **kw))
                for link in dsites.find_webcam_links(html, site.url):
                    log(f"    → {link}")
                    add("wikidata", inspect_page(client, link, known, geocode, a.wait, **kw))
            visited[normalize_url(site.url)] = started
            if i % 20 == 0:
                checkpoint()
    client.close()

    summary = (f"{len(new_feats)} cámaras nuevas " + (f"({', '.join(f'{k}: {v}' for k, v in stats.items())})" if stats else "")
               + (f", {len(datasets)} datasets" if datasets is not None else ""))
    if a.dry_run:
        print(json.dumps({"new_features": new_feats, "datasets": datasets or []}, ensure_ascii=False, indent=1))
        log(f"[dry-run] {summary}; no se ha escrito nada")
        return 0
    state["last_run"] = started
    checkpoint(final=True)
    if datasets is not None:
        dsites.save_json(a.datasets_output, {"generated_at": started, "datasets": datasets})
    log(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
