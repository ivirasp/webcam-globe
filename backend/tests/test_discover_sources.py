"""Tests del descubrimiento de fuentes (sin red: HTML y respuestas simuladas)."""
import json
from datetime import datetime, timezone

from scripts import discover_sources as ds

BASE = "https://www.turismo-ejemplo.es/webcam-playa"


# ---------- Dominios bloqueados ----------

def test_is_blocked_incluye_subdominios():
    assert ds.is_blocked("https://www.skylinewebcams.com/es/webcam/espana.html")
    assert ds.is_blocked("https://img.camaramar.com/cam/1.jpg")
    assert ds.is_blocked("http://webcamsdeasturias.com/x")
    assert ds.is_blocked("https://surfline.com/surf-report")
    assert not ds.is_blocked("https://www.sanxenxo.es/webcam")
    assert not ds.is_blocked("https://notsurfline.com/")          # no es subdominio
    assert ds.should_skip_page("https://es.wikipedia.org/wiki/Playa")
    assert ds.should_skip_page("ftp://ejemplo.es/cam.jpg")


def test_extract_media_descarta_bloqueados_y_ruido():
    html = """
      <img src="/img/logo.png" alt="Logo ayuntamiento">
      <img src="/webcam/playa_ultima.jpg" alt="Webcam playa">
      <img src="https://www.skylinewebcams.com/cam/123.jpg" alt="webcam">
      <img src="/fotos/paisaje.jpg" alt="Paisaje">
      <img src="http://192.0.2.10/axis-cgi/mjpg/video.cgi" alt="cámara">
      <a href="/media/camara2/current.jpg">Ver cámara 2</a>
      <video><source src="https://stream.puerto.es/live/cam1/index.m3u8"></video>
      <script>var hls = "https://cdn.ejemplo.es/directo/playlist.m3u8?token=1";</script>
      <iframe src="https://www.youtube.com/embed/abcdefghijk" title="Directo playa"></iframe>
      <iframe src="https://maps.google.com/maps?q=1,1"></iframe>
      <iframe src="https://g0.ipcamlive.com/player/player.php?alias=xyz"></iframe>
    """
    media = {m.url: m for m in ds.extract_media(html, BASE)}
    assert "https://www.turismo-ejemplo.es/webcam/playa_ultima.jpg" in media
    assert "https://www.turismo-ejemplo.es/media/camara2/current.jpg" in media
    assert media["http://192.0.2.10/axis-cgi/mjpg/video.cgi"].stream_format == "mjpeg"
    assert media["https://stream.puerto.es/live/cam1/index.m3u8"].media_type == "hls"
    assert media["https://cdn.ejemplo.es/directo/playlist.m3u8?token=1"].media_type == "hls"
    yt = media["https://www.youtube.com/embed/abcdefghijk"]
    assert yt.media_type == "iframe" and yt.stream_format == "youtube" and yt.title == "Directo playa"
    assert "https://g0.ipcamlive.com/player/player.php?alias=xyz" in media
    # fuera: logo, foto estática sin pistas de webcam, plataforma bloqueada y el iframe de mapas
    assert not any("logo" in u or "paisaje" in u or "skyline" in u or "maps.google" in u for u in media)


# ---------- Coordenadas ----------

def test_coords_meta_geo_position():
    assert ds.extract_coords('<meta name="geo.position" content="43.3623;-8.4115">') == (43.3623, -8.4115)
    assert ds.extract_coords('<meta name="ICBM" content="36.7213, -4.4214">') == (36.7213, -4.4214)


def test_coords_json_ld_anidado():
    html = """<script type="application/ld+json">
      {"@context":"https://schema.org","@type":"TouristAttraction","name":"Playa",
       "location":{"@type":"Place","geo":{"@type":"GeoCoordinates","latitude":"42,4012","longitude":-8.8105}}}
    </script>"""
    assert ds.extract_coords(html) == (42.4012, -8.8105)


def test_coords_enlaces_de_mapas():
    assert ds.extract_coords('<a href="https://www.google.com/maps/@40.4168,-3.7038,15z">mapa</a>') \
        == (40.4168, -3.7038)
    assert ds.extract_coords('<a href="https://maps.google.es/maps?q=39.4699,-0.3763">x</a>') == (39.4699, -0.3763)
    # embed de Google: !2d = longitud, !3d = latitud
    emb = '<iframe src="https://www.google.com/maps/embed?pb=!1m18!2d-5.9845!3d37.3891!2m3"></iframe>'
    assert ds.extract_coords(emb) == (37.3891, -5.9845)
    osm = '<a href="https://www.openstreetmap.org/?mlat=43.2630&amp;mlon=-2.9350#map=15/43.2630/-2.9350">osm</a>'
    assert ds.extract_coords(osm) == (43.263, -2.935)
    bbox = '<iframe src="https://www.openstreetmap.org/export/embed.html?bbox=-0.40%2C39.46%2C-0.36%2C39.48"></iframe>'
    lat, lon = ds.extract_coords(bbox)
    assert abs(lat - 39.47) < 1e-6 and abs(lon - -0.38) < 1e-6


