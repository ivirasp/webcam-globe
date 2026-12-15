# Especificación — Globo de webcams

## Objetivo
Una web (PWA) con un globo 3D donde se ven webcams públicas de todo el mundo: agrupadas cuando el zoom
está lejos, como puntos a media distancia y como miniaturas actualizadas de cerca. Al hacer clic se abre la
imagen o el vídeo en directo. Coste objetivo: ~0 €.

**Modelo:** la web tendrá **publicidad** (uso comercial). Cada fuente debe permitirlo; si no, va solo
como enlace a su visor oficial (regla 6b de `AGENTS.md`).

| Fuente | Licencia | Uso comercial |
|---|---|---|
| DGT | CC BY | ✅ citando a la DGT |
| Madrid, Calle 30, Málaga, Vitoria-Gasteiz, Euskadi | CC BY 4.0 | ✅ citando la fuente |
| Vigo | ODC-BY | ✅ citando la fuente |
| Cataluña (SCT) | Llicència oberta d'ús d'informació – Catalunya | ✅ citando la fuente |
| MeteoGalicia | Aviso legal Xunta (reutilización, también comercial, citando la fuente) | ✅ |
| CRTVG (G24) | Todos los derechos reservados; «uso persoal e privado», uso comercial prohibido | ❌ → **solo enlace**; permiso solicitado |
| Windy (no integrada) | Condiciones de Windy | ⚠️ por verificar antes de integrar |
| Candidatos del descubrimiento | Variable | ⚠️ se comprueba uno a uno al revisar |

## 1. Catálogo de cámaras

### Fuentes
| Fuente | Estado | Formato | Licencia | ¿Re-alojar miniaturas? | Notas |
|---|---|---|---|---|---|
| DGT (España, sin País Vasco ni Cataluña) | ✅ importador hecho | DATEX II v3.6 XML | CC BY (citar a la DGT) | Sí, con atribución | `https://nap.dgt.es/datex2/v3/dgt/DevicePublication/camaras_datex2_v36.xml`. El feed antiguo `infocar.dgt.es/.../CCTVSiteTablePublication` está obsoleto. Imagen: `https://etraffic.dgt.es/camarasEtraffic/<id>.jpg` |
| Vigo (Concello de Vigo, tráfico) | ✅ importador hecho (61 cámaras) | GeoJSON (WGS84) | ODC-BY (citar: «Cámaras: © Concello de Vigo, datos abiertos (ODC-BY)») | Sí, con atribución | Dataset `https://datos-ckan.vigo.org/dataset/t-camaras`; GeoJSON `https://datos.vigo.org/data/trafico/camaras-trafico.geojson` (campos `id`, `nombre`, `url`, `lat`, `lon`). El campo `url` (http, redirige a https) devuelve directamente el JPEG |
| Windy Webcams API v3 | 🟡 esqueleto | JSON + clave en cabecera `X-WINDY-API-KEY` | Términos de Windy, hay que enlazar a Windy | **No**: en el plan gratuito las URLs de imagen caducan a los 10 min | Pedir las URLs al cargar la vista y mostrarlas directamente, sin caché propia |
| Euskadi (Tráfico, Open Data Euskadi) | 🟡 importador hecho, verificar con datos reales | JSON paginado (`_page`, 20/pág., ~489 cámaras) | CC BY 4.0 | Sí, con atribución | `https://api.euskadi.eus/traffic/v1.0/cameras`. `latitude`/`longitude` vienen en **UTM ETRS89 30N** → se convierten. Solo parte de las cámaras trae `urlImage`; las demás se descartan |
| Cataluña (Servei Català de Trànsit) | 🟡 importador hecho, verificar imágenes | **WFS/GML** (no DATEX II), 38 cámaras | Llicència oberta d'ús d'informació – Catalunya | Sí, citando la fuente | `https://www.gencat.cat/transit/opendata/cameres.xml`. `gml:coordinates` = "lon,lat". Imagen `.gif` por **http** (`mct.gencat.cat`): comprobar que carga en una web https |
| Ayto. Madrid (Informo) | 🟡 importador hecho, estructura sin verificar | KML (catálogo 202088-0) | CC BY 4.0 | Sí, con atribución | La URL `.csv` no responde; se usa el KML (antigua y nueva URL del portal). Imagen `https://informo.madrid.es/cameras/Camara{ID}.jpg`, refresco ~10 min |
| MeteoGalicia | 🟡 importador hecho, estructura sin verificar | JSON (`listaCamaras`) | Aviso legal Xunta: reutilización citando la fuente | Sí, citando la fuente | `https://servizos.meteogalicia.gal/mgrss/observacion/jsonCamaras.action`. No se pudo descargar desde el entorno de desarrollo |
| Málaga (Ayuntamiento, tráfico) | 🟡 importador hecho (145 cámaras) | GeoJSON (WGS84) | CC BY 4.0 | Sí, con atribución | El `.gml` del catálogo falla en el servidor; se usa el `.geojson` del mismo recurso. Imagen JPEG directa (`URLIMAGEN`) |
| Vitoria-Gasteiz (Ayuntamiento, tráfico) | 🟡 importador hecho (40 cámaras), licencia por confirmar | GeoJSON (WGS84) | CC BY 4.0 (según portal; sin confirmar en datos.gob.es) | Sí, con atribución | Imagen JPEG directa; nombre bilingüe `es#eu` (se usa el castellano) |
| Madrid Calle 30 (M-30) | 🟡 importador hecho (37 cámaras) | XML (`mc30.es/xml-data/camaras.xml`) | CC BY 4.0 (publicado en datos.madrid.es) | Sí, con atribución | Algunas imágenes son un placeholder de ~1,7 KB cuando la cámara no emite |
| CRTVG · G24 (cámaras web) | 🔗 solo enlace, permiso pedido (26 cámaras) | JSON (`https://camarasweb.g24.gal/assets/camarasweb.g24.gal/config.json`) | Todos los derechos reservados (aviso legal de g24.gal: sin permiso escrito no se puede reproducir ni publicar) | **No** | Solo nombre, posición y enlace al visor oficial (`/camviewer/?camera=<id>`). No se guarda ni el HLS, ni la miniatura, ni las descripciones. Si llega el permiso, se cambiará en otra tarea |
| AEMET, estaciones de esquí, puertos | ⬜ por investigar | | | | Gemini documenta cada una en `docs/fuentes/` |

