import { API_BASE, ZOOM, MAX_MARKERS, PANEL_REFRESH_MS, HEARTBEAT_MS } from './config.js';

const ESRI_ATTR = 'Imágenes: Esri, Maxar, Earthstar Geographics y la comunidad GIS';

const map = new maplibregl.Map({
  container: 'map',
  hash: true, // URL compartible: #zoom/lat/lon
  center: [-3.7, 40.4],
  zoom: 2.2,
  maxPitch: 70,
  style: {
    version: 8,
    glyphs: 'https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf',
    sources: {
      esri: {
        type: 'raster', tileSize: 256, maxzoom: 19, attribution: ESRI_ATTR,
        tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'],
      },
      labels: {
        type: 'raster', tileSize: 256, maxzoom: 19,
        tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}'],
      },
    },
    layers: [
      { id: 'esri', type: 'raster', source: 'esri' },
      { id: 'labels', type: 'raster', source: 'labels', paint: { 'raster-opacity': 0.85 } },
    ],
  },
});

map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), 'top-right');
map.addControl(new maplibregl.GlobeControl(), 'top-right');
map.addControl(new maplibregl.GeolocateControl({ fitBoundsOptions: { maxZoom: 11 } }), 'top-right');

map.on('style.load', () => {
  map.setProjection({ type: 'globe' });
});

// ---------- Datos ----------
let offline = false;   // true = sin backend: catálogo estático (data/cameras.geojson o sample.geojson)
let sample = null;     // FeatureCollection estático en modo sin API
let sources = {};      // data/sources.json: {source: {name, attribution, license, url}}
const OFFLINE_MAX_MARKERS = 60; // no saturar a la DGT con peticiones de imágenes

async function getJSON(url, opts) {
  const r = await fetch(url, opts);
  if (!r.ok) throw new Error(`${r.status} ${url}`);
  return r.json();
}

async function loadCatalogue() {
  try {
    return await getJSON(`${API_BASE}/api/cameras.geojson`);
  } catch {
    offline = true;
    sources = await getJSON('data/sources.json').catch(() => ({}));
    try {
      sample = await getJSON('data/cameras.geojson');
      const d = sample.generated_at ? new Date(sample.generated_at).toLocaleDateString() : '?';
      showStatus(`Catálogo del ${d}: ${sample.features.length} cámaras`);
    } catch {
      sample = await getJSON('data/sample.geojson');
      showStatus('Modo demo: sin conexión con la API, datos de ejemplo');
    }
    return sample;
  }
}

async function camerasInBBox(b) {
  if (offline) {
    const c = map.getCenter().wrap(); // longitud normalizada a [-180, 180]
    const dist = f => (f.geometry.coordinates[0] - c.lng) ** 2 + (f.geometry.coordinates[1] - c.lat) ** 2;
    return sample.features.filter(f => {
      const [x, y] = f.geometry.coordinates;
      const inLon = b[0] <= b[2] ? x >= b[0] && x <= b[2] : x >= b[0] || x <= b[2];
      return inLon && y >= b[1] && y <= b[3];
    }).sort((a, b2) => dist(a) - dist(b2)); // las más cercanas al centro primero
  }
  const fc = await getJSON(`${API_BASE}/api/cameras?bbox=${b.map(n => n.toFixed(4)).join(',')}&limit=${MAX_MARKERS}`);
  return fc.features;
}

async function getCamera(id) {
  if (offline) return sample.features.find(f => f.properties.id === id);
  return getJSON(`${API_BASE}/api/cameras/${encodeURIComponent(id)}`);
}

function absUrl(u) {
  if (!u) return null;
  return u.startsWith('/') ? API_BASE + u : u;
}

function viewBBox() {
  const b = map.getBounds();
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const wrap = lon => ((lon + 540) % 360) - 180;
  return [wrap(b.getWest()), clamp(b.getSouth(), -90, 90), wrap(b.getEast()), clamp(b.getNorth(), -90, 90)];
}

