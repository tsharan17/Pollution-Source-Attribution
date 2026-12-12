// Connects the Live store to polso_bridge.py (board serial port -> browser) when that bridge is serving this page.
// With the plain preview server there is no /api/bridge, so nothing happens and the page stays "NOT CONNECTED".
import { createSerialGatewayTelemetryAdapter } from './adapters.js';
import { setPositionRequired, setBridgeStatus, setLocationInfo } from './store.js';
import { CLOUD } from './cloud-config.js';

function pill() {
  const el = document.createElement('div');
  el.id = 'polso-bridge-pill';
  el.setAttribute('role', 'status');
  el.style.cssText = 'position:fixed;left:14px;bottom:14px;z-index:9999;max-width:min(205px,calc(100vw - 28px));padding:7px 12px;border-radius:10px;font:500 12px/1.3 var(--font-sans,system-ui,sans-serif);letter-spacing:.02em;background:rgba(20,24,32,.92);color:#cfe;border:1px solid rgba(120,200,180,.45);pointer-events:none;white-space:normal;overflow:hidden';
  document.body.append(el);
  return el;
}

export async function connectBridge() {
  let info = null;
  try {
    const r = await fetch('/api/bridge', { cache: 'no-store' });
    if (r.ok && (r.headers.get('content-type') || '').includes('json')) info = await r.json();
  } catch { /* no bridge: normal preview server */ }
  if (!info || info.bridge !== 'polso_bridge') return CLOUD.databaseURL ? connectCloud(CLOUD.databaseURL) : null;

  setPositionRequired(!info.positionOptional);
  const adapter = createSerialGatewayTelemetryAdapter();
  const el = pill();
  const show = (text, bad = false) => {
    el.textContent = `BOARD BRIDGE · ${text}`;
    el.style.borderColor = bad ? 'rgba(255,170,90,.7)' : 'rgba(120,200,180,.45)';
    el.style.color = bad ? '#ffd9b0' : '#cfe';
  };
  show(info.replay ? 'REPLAY of a recorded session (not live)' : `connecting to ${info.port}…`);

  const source = new EventSource('/api/stream');
  adapter.bind({
    subscribe(callback) {
      source.addEventListener('packet', ev => callback(ev.data));
      return () => source.close();
    }
  });
  source.addEventListener('status', ev => {
    try {
      const s = JSON.parse(ev.data);
      show(s.text, s.state === 'error' || s.state === 'no-data' || s.state === 'fault');
      setBridgeStatus({ ...s, replay: Boolean(info.replay), port: info.port, speed: info.speed || 1 });
    } catch { /* ignore malformed status */ }
  });
  source.onerror = () => { show('bridge not reachable — is polso_bridge running?', true); setBridgeStatus({ state: 'unreachable', text: 'The bridge program is not reachable. Is its window still open?', replay: Boolean(info.replay), port: info.port }); };
  if (info.location === 'laptop') shareLaptopLocation();
  window.polsoBridge = { info, source };
  return info;
}

// The board has no GPS, so its position is the laptop's. polso_bridge.py first asks Windows Location
// Services; as a backup this page asks the browser once (a permission prompt) and posts the answer to the
// bridge, which picks the more accurate of the two. Positions are always labelled "laptop location, not GPS".
function shareLaptopLocation() {
  const post = body => fetch('/api/position', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).catch(() => {});
  const poll = async () => {
    try { const r = await fetch('/api/position', { cache: 'no-store' }); if (r.ok) setLocationInfo(await r.json()); } catch { /* bridge gone */ }
  };
  poll(); setInterval(poll, 15_000);
  if (!('geolocation' in navigator)) { post({ error: 'this browser has no location access' }); return; }
  let lastPost = 0;
  navigator.geolocation.watchPosition(p => {
    if (Date.now() - lastPost < 30_000) return;
    lastPost = Date.now();
    post({ latitudeDeg: p.coords.latitude, longitudeDeg: p.coords.longitude, accuracyM: Number.isFinite(p.coords.accuracy) ? p.coords.accuracy : null });
    setTimeout(poll, 500);
  }, err => {
    post({ error: err.code === 1 ? 'blocked in the browser (click the location icon in the address bar to allow)' : err.code === 2 ? 'browser could not find a position' : 'browser location timed out' });
    setTimeout(poll, 500);
  }, { enableHighAccuracy: true, maximumAge: 60_000, timeout: 30_000 });
}

// ---- cloud mode (the hosted dashboard, e.g. on a phone) --------------------------------------------
// The laptop bridge copies every packet to Firebase (/live/latest about once a second, /live/status,
// /live/samples/<time>_<id> for each 60 s decision sample). Firebase's REST API can stream a path as
// server-sent events, so no Firebase library is needed. This page only reads.
const OFFLINE_AFTER_MS = 20_000;

// Firebase never stores null values, so a packet read back from the database is missing every field
// that was null on the laptop (firmware.version, gps.hdop, observation.sampleId between decisions ...).
// The telemetry contract requires those keys to be present (null allowed), so put them back as null.
const NULLABLE_SHAPE = {
  firmware: ['version', 'status'],
  health: ['controller', 'pms7003', 'bme688', 'gps', 'packetIntegrity'],
  pm: ['pm1UgM3', 'pm25UgM3', 'pm10UgM3'],
  bme688: ['gasResistanceOhm', 'temperatureC', 'relativeHumidityPct', 'pressureHpa', 'heaterCycleStatus', 'calibrationStatus'],
  gps: ['fixValid', 'fixStatus', 'latitudeDeg', 'longitudeDeg', 'timestamp', 'horizontalAccuracyM', 'hdop', 'satellites'],
  observation: ['complete', 'sampleId', 'windowStart', 'windowEnd'],
  attribution: ['category', 'confidence', 'modelVersion'],
};
const OPTIONAL_SHAPE = { mq: ['outputMv', 'cleanAirMv', 'ratioToCleanAir', 'status'] };
export function restoreFirebaseNulls(pkt) {
  const out = { ...pkt };
  const fill = (key, fields) => { const o = { ...(out[key] && typeof out[key] === 'object' ? out[key] : {}) }; fields.forEach(f => { if (!(f in o)) o[f] = null; }); out[key] = o; };
  Object.entries(NULLABLE_SHAPE).forEach(([k, f]) => fill(k, f));
  Object.entries(OPTIONAL_SHAPE).forEach(([k, f]) => { if (out[k] && typeof out[k] === 'object') fill(k, f); });
  if (out.observation.complete == null) out.observation.complete = false;
  return out;
}