def test_coords_descarta_fuera_de_espana_y_basura():
    assert ds.extract_coords('<meta name="geo.position" content="51.5074;-0.1278">') is None  # Londres
    assert ds.extract_coords('<meta name="geo.position" content="0;0">') is None
    assert ds.extract_coords('<script type="application/ld+json">{roto</script>') is None
    assert ds.extract_coords("<p>sin datos</p>") is None
    # Canarias sí está dentro
    assert ds.extract_coords('<meta name="geo.position" content="28.1235;-15.4363">') == (28.1235, -15.4363)


def test_extract_place_name():
    assert ds.extract_place_name("<title>Playa de Riazor | Webcam en directo</title>") == "Playa de Riazor"
    assert ds.extract_place_name('<meta property="og:title" content="Webcam de Sanxenxo - Concello">') \
        == "Sanxenxo - Concello"
    assert ds.extract_place_name("<h1>Puerto de Mahón</h1>") == "Puerto de Mahón"
    assert ds.extract_place_name("<p>nada</p>") is None


# ---------- Deduplicado y salida ----------

def test_normalize_url_quita_esquema_www_y_anticache():
    a = ds.normalize_url("http://www.Ejemplo.es/cam/1.jpg?t=123&id=5")
    b = ds.normalize_url("https://ejemplo.es/cam/1.jpg?id=5&_=999")
    assert a == b
    assert ds.normalize_url("https://e.es/cam.jpg?id=5") != ds.normalize_url("https://e.es/cam.jpg?id=6")


def test_known_urls_y_feature_compatible_con_frontend(tmp_path):
    m = ds.Media("https://ejemplo.es/webcam/actual.jpg", "image", None, None)
    f = ds.build_feature(m, BASE, 43.36, -8.41, "high", "Playa de Riazor", now="2026-12-14T00:00:00+00:00")
    p = f["properties"]
    assert f["geometry"]["coordinates"] == [-8.41, 43.36]
    assert p["id"].startswith("cand:") and p["name"] == "Playa de Riazor"
    assert (p["media_type"], p["confidence"], p["status"]) == ("image", "high", "pending")
    assert p["image_url"] == m.url and p["stream_url"] is None and p["source_url"] == BASE
    hls = ds.build_feature(ds.Media("https://e.es/live.m3u8", "hls"), BASE, 40, -3, "medium", None)
    assert hls["properties"]["stream_url"] == "https://e.es/live.m3u8" and hls["properties"]["image_url"] is None

    path = tmp_path / "candidates.geojson"
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [f]}))
    known = ds.known_urls_from_geojson(path)
    assert ds.normalize_url("http://www.ejemplo.es/webcam/actual.jpg?t=1") in known
    assert ds.known_urls_from_geojson(tmp_path / "no-existe.geojson") == set()


def test_image_looks_dynamic():
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    assert ds.image_looks_dynamic(b"a" * 10, b"b" * 10, {})
    assert ds.image_looks_dynamic(b"a", b"a", {"Cache-Control": "no-cache"})
    assert ds.image_looks_dynamic(b"a", b"a", {"Last-Modified": "Mon, 14 Dec 2026 11:30:00 GMT"}, now)
    assert not ds.image_looks_dynamic(b"a", b"a", {"Last-Modified": "Mon, 01 Jun 2026 10:00:00 GMT"}, now)
    assert not ds.image_looks_dynamic(b"a", b"a", {"Cache-Control": "public, max-age=86400"})


# ---------- datos.gob.es ----------

