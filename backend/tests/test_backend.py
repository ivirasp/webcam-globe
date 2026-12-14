import asyncio
import io
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app import api, db
import json

from importers import catalunya, dgt, euskadi, madrid, meteogalicia, vigo, windy
from importers._geo import utm_to_wgs84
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


def _prev_catalogue():
    feat = lambda i, src: {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-2.9, 43.2]},
                           "properties": {"id": f"{src}:{i}", "name": "c", "source": src,
                                          "image_url": None, "stream_url": None}}
    return {"type": "FeatureCollection", "generated_at": "2026-12-13T05:00:00+00:00",
            "features": [feat(1, "euskadi"), feat(2, "euskadi"), feat(3, "otra")]}


def _setup_t22(monkeypatch):
    from scripts import build_catalogue as bc
    monkeypatch.setattr(dgt, "fetch", lambda: dgt.parse((FIX / "dgt_sample.xml").read_bytes()))
    bad = {"module": "importers.no_existe", "name": "Eus", "attribution": "Atrib Eus",
           "license": "x", "url": "x"}
    return bc, {"dgt": bc.SOURCES["dgt"], "euskadi": bad}


def test_build_catalogue_conserva_fuente_caida(tmp_path, monkeypatch, capsys):
    import json
    bc, srcs = _setup_t22(monkeypatch)
    out = tmp_path / "c.geojson"
    assert bc.build(out, srcs, previous=_prev_catalogue) == 0  # función inyectada
    fc = json.loads(out.read_text(encoding="utf-8"))
    assert sum(f["properties"]["source"] == "euskadi" for f in fc["features"]) == 2
    assert not any(f["properties"]["source"] == "otra" for f in fc["features"])
    assert fc["stale_sources"] == {"euskadi": "2026-12-13T05:00:00+00:00"}
    src = json.loads((tmp_path / "sources.json").read_text(encoding="utf-8"))
    assert src["euskadi"]["attribution"] == "Atrib Eus" and "dgt" in src
    assert "se conservan 2 cámaras del catálogo anterior (2026-12-13T05:00:00+00:00)" in capsys.readouterr().err


def test_build_catalogue_fuente_vacia_conserva(tmp_path, monkeypatch):
    import json
    bc, srcs = _setup_t22(monkeypatch)
    from importers import euskadi
    monkeypatch.setattr(euskadi, "fetch", lambda: [])
    srcs["euskadi"]["module"] = "importers.euskadi"
    out = tmp_path / "c.geojson"
    assert bc.build(out, srcs, previous=_prev_catalogue()) == 0  # también acepta un dict
    assert "euskadi" in json.loads(out.read_text(encoding="utf-8"))["stale_sources"]


def test_build_catalogue_caida_sin_anterior_se_omite(tmp_path, monkeypatch):
    import json
    bc, srcs = _setup_t22(monkeypatch)
    prev = {"generated_at": "x", "features": []}
    out = tmp_path / "c.geojson"
    assert bc.build(out, srcs, previous=prev) == 0
    fc = json.loads(out.read_text(encoding="utf-8"))
    assert fc["stale_sources"] == {}
    assert {f["properties"]["source"] for f in fc["features"]} == {"dgt"}
    assert set(json.loads((tmp_path / "sources.json").read_text(encoding="utf-8"))) == {"dgt"}


def test_build_catalogue_sin_catalogo_anterior(tmp_path, monkeypatch):
    import json
    bc, srcs = _setup_t22(monkeypatch)
    out = tmp_path / "c.geojson"
    assert bc.build(out, srcs, previous=lambda: None) == 0  # catálogo anterior ilegible
    fc = json.loads(out.read_text(encoding="utf-8"))
    assert fc["stale_sources"] == {}
    assert {f["properties"]["source"] for f in fc["features"]} == {"dgt"}


def test_build_catalogue_previous_perezoso(tmp_path, monkeypatch):
    from scripts import build_catalogue as bc
    monkeypatch.setattr(dgt, "fetch", lambda: dgt.parse((FIX / "dgt_sample.xml").read_bytes()))
    llamadas = []
    assert bc.build(tmp_path / "c.geojson", {"dgt": bc.SOURCES["dgt"]},
                    previous=lambda: llamadas.append(1)) == 0
    assert llamadas == []  # todas las fuentes OK: no se descarga nada


def test_build_catalogue_generated_at_ausente(tmp_path, monkeypatch, capsys):
    import json
    bc, srcs = _setup_t22(monkeypatch)
    prev = _prev_catalogue()
    del prev["generated_at"]
    out = tmp_path / "c.geojson"
    assert bc.build(out, srcs, previous=prev) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["stale_sources"] == {"euskadi": "desconocido"}
    assert "(desconocido)" in capsys.readouterr().err


def test_load_previous_fichero_local(tmp_path):
    from scripts import build_catalogue as bc
    f = tmp_path / "prev.geojson"
    f.write_text(json.dumps(_prev_catalogue()), encoding="utf-8")
    assert len(bc.load_previous(str(f))["features"]) == 3


def test_load_previous_http_user_agent(monkeypatch):
    import httpx
    from app import config
    from scripts import build_catalogue as bc
    vistos = {}

    def fake_get(url, **kw):
        vistos.update(kw)
        return httpx.Response(200, json=_prev_catalogue(), request=httpx.Request("GET", url))
    monkeypatch.setattr(httpx, "get", fake_get)
    assert bc.load_previous("https://example.org/c.geojson")["features"]
    assert vistos["headers"]["User-Agent"] == config.USER_AGENT


