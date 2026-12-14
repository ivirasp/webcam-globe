"""Tests del descubrimiento sin buscadores: Wikidata, OpenStreetMap y rastreo de webs oficiales (sin red)."""
import json
from datetime import datetime, timedelta, timezone

import httpx

from scripts import discover_sites as dsites
from scripts import discover_sources as ds


def test_parse_wikidata():
    payload = {"results": {"bindings": [
        {"item": {"value": "http://www.wikidata.org/entity/Q15682"}, "itemLabel": {"value": "Cádiz"},
         "web": {"value": "https://institucional.cadiz.es/"}, "coord": {"value": "Point(-6.2925 36.5297)"}},
        {"item": {"value": "http://www.wikidata.org/entity/Q15682"}, "itemLabel": {"value": "Cádiz"},
         "web": {"value": "http://institucional.cadiz.es"}},                      # duplicado normalizado
        {"item": {"value": "http://www.wikidata.org/entity/Q1"}, "itemLabel": {"value": "Sin coords"},
         "web": {"value": "https://www.pueblo.es/"}},
        {"item": {"value": "http://www.wikidata.org/entity/Q2"}, "itemLabel": {"value": "Red social"},
         "web": {"value": "https://www.facebook.com/pueblo"}},                    # se salta
        {"item": {"value": "http://www.wikidata.org/entity/Q3"}, "itemLabel": {"value": "Fuera"},
         "web": {"value": "https://www.london.gov.uk/"}, "coord": {"value": "Point(-0.12 51.5)"}},
    ]}}
    sites = dsites.parse_wikidata(payload, "municipio")
    assert [s.entity for s in sites] == ["Q15682", "Q1", "Q3"]
    assert sites[0].coords == (36.5297, -6.2925) and sites[0].category == "municipio"
    assert sites[1].coords is None
    assert sites[2].coords is None          # coordenadas fuera de España → sin coordenadas
    assert "wdt:P856" in dsites.sparql_for("playa") and "Q40080" in dsites.sparql_for("playa")
    assert dsites.wikidata_url("municipio").startswith("https://query.wikidata.org/sparql?query=")


def test_parse_overpass():
    payload = {"elements": [
        {"type": "node", "id": 1, "lat": 43.462, "lon": -3.805,
         "tags": {"contact:webcam": "https://www.santander.es/webcam/sardinero.jpg", "name": "Sardinero"}},
        {"type": "way", "id": 2, "center": {"lat": 42.6, "lon": 0.7},
         "tags": {"webcam": "https://www.estacion.es/webcams;https://otra.es/x"}},
        {"type": "node", "id": 3, "lat": 40, "lon": -3, "tags": {"contact:webcam": "no es una url"}},
        {"type": "node", "id": 4, "lat": 40, "lon": -3, "tags": {"contact:webcam": "https://www.skylinewebcams.com/x"}},
        {"type": "node", "id": 5, "lat": 43.462, "lon": -3.805,
         "tags": {"contact:webcam": "http://santander.es/webcam/sardinero.jpg?t=1"}},       # duplicado
    ]}
    cams = dsites.parse_overpass(payload)
    assert [(c.osm_id, c.url) for c in cams] == [("node/1", "https://www.santander.es/webcam/sardinero.jpg"),
                                                ("way/2", "https://www.estacion.es/webcams")]
    assert (cams[1].lat, cams[1].lon) == (42.6, 0.7) and cams[0].name == "Sardinero"
    assert dsites.looks_like_media_url(cams[0].url) == "image"
    assert dsites.looks_like_media_url("https://x.es/live/index.m3u8") == "hls"
    assert dsites.looks_like_media_url(cams[1].url) is None


