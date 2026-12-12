// Surrounding (outdoor) air on the Live map.
//   Open-Meteo  (no key, called from the browser): CAMS model estimate of PM2.5, PM10, NO2, SO2, O3, CO,
//               dust, aerosol optical depth and AQI at any point. A model, not a measurement.
//   OpenAQ      (/api/openaq, key kept on the server): measured values from nearby monitoring stations.
//   CPCB        (/api/cpcb via data.gov.in, key kept on the server): Indian government station readings.
// /api/* is answered by the Vercel functions (website/api/) on the hosted site and by polso_bridge.py locally.

const OM_URL = 'https://air-quality-api.open-meteo.com/v1/air-quality';
const OM_VARS = ['pm2_5', 'pm10', 'nitrogen_dioxide', 'sulphur_dioxide', 'ozone', 'carbon_monoxide', 'dust', 'aerosol_optical_depth', 'us_aqi', 'european_aqi'];
const OM_LABEL = { pm2_5: 'PM2.5', pm10: 'PM10', nitrogen_dioxide: 'NO₂', sulphur_dioxide: 'SO₂', ozone: 'O₃', carbon_monoxide: 'CO', dust: 'Dust', aerosol_optical_depth: 'Aerosol optical depth', us_aqi: 'US AQI', european_aqi: 'European AQI' };
const STATION_REFRESH_MS = 10 * 60_000, MODEL_REFRESH_MS = 15 * 60_000, MOVE_KM = 5;

// colour bands: India's CPCB National AQI breakpoints for PM2.5 (24-h, µg/m³). A current hourly value
// coloured on a 24-h scale is indicative only; the legend says so.
export const PM25_BANDS = [[30, '#3fae49', 'Good'], [60, '#9acd32', 'Satisfactory'], [90, '#f2c511', 'Moderate'], [120, '#f28c28', 'Poor'], [250, '#e2382f', 'Very poor'], [Infinity, '#8b1a1a', 'Severe']];
export const pm25Band = v => (typeof v === 'number' && Number.isFinite(v) ? PM25_BANDS.find(([max]) => v <= max) : null);

