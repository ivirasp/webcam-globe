// URL del backend. En local apunta a uvicorn; en producción cámbiala por la de tu API
// (p. ej. https://api.tudominio.com). Si la API no responde, la web usa data/sample.geojson.
const isLocal = ['localhost', '127.0.0.1'].includes(location.hostname);
export const API_BASE = localStorage.getItem('apiBase') ?? (isLocal ? 'http://localhost:8000' : '');

export const ZOOM = {
  clusterMax: 5,   // < 6: clusters
  thumbs: 11,      // ≥ 11: miniaturas por bbox
  heartbeat: 9,    // ≥ 9: avisar al backend de que hay alguien mirando
};
export const MAX_MARKERS = 150;
export const PANEL_REFRESH_MS = 10_000;
export const HEARTBEAT_MS = 60_000;