def test_parse_datos_gob_filtra_ruido_y_lee_ambos_formatos():
    payload = {"result": {"items": [
        {"_about": "https://datos.gob.es/catalogo/l01360577-camaras-de-trafico1",
         "title": [{"_value": "Cámaras de Tráfico", "_lang": "es"}],
         "keyword": [{"_value": "cámaras", "_lang": "es"}],
         "distribution": [
             {"accessURL": "https://datos.vigo.org/data/trafico/camaras-trafico.geojson",
              "format": "http://publications.europa.eu/resource/authority/file-type/GEOJSON"},
             {"accessURL": "https://datos.vigo.org/data/trafico/camaras-trafico.xls",
              "format": "http://publications.europa.eu/resource/authority/file-type/XLS"}]},
        {"_about": "https://datos.gob.es/catalogo/a16003011-camaras-de-trafico-de-euskadi1",
         "title": "Cámaras de tráfico de Euskadi",
         "distribution": {"accessURL": "https://opendata.euskadi.eus/camaras-trafico.geojson",
                          "format": {"value": "application/vnd.geo+json"}}},
        {"_about": "x-huevos", "title": [{"_value": "Cámaras de huevo sobreexpresoras [Dataset]", "_lang": "es"}],
         "distribution": [{"accessURL": "https://digital.csic.es/a.csv", "format": {"value": "text/csv"}}]},
        {"_about": "x-zbe", "title": "Madrid ZBE. Cámaras con lector OCR",
         "distribution": [{"accessURL": "https://datos.madrid.es/zbe.csv", "format": {"value": "text/csv"}}]},
        {"_about": "x-sin-formato", "title": "Webcams municipales",
         "distribution": [{"accessURL": "https://ejemplo.es/webcams.pdf", "format": {"value": "application/pdf"}}]},
    ]}}
    out = ds.parse_datos_gob(payload)
    assert [d["about"].rsplit("/", 1)[-1] for d in out] == ["l01360577-camaras-de-trafico1",
                                                             "a16003011-camaras-de-trafico-de-euskadi1"]
    assert out[0]["title"] == "Cámaras de Tráfico"
    assert [x["url"].rsplit(".", 1)[-1] for x in out[0]["distributions"]] == ["geojson"]  # xls fuera
    assert out[1]["distributions"][0]["format"] == "vnd.geo+json"
    assert ds.parse_datos_gob({}) == [] and ds.parse_datos_gob({"result": {"items": [None]}}) == []


# ---------- Protección SSRF (revisión de Gemini) ----------

def test_is_public_host_rechaza_redes_internas(monkeypatch):
    for url in ["http://127.0.0.1/cam.jpg", "http://169.254.169.254/latest/meta-data/", "http://10.0.0.5/x",
                "http://192.168.1.20/video.cgi", "http://[::1]/x", "http://localhost:8000/", "http://nas.local/cam",
                "http://0.0.0.0/", "http://192.0.2.10/axis-cgi/mjpg/video.cgi"]:
        assert not ds.is_public_host(url), url
    assert ds.is_public_host("https://8.8.8.8/x")
    # nombre que resuelve a una IP privada → fuera; a una pública → dentro
    monkeypatch.setattr(ds.socket, "getaddrinfo", lambda h, p: [(0, 0, 0, "", ("10.1.2.3", 0))])
    assert not ds.is_public_host("https://intranet.ejemplo.es/cam.jpg")
    monkeypatch.setattr(ds.socket, "getaddrinfo", lambda h, p: [(0, 0, 0, "", ("93.184.215.14", 0))])
    assert ds.is_public_host("https://www.ejemplo.es/cam.jpg")
    assert ds.should_skip_page("http://192.168.0.1/webcam.html")


def test_cliente_no_sigue_redireccion_a_ip_interna(monkeypatch):
    import httpx

    monkeypatch.setattr(ds.socket, "getaddrinfo", lambda h, p: [(0, 0, 0, "", ("93.184.215.14", 0))])
    pedidas = []

    def handler(req: httpx.Request) -> httpx.Response:
        pedidas.append(str(req.url))
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        if req.url.path == "/cam.jpg":
            return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"})
        if req.url.path == "/buena.jpg":
            return httpx.Response(301, headers={"location": "/final.jpg"})
        return httpx.Response(200, headers={"content-type": "image/jpeg"}, content=b"x" * 10)

    c = ds.PoliteClient(delay=0, verbose=False, transport=httpx.MockTransport(handler))
    assert c.get("https://www.ejemplo.es/cam.jpg", 1000) is None
    assert not any("169.254" in u for u in pedidas)          # nunca se llega a pedir
    status, _, body = c.get("https://www.ejemplo.es/buena.jpg", 1000)
    assert status == 200 and body == b"x" * 10 and pedidas[-1].endswith("/final.jpg")
    c.close()


def test_candidato_no_realojable_y_bandeja_corrupta(tmp_path):
    f = ds.build_feature(ds.Media("https://e.es/webcam.jpg", "image"), BASE, 40, -3, "high", "x")
    assert f["properties"]["rehost"] is False
    bad = tmp_path / "c.geojson"
    bad.write_text('{"type": "FeatureCollection"}')
    assert ds.load_previous(bad)["features"] == []
