import { getLiveState, selectObservation, subscribeLive, POSITION_SOURCE } from '../../live/store.js';
import { mountOutdoorAir } from './outdoor-air.js';

let leafletLoad;
const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;' }[c]));
const number = (value, digits = 5) => typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '—';
const time = value => value && Number.isFinite(Date.parse(value)) ? new Date(value).toLocaleString() : '—';

function loadLeaflet() {
  if (window.L) return Promise.resolve(window.L);
  if (leafletLoad) return leafletLoad;
  leafletLoad = new Promise((resolve, reject) => {
    if (!document.querySelector('link[data-live-leaflet]')) {
      const css = document.createElement('link'); css.rel = 'stylesheet'; css.href = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css'; css.dataset.liveLeaflet = 'yes'; document.head.append(css);
    }
    const script = document.createElement('script'); script.src = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js'; script.async = true;
    script.onload = () => window.L ? resolve(window.L) : reject(new Error('Leaflet loaded without a global API.'));
    script.onerror = () => reject(new Error('The map library could not be loaded.'));
    document.head.append(script);
  });
  return leafletLoad;
}

export function mountLiveMap(root) {
  if (!root) return { update() {}, destroy() {} };
  let disposed = false, outdoor = null, map = null, deviceMarker = null, accuracyCircle = null, routeLine = null, library = null, filterMs = 86_400_000, autoCentered = false;
  const sampleMarkers = new Map();
  const layers = { device: true, samples: true, route: true };
  const statusEl = root.querySelector('[data-live-map-status]');
  const inspector = root.querySelector('[data-map-inspector]');
  const evidenceEl = root.querySelector('[data-map-evidence]');
  const badgeEl = root.querySelector('[data-map-selected-badge]');
  const timeSelect = root.querySelector('[data-map-time]');

  const renderSelected = state => {
    const selected = state.observations.find(item => item.id === state.selectedObservationId) || state.observations.at(-1) || null;
    if (!selected) {
      inspector.innerHTML = '<div class="empty-state compact"><b>NO SAMPLE SELECTED</b><p>A sample requires complete PM1/PM2.5/PM10 values, valid GPS and a unique explicit time window.</p></div>';
      evidenceEl.textContent = state.evidence === 'TEST_FIXTURE' ? 'TEST FIXTURE · NO SAMPLE SELECTED' : 'NO LOCATION-LINKED SAMPLE';
      badgeEl.innerHTML = '<span class="evidence not-connected">NOT CONNECTED</span>';
      return;
    }
    const attributed = selected.attribution;
    evidenceEl.textContent = selected.provenance === 'TEST_FIXTURE' ? 'TEST FIXTURE · SYNTHETIC ROUTE' : selected.quality;
    badgeEl.innerHTML = selected.provenance === 'TEST_FIXTURE' ? '<span class="evidence demo-data">TEST FIXTURE</span>' : '<span class="evidence live-measured">LIVE MEASURED</span>';
    inspector.innerHTML = `<div class="selected-sample-title"><b>${escape(selected.id)}</b><span>${escape(selected.quality)}</span></div><div class="sample-location">${selected.gps ? `<b>${number(selected.gps.latitudeDeg)}°, ${number(selected.gps.longitudeDeg)}°</b><small>${time(selected.timestamp)} · ${escape(POSITION_SOURCE[selected.gps.source] || 'POSITION')}${selected.gps.accuracyM != null ? ` · ±${number(selected.gps.accuracyM, 0)} m` : ''}</small>` : `<b>NO POSITION</b><small>${time(selected.timestamp)} · this sample has no position, so it is not drawn on the map</small>`}</div><div class="sample-reading-grid">${[['PM1',selected.pm.pm1UgM3,'µg/m³'],['PM2.5',selected.pm.pm25UgM3,'µg/m³'],['PM10',selected.pm.pm10UgM3,'µg/m³'],['Raw gas resistance',selected.bme688.gasResistanceOhm,'Ω'],['Temperature',selected.bme688.temperatureC,'°C'],['Humidity',selected.bme688.relativeHumidityPct,'%'],['Pressure',selected.bme688.pressureHpa,'hPa']].map(([name,value,unit])=>`<div><span>${name}</span><b>${number(value, 2)} ${value==null?'':unit}</b></div>`).join('')}</div><div class="sample-prediction"><span>SOURCE ATTRIBUTION</span><b>${attributed?`${escape(attributed.category.replaceAll('_',' ').toUpperCase())} · MODEL PREDICTION`:'NOT AVAILABLE'}</b><small>${attributed?`Confidence ${attributed.confidence==null?'NOT SUPPLIED':`${number(attributed.confidence*100,1)}%`} · model ${escape(attributed.modelVersion||'not provided')}`:'No classifier output was present in this sample.'} This is not a verified emitter identity.</small></div><span class="sample-provenance">${escape(selected.provenance)} · ${time(selected.windowStart)} – ${time(selected.timestamp)}</span>`;
  };

  const updateMap = state => {
    if (!map || !library) return;
    const L = library, ageStatus = state.gpsStatus;
    const visibleObservations = state.observations.filter(item => item.gps && (filterMs === 'all' || Date.now() - Date.parse(item.timestamp) <= Number(filterMs)));
    if (state.currentPosition) {
      const point = [state.currentPosition.latitudeDeg, state.currentPosition.longitudeDeg];
      const stale = ageStatus.includes('STALE') || ageStatus.includes('NO FIX');
      const options = { radius: 9, color: stale ? '#ffd07a' : '#40f0bd', weight: 3, fillColor: stale ? '#ad7622' : '#11aa8d', fillOpacity: .9, className: stale ? 'map-device-marker stale' : 'map-device-marker' };
      const acc = state.currentPosition.accuracyM;
      if (acc != null && acc > 0) {
        if (!accuracyCircle) accuracyCircle = L.circle(point, { radius: acc, color: '#40f0bd', weight: 1, opacity: .6, fillColor: '#40f0bd', fillOpacity: .08, interactive: false });
        accuracyCircle.setLatLng(point).setRadius(acc);
        if (layers.device) accuracyCircle.addTo(map); else map.removeLayer(accuracyCircle);
      } else if (accuracyCircle) map.removeLayer(accuracyCircle);
      if (!deviceMarker) deviceMarker = L.circleMarker(point, { ...options, bubblingMouseEvents: false }).addTo(map);
      else deviceMarker.setLatLng(point).setStyle(options);
      const freshness = state.freshness === 'STALE DATA' ? ' · STALE PACKET' : '';
      deviceMarker.bindPopup(`<b>PolSo node (on this laptop)</b><br>${escape(state.connectionStatus)}${freshness}<br>${escape(POSITION_SOURCE[state.currentPosition.source] || 'Position')}<br>Position time: ${time(state.currentPosition.timestamp)}<br>Accuracy: ${state.currentPosition.accuracyM == null ? 'not reported' : `±${number(state.currentPosition.accuracyM, 0)} m (circle)`}<br><small>Where the node is · not an emitter location</small>`);
      if (layers.device) deviceMarker.addTo(map); else map.removeLayer(deviceMarker);
    } else if (deviceMarker) map.removeLayer(deviceMarker);

    const ids = new Set(visibleObservations.map(item => item.id));
    for (const [id, marker] of sampleMarkers) if (!ids.has(id)) { map.removeLayer(marker); sampleMarkers.delete(id); }
    for (const item of visibleObservations) {
      let marker = sampleMarkers.get(item.id);
      if (!marker) {
        marker = L.circleMarker([item.gps.latitudeDeg, item.gps.longitudeDeg], { radius: 6, color: '#b59aff', weight: 2, bubblingMouseEvents: false, fillColor: item.provenance === 'TEST_FIXTURE' ? '#7b5dd1' : '#5c9eea', fillOpacity: .9 }).bindPopup(`<b>${escape(item.id)}</b><br>${item.provenance === 'TEST_FIXTURE' ? 'TEST FIXTURE' : 'LIVE MEASURED'}<br>${time(item.timestamp)}<br>PM2.5: ${number(item.pm.pm25UgM3, 1)} µg/m³<br><small>Sample point, not emitter position</small>`);
        marker.on('click', () => selectObservation(item.id));
        sampleMarkers.set(item.id, marker);
      } else marker.setLatLng([item.gps.latitudeDeg, item.gps.longitudeDeg]);
      if (layers.samples) marker.addTo(map); else map.removeLayer(marker);
    }
    if (routeLine) map.removeLayer(routeLine);
    const visibleRoute = state.route.filter(point => filterMs === 'all' || Date.now() - Date.parse(point.timestamp) <= Number(filterMs));
    if (visibleRoute.length > 1) {
      routeLine = L.polyline(visibleRoute.map(point => [point.latitudeDeg, point.longitudeDeg]), { color: '#48cbbc', weight: 3, opacity: .85, dashArray: state.evidence === 'TEST_FIXTURE' ? '7 7' : null });
      if (layers.route) routeLine.addTo(map);
    }
    if (!autoCentered) {
      const positions = [
        ...visibleObservations.map(item => [item.gps.latitudeDeg, item.gps.longitudeDeg]),
        ...visibleRoute.map(point => [point.latitudeDeg, point.longitudeDeg]),
        ...(state.currentPosition ? [[state.currentPosition.latitudeDeg, state.currentPosition.longitudeDeg]] : [])
      ];
      if (positions.length > 1) {
        map.fitBounds(L.latLngBounds(positions), { padding: [90, 90], maxZoom: 16, animate: false });
        autoCentered = true;
      } else if (positions.length === 1) {
        map.setView(positions[0], 15, { animate: false });
        autoCentered = true;
      }
    }
    if (!state.currentPosition && visibleObservations.length === 0) statusEl.textContent = 'Basemap is available. No device fix or location-linked observation is connected.';
    else if (state.evidence === 'TEST_FIXTURE') statusEl.textContent = `${visibleObservations.length} synthetic test samples · fixture coordinates are not a device location.`;
    else statusEl.textContent = `${state.gpsStatus} · position from ${time(state.currentPosition?.timestamp)} · ${visibleObservations.length} samples (a stationary laptop puts them on one spot).`;
    if (deviceMarker && state.currentPosition) deviceMarker.setStyle({ opacity: layers.device ? 1 : 0, fillOpacity: layers.device ? .9 : 0 });
    renderSelected(state);
    outdoor?.update();
  };

  const ensureMap = () => loadLeaflet().then(L => {
    if (disposed || !root.isConnected || map) return;
    library = L;
    map = L.map(root.querySelector('#live-map-canvas'), { center: [15, 0], zoom: 2, zoomControl: true, preferCanvas: false, attributionControl: true, worldCopyJump: true });
    const tileUrl = window.POLSO_MAP_TILE_URL || 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
    L.tileLayer(tileUrl, { minZoom: 2, maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a>' }).addTo(map);
    L.control.scale({ metric: true, imperial: false, position: 'bottomleft' }).addTo(map);
    map.zoomControl.setPosition('topright');
    map.on('tileerror', () => { if (!disposed) statusEl.textContent = 'Basemap tiles are temporarily unavailable. Attribution remains visible; telemetry state is unchanged.'; });
    requestAnimationFrame(() => { if (!disposed && map) map.invalidateSize(); });
    outdoor = mountOutdoorAir({ map, L, root, statusText: t => { statusEl.textContent = t; }, getReference: () => {
      const st = getLiveState(), pos = st.currentPosition, c = map.getCenter();
      const usable = map.getZoom() >= 6;
      return { point: pos ? [pos.latitudeDeg, pos.longitudeDeg] : usable ? [c.lat, c.lng] : null, fromDevice: Boolean(pos),
        label: pos ? 'POLSO NODE POSITION' : 'MAP CENTRE (NO NODE POSITION) · ZOOM IN TO CHOOSE', nodePm25: st.latest?.pm?.pm25UgM3 ?? null };
    } });
    updateMap(getLiveState());
  }).catch(error => {
    if (!disposed) statusEl.textContent = `${error.message} · no coordinates or readings were fabricated.`;
  });

  const onTime = () => { filterMs = timeSelect.value === 'all' ? 'all' : Number(timeSelect.value); updateMap(getLiveState()); };
  const onLayer = event => { const input = event.target.closest('[data-map-layer]'); if (!input) return; layers[input.dataset.mapLayer] = input.checked; updateMap(getLiveState()); };
  const onClick = event => {
    if (!event.target.closest('[data-action="live-map-recenter"]')) return;
    const current = getLiveState().currentPosition;
    if (current && map) map.setView([current.latitudeDeg, current.longitudeDeg], Math.max(map.getZoom(), 14), { animate: true });
    else statusEl.textContent = 'Recenter is unavailable until the prototype reports a valid GPS fix.';
  };
  timeSelect?.addEventListener('change', onTime);
  root.addEventListener('change', onLayer); root.addEventListener('click', onClick);
  const unsubscribe = subscribeLive(updateMap);
  ensureMap();
  return {
    update: updateMap,
    destroy() { disposed = true; outdoor?.destroy(); unsubscribe(); timeSelect?.removeEventListener('change', onTime); root.removeEventListener('change', onLayer); root.removeEventListener('click', onClick); if (map) map.remove(); map = null; }
  };
}
