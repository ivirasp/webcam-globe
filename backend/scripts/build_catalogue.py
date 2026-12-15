"""Genera el catálogo estático para GitHub Pages (sin servidor).

Uso: python -m scripts.build_catalogue [salida.geojson]
  (por defecto frontend/data/cameras.geojson; junto a él escribe sources.json)

Si una fuente falla (o devuelve 0 cámaras), avisa y reutiliza sus cámaras del catálogo publicado
anterior (CATALOG_URL), marcándola en `stale_sources`. Solo devuelve error si no hay ninguna cámara.
"""
import importlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app import config

# Para añadir una fuente: nueva entrada con su módulo (debe tener `fetch()`) y sus metadatos.
SOURCES: dict[str, dict] = {
    "dgt": {
        "module": "importers.dgt",
        "name": "DGT (Dirección General de Tráfico)",
        "attribution": "Cámaras: © Dirección General de Tráfico (DGT), CC BY",
        "license": "CC BY",
        "url": "https://nap.dgt.es/",
    },
    "vigo": {
        "module": "importers.vigo",
        "name": "Concello de Vigo (tráfico)",
        "attribution": "Cámaras: © Concello de Vigo, datos abiertos (ODC-BY)",
        "license": "ODC-BY",
        "url": "https://datos-ckan.vigo.org/dataset/t-camaras",
    },
    "meteogalicia": {
        "module": "importers.meteogalicia",
        "name": "MeteoGalicia (Xunta de Galicia)",
        "attribution": "Cámaras: © MeteoGalicia, Xunta de Galicia",
        "license": "Aviso legal Xunta de Galicia (reutilización citando la fuente)",
        "url": "https://www.meteogalicia.gal/",
    },
    "euskadi": {
        "module": "importers.euskadi",
        "name": "Tráfico Euskadi (Open Data Euskadi)",
        "attribution": "Cámaras: © Gobierno Vasco / Open Data Euskadi (CC BY 4.0)",
        "license": "CC BY 4.0",
        "url": "https://opendata.euskadi.eus/",
    },
    "catalunya": {
        "module": "importers.catalunya",
        "name": "Servei Català de Trànsit",
        "attribution": "Cámaras: © Servei Català de Trànsit, Generalitat de Catalunya (Llicència oberta d'ús d'informació)",
        "license": "Llicència oberta d'ús d'informació – Catalunya",
        "url": "https://transit.gencat.cat/",
    },
    "madrid": {
        "module": "importers.madrid",
        "name": "Ayuntamiento de Madrid (Informo)",
        "attribution": "Cámaras: © Ayuntamiento de Madrid, datos abiertos (CC BY 4.0)",
        "license": "CC BY 4.0",
        "url": "https://informo.madrid.es/",
    },
    "malaga": {
        "module": "importers.malaga",
        "name": "Ayuntamiento de Málaga (tráfico)",
        "attribution": "Cámaras: © Ayuntamiento de Málaga, datos abiertos (CC BY 4.0)",
        "license": "CC BY 4.0",
        "url": "https://datosabiertos.malaga.eu/dataset/camaras-de-trafico",
    },
    "vitoria": {
        "module": "importers.vitoria",
        "name": "Ayuntamiento de Vitoria-Gasteiz (tráfico)",
        "attribution": "Cámaras: © Ayuntamiento de Vitoria-Gasteiz, datos abiertos (CC BY 4.0)",
        "license": "CC BY 4.0",
        "url": "https://www.vitoria-gasteiz.org/",
    },
    "m30": {
        "module": "importers.m30",
        "name": "Madrid Calle 30 (M-30)",
        "attribution": "Cámaras: © Madrid Calle 30 / Ayuntamiento de Madrid, datos abiertos (CC BY 4.0)",
        "license": "CC BY 4.0",
        "url": "https://www.mc30.es/",
    },
    "crtvg": {
        "module": "importers.crtvg",
        "name": "CRTVG · G24 (solo enlace)",
        "attribution": "Cámaras: © CRTVG · G24 (solo enlace al visor oficial)",
        "license": "Todos los derechos reservados — solo enlace",
        "url": "https://camarasweb.g24.gal/",
    },
}

CATALOG_URL = os.getenv("CATALOG_URL", "https://ivirasp.github.io/webcam-globe/data/cameras.geojson")

DEFAULT_OUT = Path(__file__).resolve().parents[2] / "frontend" / "data" / "cameras.geojson"


def _feature(cam) -> dict:
    props = {"id": cam.id, "name": cam.name, "source": cam.source,
             "image_url": cam.image_url, "stream_url": cam.stream_url}
    for key in ("province", "city"):
        if cam.extra.get(key):
            props[key] = cam.extra[key]
    return {"type": "Feature",
            "geometry": {"type": "Point", "coordinates": [round(cam.lon, 5), round(cam.lat, 5)]},
            "properties": props}


def load_previous(url: str = CATALOG_URL) -> dict | None:
    """Lee el catálogo publicado anterior (URL o ruta a fichero local); None si no se puede leer."""
    try:
        if not url.startswith(("http://", "https://")) and Path(url).is_file():
            fc = json.loads(Path(url).read_text(encoding="utf-8"))
        else:
            r = httpx.get(url, timeout=30, headers={"User-Agent": config.USER_AGENT}, follow_redirects=True)
            r.raise_for_status()
            fc = r.json()
        return fc if isinstance(fc.get("features"), list) else None
    except Exception as e:
        print(f"AVISO: no se pudo leer el catálogo anterior ({e}); sin respaldo", file=sys.stderr)
        return None


def build(out: Path, sources: dict[str, dict] | None = None, previous=None) -> int:
    """`previous`: catálogo anterior (dict) o función sin argumentos que lo devuelve (se llama de forma
    perezosa, solo si alguna fuente falla o devuelve 0 cámaras); None = sin respaldo."""
    sources = SOURCES if sources is None else sources
    loaded = not callable(previous)
    features, used, stale = [], {}, {}
    for key, meta in sources.items():
        cams, error = [], None
        try:
            cams = [c for c in importlib.import_module(meta["module"]).fetch() if c.is_valid()]
        except Exception as e:  # una fuente caída no debe tumbar las demás
            error = e
        if cams:
            print(f"[{key}] {len(cams)} cámaras")
            features.extend(_feature(c) for c in cams)
        else:
            if not loaded:
                previous, loaded = previous(), True
            old = [f for f in (previous or {}).get("features", [])
                   if (f.get("properties") or {}).get("source") == key]
            motivo = error if error else "0 cámaras"
            if old:
                when = previous.get("generated_at") or "desconocido"
                print(f"AVISO: '{key}' ha fallado ({motivo}); se conservan {len(old)} cámaras "
                      f"del catálogo anterior ({when})", file=sys.stderr)
                features.extend(old)
                stale[key] = when
            else:
                print(f"AVISO: la fuente '{key}' ha fallado ({motivo}) y no hay catálogo anterior; se omite",
                      file=sys.stderr)
                continue
        used[key] = {k: meta[k] for k in ("name", "attribution", "license", "url")}
    if not features:
        print("ERROR: ninguna cámara obtenida; no se escribe el catálogo", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    fc = {"type": "FeatureCollection",
          "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
          "stale_sources": stale,
          "features": features}
    out.write_text(json.dumps(fc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out.parent / "sources.json").write_text(
        json.dumps(used, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Escrito {out} ({out.stat().st_size / 1024:.0f} KB, {len(features)} cámaras)")
    return 0


def main(argv: list[str]) -> int:
    return build(Path(argv[0]) if argv else DEFAULT_OUT, previous=load_previous)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
