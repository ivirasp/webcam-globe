# Tablero de tareas

Estados: `pendiente` · `en curso` · `en revisión` · `hecha`
Asignación: **Claude** (implementa), **Gemini** (revisa e investiga), **Gratuita** (DeepSeek, Qwen, Copilot,
Ollama…: tareas pequeñas y cerradas), **Humano** (tú: decides, haces el merge y gestionas cuentas y claves).

| ID | Tarea | Quién | Revisa | Estado |
|---|---|---|---|---|
| T01 | Esqueleto del repo, docs de coordinación, CI | Claude | Humano | hecha |
| T02 | BD SQLite + R*Tree, API bbox | Claude | Gemini | hecha |
| T03 | Importador DGT DATEX II v3.6 | Claude | Gemini | hecha (probar con el feed real) |
| T04 | Worker de miniaturas + lazy polling + subida a R2 | Claude | Gemini | hecha (probar con R2 real) |
| T05 | Globo, clusters, puntos, miniaturas por bbox, panel, hash | Claude | Gemini | hecha |
| T06 | Ejecutar el importador DGT contra el feed real y corregir el parser si hace falta | Claude | Humano | hecha |
| T07 | Investigar fuentes: MeteoGalicia, AEMET, Ayto. Madrid, Calle 30, estaciones de esquí, Puertos del Estado → `docs/fuentes/*.md` | Gemini | Humano | pendiente |
| T08 | Importador Windy completo (paginación, categorías, URLs de imagen bajo demanda) | Claude | Gemini | pendiente |
| T09 | Tests para `importers/windy.py` con una respuesta de ejemplo | Gratuita | Claude | pendiente |
| T10 | Iconos de la PWA (192 y 512 px) y favicon | Gemini (imagen) | Humano | pendiente |
| T11 | Accesibilidad del panel (foco, Escape, aria) | Gratuita | Gemini | pendiente |
| T12 | Despliegue: GitHub Pages (frontend) + VPS o túnel (backend), cuenta R2 | Humano + Claude | Gemini | pendiente |
| T13 | Auditoría completa antes de publicar (seguridad, licencias, rendimiento) | Gemini | Humano | pendiente |
| T14 | Importadores de las fuentes que salgan de T07 | Claude / Gratuita | Gemini | pendiente |
| T15 | Catálogo completo sin servidor, actualizado cada día (`build_catalogue.py` + Pages) | Claude | Humano | hecha |
| T16 | Importador de cámaras de Vigo | Claude / Gratuita | Gemini | hecha |
| T17 | Importadores oficiales: MeteoGalicia, Euskadi, Cataluña, Madrid | Claude | Gemini | hecha |
| T18 | Verificar T17 con los datos reales (número de cámaras e imágenes) y ajustar parsers/fixtures | Claude | Humano | pendiente |
| T19 | Script de descubrimiento de fuentes (`scripts/discover_sources.py`) → bandeja de revisión | Claude | Gemini | hecha |
| T20 | Descubrimiento: páginas semilla (la búsqueda web está bloqueada desde VPS), filtro de datos.gob.es por título, marca de ya integrados, catálogo desde la web publicada | Claude | Gemini | hecha |
| T21 | Importadores de fuentes nuevas de datos.gob.es (Málaga, Vitoria-Gasteiz, M30 integradas; 7 descartadas en `docs/fuentes/descartadas.md`) | Claude | Gemini | hecha |
| T22 | Catálogo: si una fuente falla al publicar, conservar sus cámaras del catálogo anterior (hoy se pierden hasta el día siguiente) | Claude | Gemini | hecha |
| T23 | Reintentar desde el VPS las fuentes sin verificar de T21: València, Bizkaia, Pamplona, Bilbao, Sant Boi | Claude | Humano | pendiente |
| T24 | Descubrimiento sin buscadores: webs oficiales de Wikidata (por tandas) + webcams de OpenStreetMap | Claude | Gemini | hecha |
| T25 | Descubrimiento: mejoras tras la 1.ª ejecución real (reproductores, MJPEG, imágenes etiquetadas, motivos de descarte, oficial/privado, un dominio por tanda) | Claude | Gemini | hecha (pendiente revisión de Gemini) |
| T26 | Pedir la revisión de Gemini de T25 (PR #15) cuando se renueve el cupo y aplicar lo que proceda | Claude | Gemini | pendiente |
| T27 | Cámaras de la CRTVG (G24) solo como enlace (sin vídeo, miniaturas ni descripciones; permiso pedido) | Claude | Gemini | hecha |
| T28 | Descubrimiento: falsos positivos («campana»≠cam, YouTube de portadas, «no-cache») + limpiar bandeja + herramienta de revisión (con comprobación de uso comercial) | Claude | Gemini | pendiente |
| T29 | CRTVG: si conceden permiso (también comercial), mostrar su reproductor oficial incrustado con logo y enlace | Claude | Humano | esperando respuesta |
