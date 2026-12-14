"""Tests de los importadores T21 (Málaga, Vitoria-Gasteiz, Madrid Calle 30). Sin red."""
import json
from pathlib import Path

from importers import malaga

FIX = Path(__file__).parent / "fixtures"


def test_malaga_parse():
    cams = malaga.parse(json.loads((FIX / "malaga_sample.geojson").read_text(encoding="utf-8")))
    assert [c.id for c in cams] == ["malaga:21611", "malaga:75066", "malaga:75086"]
    c = cams[0]
    assert (c.lat, c.lon) == (36.72406291, -4.539063) and c.is_valid() and c.rehost
    assert c.image_url == "https://ctraficomovilidad.malaga.eu/recursos/movilidad/camaras_trafico/TV-87.jpg"
    assert c.extra["license"] == "CC BY 4.0"


def test_malaga_parse_robusto():
    assert malaga.parse({"features": None}) == []
    assert malaga.parse({"features": [{"properties": {"ID": 1}, "geometry": None}, 5]}) == []