def test_find_webcam_links():
    html = """
      <a href="/turismo/webcam">Webcams</a>
      <a href="https://turismo.sanxenxo.gal/camaras-en-directo">Ver playas</a>
      <a href="/cultura/pleno-en-directo">Pleno en directo</a>
      <a href="https://www.skylinewebcams.com/sanxenxo">Webcam</a>
      <a href="https://otraweb.es/webcam">Webcam</a>
      <a href="/turismo/webcam#arriba">Webcam (otra vez)</a>
      <a href="/noticias">Noticias</a>
      <a href="/live-cam/puerto" title="Puerto">Puerto</a>
      <a href="/cam/4">Cam 4</a>
    """
    links = dsites.find_webcam_links(html, "https://www.sanxenxo.gal/", limit=5)
    assert links == ["https://www.sanxenxo.gal/turismo/webcam", "https://turismo.sanxenxo.gal/camaras-en-directo",
                     "https://www.sanxenxo.gal/live-cam/puerto", "https://www.sanxenxo.gal/cam/4"]
    assert len(dsites.find_webcam_links(html, "https://www.sanxenxo.gal/")) == 3     # límite por defecto
    assert dsites.same_site("https://a.ayto.com.es/x", "https://ayto.com.es/")
    assert not dsites.same_site("https://otro.com.es/x", "https://ayto.com.es/")


def test_pick_sites_y_plazos():
    sites = [dsites.Site("https://m1.es/", "M1", "Q1", "municipio"),
             dsites.Site("https://esqui.es/", "Esquí", "Q2", "estacion_esqui"),
             dsites.Site("https://m2.es/", "M2", "Q3", "municipio"),
             dsites.Site("https://playa.es/", "Playa", "Q4", "playa")]
    visited = {ds.normalize_url("https://esqui.es/"): "2026-12-01T00:00:00+00:00",
               ds.normalize_url("https://m2.es/"): "2026-11-01T00:00:00+00:00"}
    picked = [s.name for s in dsites.pick_sites(sites, visited, 3)]
    assert picked == ["Playa", "M1", "M2"]            # nunca visitadas primero (playa antes que municipio)
    assert dsites.pick_sites(sites, visited, 0) == []
    now = datetime(2026, 12, 14, tzinfo=timezone.utc)
    assert dsites.is_due(None, timedelta(days=7), now)
    assert dsites.is_due("2026-12-01T00:00:00+00:00", timedelta(days=7), now)
    assert not dsites.is_due("2026-12-10T00:00:00+00:00", timedelta(days=7), now)
    assert dsites.sites_from_cache(dsites.sites_to_cache(sites))[1].category == "estacion_esqui"
    assert dsites.sites_from_cache({"sites": [{"raro": 1}]}) == []


def test_rastreo_de_punta_a_punta(tmp_path, monkeypatch):
    """Portada de un ayuntamiento (Wikidata) → enlace «Webcam» → página con <img> → imagen que cambia."""
    monkeypatch.setattr(ds.socket, "getaddrinfo", lambda h, p: [(0, 0, 0, "", ("93.184.215.14", 0))])
    contador = {"img": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /privado/\n")
        if path == "/":
            return httpx.Response(200, headers={"content-type": "text/html"},
                                  text='<a href="/turismo/webcam">Webcam de la playa</a><a href="/privado/webcam">x</a>')
        if path == "/turismo/webcam":
            return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"},
                                  text='<title>Playa de Ejemplo | Webcam</title><img src="/cams/playa_actual.jpg">')
        if path == "/cams/playa_actual.jpg":
            contador["img"] += 1
            return httpx.Response(200, headers={"content-type": "image/jpeg"},
                                  content=bytes([contador["img"]]) * 20_000)   # cambia en cada descarga
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    real_client = ds.PoliteClient
    monkeypatch.setattr(ds, "PoliteClient",
                        lambda **kw: real_client(delay=0, verbose=False, transport=transport))
    state, out = tmp_path / "state.json", tmp_path / "cand.geojson"
    dsites.save_json(tmp_path / "sites_cache.json", dsites.sites_to_cache(
        [dsites.Site("https://www.ayto-ejemplo.es/", "Ejemplo", "Q999", "municipio", 43.0, -8.0)]))
    dsites.save_json(state, {})
    argv = ["--skip-datos", "--skip-osm", "--no-geocode", "--wait", "0", "--sites", "5",
            "--state", str(state), "--output", str(out), "--catalog", str(tmp_path / "no-hay.geojson"),
            "--urls", str(tmp_path / "sin-semillas.txt"), "--quiet"]
    assert ds.main(argv) == 0

    feats = json.loads(out.read_text())["features"]
    assert len(feats) == 1
    p = feats[0]["properties"]
    assert p["media_url"] == "https://www.ayto-ejemplo.es/cams/playa_actual.jpg"
    assert p["source_url"] == "https://www.ayto-ejemplo.es/turismo/webcam"
    assert (p["origin"], p["confidence"], p["entity"]) == ("wikidata", "medium", "wikidata:Q999 · Ejemplo")
    assert feats[0]["geometry"]["coordinates"] == [-8.0, 43.0]          # coordenadas del municipio
    assert ds.normalize_url("https://www.ayto-ejemplo.es/") in json.loads(state.read_text())["visited"]

    # Segunda ejecución: la web ya está visitada y la cámara ya está en la bandeja → nada nuevo
    assert ds.main(argv) == 0
    assert len(json.loads(out.read_text())["features"]) == 1