### Almacenamiento
- **MVP:** SQLite con índice espacial **R*Tree**, que viene incluido en SQLite y no necesita SpatiaLite.
  Responde de sobra a consultas por bbox con decenas de miles de cámaras.
- **Si se pasa de ~200k cámaras o hace falta concurrencia de escritura:** migrar a PostgreSQL + PostGIS.
  La capa `app/db.py` aísla las consultas para que la migración sea local.

### Descubrimiento de fuentes nuevas (bandeja de revisión)
`backend/scripts/discover_sources.py` busca webcams públicas y oficiales y **no publica nada**: deja
candidatos para revisión humana en `backend/data/` (no se sube al repo).
- **datos.gob.es** → `candidate_datasets.json`: datasets que parecen catálogos de cámaras (para crear
  importadores). Se usa `/apidata/catalog/dataset/{keyword|title}/{término}.json`, porque
  `dataset.json?title=` ignora el filtro. La búsqueda por título es ruidosa y se filtra por relevancia.
- **Wikidata** (sin buscadores): webs oficiales (P856) y coordenadas (P625) de estaciones de esquí,
  playas, puertos, provincias/CCAA y los ~8.100 municipios. Se rastrean **por tandas** (300/noche por
  defecto; vuelta completa ≈ 1 mes): portada → enlaces «webcam», «en directo»… (misma web) → cámaras.
  Si la página no trae coordenadas, se usan las de la entidad en Wikidata (`confidence: medium`).
- **OpenStreetMap** (Overpass): objetos en España con `contact:webcam`/`webcam`, con su posición exacta
  (`confidence: high`). Datos OSM: ODbL.
