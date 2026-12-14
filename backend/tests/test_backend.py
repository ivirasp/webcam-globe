import asyncio
import io
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app import api, db
import json

from importers import dgt, vigo, windy
from worker import capture

FIX = Path(__file__).parent / "fixtures"


def test_bbox_basic(conn):
    ids = {r["id"] for r in db.cameras_in_bbox(conn, (-10, 35, 5, 45))}
    assert ids == {"t:mad", "t:bcn"}


def test_invalid_camera_skipped(conn):
    assert db.get_camera(conn, "t:bad") is None


def test_bbox_antimeridian(conn):
    ids = {r["id"] for r in db.cameras_in_bbox(conn, (170, -20, -170, -10))}
    assert ids == {"t:fiji", "t:samoa"}


def test_dgt_parse():
    # Fixture con 4 registros reales del feed de la DGT (formato DATEX II v3.6 real)
    cams = dgt.parse((FIX / "dgt_sample.xml").read_bytes())
    assert [c.id for c in cams] == ["dgt:176130", "dgt:176131", "dgt:167979", "dgt:167598"]
    c = cams[0]
    assert (c.lat, c.lon) == (42.2624, -3.9403)
    assert c.name == "A-62 km 25.3 → Burgos"
    assert c.extra["road"] == "A-62" and c.extra["km"] == "25.3" and c.extra["province"] == "Burgos"
    assert c.image_url.endswith("176130.jpg") and c.rehost
    assert cams[1].name == "A-62 km 31.2 → Portugal"
    # sin destino en el feed: el nombre no lleva flecha
    assert cams[2].name == "AP-6 km 52.978" and cams[2].extra["province"] == "Madrid"
    assert cams[3].image_url == dgt.IMAGE_URL.format(id="167598")


def test_dgt_parse_skips_invalid():
    xml = b"""<?xml version="1.0"?>
<d2:payload xmlns:d2="http://levelC/schema/3/d2Payload" xmlns:ns2="http://levelC/schema/3/faultAndStatus"
  xmlns:loc="http://levelC/schema/3/locationReferencing">
  <ns2:device id="1"><ns2:typeOfDevice>variableMessageSign</ns2:typeOfDevice>
    <loc:latitude>40</loc:latitude><loc:longitude>-3</loc:longitude></ns2:device>
  <ns2:device id="2"><ns2:typeOfDevice>camera</ns2:typeOfDevice>
    <loc:latitude>no-numero</loc:latitude><loc:longitude>-3</loc:longitude></ns2:device>
</d2:payload>"""
    assert dgt.parse(xml) == []


def test_vigo_parse():
    cams = vigo.parse(json.loads((FIX / "vigo_sample.geojson").read_text(encoding="utf-8")))
    assert [c.id for c in cams] == ["vigo:05", "vigo:09", "vigo:24", "vigo:616"]
    c = cams[0]
    assert (c.lat, c.lon) == (42.21836, -8.74407) and c.name == "Castelao - Grove"
    assert c.source == "vigo" and c.rehost and c.is_valid()
    assert c.image_url == "https://camaras.vigo.org/webcam/camv2.php?id=05"
    assert c.extra["license"] == "ODC-BY"


def test_vigo_parse_skips_invalid():
    assert vigo.parse({"features": [
        {"geometry": None, "properties": {"id": "1", "nombre": "x"}},
        {"geometry": {"coordinates": [-8.7, 42.2]}, "properties": {"nombre": "sin id"}},
    ]}) == []


def test_vigo_parse_robusto():
    assert vigo.parse({"features": None}) == []
    pt = {"type": "Point", "coordinates": [-8.7, 42.2]}
    cams = vigo.parse({"features": [
        None, "texto", 5,
        {"geometry": pt, "properties": {"id": 0, "nombre": "cero", "url": "http://x.org/a.jpg"}},
        {"geometry": pt, "properties": {"id": "1", "nombre": "na", "url": "N/A"}},
        {"geometry": pt, "properties": {"id": "2", "nombre": "rel", "url": "/rel/a.jpg"}},
        {"geometry": pt, "properties": {"id": "3", "nombre": "ftp", "url": "ftp://x/a.jpg"}},
    ]})
    assert [c.id for c in cams] == ["vigo:0", "vigo:1", "vigo:2", "vigo:3"]
    assert cams[0].image_url == "https://x.org/a.jpg"
    assert all(c.image_url is None for c in cams[1:])


