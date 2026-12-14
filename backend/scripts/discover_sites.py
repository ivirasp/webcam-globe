"""Descubrimiento SIN buscadores (los buscadores bloquean las IPs de servidores):

  Vía A — Wikidata: webs oficiales (P856) y coordenadas (P625) de municipios, provincias y comunidades,
          estaciones de esquí, puertos y playas de España. Se rastrean por tandas: portada → enlaces del
          tipo «webcam», «cámara en directo»… → páginas de cámaras.
  Vía B — OpenStreetMap (Overpass): objetos en España con `contact:webcam` / `webcam` (URL de la cámara),
          ya con su posición exacta.

Lo usa `discover_sources.py`; aquí solo hay piezas sin estado global, fáciles de probar sin red.
Datos: Wikidata es CC0; OpenStreetMap es ODbL («© colaboradores de OpenStreetMap»). La licencia de cada
IMAGEN es la de su web de origen y se revisa a mano antes de publicar nada.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode, urljoin

from bs4 import BeautifulSoup

WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"
OVERPASS_API = "https://overpass-api.de/api/interpreter"

# Categorías de Wikidata. Orden = prioridad de rastreo (las que más webcams suelen tener, primero).
# QIDs: Q130003 estación de esquí, Q40080 playa, Q44782 puerto, Q2074737 municipio de España, Q29 España.
# Provincias y comunidades: por su código ISO 3166-2 (P300) «ES-…», más robusto que su clase.
WIKIDATA_CATEGORIES: dict[str, str] = {
    "estacion_esqui": "?item wdt:P31/wdt:P279* wd:Q130003 ; wdt:P17 wd:Q29 .",
    "playa": "?item wdt:P31/wdt:P279* wd:Q40080 ; wdt:P17 wd:Q29 .",
    "puerto": "?item wdt:P31/wdt:P279* wd:Q44782 ; wdt:P17 wd:Q29 .",
    "provincia_ccaa": '?item wdt:P300 ?iso . FILTER(STRSTARTS(?iso, "ES-"))',
    "municipio": "?item wdt:P31 wd:Q2074737 .",
}
CATEGORY_PRIORITY = {c: i for i, c in enumerate(WIKIDATA_CATEGORIES)}

OVERPASS_QUERY = """[out:json][timeout:180];
area["ISO3166-1"="ES"][admin_level=2]->.es;
nwr(area.es)["contact:webcam"];
out center tags;
nwr(area.es)["webcam"~"^https?://"];
out center tags;"""

# Enlaces de una web oficial que probablemente llevan a una cámara (texto del enlace, title o URL).
WEBCAM_LINK = re.compile(
    r"(web[\s_-]?cam|c[aá]maras?[\s_-]*(web|en[\s_-]directo|online|en[\s_-]vivo|de[\s_-]la[\s_-]playa)|"
    r"c[aà]meres?[\s_-]*(web|en[\s_-]directe)|kamera|en[\s_-]directo|en[\s_-]directe|zuzenean|"
    r"live[\s_-]?cam|cam[\s_-]?live|\bcams?\b|streaming)", re.I)
NOT_WEBCAM_LINK = re.compile(r"(c[aá]mara[\s_-]de[\s_-]comercio|cambra|pleno|plenos|youtube\.com/@|"
                             r"facebook|instagram|twitter|tiktok|\.pdf(\?|$)|mailto:|tel:)", re.I)
MAX_LINKS_PER_SITE = 3


@dataclass
class Site:
    url: str
    name: str
    entity: str             # QID de Wikidata, p. ej. «Q15682»
    category: str
    lat: float | None = None
    lon: float | None = None

    @property
    def coords(self) -> tuple[float, float] | None:
        return (self.lat, self.lon) if self.lat is not None and self.lon is not None else None


@dataclass
class OsmCam:
    url: str
    name: str
    osm_id: str             # «node/123», «way/456»…
    lat: float
    lon: float


# ---------------------------------------------------------------------------
# Wikidata
# ---------------------------------------------------------------------------

def sparql_for(category: str) -> str:
    return ("SELECT ?item ?itemLabel ?web ?coord WHERE { " + WIKIDATA_CATEGORIES[category] +
            " ?item wdt:P856 ?web . OPTIONAL { ?item wdt:P625 ?coord . } "
            'SERVICE wikibase:label { bd:serviceParam wikibase:language "es,ca,gl,eu,en". } }')


def wikidata_url(category: str) -> str:
    return WIKIDATA_SPARQL + "?" + urlencode({"query": sparql_for(category), "format": "json"})


_POINT = re.compile(r"Point\(\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s*\)")


def parse_wikidata(payload: dict, category: str) -> list[Site]:
    """Filas SPARQL → Site. Una entidad puede tener varias webs (se queda con todas, deduplicadas)."""
    from scripts.discover_sources import _pair, normalize_url, should_skip_page

    out: dict[str, Site] = {}
    for b in (payload.get("results") or {}).get("bindings") or []:
        web = ((b.get("web") or {}).get("value") or "").strip()
        item = (b.get("item") or {}).get("value") or ""
        if not web or should_skip_page(web):
            continue
        lat = lon = None
        m = _POINT.search((b.get("coord") or {}).get("value") or "")
        if m and (pair := _pair(m.group(2), m.group(1))):   # WKT: Point(lon lat)
            lat, lon = pair
        key = normalize_url(web)
        if key not in out:
            out[key] = Site(url=web, name=(b.get("itemLabel") or {}).get("value") or "",
                            entity=item.rsplit("/", 1)[-1], category=category, lat=lat, lon=lon)
        elif out[key].lat is None and lat is not None:   # otra fila de la misma web sí trae coordenadas
            out[key].lat, out[key].lon = lat, lon
    return list(out.values())


# ---------------------------------------------------------------------------
# OpenStreetMap
# ---------------------------------------------------------------------------

def parse_overpass(payload: dict) -> list[OsmCam]:
    from scripts.discover_sources import _pair, normalize_url, should_skip_page

    out: dict[str, OsmCam] = {}
    for el in payload.get("elements") or []:
        tags = el.get("tags") or {}
        url = (tags.get("contact:webcam") or tags.get("webcam") or "").strip().split(";")[0].strip()
        if not url.startswith(("http://", "https://")) or should_skip_page(url):
            continue
        c = el.get("center") or el
        pair = _pair(c.get("lat"), c.get("lon"))
        if not pair:
            continue
        name = tags.get("name") or tags.get("name:es") or tags.get("description") or ""
        key = normalize_url(url)
        if key not in out:
            out[key] = OsmCam(url=url, name=name, osm_id=f"{el.get('type')}/{el.get('id')}",
                              lat=pair[0], lon=pair[1])
    return list(out.values())


_IPCAMLIVE_PAGE = re.compile(r"^https?://(?:www\.)?ipcamlive\.com/([0-9a-f]{10,16})/?$", re.I)


def player_url(url: str) -> str:
    """Página pública de ipcamlive (`ipcamlive.com/<alias>`) → su reproductor embebible."""
    m = _IPCAMLIVE_PAGE.match(url.strip())
    return f"https://g0.ipcamlive.com/player/player.php?alias={m.group(1)}&autoplay=0" if m else url


def looks_like_media_url(url: str) -> str | None:
    """«image», «hls», «iframe» (reproductor embebible) o None (página) según la URL que dio OSM."""
    from scripts.discover_sources import IFRAME_HOSTS, MJPEG_HINT

    if IFRAME_HOSTS.search(url) and not _IPCAMLIVE_PAGE.match(url) or player_url(url) != url:
        return "iframe"
    if re.search(r"\.m3u8(\?|$)", url, re.I):
        return "hls"
    if re.search(r"\.(jpe?g|png|gif|webp)(\?|$)", url, re.I) or MJPEG_HINT.search(url):
        return "image"
    return None


# ---------------------------------------------------------------------------
# Rastreo de webs oficiales
# ---------------------------------------------------------------------------

def _site_key(host: str) -> str:
    """Dominio «registrable» aproximado: últimas 2 etiquetas (3 si es .com.es, .org.es, .gob.es…)."""
    parts = host.split(".")
    n = 3 if len(parts) >= 3 and parts[-2] in {"com", "org", "gob", "nom", "edu"} and parts[-1] == "es" else 2
    return ".".join(parts[-n:])


def same_site(a: str, b: str) -> bool:
    from scripts.discover_sources import domain_of

    return bool(domain_of(a)) and _site_key(domain_of(a)) == _site_key(domain_of(b))


def find_webcam_links(html: str, base_url: str, limit: int = MAX_LINKS_PER_SITE) -> list[str]:
    """Enlaces de la misma web (o subdominios) cuyo texto, title o URL apunta a una cámara."""
    from scripts.discover_sources import normalize_url, should_skip_page

    soup = BeautifulSoup(html, "html.parser")
    seen, out = {normalize_url(base_url)}, []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith("#") or href.lower().startswith("javascript:"):
            continue
        url = urljoin(base_url, href).split("#")[0]
        text = " ".join(filter(None, [a.get_text(" ", strip=True), a.get("title"), a.get("aria-label")]))
        hay = f"{text} {url}"
        if not WEBCAM_LINK.search(hay) or NOT_WEBCAM_LINK.search(hay):
            continue
        if not same_site(url, base_url) or should_skip_page(url):
            continue
        key = normalize_url(url)
        if key in seen:
            continue
        seen.add(key)
        out.append(url)
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------------------
# Estado persistente (por dónde va el rastreo)
# ---------------------------------------------------------------------------

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def load_json(path: Path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)   # escritura atómica: un corte a mitad no deja el estado corrupto


def is_due(last_iso: str | None, every: timedelta, now: datetime | None = None) -> bool:
    if not last_iso:
        return True
    try:
        return (now or _now()) - datetime.fromisoformat(last_iso) >= every
    except (ValueError, TypeError):   # formato raro o fecha sin zona horaria → se considera vencido
        return True


def sites_to_cache(sites: list[Site]) -> dict:
    return {"fetched_at": _iso(_now()), "sites": [asdict(s) for s in sites]}


def merge_sites_cache(old: dict, fetched: dict[str, list[Site]], failed: list[str]) -> dict:
    """Actualiza la caché por categoría: las que se descargaron bien sustituyen a las antiguas; las que
    fallaron conservan su lista anterior. `fetched_at` solo avanza si no falló ninguna, para que las
    fallidas se reintenten en la siguiente ejecución en vez de esperar 30 días."""
    keep = [s for s in sites_from_cache(old) if s.category not in fetched]
    new_sites = keep + [s for cat in fetched for s in fetched[cat]]
    cats = dict((old or {}).get("categories") or {})
    now = _iso(_now())
    cats.update({cat: now for cat in fetched})
    return {"fetched_at": now if not failed else (old or {}).get("fetched_at"),
            "categories": cats, "failed": failed, "sites": [asdict(s) for s in new_sites]}


def sites_from_cache(data: dict) -> list[Site]:
    out = []
    for d in (data or {}).get("sites") or []:
        try:
            out.append(Site(**d))
        except TypeError:
            continue
    return out


def pick_sites(sites: list[Site], visited: dict[str, str], n: int) -> list[Site]:
    """Las `n` webs a rastrear hoy: primero las nunca visitadas, luego las más antiguas; a igualdad,
    por prioridad de categoría (esquí, playas y puertos antes que municipios)."""
    from scripts.discover_sources import domain_of, normalize_url

    ordered = sorted(sites, key=lambda s: (visited.get(normalize_url(s.url), ""),
                                           CATEGORY_PRIORITY.get(s.category, 99)))
    out, hosts = [], set()
    if n <= 0:
        return out
    for s in ordered:   # un mismo dominio una sola vez por tanda (p. ej. baqueira.es y baqueira.es/ca)
        key = _site_key(domain_of(s.url))
        if key in hosts:
            continue
        hosts.add(key)
        out.append(s)
        if len(out) >= max(0, n):
            break
    return out