# ---------- Revisión de Gemini (T24) ----------

def test_is_due_fecha_sin_zona_horaria():
    assert dsites.is_due("2026-12-10T00:00:00", timedelta(days=7))     # naive → vencido, sin TypeError


def test_wikidata_coordenadas_de_otra_fila():
    payload = {"results": {"bindings": [
        {"item": {"value": "x/Q1"}, "itemLabel": {"value": "A"}, "web": {"value": "https://a.es/"}},
        {"item": {"value": "x/Q1"}, "itemLabel": {"value": "A"}, "web": {"value": "https://a.es"},
         "coord": {"value": "Point(-3.7 40.4)"}},
    ]}}
    assert dsites.parse_wikidata(payload, "municipio")[0].coords == (40.4, -3.7)


def test_cache_de_webs_por_categoria():
    viejo = {"fetched_at": "2026-11-01T00:00:00+00:00",
             "sites": [{"url": "https://m.es/", "name": "M", "entity": "Q1", "category": "municipio"},
                       {"url": "https://p.es/", "name": "P", "entity": "Q2", "category": "playa"}]}
    nuevo = {"playa": [dsites.Site("https://p2.es/", "P2", "Q3", "playa")]}
    c = dsites.merge_sites_cache(viejo, nuevo, failed=["municipio"])
    assert sorted(s.name for s in dsites.sites_from_cache(c)) == ["M", "P2"]   # municipio conservado
    assert c["fetched_at"] == "2026-11-01T00:00:00+00:00" and c["failed"] == ["municipio"]  # se reintentará
    c2 = dsites.merge_sites_cache(c, {"municipio": [dsites.Site("https://m.es/", "M", "Q1", "municipio")]}, [])
    assert c2["fetched_at"] != "2026-11-01T00:00:00+00:00" and c2["failed"] == []


# ---------- T25: mejoras tras la primera ejecución real ----------

def test_motivos_de_descarte(monkeypatch):
    import socket as _socket

    def no_resuelve(h, p):
        raise _socket.gaierror("no existe")
    monkeypatch.setattr(ds.socket, "getaddrinfo", no_resuelve)
    assert ds.host_problem("http://webcam-alcudiamar.es/") == "el dominio no existe o no resuelve (DNS)"
    assert ds.host_problem("http://10.0.0.1/cam.jpg") == "IP privada o reservada"
    assert ds.host_problem("http://localhost/x") == "host local"
    monkeypatch.setattr(ds.socket, "getaddrinfo", lambda h, p: [(0, 0, 0, "", ("192.168.1.5", 0))])
    assert ds.host_problem("http://nas.midominio.es/") == "el dominio apunta a una IP privada"
    monkeypatch.setattr(ds.socket, "getaddrinfo", lambda h, p: [(0, 0, 0, "", ("93.184.215.14", 0))])
    assert ds.host_problem("https://www.cuenca.es/webcam") is None

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /images/\n")
        return httpx.Response(200, headers={"content-type": "image/jpeg"}, content=b"x" * 10)
    c = ds.PoliteClient(delay=0, verbose=False, transport=httpx.MockTransport(handler))
    assert c.get("http://www.movilidadgranada.com/images/camaras/28_58.jpg", 100) is None
    assert c.last_reason == "robots.txt lo prohíbe"
    c.close()


