import test from 'node:test';
import assert from 'node:assert/strict';
import { acceptTelemetry, getLiveState, setPositionRequired } from '../src/live/store.js';
import { validateTelemetry } from '../src/live/telemetry.js';

const iso = ms => new Date(ms).toISOString();
function packet(seq, { site = false, category = 'vehicle_exhaust', complete = true } = {}) {
  const now = Date.now(), ts = iso(now);
  return {
    schemaVersion: 1, deviceId: 'POLSO-TEST', bootId: 'BOOT-TEST-' + (globalThis.__boot ??= Math.random().toString(36).slice(2)), sequence: seq, timestamp: ts,
    provenance: 'LIVE_MEASURED', firmware: { version: 'v1.2', status: 'ok' },
    health: { controller: 'ok', pms7003: 'ok', bme688: 'ok', gps: 'unknown', packetIntegrity: 'ok' },
    pm: { pm1UgM3: 12, pm25UgM3: 30, pm10UgM3: 41 },
    bme688: { gasResistanceOhm: 120000, temperatureC: 29.5, relativeHumidityPct: 48, pressureHpa: 950, heaterCycleStatus: 'ok', calibrationStatus: 'uncalibrated' },
    gps: site ? { fixValid: true, fixStatus: 'unknown', latitudeDeg: 17.385, longitudeDeg: 78.4867, timestamp: ts, horizontalAccuracyM: null, hdop: null, satellites: null }
      : { fixValid: false, fixStatus: 'no_fix', latitudeDeg: null, longitudeDeg: null, timestamp: null, horizontalAccuracyM: null, hdop: null, satellites: null },
    observation: complete ? { complete: true, sampleId: 'S-' + seq, windowStart: iso(now - 60000), windowEnd: ts } : { complete: false, sampleId: null, windowStart: null, windowEnd: null },
    attribution: { category, confidence: 0.8, modelVersion: 'PolSo v1.2' }
  };
}

test('default stays strict: a sample without GPS is rejected', () => {
  setPositionRequired(true);
  const r = acceptTelemetry(packet(1), 'test');
  assert.equal(r.accepted, false);
  assert.match(r.errors.join(' '), /valid GPS fix/);
});

test('v1.2 categories (others, unknown) validate', () => {
  setPositionRequired(false);
  for (const c of ['others', 'unknown', 'background', 'uncertain']) assert.equal(validateTelemetry(packet(1, { category: c }), { requirePosition: false }).valid, true, c);
  assert.equal(validateTelemetry(packet(1, { category: 'nonsense' }), { requirePosition: false }).valid, false);
});

test('position-optional mode stores samples without coordinates and never invents a position', () => {
  setPositionRequired(false);
  assert.equal(acceptTelemetry(packet(10), 'test').accepted, true);
  const s = getLiveState();
  const o = s.observations.find(x => x.id === 'S-10');
  assert.ok(o, 'sample stored');
  assert.equal(o.gps, null);
  assert.equal(s.currentPosition, null);
  assert.equal(s.gpsStatus, 'NO POSITION YET');
  assert.equal(s.evidence, 'LIVE_MEASURED');
});

test('a configured site position is labelled as not GPS and gives positioned samples', () => {
  setPositionRequired(false);
  assert.equal(acceptTelemetry(packet(20, { site: true }), 'test').accepted, true);
  const s = getLiveState();
  const o = s.observations.find(x => x.id === 'S-20');
  assert.equal(o.gps.latitudeDeg, 17.385);
  assert.match(s.gpsStatus, /FIXED SITE POSITION \(NOT GPS\)/);
});

test('a sample with a failed PMS7003 is still refused', () => {
  setPositionRequired(false);
  const p = packet(30); p.health.pms7003 = 'fault';
  acceptTelemetry(p, 'test');
  assert.equal(getLiveState().observations.some(x => x.id === 'S-30'), false);
});

test('optional MQ block: validated, kept with the sample, and older packets without it still pass', () => {
  setPositionRequired(false);
  const p = packet(50);
  p.mq = { outputMv: 1290, cleanAirMv: 1283, ratioToCleanAir: 1.005, status: 'ok', phase: 'running' };
  p.health.mq = 'ok';
  assert.equal(validateTelemetry(p, { requirePosition: false }).valid, true);
  assert.equal(acceptTelemetry(p, 'test').accepted, true);
  const s = getLiveState();
  assert.equal(s.observations.find(x => x.id === 'S-50').mq.outputMv, 1290);
  assert.equal(s.mqHistory.at(-1).mv, 1290);
  const bad = packet(51); bad.mq = { outputMv: -5, cleanAirMv: null, ratioToCleanAir: null, status: 'ok' };
  assert.equal(validateTelemetry(bad, { requirePosition: false }).valid, false);
  const bad2 = packet(52); bad2.mq = { outputMv: 1000, cleanAirMv: null, ratioToCleanAir: null, status: 'great' };
  assert.equal(validateTelemetry(bad2, { requirePosition: false }).valid, false);
  assert.equal(validateTelemetry(packet(53), { requirePosition: false }).valid, true);
});

test('laptop location: labelled as laptop (not GPS), kept with samples, bad source rejected', () => {
  setPositionRequired(false);
  const p = packet(60, { site: true });
  p.gps.source = 'laptop_os'; p.gps.horizontalAccuracyM = 40;
  assert.equal(acceptTelemetry(p, 'test').accepted, true);
  const s = getLiveState();
  assert.equal(s.gpsStatus, 'LAPTOP LOCATION · WINDOWS (NOT GPS)');
  assert.equal(s.currentPosition.source, 'laptop_os');
  assert.equal(s.observations.find(x => x.id === 'S-60').gps.source, 'laptop_os');
  const bad = packet(61, { site: true }); bad.gps.source = 'satellite-ish';
  assert.equal(validateTelemetry(bad, { requirePosition: false }).valid, false);
});
