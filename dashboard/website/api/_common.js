// Shared helpers for the Vercel functions (Node 18+ has fetch built in).
const km = (a, b, c, d) => { const p = Math.PI / 180, x = Math.sin((c - a) * p / 2) ** 2 + Math.cos(a * p) * Math.cos(c * p) * Math.sin((d - b) * p / 2) ** 2; return 12742 * Math.asin(Math.sqrt(x)); };
const num = v => { const f = Number(v); return v === null || v === '' || !Number.isFinite(f) ? null : f; };

function readLatLon(req) {
  const url = new URL(req.url, 'http://x');
  const lat = num(url.searchParams.get('lat')), lon = num(url.searchParams.get('lon'));
  if (lat == null || lon == null || Math.abs(lat) > 90 || Math.abs(lon) > 180) return null;
  return [Math.round(lat * 100) / 100, Math.round(lon * 100) / 100];
}

function send(res, code, obj, cacheS, staleS) {
  res.statusCode = code;
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  // cached at Vercel's edge per (rounded) lat/lon, so many phones cost one upstream call
  res.setHeader('Cache-Control', cacheS ? `public, s-maxage=${cacheS}, stale-while-revalidate=${staleS || cacheS}` : 'no-store');
  res.end(JSON.stringify(obj));
}

module.exports = { km, num, readLatLon, send };
