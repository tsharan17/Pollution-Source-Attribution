// GET /api/cpcb?lat=..&lon=..  ->  CPCB (India) real-time station readings within 50 km, via data.gov.in
// ("Real time Air Quality Index from various locations"). Values are passed on exactly as published.
// Key: Vercel env DATA_GOV_IN_API_KEY if set, else data.gov.in's published sample key (10 rows per request).
// The state is looked up from the coordinates (OpenStreetMap Nominatim) so only that state's rows are paged.
const { km, num, readLatLon, send } = require('./_common.js');
const BASE = 'https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69';
const SAMPLE_KEY = '579b464db66ec23bdd000001cdd3946e44ce4aad7209ff7b23ac571b';
const UA = 'PolSo-19 air-quality dashboard (github.com/tsharan17/Pollution-Source-Attribution)';
const stateCache = new Map();

async function stateOf(lat, lon) {
  const k = `${lat.toFixed(1)},${lon.toFixed(1)}`;
  if (stateCache.has(k)) return stateCache.get(k);
  const r = await fetch(`https://nominatim.openstreetmap.org/reverse?format=jsonv2&zoom=5&lat=${lat}&lon=${lon}`, { headers: { 'User-Agent': UA, 'Accept-Language': 'en' } });
  if (!r.ok) throw new Error(`state lookup HTTP ${r.status}`);
  const a = (await r.json()).address || {};
  const st = a.country_code === 'in' ? (a.state || a.territory || null) : null;
  stateCache.set(k, st);
  return st;
}

const sleep = ms => new Promise(r => setTimeout(r, ms));
async function getJson(u) {                              // retries "429 too many requests" with a back-off
  for (let attempt = 0; ; attempt++) {
    const r = await fetch(u, { headers: { 'User-Agent': UA } });
    if (r.ok) return r.json();
    if (r.status !== 429 || attempt >= 3) throw new Error(`data.gov.in HTTP ${r.status}`);
    await sleep(1500 * (attempt + 1));
  }
}

async function pageAll(key, state) {
  const url = (limit, offset) => `${BASE}?api-key=${encodeURIComponent(key)}&format=json&limit=${limit}&offset=${offset}&filters%5Bstate%5D=${encodeURIComponent(state)}`;
  const want = 1000;
  const j = await getJson(url(want, 0));
  let recs = j.records || [];
  const total = Number(j.total) || recs.length, step = Math.max(1, Number(j.limit) || recs.length || 10);
  const offsets = [];
  for (let o = recs.length; o < Math.min(total, 1500); o += step) offsets.push(o);
  for (let i = 0; i < offsets.length; i += 3) {           // gentle: 3 requests at a time (the sample key is rate-limited)
    const pages = await Promise.all(offsets.slice(i, i + 3).map(o => getJson(url(step, o)).catch(() => ({ records: [] }))));
    pages.forEach(p => { recs = recs.concat(p.records || []); });
  }
  return recs;
}

function group(recs, lat, lon) {
  const byStation = new Map();
  for (const r of recs) {
    const slat = num(r.latitude), slon = num(r.longitude);
    if (slat == null || slon == null) continue;
    if (!byStation.has(r.station)) byStation.set(r.station, { name: r.station, city: r.city, state: r.state, latitude: slat, longitude: slon, updated: r.last_update, values: [] });
    const avg = num(r.avg_value ?? r.pollutant_avg);
    if (avg == null) continue;
    const s = byStation.get(r.station);
    if (!s.values.some(v => v.parameter === r.pollutant_id))
      s.values.push({ parameter: r.pollutant_id, label: r.pollutant_id, value: avg, min: num(r.min_value ?? r.pollutant_min), max: num(r.max_value ?? r.pollutant_max) });
  }
  return [...byStation.values()].filter(s => s.values.length)
    .map(s => ({ ...s, distanceKm: Math.round(km(lat, lon, s.latitude, s.longitude) * 100) / 100 }))
    .filter(s => s.distanceKm <= 50).sort((a, b) => a.distanceKm - b.distanceKm).slice(0, 15);
}

module.exports = async (req, res) => {
  const key = process.env.DATA_GOV_IN_API_KEY || SAMPLE_KEY;
  const ll = readLatLon(req);
  if (!ll) return send(res, 400, { error: 'lat and lon are required', stations: [] });
  const [lat, lon] = ll;
  try {
    const state = await stateOf(lat, lon);
    if (!state) return send(res, 200, { source: 'CPCB (data.gov.in)', kind: 'measured', center: [lat, lon], radiusKm: 50, stations: [], note: 'CPCB covers India only', fetchedAt: Date.now() / 1000 }, 3600);
    const stations = group(await pageAll(key, state), lat, lon);
    send(res, 200, { source: 'CPCB (data.gov.in)', kind: 'measured', state, center: [lat, lon], radiusKm: 50, stations, fetchedAt: Date.now() / 1000 }, 1800, 86400);
  } catch (e) {
    send(res, 502, { error: `CPCB request failed (${e.message})`, stations: [] });
  }
};
module.exports._test = { group };