function applyAt(root, path, data, merge) {
  const keys = path.split('/').filter(Boolean);
  if (!keys.length) return merge && root && typeof root === 'object' && data && typeof data === 'object' ? { ...root, ...data } : data;
  const out = root && typeof root === 'object' ? { ...root } : {};
  let node = out;
  keys.slice(0, -1).forEach(k => { node[k] = node[k] && typeof node[k] === 'object' ? { ...node[k] } : {}; node = node[k]; });
  const last = keys.at(-1);
  if (merge && node[last] && typeof node[last] === 'object' && data && typeof data === 'object') node[last] = { ...node[last], ...data };
  else if (data === null) delete node[last];
  else node[last] = data;
  return out;
}

function streamPath(url, onValue, onState) {
  let value = null, es = null, retry = null;
  const open = () => {
    es = new EventSource(url);
    const handle = merge => ev => { try { const m = JSON.parse(ev.data); value = applyAt(value, m.path || '/', m.data, merge); onValue(value); } catch { /* ignore */ } };
    es.addEventListener('put', handle(false));
    es.addEventListener('patch', handle(true));
    es.addEventListener('cancel', () => onState('denied'));
    es.onopen = () => onState('open');
    es.onerror = () => { onState('error'); if (es.readyState === EventSource.CLOSED) { es.close(); clearTimeout(retry); retry = setTimeout(open, 5000); } };
  };
  open();
  return () => { clearTimeout(retry); es?.close(); };
}

async function connectCloud(databaseURL) {
  const db = databaseURL.replace(/\/+$/, '');
  setPositionRequired(false);
  const adapter = createSerialGatewayTelemetryAdapter();
  const el = pill();
  const show = (text, bad = false) => {
    el.textContent = `CLOUD · ${text}`;
    el.style.borderColor = bad ? 'rgba(255,170,90,.7)' : 'rgba(120,200,180,.45)';
    el.style.color = bad ? '#ffd9b0' : '#cfe';
  };
  show('connecting…');
  let push = () => {};
  adapter.bind({ subscribe(cb) { push = cb; return () => {}; } });

  // packets reach the store in order: never send an older sequence of the same boot twice
  const lastSeq = new Map();
  let lastPacketAt = 0, lastPacketTs = null, status = null, offline = false;
  const feed = pkt => {
    if (!pkt || typeof pkt !== 'object' || !pkt.bootId) return;
    if ((lastSeq.get(pkt.bootId) ?? -1) >= pkt.sequence) return;
    lastSeq.set(pkt.bootId, pkt.sequence);
    const ts = Date.parse(pkt.timestamp);
    if (Number.isFinite(ts) && Date.now() - ts < OFFLINE_AFTER_MS) lastPacketAt = Date.now();
    lastPacketTs = pkt.timestamp;
    push(JSON.stringify(restoreFirebaseNulls(pkt)));
  };
  const publishStatus = () => {
    if (offline) {
      const when = lastPacketTs ? new Date(lastPacketTs).toLocaleString() : 'never';
      setBridgeStatus({ state: 'offline', text: `The PolSo node is not sending data right now (last data: ${when}). The laptop bridge or its internet may be off.`, cloud: true, replay: false, port: 'cloud', speed: 1 });
    } else if (status) setBridgeStatus({ ...status, cloud: true, replay: false, port: 'cloud', speed: 1 });
  };

  try {
    const r = await fetch(`${db}/live/samples.json?orderBy=${encodeURIComponent('"$key"')}&limitToLast=300`, { cache: 'no-store' });
    const obj = r.ok ? await r.json() : null;
    if (obj && typeof obj === 'object') Object.keys(obj).sort().forEach(k => feed(obj[k]));
  } catch { /* history is optional */ }

  const stopLatest = streamPath(`${db}/live/latest.json`, feed, st => {
    if (st === 'denied') show('reading is not allowed (check the database rules)', true);
    else if (st === 'error') show('connection lost · retrying…', true);
  });
  const stopStatus = streamPath(`${db}/live/status.json`, s => { status = s; publishStatus(); }, () => {});
  const tick = () => {
    const wasOffline = offline;
    offline = !lastPacketAt || Date.now() - lastPacketAt > OFFLINE_AFTER_MS;
    if (offline) show(lastPacketTs ? `node offline · last data ${new Date(lastPacketTs).toLocaleTimeString()}` : 'waiting for the PolSo node…', true);
    else show(status?.state === 'running' ? 'live from the PolSo node' : `live · ${status?.state || 'connected'}`);
    if (offline !== wasOffline) publishStatus();
  };
  tick(); const timer = setInterval(tick, 2000);
  const info = { bridge: 'cloud', databaseURL: db, replay: false };
  window.polsoBridge = { info, stop() { stopLatest(); stopStatus(); clearInterval(timer); } };
  return info;
}
