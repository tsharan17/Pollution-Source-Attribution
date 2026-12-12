// GET /api/cpcb?lat=..&lon=..  ->  CPCB (India) real-time station readings within 50 km, via data.gov.in.
// Key stays on the server (Vercel env DATA_GOV_IN_API_KEY). Values are passed on exactly as published.
const { km, num, readLatLon, send } = require('./_common.js');
const BASE = 'https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69';

module.exports = async (req, res) => {
  const key = process.env.DATA_GOV_IN_API_KEY;
  if (!key) return send(res, 503, { error: 'CPCB is not set up (DATA_GOV_IN_API_KEY missing in Vercel)', stations: [] });
  const ll = readLatLon(req);
  if (!ll) return send(res, 400, { error: 'lat and lon are required', stations: [] });
  const [lat, lon] = ll;
  try {
    let recs = [];
    for (let offset = 0; offset < 10000; offset += 1000) {
      const r = await fetch(`${BASE}?api-key=${encodeURIComponent(key)}&format=json&limit=1000&offset=${offset}`);
      if (!r.ok) return send(res, 502, { error: `data.gov.in HTTP ${r.status}`, stations: [] }, 60);
      const page = (await r.json()).records || [];
      recs = recs.concat(page);
      if (page.length < 1000) break;
    }
    const byStation = new Map();
    for (const r of recs) {
      const slat = num(r.latitude), slon = num(r.longitude);
      if (slat == null || slon == null) continue;
      if (!byStation.has(r.station)) byStation.set(r.station, { name: r.station, city: r.city, state: r.state, latitude: slat, longitude: slon, updated: r.last_update, values: [] });
      const avg = num(r.avg_value ?? r.pollutant_avg);
      if (avg == null) continue;
      byStation.get(r.station).values.push({ parameter: r.pollutant_id, label: r.pollutant_id, value: avg, min: num(r.min_value ?? r.pollutant_min), max: num(r.max_value ?? r.pollutant_max) });
    }
    const stations = [...byStation.values()].filter(s => s.values.length)
      .map(s => ({ ...s, distanceKm: Math.round(km(lat, lon, s.latitude, s.longitude) * 100) / 100 }))
      .filter(s => s.distanceKm <= 50).sort((a, b) => a.distanceKm - b.distanceKm).slice(0, 12);
    send(res, 200, { source: 'CPCB (data.gov.in)', kind: 'measured', center: [lat, lon], radiusKm: 50, stations, fetchedAt: Date.now() / 1000 }, 900);
  } catch (e) {
    send(res, 502, { error: `data.gov.in request failed (${e.name})`, stations: [] }, 60);
  }
};
