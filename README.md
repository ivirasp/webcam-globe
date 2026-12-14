# 🌍 Globo de webcams

Webcams públicas geolocalizadas sobre un globo 3D (MapLibre GL JS): clusters a vista de continente,
puntos a escala regional y miniaturas actualizadas al acercarse. Al hacer clic se abre la imagen o el vídeo en directo.

Este proyecto se desarrolla con **varias IAs coordinadas** (Claude, Gemini y otras gratuitas).
Si eres una IA, empieza por [`AGENTS.md`](AGENTS.md). Si eres humano, lee [`docs/FLUJO_IA.md`](docs/FLUJO_IA.md).

| Documento | Para qué |
|---|---|
| [`docs/SPEC.md`](docs/SPEC.md) | Qué se construye y por qué |
| [`docs/TAREAS.md`](docs/TAREAS.md) | Tablero: tareas y la IA que hace cada una |
| [`AGENTS.md`](AGENTS.md) | Reglas comunes, contrato de datos y API |
| [`CLAUDE.md`](CLAUDE.md) / [`GEMINI.md`](GEMINI.md) | Papel de cada IA |

## Arrancar en local
```bash
cp .env.example .env
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m importers.run dgt        # importa ~cámaras DGT
uvicorn app.api:app --reload       # API en http://localhost:8000
python -m worker.capture --loop    # en otra terminal: miniaturas de las zonas que se están mirando
```
```bash
cd frontend && python -m http.server 5173   # abre http://localhost:5173
```
Sin backend, el frontend funciona en **modo demo** con `frontend/data/sample.geojson`.

## Desplegar (~0 €)
- **Frontend:** GitHub Pages ya está configurado con el workflow `.github/workflows/pages.yml`, que publica `frontend/`.
  Actívalo en *Settings → Pages → Source: GitHub Actions*. Para conectar tu API, edita `API_BASE` en `frontend/config.js`.
- **Backend y worker:** un VPS pequeño o un equipo propio con Cloudflare Tunnel. Por cron:
  `python -m importers.run dgt` una vez al día; `worker.capture --loop` como servicio.
- **Miniaturas:** con `THUMBS_BACKEND=r2` y las credenciales de Cloudflare R2 en `.env`.

## Atribuciones
- Cámaras de tráfico: © Dirección General de Tráfico (DGT), datos abiertos del NAP, licencia CC BY.
- Imágenes de satélite: Esri, Maxar, Earthstar Geographics y la comunidad de usuarios GIS.
- Webcams de Windy (cuando se active): © Windy.com.