// ---------- Capas ----------
map.on('load', async () => {
  const data = await loadCatalogue();
  map.addSource('cams', {
    type: 'geojson', data, cluster: true, clusterMaxZoom: ZOOM.clusterMax, clusterRadius: 50,
  });

  map.addLayer({
    id: 'clusters', type: 'circle', source: 'cams', filter: ['has', 'point_count'],
    paint: {
      'circle-color': ['step', ['get', 'point_count'], '#4cc3ff', 50, '#ffb547', 300, '#ff5d73'],
      'circle-radius': ['step', ['get', 'point_count'], 16, 50, 22, 300, 30],
      'circle-stroke-width': 2, 'circle-stroke-color': '#fff', 'circle-opacity': 0.9,
    },
  });
  map.addLayer({
    id: 'cluster-count', type: 'symbol', source: 'cams', filter: ['has', 'point_count'],
    layout: { 'text-field': ['get', 'point_count_abbreviated'], 'text-font': ['Open Sans Semibold'], 'text-size': 13 },
    paint: { 'text-color': '#0b1220' },
  });
  map.addLayer({
    id: 'points', type: 'circle', source: 'cams', filter: ['!', ['has', 'point_count']],
    maxzoom: ZOOM.thumbs,
    paint: {
      'circle-color': '#4cc3ff', 'circle-stroke-color': '#fff', 'circle-stroke-width': 1.5,
      'circle-radius': ['interpolate', ['linear'], ['zoom'], 4, 3, 10, 7],
    },
  });

  map.on('click', 'clusters', async e => {
    const f = e.features[0];
    const zoom = await map.getSource('cams').getClusterExpansionZoom(f.properties.cluster_id);
    map.easeTo({ center: f.geometry.coordinates, zoom });
  });
  map.on('click', 'points', e => openCamera(e.features[0].properties.id));
  for (const l of ['clusters', 'points']) {
    map.on('mouseenter', l, () => (map.getCanvas().style.cursor = 'pointer'));
    map.on('mouseleave', l, () => (map.getCanvas().style.cursor = ''));
  }

  map.on('moveend', onMoveEnd);
  onMoveEnd();

  const camParam = new URLSearchParams(location.search).get('cam');
  if (camParam) openCamera(camParam);
});

// ---------- Miniaturas por bbox (zoom cercano) ----------
const markers = new Map(); // id -> Marker
let moveSeq = 0;

async function onMoveEnd() {
  heartbeat();
  const seq = ++moveSeq;
  if (map.getZoom() < ZOOM.thumbs) {
    clearMarkers();
    return;
  }
  let feats;
  try {
    feats = await camerasInBBox(viewBBox());
  } catch (e) {
    console.warn(e);
    return;
  }
  if (seq !== moveSeq) return; // el usuario ya se ha movido otra vez
  const keep = new Set();
  for (const f of feats.slice(0, offline ? OFFLINE_MAX_MARKERS : MAX_MARKERS)) {
    const p = f.properties;
    keep.add(p.id);
    const thumb = absUrl(p.thumb_url) || (offline ? p.image_url : null);
    const existing = markers.get(p.id);
    if (existing) {
      const img = existing.getElement().querySelector('img');
      if (img && thumb && img.src !== thumb) img.src = thumb;
      continue;
    }
    markers.set(p.id, new maplibregl.Marker({ element: thumbEl(p, thumb) })
      .setLngLat(f.geometry.coordinates).addTo(map));
  }
  for (const [id, m] of markers) if (!keep.has(id)) { m.remove(); markers.delete(id); }
}

function thumbEl(p, thumb) {
  const el = document.createElement('button');
  el.className = 'thumb' + (thumb ? '' : ' nothumb');
  el.title = p.name;
  el.setAttribute('aria-label', `Abrir cámara ${p.name}`);
  if (thumb) {
    const img = document.createElement('img');
    img.loading = 'lazy';
    img.alt = '';
    img.src = thumb;
    img.onerror = () => { el.classList.add('nothumb'); img.remove(); el.textContent = '📷'; };
    el.append(img);
  } else {
    el.textContent = '📷';
  }
  el.addEventListener('click', ev => { ev.stopPropagation(); openCamera(p.id); });
  return el;
}

function clearMarkers() {
  for (const m of markers.values()) m.remove();
  markers.clear();
}

// ---------- Lazy polling: avisar de la zona que se está mirando ----------
let lastBeat = 0;
function heartbeat(force = false) {
  if (offline || map.getZoom() < ZOOM.heartbeat) return;
  const now = Date.now();
  if (!force && now - lastBeat < 20_000) return;
  lastBeat = now;
  fetch(`${API_BASE}/api/heartbeat`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ bbox: viewBBox() }),
  }).catch(() => {});
}
setInterval(() => document.visibilityState === 'visible' && heartbeat(true), HEARTBEAT_MS);

// ---------- Panel en vivo ----------
const panel = document.getElementById('panel');
const media = document.getElementById('panel-media');
let refreshTimer = null;
let current = null;

