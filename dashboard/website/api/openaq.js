// GET /api/openaq?lat=..&lon=..  ->  measured values from OpenAQ stations within 25 km.
// The OpenAQ key stays on the server (Vercel env OPENAQ_API_KEY); OpenAQ does not allow browser calls.
const { km, readLatLon, send } = require('./_common.js');
const BASE = 'https://api.openaq.org/v3';

module.exports = async (req, res) => {
  const key = process.env.OPENAQ_API_KEY;
  if (!key) return send(res, 503, { error: 'OpenAQ is not set up (OPENAQ_API_KEY missing in Vercel)', stations: [] });
  const ll = readLatLon(req);
  if (!ll) return send(res, 400, { error: 'lat and lon are required', stations: [] });
  const [lat, lon] = ll, headers = { 'X-API-Key': key, Accept: 'application/json' };
  try {
    const r = await fetch(`${BASE}/locations?coordinates=${lat.toFixed(4)},${lon.toFixed(4)}&radius=25000&limit=100`, { headers });
    if (!r.ok) return send(res, 502, { error: `OpenAQ HTTP ${r.status}`, stations: [] }, 60);
    const locs = (await r.json()).results || [];
    const now = Date.now();
    const cands = locs.filter(l => l.coordinates && l.coordinates.latitude != null)
      .map(l => ({ l, d: km(lat, lon, l.coordinates.latitude, l.coordinates.longitude), last: Date.parse(l.datetimeLast?.utc) }))
      .filter(c => Number.isFinite(c.last) && now - c.last < 72 * 3600e3)
      .sort((a, b) => a.d - b.d).slice(0, 12);
    const stations = (await Promise.all(cands.map(async ({ l, d }) => {
      const sensors = new Map((l.sensors || []).map(s => [s.id, s.parameter || {}]));
      let latest = [];
      try { const q = await fetch(`${BASE}/locations/${l.id}/latest`, { headers }); if (q.ok) latest = (await q.json()).results || []; } catch { /* skip */ }
      const values = latest.filter(m => m.value != null && sensors.has(m.sensorsId)).map(m => {
        const p = sensors.get(m.sensorsId);
        return { parameter: p.name, label: p.displayName || p.name, value: m.value, units: p.units, datetime: m.datetime?.utc };
      });
      return values.length ? { id: l.id, name: l.name || `Station ${l.id}`, latitude: l.coordinates.latitude, longitude: l.coordinates.longitude,
        distanceKm: Math.round(d * 100) / 100, provider: l.provider?.name || null, isMonitor: l.isMonitor ?? null, updated: l.datetimeLast?.utc, values } : null;
    }))).filter(Boolean);
    send(res, 200, { source: 'OpenAQ', kind: 'measured', center: [lat, lon], radiusKm: 25, stations, fetchedAt: now / 1000 }, 600);
  } catch (e) {
    send(res, 502, { error: `OpenAQ request failed (${e.name})`, stations: [] }, 60);
  }
};