def test_dominios_irrelevantes_y_reproductores():
    assert ds.is_blocked("https://web.archive.org/web/2026/https://streetcomplete.app/p/366533.jpg")
    assert ds.is_blocked("https://static.tp-link.com/upload/case-study/x.jpg")
    assert ds.MJPEG_HINT.search("https://zoneminder.vera.es/zm/cgi-bin/nph-zms?mode=jpeg&monitor=6")
    assert ds.MJPEG_HINT.search("http://gavincamping.dyndns.org:8001/snapshot.cgi?chan=0")
    assert dsites.looks_like_media_url("https://g0.ipcamlive.com/player/player.php?alias=calaagulla&autoplay=0") == "iframe"
    assert dsites.looks_like_media_url("https://rtsp.me/embed/hd9Rd8r4/") == "iframe"
    assert dsites.looks_like_media_url("https://www.ipcamlive.com/6149f4deaa509") == "iframe"
    assert dsites.player_url("https://www.ipcamlive.com/6149f4deaa509") == \
        "https://g0.ipcamlive.com/player/player.php?alias=6149f4deaa509&autoplay=0"
    assert dsites.looks_like_media_url("https://zoneminder.vera.es/zm/cgi-bin/nph-zms?mode=jpeg&monitor=1") == "image"
    assert dsites.looks_like_media_url("https://www.cuenca.es/webcam-anteplaza") is None


def test_imagen_etiquetada_no_exige_cambio(monkeypatch):
    monkeypatch.setattr(ds.socket, "getaddrinfo", lambda h, p: [(0, 0, 0, "", ("93.184.215.14", 0))])

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, headers={"content-type": "image/jpeg"}, content=b"z" * 20_000)  # siempre igual
    c = ds.PoliteClient(delay=0, verbose=False, transport=httpx.MockTransport(handler))
    url = "https://etraffic.dgt.es/camarasEtraffic/18.jpg"
    estricta = ds.Media(url, "image")
    assert not ds.check_media(c, estricta, wait=0)                      # rastreo normal: se descarta
    relajada = ds.Media(url, "image")
    assert ds.check_media(c, relajada, wait=0, require_dynamic=False)   # etiquetada en OSM: se acepta
    assert relajada.updates == "sin comprobar"
    f = ds.build_feature(relajada, url, 40, -3, "high", "DGT 18", origin="osm")
    assert f["properties"]["updates"] == "sin comprobar" and f["properties"]["owner"] == "oficial"
    c.close()


def test_owner_hint():
    oficiales = {"cuenca.es", "vera.es"}
    assert ds.owner_hint("http://www.cuenca.es/webcam-plaza-mayor", oficiales) == "oficial"
    assert ds.owner_hint("https://zoneminder.vera.es/zm/cgi-bin/nph-zms", oficiales) == "oficial"
    assert ds.owner_hint("https://mct.gencat.cat/mct2bo/TransitCamera?nom=sc63.gif") == "oficial"
    assert ds.owner_hint("https://www.gipuzkoa.eus/eu/web/ingurumena/hondartzak/web-kamerak") == "oficial"
    assert ds.owner_hint("https://movilidad.aytoburgos.es/camaras-de-trafico") == "oficial"
    assert ds.owner_hint("http://www.guenthoer.de/ibiza/") == "privado o desconocido"
    assert ds.owner_hint("https://campingelrobleverde.com/webcam/", oficiales) == "privado o desconocido"


def test_pick_sites_un_dominio_por_tanda():
    sites = [dsites.Site("http://www.baqueira.es/", "Baqueira", "Q1", "estacion_esqui"),
             dsites.Site("https://www.baqueira.es/ca", "Baqueira", "Q1", "estacion_esqui"),
             dsites.Site("https://candanchu.com/", "Candanchú", "Q2", "estacion_esqui")]
    assert [s.url for s in dsites.pick_sites(sites, {}, 5)] == ["http://www.baqueira.es/", "https://candanchu.com/"]
