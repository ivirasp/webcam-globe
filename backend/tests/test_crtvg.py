import json
from pathlib import Path

from importers import crtvg

FIX = Path(__file__).parent / "fixtures"


def _load():
    return json.loads((FIX / "crtvg_sample.json").read_text(encoding="utf-8"))


def test_crtvg_parse():
    cams = crtvg.parse(_load())
    assert [c.id for c in cams] == ["crtvg:iumMQCbpXLndFtL58bVgee", "crtvg:YozrfwhaoLQ3RUAZwybdBc",
                                    "crtvg:RHmQpsPGzY6MEtA8yW9aJd"]  # la inactiva se salta
    c = cams[0]
    assert c.source == "crtvg" and c.is_valid() and not c.rehost
    assert c.image_url is None
    assert c.stream_url == "https://camarasweb.g24.gal/camviewer/?camera=iumMQCbpXLndFtL58bVgee"
    assert (c.name, c.lat, c.lon) == ("A Coruña", 43.372863, -8.410206)
    assert c.extra["source_url"] == "https://camarasweb.g24.gal/"
    assert "solo enlace" in c.extra["license"]


def test_crtvg_no_guarda_hls_ni_miniatura():
    data = _load()
    # aunque el origen traiga HLS, miniatura o descripción, no deben llegar a la Camera
    data["cameras"][0].update({"url": "https://x/live.m3u8", "thumbnail": "https://x/latest.png",
                               "description": "texto"})
    blob = json.dumps([c.to_dict() for c in crtvg.parse(data)])
    assert ".m3u8" not in blob and "latest.png" not in blob and "texto" not in blob


def test_crtvg_robusto():
    assert crtvg.parse({}) == [] and crtvg.parse(None) == []
    assert crtvg.parse([{"id": 1, "name": "x"}, 5, {"id": 2, "location": {"lat": "a", "lon": 1}}]) == []


def test_crtvg_registro():
    from importers import run
    from scripts import build_catalogue
    assert "crtvg" in run.SOURCES and "crtvg" in build_catalogue.SOURCES
