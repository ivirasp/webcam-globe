# AGENTS.md — Reglas comunes para todas las IAs

Este archivo es la **fuente de verdad** para cualquier IA que trabaje en el repo
(Claude, Gemini, Copilot, DeepSeek, Qwen, modelos locales…). Léelo entero antes de tocar nada.

## Qué es el proyecto
Globo 3D con webcams públicas geolocalizadas. Especificación completa: `docs/SPEC.md`.
Tablero de tareas y quién hace qué: `docs/TAREAS.md`.

## Estructura
```
backend/
  app/db.py          SQLite + índice espacial R*Tree (sin dependencias nativas)
  app/api.py         API REST FastAPI (/api/cameras, /api/heartbeat…)
  app/config.py      Configuración por variables de entorno
  importers/         Un archivo por fuente (dgt.py, windy.py…) → función `fetch() -> list[Camera]`
  worker/capture.py  Descarga snapshots, genera miniaturas WebP 320x180, sube a disco o R2
  tests/             pytest. Fixtures en tests/fixtures/
frontend/            HTML + JS vanilla (ES modules), MapLibre GL JS 5, PWA. Sin build.
docs/                SPEC, TAREAS, FLUJO_IA, prompts reutilizables
```

## Reglas de trabajo (obligatorias)
1. **Una tarea = una rama = un PR.** Nombre de rama: `<ia>/<id-tarea>-<slug>`, p. ej. `claude/T04-importador-dgt`.
2. **No edites archivos fuera del alcance de tu tarea.** Si hace falta, anótalo en el PR y no lo toques.
3. **Antes de abrir PR:** `cd backend && pytest -q` debe pasar y `node --check frontend/*.js` sin errores.
4. **Contrato de datos fijo.** El modelo `Camera` (ver abajo) y las rutas de la API no se cambian sin
   actualizar `docs/SPEC.md` en el mismo PR y avisarlo en la descripción.
5. **Nada de secretos en el repo.** Claves en `.env` (ignorado). Documenta variables nuevas en `.env.example`.
6. **Respeta las fuentes:** cada importador declara `source`, `license` y `attribution`, y si su imagen
   puede re-alojarse (`rehost`). Nunca re-alojes imágenes de fuentes con `rehost=False`.
6b. **La web tendrá publicidad (uso comercial).** Una fuente solo se integra si su licencia o sus
   condiciones **permiten el uso comercial** (p. ej. CC BY, ODC-BY, aviso legal que permita la
   reutilización comercial). Si prohíbe el uso comercial o exige permiso (p. ej. «solo uso personal y
   privado»), como mucho se muestra **solo como enlace** a su visor oficial (`image_url=None`,
   `stream_url` = página oficial), sin vídeo, miniaturas ni textos suyos, hasta tener permiso escrito.
   Si no está claro, se pregunta al humano. Anota la decisión en `docs/SPEC.md` (columna «Uso comercial»).
7. **Actualiza `docs/TAREAS.md`** al empezar (estado `en curso`) y al terminar (`en revisión`).
8. Comentarios y docs en español; nombres de código en inglés.

## Contrato `Camera`
| campo | tipo | notas |
|---|---|---|
| id | str | `<source>:<id_origen>`, p. ej. `dgt:176130` |
| name | str | |
| lat, lon | float | WGS84 |
| image_url | str \| null | snapshot fijo original |
| stream_url | str \| null | HLS, YouTube o web oficial |
| source | str | `dgt`, `windy`… |
| rehost | bool | si se pueden generar miniaturas propias |
| altitude | float \| null | metros |
| thumb_url | str \| null | la rellena el worker |
| thumb_updated_at | str \| null | ISO 8601 UTC |

## API
- `GET /api/cameras?bbox=minLon,minLat,maxLon,maxLat&limit=500` → GeoJSON FeatureCollection
- `GET /api/cameras.geojson` → catálogo completo ligero (para clustering)
- `GET /api/cameras/{id}` → detalle
- `POST /api/heartbeat` `{"bbox":[...]}` → marca región activa (lazy polling)
- `GET /api/health`

## Comandos
```bash
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
python -m importers.run dgt          # importa cámaras DGT
uvicorn app.api:app --reload         # API en :8000
python -m worker.capture --loop      # worker de miniaturas
cd ../frontend && python -m http.server 5173   # frontend
pytest -q
```