def test_windy_parse():
    cams = windy.parse({"webcams": [
        {"webcamId": 123, "title": "Lago", "location": {"latitude": 45.5, "longitude": 10.5}},
        {"webcamId": 124, "title": "Sin loc"},
    ]})
    assert len(cams) == 1 and cams[0].rehost is False and cams[0].image_url is None


def test_api(conn):
    api.set_connection(conn)
    c = TestClient(api.app)
    assert c.get("/api/health").json()["cameras"] == 4
    fc = c.get("/api/cameras", params={"bbox": "-10,35,5,45"}).json()
    assert {f["properties"]["id"] for f in fc["features"]} == {"t:mad", "t:bcn"}
    assert c.get("/api/cameras", params={"bbox": "a,b,c"}).status_code == 400
    assert c.get("/api/cameras/t:mad").json()["geometry"]["coordinates"] == [-3.7038, 40.4168]
    assert c.get("/api/cameras/nope").status_code == 404
    assert len(c.get("/api/cameras.geojson").json()["features"]) == 4


def test_lazy_polling_and_worker(conn, tmp_path):
    api.set_connection(conn)
    c = TestClient(api.app)
    assert db.cameras_due_for_refresh(conn) == []  # sin usuarios → nada
    assert c.post("/api/heartbeat", json={"bbox": [-4, 40, -3, 41]}).status_code == 204
    due = db.cameras_due_for_refresh(conn)
    assert [r["id"] for r in due] == ["t:mad"]

    img = io.BytesIO()
    Image.new("RGB", (1280, 720), (30, 120, 200)).save(img, "JPEG")

    async def fake_fetch(client, url):
        return img.getvalue()

    store = capture.LocalStore(root=tmp_path, base_url="/thumbs")
    ok, fail = asyncio.run(capture.process(due, store, conn, fetcher=fake_fetch))
    assert (ok, fail) == (1, 0)
    thumb = Image.open(tmp_path / "t_mad.webp")
    assert thumb.size == (320, 180)
    assert db.get_camera(conn, "t:mad")["thumb_url"].startswith("/thumbs/t_mad.webp")
    assert db.cameras_due_for_refresh(conn) == []  # ya está al día


def test_heartbeat_world_ignored(conn):
    api.set_connection(conn)
    TestClient(api.app).post("/api/heartbeat", json={"bbox": [-180, -90, 180, 90]})
    assert db.active_regions(conn) == []


def test_build_catalogue(tmp_path, monkeypatch):
    import json
    from scripts import build_catalogue as bc
    monkeypatch.setattr(dgt, "fetch", lambda: dgt.parse((FIX / "dgt_sample.xml").read_bytes()))
    out = tmp_path / "cameras.geojson"
    bad = {"module": "importers.no_existe", "name": "x", "attribution": "x", "license": "x", "url": "x"}
    assert bc.build(out, {"dgt": bc.SOURCES["dgt"], "rota": bad}) == 0  # la fuente rota no tumba el resto
    fc = json.loads(out.read_text(encoding="utf-8"))
    assert fc["generated_at"] and fc["features"]
    p = fc["features"][0]["properties"]
    assert {"id", "name", "source", "image_url", "stream_url"} <= set(p)
    assert "attribution" not in p
    src = json.loads((tmp_path / "sources.json").read_text(encoding="utf-8"))
    assert set(src) == {"dgt"} and src["dgt"]["attribution"]


def test_build_catalogue_sin_camaras(tmp_path, monkeypatch):
    from scripts import build_catalogue as bc
    monkeypatch.setattr(dgt, "fetch", lambda: [])
    assert bc.build(tmp_path / "c.geojson", {"dgt": bc.SOURCES["dgt"]}) == 1
    assert not (tmp_path / "c.geojson").exists()