async function openCamera(id) {
  let f;
  try { f = await getCamera(id); } catch { f = null; }
  if (!f) { showStatus('Cámara no encontrada', 3000); return; }
  current = f;
  const p = f.properties;
  const [lon, lat] = f.geometry.coordinates;

  document.getElementById('panel-title').textContent = p.name;
  renderMedia(p);

  const info = document.getElementById('panel-info');
  info.replaceChildren();
  const extra = p.extra || {};
  const rows = [
    ['Fuente', p.source?.toUpperCase()],
    ['Ubicación', [extra.province || p.province, extra.city || p.city, extra.country].filter(Boolean).join(', ') || null],
    ['Coordenadas', `${lat.toFixed(4)}, ${lon.toFixed(4)}`],
    ['Altitud', p.altitude != null ? `${Math.round(p.altitude)} m` : null],
    ['Miniatura', p.thumb_updated_at ? new Date(p.thumb_updated_at).toLocaleString() : null],
  ];
  for (const [k, v] of rows) {
    if (!v) continue;
    const dt = document.createElement('dt'); dt.textContent = k;
    const dd = document.createElement('dd'); dd.textContent = v;
    info.append(dt, dd);
  }
  const src = document.getElementById('panel-source');
  const official = p.stream_url || extra.source_url || p.image_url;
  src.hidden = !official;
  if (official) src.href = official;
  document.getElementById('panel-attribution').textContent = p.attribution || sources[p.source]?.attribution || extra.attribution || '';

  const url = new URL(location.href);
  url.searchParams.set('cam', id);
  history.replaceState(null, '', url);

  panel.classList.add('open');
  panel.setAttribute('aria-hidden', 'false');
  document.getElementById('panel-close').focus();
  if (map.getZoom() < 9) map.flyTo({ center: [lon, lat], zoom: 12 });
}

function renderMedia(p) {
  clearInterval(refreshTimer);
  media.replaceChildren();
  const s = p.stream_url || '';
  const yt = s.match(/(?:youtube\.com\/(?:watch\?v=|live\/|embed\/)|youtu\.be\/)([\w-]{11})/);
  if (yt) {
    const f = document.createElement('iframe');
    f.src = `https://www.youtube-nocookie.com/embed/${yt[1]}?autoplay=1&mute=1`;
    f.allow = 'autoplay; encrypted-media; picture-in-picture';
    f.allowFullscreen = true;
    media.append(f);
    return;
  }
  if (s.endsWith('.m3u8')) {
    playHls(s);
    return;
  }
  if (p.image_url) {
    const img = document.createElement('img');
    img.alt = p.name;
    const load = () => { img.src = p.image_url + (p.image_url.includes('?') ? '&' : '?') + 't=' + Date.now(); };
    img.onerror = () => msg('La imagen no está disponible ahora mismo.');
    load();
    media.append(img);
    refreshTimer = setInterval(() => document.visibilityState === 'visible' && load(), PANEL_REFRESH_MS);
    return;
  }
  msg(s ? 'Esta cámara se ve en la web de la fuente (enlace abajo).' : 'Sin imagen disponible.');
}

async function playHls(src) {
  const v = document.createElement('video');
  v.controls = true; v.muted = true; v.autoplay = true; v.playsInline = true;
  media.append(v);
  if (v.canPlayType('application/vnd.apple.mpegurl')) { v.src = src; return; }
  if (!window.Hls) {
    await new Promise((ok, ko) => {
      const s = document.createElement('script');
      s.src = 'https://cdn.jsdelivr.net/npm/hls.js@1/dist/hls.min.js';
      s.onload = ok; s.onerror = ko;
      document.head.append(s);
    }).catch(() => msg('No se pudo cargar el reproductor de vídeo.'));
    if (!window.Hls) return;
  }
  const hls = new window.Hls();
  hls.loadSource(src);
  hls.attachMedia(v);
}

function msg(text) {
  const d = document.createElement('div');
  d.className = 'msg';
  d.textContent = text;
  media.replaceChildren(d);
}

function closePanel() {
  clearInterval(refreshTimer);
  media.replaceChildren();
  panel.classList.remove('open');
  panel.setAttribute('aria-hidden', 'true');
  current = null;
  const url = new URL(location.href);
  url.searchParams.delete('cam');
  history.replaceState(null, '', url);
}

document.getElementById('panel-close').addEventListener('click', closePanel);
document.addEventListener('keydown', e => e.key === 'Escape' && current && closePanel());

document.getElementById('panel-share').addEventListener('click', async () => {
  const url = location.href;
  try {
    if (navigator.share) await navigator.share({ title: current?.properties.name, url });
    else { await navigator.clipboard.writeText(url); showStatus('Enlace copiado', 2000); }
  } catch { /* cancelado */ }
});

// ---------- Utilidades ----------
let statusTimer;
function showStatus(text, ms) {
  const el = document.getElementById('status');
  el.textContent = text;
  el.hidden = false;
  clearTimeout(statusTimer);
  if (ms) statusTimer = setTimeout(() => (el.hidden = true), ms);
}

if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
