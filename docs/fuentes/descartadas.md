# Fuentes descartadas (T21)

Revisadas el 2026-12-14 contra los criterios de T21 (coordenadas, imagen pública, licencia, sin duplicar).
No volver a revisarlas salvo que cambie el motivo.

| Fuente | Catálogo | Motivo concreto |
|---|---|---|
| València (ciudad) | `geoportal.valencia.es/.../Trafico/MapServer/190` | El GeoJSON funciona (683 cámaras, WGS84) pero solo trae la página visor (`camaras.valencia.es/camaras/visualizador.html?id=…`). `camaras.valencia.es` no respondió (timeout) desde el entorno de CI, así que no se pudo comprobar ninguna URL de imagen. Reintentar desde otra red/VPS e inspeccionar el visor. |
| Bilbao | `bilbao.eus/aytoonline/srvDatasetCamaras?formato=geojson` | Responde **403** (bloqueo anti-bot, también con User-Agent de navegador). No se pudo ver el formato ni las imágenes. |
| Zaragoza | `idezar-sig.zaragoza.es/.../MU1_CC_espectro_camaras` | `espectro_camaras` son polígonos de campo de visión. La colección de ubicaciones es `movilidad:MU1_CC_camaras_trafico` (84 puntos, WGS84), pero no tiene URL de imagen pública (`imagen` es una ruta interna `FOTOS/…` o nula) y `acceso` es «Personal CCT, Policía local». |
| Bizkaia (Diputación) | `opendatabizkaia.eus/.../camaras-trafico?format=json` | Timeout desde el entorno de CI; no se pudo descargar. Además hay que descartar las que ya trae `euskadi`. Pendiente de reintentar. |
| La Palma (Cabildo) | `opendatalapalma.es/datasets/1403ed65…_0.csv` | El CSV funciona, pero las coordenadas están en EPSG:3857 y, sobre todo, las cámaras son **privadas** (Tipo = Privada: tiendas, alquiladores, puertos) con URL a webs de terceros, sin licencia de reutilización de las imágenes. |
| Pamplona | `sig.pamplona.es/ogc/wfs?request=getcapabilities` | Timeout desde el entorno de CI; no se pudo localizar la capa ni comprobar imágenes. Pendiente de reintentar. |
| Sant Boi de Llobregat | `dadesobertes.santboi.cat` | Hub de ArcGIS (HTML dinámico); la distribución encontrada es FileGDB y no se localizó una API/GeoJSON ni imágenes en el tiempo disponible. Sin verificar. |