- Cada candidato lleva `owner` (`oficial` si el dominio es de una administración o es la web oficial de
  un municipio/provincia según Wikidata; si no, `privado o desconocido`) y, si es imagen, `updates`
  (`sí` o `sin comprobar`: las URLs etiquetadas en OSM no tienen que cambiar en la espera de 8 s, porque
  muchas cámaras de tráfico refrescan cada 5–10 min). El registro explica cada descarte (DNS, IP
  privada, robots.txt, robots inaccesible en puerto no estándar…).
- Plazos: datos.gob.es, OSM y semillas cada 7 días; lista de webs de Wikidata cada 30. Estado en
  `backend/data/discover_state.json`; bandeja y estado se guardan cada 20 webs (resiste el `timeout`).
- **Páginas semilla** (`backend/scripts/seed_urls.txt`, las aportan personas o IAs) y, opcionalmente,
  **búsqueda web** (`--search`, `ddgs`; los buscadores la bloquean desde IPs de VPS y centros de datos)
  → `candidates.geojson`: cámaras sueltas (imagen, MJPEG, HLS o iframe en directo) con `confidence`
  `high` (coordenadas en la página) o `medium` (geocodificadas con Nominatim) y `status: pending`.
- Los datasets se filtran por **título** (en las palabras clave se cuelan estadísticas del INE) y se
  marcan como `integrated` si ya tienen importador.
- Respeta robots.txt, pausa 2,5 s entre peticiones (1 s en Nominatim), User-Agent del proyecto y lista
  de plataformas comerciales bloqueadas. Las imágenes solo se aceptan si se actualizan (cambian entre dos
  descargas o sus cabeceras lo indican).
- Pensado para cron semanal en un VPS (ver cabecera del script). Para pasar un candidato a producción
  hay que comprobar **licencia y permiso de reutilización** de la web de origen y crear un importador.

## 2. Worker de miniaturas
- Descarga el snapshot, lo recorta y redimensiona a **320×180 WebP** y lo guarda en `thumbs/<id>.webp`.
- **Almacenamiento:** disco local (desarrollo) o **Cloudflare R2** (producción, compatible con S3, vía boto3).
- **Lazy polling:** el frontend envía `POST /api/heartbeat` con su bbox cada 60 s cuando el zoom es ≥ 9. El worker
  solo refresca las cámaras con `rehost=1` que caen en regiones activas en los últimos `ACTIVE_REGION_TTL`
  segundos y cuya miniatura tiene más de `THUMB_MAX_AGE` segundos.
- Respetuoso con el origen: concurrencia limitada, timeout corto, User-Agent identificable y backoff si falla.

## 3. Frontend
- MapLibre GL JS 5, globo con `map.setProjection({type:'globe'})` dentro de `style.load`.
- Capa base: ESRI World Imagery (ráster, requiere atribución "Esri, Maxar, Earthstar Geographics…"). Revisar
  los términos de Esri antes de un uso con mucho tráfico; la alternativa es EOX Sentinel-2 cloudless.
- Niveles de zoom:
  - `< 6`: clusters nativos con contador (`cluster: true` en la fuente GeoJSON).
  - `6–10`: puntos individuales.
  - `≥ 11`: `GET /api/cameras?bbox=` y miniaturas como marcadores HTML (máx. 150 en pantalla).
- Panel lateral al hacer clic: imagen grande que se refresca cada 10 s, o un iframe o HLS si hay stream.
  Muestra la fuente, la atribución, la hora de actualización, la altitud y un botón de compartir.
- URL compartible: `#zoom/lat/lon` (opción `hash` de MapLibre) y `?cam=<id>` para abrir una cámara directamente.
- PWA: `manifest.webmanifest` y un service worker que cachea la interfaz (no las imágenes de las cámaras).
- **Modo sin backend:** si la API no responde, carga `frontend/data/sample.geojson` para poder publicar una
  demo en GitHub Pages desde el primer día.

## 4. Despliegue
- Frontend: GitHub Pages o Cloudflare Pages (carpeta `frontend/`).
- Backend, worker y BD: VPS pequeño o servidor propio detrás de un Cloudflare Tunnel. Cron:
  importadores cada 24 h y worker en bucle.
- Variables: ver `.env.example`.

## Fuera de alcance (por ahora)
Cuentas de usuario, favoritos y timelapses.
