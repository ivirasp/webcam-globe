"""Tests de los importadores T21 (Málaga, Vitoria-Gasteiz, Madrid Calle 30). Sin red."""
import json
from pathlib import Path

from importers import m30, malaga, vitoria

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


def test_vitoria_parse():
    cams = vitoria.parse(json.loads((FIX / "vitoria_sample.geojson").read_text(encoding="utf-8")))
    assert [c.id for c in cams] == ["vitoria:CM06_ROI_4", "vitoria:CM04_ROI_3", cams[2].id]
    c = cams[0]
    assert c.name == "Aguirrelanda-Portal de Arriaga" and "#" not in c.name  # solo castellano
    assert (c.lat, c.lon) == (42.8616, -2.67493) and c.is_valid()
    assert c.image_url == "https://www.vitoria-gasteiz.org/c11-01w/cameras?action=get&id=CM06_ROI_4"
    assert vitoria.parse({"features": [{"id": "x", "geometry": None}, 3]}) == []


def test_m30_parse():
    cams = m30.parse((FIX / "m30_sample.xml").read_bytes())
    assert [c.id for c in cams][:2] == ["m30:09NC39TV01", "m30:15RR64TV01"] and len(cams) == 4
    assert cams[0].image_url == "https://www.mc30.es/xml-data/imagenes_camaras/09NC39TV01.jpg"
    assert cams[2].image_url.endswith("M30-PK00%2B000C(MANOTERAS).jpg")  # «+» codificado
    assert all(c.is_valid() and c.rehost for c in cams)
    assert m30.parse(b"<Camaras><Camara><Nombre>x</Nombre></Camara></Camaras>") == []


def test_m30_xml_roto_y_url_alternativa():
    assert m30.parse(b"<Camaras><Camara>") == []
    assert m30.parse(b"<html>error") == []
    xml = (b"<Camaras><Camara><Posicion><Latitud>40.4</Latitud><Longitud>-3.7</Longitud></Posicion>"
           b"<Nombre>X1</Nombre><URL>www.mc30.es/a/b+c.jpg</URL></Camara></Camaras>")
    assert m30.parse(xml)[0].image_url == "https://www.mc30.es/a/b%2Bc.jpg"


def test_malaga_http_mayusculas():
    d = {"features": [{"properties": {"ID": 1, "URLIMAGEN": "HTTP://x.es/a.jpg"},
                       "geometry": {"coordinates": [-4.5, 36.7]}}]}
    assert malaga.parse(d)[0].image_url == "https://x.es/a.jpg"


def test_vitoria_id_en_propiedades():
    d = {"features": [{"properties": {"id": "A1"}, "geometry": {"coordinates": [-2.67, 42.86]}},
                      {"properties": {"ID": "B2"}, "geometry": {"coordinates": [-2.68, 42.85]}}]}
    assert [c.id for c in vitoria.parse(d)] == ["vitoria:A1", "vitoria:B2"]


def test_t21_registro():
    from importers import run
    from scripts import build_catalogue
    for k in ("malaga", "vitoria", "m30"):
        assert k in run.SOURCES and k in build_catalogue.SOURCES
