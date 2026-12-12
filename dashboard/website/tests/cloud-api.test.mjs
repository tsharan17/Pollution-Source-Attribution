import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);

const iso = ms => new Date(ms).toISOString().replace(/\.\d+Z$/, 'Z');
function fakeRes() { return { statusCode: 0, headers: {}, body: '', setHeader(k, v) { this.headers[k] = v; }, end(b) { this.body = b; } }; }
function route(map) { return async url => { const k = Object.keys(map).find(p => String(url).includes(p)); if (!k) throw new Error('unexpected ' + url); return { ok: true, status: 200, json: async () => map[k] }; }; }

test('openaq function: nearest fresh station with named values, key never sent to the browser', async () => {
  process.env.OPENAQ_API_KEY = 'secret';
  const calls = [];
  const fresh = iso(Date.now() - 3600e3);
  global.fetch = async (url, opt) => { calls.push([String(url), opt?.headers?.['X-API-Key']]); return route({
    '/locations?': { results: [
      { id: 5, name: 'A', coordinates: { latitude: 17.45, longitude: 78.35 }, datetimeLast: { utc: fresh }, provider: { name: 'CPCB' }, sensors: [{ id: 51, parameter: { name: 'pm25', units: 'µg/m³', displayName: 'PM2.5' } }] },
      { id: 6, name: 'old', coordinates: { latitude: 17.4, longitude: 78.3 }, datetimeLast: { utc: '2020-01-01T00:00:00Z' }, sensors: [] }] },
    '/locations/5/latest': { results: [{ sensorsId: 51, value: 33.3, datetime: { utc: fresh } }] } })(url); };
  const res = fakeRes();
  await require('../api/openaq.js')({ url: '/api/openaq?lat=17.44&lon=78.35' }, res);
  const j = JSON.parse(res.body);
  assert.equal(res.statusCode, 200);
  assert.equal(j.stations.length, 1);
  assert.deepEqual(j.stations[0].values.map(v => [v.parameter, v.value]), [['pm25', 33.3]]);
  assert.match(calls[0][0], /coordinates=17\.4400,78\.3500&radius=25000/);
  assert.ok(calls.every(c => c[1] === 'secret'));
  assert.ok(!res.body.includes('secret'));
  assert.match(res.headers['Cache-Control'], /s-maxage=600/);
});

test('openaq function: 503 without a key, 400 without coordinates', async () => {
  delete process.env.OPENAQ_API_KEY;
  let res = fakeRes(); await require('../api/openaq.js')({ url: '/api/openaq?lat=1&lon=2' }, res); assert.equal(res.statusCode, 503);
  process.env.OPENAQ_API_KEY = 'k';
  res = fakeRes(); await require('../api/openaq.js')({ url: '/api/openaq?lat=abc' }, res); assert.equal(res.statusCode, 400);
});

test('cpcb function: groups pollutants per station, drops NA and far stations', async () => {
  process.env.DATA_GOV_IN_API_KEY = 'k2';
  global.fetch = route({ 'nominatim': { address: { state: 'Telangana', country_code: 'in' } }, 'data.gov.in': { total: 3, limit: '1000', records: [
    { station: 'S1', city: 'Hyderabad', state: 'Telangana', latitude: '17.5184', longitude: '78.2788', last_update: '12-12-2026 10:00:00', pollutant_id: 'PM2.5', min_value: '30', max_value: '88', avg_value: '55' },
    { station: 'S1', city: 'Hyderabad', state: 'Telangana', latitude: '17.5184', longitude: '78.2788', last_update: '12-12-2026 10:00:00', pollutant_id: 'NO2', min_value: '5', max_value: '20', avg_value: 'NA' },
    { station: 'Far', latitude: '28.6', longitude: '77.2', pollutant_id: 'PM2.5', avg_value: '250' }] } });
  const res = fakeRes();
  await require('../api/cpcb.js')({ url: '/api/cpcb?lat=17.44&lon=78.35' }, res);
  const j = JSON.parse(res.body);
  assert.equal(j.stations.length, 1);
  assert.deepEqual(j.stations[0].values, [{ parameter: 'PM2.5', label: 'PM2.5', value: 55, min: 30, max: 88 }]);
});