# ---------- Fuentes oficiales (T17) ----------

def test_utm_to_wgs84():
    # Puerta del Sol (Madrid) en UTM ETRS89 30N
    lat, lon = utm_to_wgs84(440298.0, 4474257.0, zone=30)
    assert abs(lat - 40.4168) < 0.001 and abs(lon - -3.7037) < 0.001


def test_meteogalicia_parse():
    cams = meteogalicia.parse(json.loads((FIX / "meteogalicia_sample.json").read_text()))
    assert [c.id for c in cams] == ["meteogalicia:10", "meteogalicia:11"]  # la 12 no tiene imagen
    assert cams[0].name == "Praia de Samil · Vigo" and cams[0].rehost
    assert (cams[1].lat, cams[1].lon) == (43.3858, -8.4064)  # coma decimal
    assert all(c.is_valid() for c in cams)


def test_euskadi_parse_utm_y_grados():
    cams = euskadi.parse(json.loads((FIX / "euskadi_sample.json").read_text()))
    assert [c.id for c in cams] == ["euskadi:75", "euskadi:900"]  # la 76 no tiene urlImage
    utm = cams[0]
    assert 43.2 < utm.lat < 43.4 and -3.0 < utm.lon < -2.8  # N-637, Barakaldo/Erandio
    assert utm.name.startswith("N - 637 km 016+500")
    assert (cams[1].lat, cams[1].lon) == (43.3183, -1.9812)


def test_euskadi_parse_robusto():
    assert euskadi.parse({"cameras": None}) == []
    assert euskadi.parse({"cameras": [None, {"cameraId": "1", "latitude": "x", "longitude": "1",
                                             "urlImage": "https://a/b.jpg"}]}) == []


def test_catalunya_parse_gml():
    cams = catalunya.parse((FIX / "catalunya_sample.xml").read_bytes())
    assert [c.id for c in cams] == ["catalunya:nc85", "catalunya:sc5"]  # id estable desde sctidcam
    c = cams[0]
    assert (c.lat, c.lon) == (41.46672443, 2.17446844)  # gml:coordinates = lon,lat
    assert c.name == "C-58 km 1.82 (Montcada I Reixac)"
    assert c.image_url.endswith("sctidcam=nc85.gif")


def test_catalunya_parse_datex():
    xml = b"""<d2:root xmlns:d2="x"><d2:cctvCameraMetadataRecord>
      <d2:cctvCameraIdentification>CAM-1</d2:cctvCameraIdentification>
      <d2:latitude>41.5</d2:latitude><d2:longitude>2.1</d2:longitude>
      <d2:urlLinkAddress>https://ex.cat/cam1.jpg</d2:urlLinkAddress>
    </d2:cctvCameraMetadataRecord></d2:root>"""
    cams = catalunya.parse(xml)
    assert len(cams) == 1 and cams[0].id == "catalunya:CAM-1"


def test_madrid_parse_kml():
    cams = madrid.parse((FIX / "madrid_sample.kml").read_bytes())
    assert [c.id for c in cams] == ["madrid:06303", "madrid:pm2"]
    sol = cams[0]
    assert sol.name == "GRAN VÍA - CALLAO" and (sol.lat, sol.lon) == (40.42, -3.7059)
    assert sol.image_url == "https://informo.madrid.es/cameras/Camara06303.jpg"  # http → https
    assert cams[1].image_url == madrid.IMAGE_URL.format(id="pm2")


def test_madrid_parse_utm():
    kml = b"""<kml xmlns="http://www.opengis.net/kml/2.2"><Placemark>
      <ExtendedData><Data name="Numero"><value>1</value></Data></ExtendedData>
      <Point><coordinates>440298.0,4474257.0</coordinates></Point></Placemark></kml>"""
    c = madrid.parse(kml)[0]
    assert abs(c.lat - 40.4168) < 0.001 and abs(c.lon - -3.7037) < 0.001


def test_build_catalogue_todas_las_fuentes():
    from scripts import build_catalogue
    assert {"dgt", "vigo", "meteogalicia", "euskadi", "catalunya", "madrid"} <= set(build_catalogue.SOURCES)
    from importers import run
    assert {"meteogalicia", "euskadi", "catalunya", "madrid"} <= set(run.SOURCES)


def test_revision_gemini_t17():
    from importers._geo import to_float
    assert to_float("nan") is None and to_float("inf") is None and to_float("1,5") == 1.5
    assert meteogalicia.parse({"listaCamaras": "error"}) == [] and meteogalicia.parse(42) == []
    # Cataluña con gml:pos en orden lon lat (invertido) → se corrige por magnitud
    xml = b"""<r xmlns:cite="c" xmlns:gml="g"><cite:cameres fid="f1">
      <gml:pos>2.17 41.46</gml:pos><cite:link>https://x/R?sctidcam=ab1.gif</cite:link></cite:cameres></r>"""
    c = catalunya.parse(xml)[0]
    assert (c.lat, c.lon) == (41.46, 2.17)
    # Madrid en UTM con el orden northing,easting
    kml = b"""<kml xmlns="http://www.opengis.net/kml/2.2"><Placemark>
      <ExtendedData><Data name="Numero"><value>2</value></Data></ExtendedData>
      <Point><coordinates>4474257.0,440298.0</coordinates></Point></Placemark></kml>"""
    m = madrid.parse(kml)[0]
    assert abs(m.lat - 40.4168) < 0.001 and abs(m.lon - -3.7037) < 0.001
