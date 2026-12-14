import asyncio
import io
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app import api, db
from importers import dgt, windy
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
    cams = dgt.parse((FIX / "dgt_sample.xml").read_bytes())
    assert [c.id for c in cams] == ["dgt:176130", "dgt:176131"]
    c = cams[0]
    assert (c.lat, c.lon) == (42.2624, -3.9403)
    assert c.name == "A-62 km 25.3 → Burgos"
    assert c.image_url.endswith("176130.jpg") and c.rehost
    assert cams[1].image_url == dgt.IMAGE_URL.format(id="176131")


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
