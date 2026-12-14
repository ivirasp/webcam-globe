"""Genera el catálogo estático para GitHub Pages (sin servidor).

Uso: python -m scripts.build_catalogue [salida.geojson]
  (por defecto frontend/data/cameras.geojson; junto a él escribe sources.json)

Si una fuente falla, avisa y sigue con las demás. Solo devuelve error si no hay ninguna cámara.
"""
import importlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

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
}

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


def build(out: Path, sources: dict[str, dict] | None = None) -> int:
    sources = SOURCES if sources is None else sources
    features, used = [], {}
    for key, meta in sources.items():
        try:
            cams = [c for c in importlib.import_module(meta["module"]).fetch() if c.is_valid()]
        except Exception as e:  # una fuente caída no debe tumbar las demás
            print(f"AVISO: la fuente '{key}' ha fallado: {e}", file=sys.stderr)
            continue
        print(f"[{key}] {len(cams)} cámaras")
        if cams:
            features.extend(_feature(c) for c in cams)
            used[key] = {k: meta[k] for k in ("name", "attribution", "license", "url")}
    if not features:
        print("ERROR: ninguna cámara obtenida; no se escribe el catálogo", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    fc = {"type": "FeatureCollection",
          "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
          "features": features}
    out.write_text(json.dumps(fc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out.parent / "sources.json").write_text(
        json.dumps(used, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Escrito {out} ({out.stat().st_size / 1024:.0f} KB, {len(features)} cámaras)")
    return 0


def main(argv: list[str]) -> int:
    return build(Path(argv[0]) if argv else DEFAULT_OUT)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
