"""Uso: python -m importers.run dgt [windy ...]"""
import importlib
import sys

from app import db

SOURCES = {"dgt": "importers.dgt", "windy": "importers.windy",
           "vigo": "importers.vigo", "meteogalicia": "importers.meteogalicia",
           "euskadi": "importers.euskadi", "catalunya": "importers.catalunya",
           "madrid": "importers.madrid",
           "malaga": "importers.malaga",
           "vitoria": "importers.vitoria", "m30": "importers.m30",
           "crtvg": "importers.crtvg"}


def main(argv: list[str]) -> int:
    names = argv or ["dgt"]
    conn = db.connect()
    for name in names:
        if name not in SOURCES:
            print(f"Fuente desconocida: {name}. Disponibles: {', '.join(SOURCES)}")
            return 2
        mod = importlib.import_module(SOURCES[name])
        cams = mod.fetch()
        n = db.upsert_cameras(conn, cams)
        print(f"[{name}] {len(cams)} leídas, {n} guardadas")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