const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = (v, d = 1) => (typeof v === 'number' && Number.isFinite(v) ? v.toFixed(d) : '—');
const km = (a, b, c, d) => { const p = Math.PI / 180, x = Math.sin((c - a) * p / 2) ** 2 + Math.cos(a * p) * Math.cos(c * p) * Math.sin((d - b) * p / 2) ** 2; return 12742 * Math.asin(Math.sqrt(x)); };
// CPCB writes "DD-MM-YYYY HH:MM:SS" in India time; everything else is ISO
const parseWhen = v => { const m = /^(\d{2})-(\d{2})-(\d{4}) (\d{2}):(\d{2}):(\d{2})$/.exec(String(v || '')); return m ? Date.parse(`${m[3]}-${m[2]}-${m[1]}T${m[4]}:${m[5]}:${m[6]}+05:30`) : Date.parse(v); };
const ago = iso => { const t = parseWhen(iso); if (!Number.isFinite(t)) return iso ? esc(iso) : 'time not given'; const m = Math.round((Date.now() - t) / 60000); return m < 1 ? 'just now' : m < 90 ? `${m} min ago` : m < 2880 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`; };

export async function fetchModelPoints(points, vars = OM_VARS) {
  const qs = new URLSearchParams({ latitude: points.map(p => p[0].toFixed(3)).join(','), longitude: points.map(p => p[1].toFixed(3)).join(','), current: vars.join(','), timezone: 'auto' });
  const r = await fetch(`${OM_URL}?${qs}`);
  if (!r.ok) throw new Error(`Open-Meteo HTTP ${r.status}`);
  const j = await r.json();
  return Array.isArray(j) ? j : [j];
}

async function fetchStations(kind, lat, lon) {
  const r = await fetch(`/api/${kind}?lat=${lat.toFixed(2)}&lon=${lon.toFixed(2)}`);
  const ct = r.headers.get('content-type') || '';
  if (!ct.includes('json')) return { error: 'not available on this server', stations: [] };
  const j = await r.json();
  return r.ok ? j : { error: j.error || `HTTP ${r.status}`, stations: [] };
}

const pmOf = st => {
  const v = st.values?.find(x => /^(pm25|pm2\.5)$/i.test(String(x.parameter || '').replace(/[_\s]/g, '')));
  return v ? v.value : null;
};

function modelRows(cur, units) {
  return OM_VARS.filter(k => cur[k] != null).map(k => `<div><span>${OM_LABEL[k]}</span><b>${fmt(cur[k], k === 'aerosol_optical_depth' ? 2 : k.endsWith('aqi') ? 0 : 1)} ${esc(units?.[k] && !k.endsWith('aqi') && k !== 'aerosol_optical_depth' ? units[k] : '')}</b></div>`).join('');
}

function stationPopup(st, kind) {
  const rows = st.values.map(v => `<tr><td>${esc(v.label || v.parameter)}</td><td><b>${fmt(v.value, 1)}</b>${kind === 'cpcb' ? (v.min != null ? ` <small>(${fmt(v.min, 0)}–${fmt(v.max, 0)})</small>` : '') : ` ${esc(v.units || '')}`}</td></tr>`).join('');
  return `<b>${esc(st.name)}</b><br><small>${kind === 'openaq' ? `OpenAQ · ${esc(st.provider || 'provider not given')} · measured` : `CPCB · ${esc(st.city || '')} · measured`}<br>${st.distanceKm != null ? `${fmt(st.distanceKm, 1)} km away · ` : ''}updated ${ago(st.updated)}</small><table class="outdoor-pop">${rows}</table>${kind === 'cpcb' ? '<small>Values exactly as published in the CPCB real-time feed: average (min–max), updated hourly. The feed does not state units.</small>' : ''}`;
}

export function mountOutdoorAir({ map, L, root, getReference, statusText }) {
  const panel = root.querySelector('[data-outdoor-air]');
  const on = { model: true, outdoor: true, openaq: true, cpcb: true };
  root.querySelectorAll('[data-map-layer="model"],[data-map-layer="openaq"],[data-map-layer="cpcb"]').forEach(i => { on[i.dataset.mapLayer] = i.checked; });
  const groups = { model: L.layerGroup(), outdoor: L.layerGroup(), openaq: L.layerGroup(), cpcb: L.layerGroup() };
  Object.entries(groups).forEach(([k, g]) => { if (on[k]) g.addTo(map); });
  const data = { point: null, pointAt: 0, pointRef: null, openaq: null, cpcb: null, stationRef: null, stationAt: 0, errors: {} };
  let disposed = false, gridTimer = null, gridKey = '', fitted = false;

  const render = () => {
    if (!panel || disposed) return;
    const ref = data.pointRef, cur = data.point?.current, units = data.point?.current_units;
    const node = getReference().nodePm25;
    const all = [...(data.openaq?.stations || []).map(s => ({ ...s, net: 'OpenAQ' })), ...(data.cpcb?.stations || []).map(s => ({ ...s, net: 'CPCB' }))].sort((a, b) => a.distanceKm - b.distanceKm);
    const nearestPm = all.find(s => pmOf(s) != null);
    const band = pm25Band(cur?.pm2_5);
    const notSetUp = kind => /not set up|missing|not available on this server|no .* key/i.test(data.errors[kind] || '');
    // a station network without an API key simply is not offered (no checkbox, no error line)
    ['openaq', 'cpcb'].forEach(k => { const i = root.querySelector(`[data-map-layer="${k}"]`); const l = i?.closest('label'); if (l) l.style.display = notSetUp(k) ? 'none' : ''; });
    const netNote = (kind, label) => notSetUp(kind) ? '' : data.errors[kind] ? `<li class="muted">${label}: ${esc(data.errors[kind])}</li>` : data[kind] ? `<li>${label}: ${data[kind].stations.length} station${data[kind].stations.length === 1 ? '' : 's'} within ${data[kind].radiusKm} km</li>` : `<li class="muted">${label}: loading…</li>`;
    panel.innerHTML = `<div class="panel-head"><div><div class="panel-title">Surrounding outdoor air</div><div class="panel-sub">${ref ? `OUTDOOR · AROUND ${fmt(ref[0], 3)}°, ${fmt(ref[1], 3)}° · ${esc(getReference().label)}` : 'WAITING FOR A POSITION OR MAP VIEW'}</div></div>${band ? `<span class="outdoor-band" style="--band:${band[1]}">Outdoor model: ${band[2]}</span>` : ''}</div>
<div class="outdoor-compare">
 <div><span>PolSo node PM2.5</span><b>${fmt(node, 1)}<small> µg/m³</small></b><em>measured here · ${node == null ? 'no packet' : 'live'}</em></div>
 <div><span>Outdoor model PM2.5</span><b>${fmt(cur?.pm2_5, 1)}<small> µg/m³</small></b><em>Open-Meteo / CAMS · ${cur?.time ? `model hour ${esc(cur.time.replace('T', ' '))}` : data.errors.model ? 'unavailable' : 'loading'}</em></div>
 ${notSetUp('openaq') && notSetUp('cpcb') ? '' : `<div><span>Nearest station PM2.5</span><b>${fmt(nearestPm ? pmOf(nearestPm) : null, 1)}<small> µg/m³</small></b><em>${nearestPm ? `measured · ${esc(nearestPm.net)} · ${esc(nearestPm.name)} · ${fmt(nearestPm.distanceKm, 1)} km · ${ago(nearestPm.updated)}` : 'no station PM2.5 nearby'}</em></div>`}
</div>
${cur ? `<div class="outdoor-title">Model estimate at this point <small>(Open-Meteo, CAMS ≈ 10–45 km grid, not a monitor)</small></div><div class="sensor-value-grid outdoor-grid">${modelRows(cur, units)}</div>` : `<p class="small-note">${esc(data.errors.model || 'Loading the model estimate…')}</p>`}
${notSetUp('openaq') && notSetUp('cpcb') ? '' : `<div class="outdoor-title">Monitoring stations nearby <small>(measured)</small></div>`}
${notSetUp('openaq') && notSetUp('cpcb') ? '' : all.length ? `<div class="outdoor-stations">${all.slice(0, 8).map(s => `<button type="button" data-outdoor-station="${esc(s.net)}|${s.latitude}|${s.longitude}"><span class="net ${s.net === 'CPCB' ? 'cpcb' : 'openaq'}">${s.net}</span><b>${esc(s.name)}</b><small>${fmt(s.distanceKm, 1)} km · ${ago(s.updated)}${pmOf(s) != null ? ` · PM2.5 ${fmt(pmOf(s), 0)}` : ''}</small></button>`).join('')}</div>` : '<p class="small-note">No station readings near this point yet.</p>'}
<ul class="outdoor-notes">${netNote('openaq', 'OpenAQ')}${netNote('cpcb', 'CPCB (data.gov.in)')}<li>Round markers with names are <b>measured</b> stations (PM2.5 shown). Plain numbers on the grid are the outdoor PM2.5 <b>model estimate</b> (µg/m³). Click a station for all its pollutants, or anywhere for the model.</li></ul>
<div class="location-boundary">Outdoor values describe the air around the node. They are context, not a check of the node: indoor air, a sensor 1 m from a source and a city station 5 km away measure different air.</div>`;
  };


  const drawBadge = () => {
    groups.outdoor.clearLayers();
    const ref = data.pointRef, cur = data.point?.current;
    if (!ref || !cur || !on.outdoor) return;
    const band = pm25Band(cur.pm2_5);
    const item = (k, lab, d = 0) => cur[k] != null ? `<span><i>${lab}</i>${fmt(cur[k], d)}</span>` : '';
    const html = `<div class="oa-badge" style="--band:${band ? band[1] : '#6c7a89'}"><div class="oa-badge-head"><b>${fmt(cur.pm2_5, 0)}</b><small>µg/m³ PM2.5 outdoor<br>${band ? band[2] : ''}</small></div><div class="oa-badge-row">${item('pm10', 'PM10')}${item('nitrogen_dioxide', 'NO₂')}${item('ozone', 'O₃')}${item('carbon_monoxide', 'CO')}${item('us_aqi', 'AQI')}</div><em>model estimate · Open-Meteo</em></div>`;
    L.marker(ref, { icon: L.divIcon({ className: 'oa-badge-icon', html, iconSize: null, iconAnchor: [-14, 40] }), interactive: false, keyboard: false, zIndexOffset: 500 }).addTo(groups.outdoor);
  };

  const drawStations = kind => {
    const g = groups[kind]; g.clearLayers();
    for (const st of data[kind]?.stations || []) {
      const pm = pmOf(st), band = pm25Band(pm);
      const short = String(st.name || '').replace(/,.*$/, '').replace(/\s*-\s*[A-Z]+$/, '');
      const html = `<div class="oa-station ${kind}" style="--band:${band ? band[1] : '#6c7a89'}"><b>${pm != null ? fmt(pm, 0) : '—'}</b><span>${esc(short)}</span></div>`;
      L.marker([st.latitude, st.longitude], { icon: L.divIcon({ className: 'oa-station-icon', html, iconSize: null, iconAnchor: [14, 14] }), bubblingMouseEvents: false, zIndexOffset: 400 })
        .bindPopup(stationPopup(st, kind), { maxWidth: 290 }).addTo(g);
    }
  };

  const loadPoint = async ref => {
    try { const [p] = await fetchModelPoints([ref]); data.point = p; data.pointAt = Date.now(); delete data.errors.model; }
    catch (e) { data.errors.model = `Open-Meteo unavailable (${e.message})`; }
    drawBadge(); render();
  };
  const loadStations = async (ref, kinds = ['openaq', 'cpcb']) => {
    await Promise.all(kinds.map(async kind => {
      try { const r = await fetchStations(kind, ref[0], ref[1]); data[kind] = r.error ? null : r; if (r.error) data.errors[kind] = r.error; else delete data.errors[kind]; }
      catch (e) { data[kind] = null; data.errors[kind] = e.message; }
      drawStations(kind);
    }));
    const r = getReference();
    if (!fitted && r.fromDevice) {
      const near = [...(data.openaq?.stations || []), ...(data.cpcb?.stations || [])].sort((a, b) => a.distanceKm - b.distanceKm).slice(0, 3);
      if (near.length) { fitted = true; map.fitBounds(L.latLngBounds([r.point, ...near.map(s => [s.latitude, s.longitude])]), { padding: [60, 60], maxZoom: 14 }); }
    }
    render();
  };

  const refresh = (force = false) => {
    if (disposed) return;
    const { point: ref } = getReference();
    if (!ref) return render();
    const moved = !data.pointRef || km(data.pointRef[0], data.pointRef[1], ref[0], ref[1]) > MOVE_KM;
    if (force || moved || Date.now() - data.pointAt > MODEL_REFRESH_MS) { data.pointRef = ref; loadPoint(ref); }
    const sMoved = !data.stationRef || km(data.stationRef[0], data.stationRef[1], ref[0], ref[1]) > MOVE_KM;
    if (force || sMoved || Date.now() - data.stationAt > STATION_REFRESH_MS) { data.stationRef = ref; data.stationAt = Date.now(); loadStations(ref); }
    render();
  };

  const loadGrid = async () => {
    if (!on.model || disposed) return;
    const b = map.getBounds(), n = 6;
    // the model grid is ~10-45 km; never sample closer than 0.05° (~5 km), centre the samples on the view
    let dLat = Math.max((b.getNorth() - b.getSouth()) / n, 0.05), dLon = Math.max((b.getEast() - b.getWest()) / n, 0.05);
    const c = b.getCenter(), s = c.lat - dLat * n / 2, w = c.lng - dLon * n / 2;
    const key = [s, w, dLat, dLon].map(x => x.toFixed(2)).join('|');
    if (key === gridKey) return; gridKey = key;
    const cells = [];
    for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
      const lat = s + (i + .5) * dLat, lon = w + (j + .5) * dLon;
      if (lat > -85 && lat < 85) cells.push([lat, ((lon + 540) % 360) - 180, lat - dLat / 2, lon - dLon / 2, lat + dLat / 2, lon + dLon / 2]);
    }
    try {
      const res = await fetchModelPoints(cells.map(c => [c[0], c[1]]), ['pm2_5', 'us_aqi']);
      if (disposed || !on.model) return;
      groups.model.clearLayers(); statusText?.('Numbers = outdoor PM2.5 model estimate, µg/m³ (Open-Meteo / CAMS).');
      res.forEach((r, k) => {
        const v = r?.current?.pm2_5, band = pm25Band(v), c = cells[k];
        if (!band) return;
        L.rectangle([[c[2], c[3]], [c[4], c[5]]], { color: band[1], weight: 1, opacity: .35, fillColor: band[1], fillOpacity: .22, interactive: false }).addTo(groups.model);
        L.marker([c[0], c[1]], { icon: L.divIcon({ className: 'oa-cell', html: `<span style="--band:${band[1]}">${fmt(v, 0)}</span>`, iconSize: [40, 20], iconAnchor: [20, 10] }), interactive: false, keyboard: false }).addTo(groups.model);
      });
    } catch (e) { statusText?.(`Model grid unavailable: ${e.message}`); gridKey = ''; }
  };
  const onMove = () => { clearTimeout(gridTimer); gridTimer = setTimeout(() => { loadGrid(); if (!getReference().fromDevice) refresh(); }, 900); };

  const onMapClick = async ev => {
    const { lat, lng } = ev.latlng;
    const pop = L.popup({ maxWidth: 280 }).setLatLng(ev.latlng).setContent('Loading the model estimate…').openOn(map);
    try {
      const [p] = await fetchModelPoints([[lat, ((lng + 540) % 360) - 180]]);
      const band = pm25Band(p.current?.pm2_5);
      pop.setContent(`<b>Model estimate here</b><br><small>${fmt(lat, 4)}°, ${fmt(lng, 4)}° · Open-Meteo (CAMS), not a monitor</small>${band ? `<div class="outdoor-pop-band" style="--band:${band[1]}">PM2.5 ${band[2]}</div>` : ''}<div class="sensor-value-grid outdoor-grid compact">${modelRows(p.current || {}, p.current_units)}</div>`);
    } catch (e) { pop.setContent(`Model estimate unavailable (${esc(e.message)})`); }
  };

  const onLayer = ev => {
    const input = ev.target.closest('[data-map-layer]'); if (!input || !(input.dataset.mapLayer in groups)) return;
    const k = input.dataset.mapLayer; on[k] = input.checked;
    if (on[k]) { groups[k].addTo(map); if (k === 'model') { gridKey = ''; loadGrid(); } if (k === 'outdoor') drawBadge(); } else map.removeLayer(groups[k]);
  };
  const onPanelClick = ev => {
    const b = ev.target.closest('[data-outdoor-station]'); if (!b) return;
    const [, la, lo] = b.dataset.outdoorStation.split('|').map(Number);
    map.setView([la, lo], Math.max(map.getZoom(), 12));
    for (const g of Object.values(groups)) g.eachLayer(m => { const p = m.getLatLng?.(); if (p && Math.abs(p.lat - la) < 1e-6 && Math.abs(p.lng - lo) < 1e-6) m.openPopup(); });
  };

  map.on('moveend', onMove); map.on('click', onMapClick);
  root.addEventListener('change', onLayer); panel?.addEventListener('click', onPanelClick);
  const timer = setInterval(() => refresh(), 60_000);
  refresh(); loadGrid();
  let lastUpdate = 0;
  return {
    update: () => { if (Date.now() - lastUpdate > 5000) { lastUpdate = Date.now(); refresh(); } },
    destroy() { disposed = true; clearInterval(timer); clearTimeout(gridTimer); map.off('moveend', onMove); map.off('click', onMapClick); root.removeEventListener('change', onLayer); panel?.removeEventListener('click', onPanelClick); }
  };
}
