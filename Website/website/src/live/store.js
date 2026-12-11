import { freshness, haversineMeters, MAX_SAMPLE_AGE_MS, validateTelemetry } from './telemetry.js';

const subscribers = new Set();
let state = emptyState();
let staleTimer = 0;
let requirePosition = true;

// Default is strict (a sample needs a fresh GPS fix). A bridge for a stationary node without GPS may switch this off:
// samples are then stored WITHOUT coordinates (gps = null), listed and charted, but never drawn on the map or 3D scene.
export function setPositionRequired(value) { requirePosition = value !== false; }
export function isPositionRequired() { return requirePosition; }

function emptyState() {
  return {
    transport: { status: 'NOT CONNECTED', name: null }, deviceId: null, bootId: null, firmware: null, health: null,
    latest: null, latestReceivedAt: null, currentPosition: null, gpsStatus: 'NO FIX',
    route: [], observations: [], selectedObservationId: null, faultHistory: [], sequence: null, evidence: 'NOT CONNECTED', errors: [], bridge: null, mqHistory: [], location: null
  };
}

function copy(value) { return typeof structuredClone === 'function' ? structuredClone(value) : JSON.parse(JSON.stringify(value)); }
function emit() { const snapshot = getLiveState(); subscribers.forEach(fn => fn(snapshot)); }
function clearStaleTimer() { clearTimeout(staleTimer); staleTimer = 0; }
function scheduleStaleNotice(timestamp) {
  clearStaleTimer();
  const remaining = 90_000 - (Date.now() - Date.parse(timestamp));
  if (remaining > 0) { staleTimer = setTimeout(() => { staleTimer = 0; emit(); }, remaining + 50); staleTimer?.unref?.(); }
}
const coordinatesOf = gps => ({ latitudeDeg: gps.latitudeDeg, longitudeDeg: gps.longitudeDeg });

export function getLiveState() {
  const snapshot = copy(state);
  snapshot.freshness = snapshot.latest ? freshness(snapshot.latest.timestamp) : 'DATA UNAVAILABLE';
  snapshot.connectionStatus = snapshot.evidence === 'TEST_FIXTURE' ? 'TEST FIXTURE · NOT CONNECTED' : snapshot.evidence === 'LIVE_MEASURED' ? snapshot.freshness === 'STALE DATA' ? 'STALE DATA' : 'LIVE MEASURED' : 'NOT CONNECTED';
  snapshot.deviceStatus = !snapshot.latest ? 'NOT CONNECTED' : snapshot.freshness === 'STALE DATA' ? 'STALE DATA' : 'PACKET RECEIVED';
  snapshot.observationCount = snapshot.observations.length;
  snapshot.travelledMeters = snapshot.route.slice(1).reduce((sum, point, i) => sum + haversineMeters(snapshot.route[i], point), 0);
  return snapshot;
}

// Status of the board bridge (warming / baseline / running / waiting / error). Display only; it is never a measurement.
export function setBridgeStatus(status) { state.bridge = status; emit(); }
// Where the laptop-location reader stands (searching / denied / ok). Display only.
export function setLocationInfo(info) { state.location = info; emit(); }
export const POSITION_SOURCE = { gps: 'GPS FIX', laptop_os: 'LAPTOP LOCATION · WINDOWS (NOT GPS)', laptop_browser: 'LAPTOP LOCATION · BROWSER (NOT GPS)', fixed_site: 'FIXED SITE POSITION (NOT GPS)' };

export function subscribeLive(listener) {
  subscribers.add(listener);
  listener(getLiveState());
  return () => subscribers.delete(listener);
}

export function acceptTelemetry(packet, transportName = 'external adapter') {
  const checked = validateTelemetry(packet, { requirePosition });
  if (!checked.valid) { state.errors = checked.errors; emit(); return { accepted: false, errors: checked.errors }; }
  if (state.deviceId && state.deviceId !== packet.deviceId) {
    const errors = ['This Live workspace is configured for one mobile prototype. A second device ID was rejected.'];
    state.errors = errors; emit(); return { accepted: false, errors };
  }
  if (state.bootId === packet.bootId && state.sequence !== null && packet.sequence <= state.sequence) {
    const errors = ['Duplicate or out-of-order sequence number.'];
    state.errors = errors; emit(); return { accepted: false, errors };
  }

  const now = Date.now(), packetAge = now - Date.parse(packet.timestamp);
  state.deviceId = packet.deviceId;
  state.bootId = packet.bootId;
  state.firmware = copy(packet.firmware);
  state.health = copy(packet.health);
  state.latest = copy(packet);
  state.latestReceivedAt = new Date(now).toISOString();
  state.sequence = packet.sequence;
  state.evidence = packet.provenance;
  state.transport = { status: packet.provenance === 'LIVE_MEASURED' ? 'PACKET RECEIVED' : 'NOT CONNECTED', name: packet.provenance === 'TEST_FIXTURE' ? 'Explicit test fixture' : transportName };
  state.errors = [];
  if (packet.mq && typeof packet.mq.outputMv === 'number') {
    state.mqHistory.push({ t: packet.timestamp, mv: packet.mq.outputMv, ratio: packet.mq.ratioToCleanAir ?? null, phase: packet.mq.phase ?? null });
    state.mqHistory = state.mqHistory.slice(-240);
  }
  if (packet.health.controller === 'fault' || packet.health.pms7003 === 'fault' || packet.health.bme688 === 'fault' || packet.health.gps === 'fault' || packet.health.packetIntegrity === 'fault') {
    state.faultHistory.unshift({ at: packet.timestamp, deviceId: packet.deviceId, health: copy(packet.health), evidence: packet.provenance });
    state.faultHistory = state.faultHistory.slice(0, 50);
  }

  // a configured site position (fixValid with fixStatus 'unknown', e.g. a stationary node without GPS) does not go stale
  const fixedSite = packet.gps.fixValid && packet.gps.fixStatus === 'unknown' && packet.gps.latitudeDeg !== null;
  const gpsFresh = fixedSite || (packet.gps.fixValid && packet.gps.timestamp && freshness(packet.gps.timestamp, now) === 'CURRENT' && packetAge < 90_000);
  if (gpsFresh) {
    const point = { ...coordinatesOf(packet.gps), timestamp: packet.gps.timestamp, accuracyM: packet.gps.horizontalAccuracyM, fixStatus: packet.gps.fixStatus, source: packet.gps.source ?? (fixedSite ? 'fixed_site' : 'gps'), sequence: packet.sequence, provenance: packet.provenance };
    state.currentPosition = point;
    state.gpsStatus = POSITION_SOURCE[point.source] || (packet.gps.fixStatus === 'unknown' ? 'FIXED SITE POSITION (NOT GPS)' : 'CURRENT FIX');
    const last = state.route.at(-1);
    if (!last || (Date.parse(point.timestamp) >= Date.parse(last.timestamp) && haversineMeters(last, point) >= 3)) {
      state.route.push(point); state.route = state.route.slice(-500);
    }
  } else if (!packet.gps.fixValid) {
    state.gpsStatus = state.currentPosition ? 'NO FIX · LAST VALID POSITION RETAINED' : (requirePosition ? 'NO FIX' : 'NO POSITION YET');
  } else if (packet.gps.fixValid) {
    state.gpsStatus = state.currentPosition ? 'STALE FIX · LAST VALID POSITION RETAINED' : 'STALE FIX';
  }

  const sample = packet.observation;
  const sampleEnd = sample.complete ? Date.parse(sample.windowEnd) : NaN;
  const sampleIsRecentEnough = Number.isFinite(sampleEnd) && now - sampleEnd <= MAX_SAMPLE_AGE_MS && sampleEnd <= now + 300_000;
  const duplicate = sample.complete && state.observations.some(item => item.id === sample.sampleId);
  const sampleHealthValid = packet.health.pms7003 === 'ok' && (packet.health.gps === 'ok' || !requirePosition) && packet.health.packetIntegrity === 'ok';
  if (sample.complete && sampleIsRecentEnough && (gpsFresh || !requirePosition) && sampleHealthValid && !duplicate) {
    state.observations.push({
      id: sample.sampleId, deviceId: packet.deviceId, timestamp: sample.windowEnd, windowStart: sample.windowStart,
      gps: gpsFresh ? { ...coordinatesOf(packet.gps), accuracyM: packet.gps.horizontalAccuracyM, fixStatus: packet.gps.fixStatus, source: packet.gps.source ?? (fixedSite ? 'fixed_site' : 'gps') } : null,
      pm: copy(packet.pm), bme688: copy(packet.bme688), mq: packet.mq ? copy(packet.mq) : null, attribution: copy(packet.attribution), provenance: packet.provenance,
      quality: Object.values(packet.health).some(value => value === 'fault') ? 'SENSOR FAULT' : packet.provenance
    });
    state.observations.sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp));
    state.observations = state.observations.slice(-1000);
    state.selectedObservationId = sample.sampleId;
  }
  scheduleStaleNotice(packet.timestamp);
  emit();
  return { accepted: true, errors: [] };
}

export function selectObservation(id) {
  state.selectedObservationId = state.observations.some(item => item.id === id) ? id : null;
  emit();
}

export function resetTestFixture() {
  if (state.evidence !== 'TEST_FIXTURE') return false;
  const bridge = state.bridge;
  clearStaleTimer(); state = emptyState(); state.bridge = bridge; emit(); return true;
}

function fixturePacket(sequence, timestamp, latitudeDeg, longitudeDeg, pm25UgM3, opts = {}) {
  const date = new Date(timestamp).toISOString();
  const gpsValid = opts.gpsValid !== false;
  const fault = opts.fault === true;
  return {
    schemaVersion: 1, deviceId: 'TEST-DEVICE-001', bootId: 'TEST-BOOT-001', sequence, timestamp: date, provenance: 'TEST_FIXTURE',
    firmware: { version: 'fixture-1.0', status: fault ? 'fault' : 'ok' },
    health: { controller: fault ? 'fault' : 'ok', pms7003: fault ? 'fault' : 'ok', bme688: 'ok', gps: gpsValid ? 'ok' : 'fault', packetIntegrity: 'ok' },
    pm: fault ? { pm1UgM3: null, pm25UgM3: null, pm10UgM3: null } : { pm1UgM3: pm25UgM3 * .56, pm25UgM3, pm10UgM3: pm25UgM3 * 1.72 },
    bme688: { gasResistanceOhm: fault ? 84_000 : 91_000 - sequence * 1_500, temperatureC: 24.6, relativeHumidityPct: 48.2, pressureHpa: 1008.4, heaterCycleStatus: 'unknown', calibrationStatus: 'uncalibrated' },
    gps: gpsValid ? { fixValid: true, fixStatus: '3d', latitudeDeg, longitudeDeg, timestamp: date, horizontalAccuracyM: 4.5, hdop: 1.2, satellites: 9 }
      : { fixValid: false, fixStatus: 'no_fix', latitudeDeg: null, longitudeDeg: null, timestamp: null, horizontalAccuracyM: null, hdop: null, satellites: 0 },
    observation: opts.sample === false || fault || !gpsValid ? { complete: false, sampleId: null, windowStart: null, windowEnd: null }
      : { complete: true, sampleId: `TEST-SAMPLE-${sequence}`, windowStart: new Date(timestamp - 30_000).toISOString(), windowEnd: date },
    attribution: null
  };
}

export function loadLiveTestFixture(kind = 'valid') {
  if (kind === 'valid') {
    if (state.evidence === 'LIVE_MEASURED') return { accepted: false, errors: ['Clear or leave verified live data before loading a test fixture.'] };
    clearTestFixture();
    const now = Date.now(), origin = { lat: 37.7749, lon: -122.4194 };
    const points = [[0, 0, 12], [.00035, .00028, 18], [.00072, .00059, 25]];
    const results = points.map(([dLat, dLon, pm], i) => acceptTelemetry(fixturePacket(i + 1, now - (2 - i) * 30_000, origin.lat + dLat, origin.lon + dLon, pm)));
    return results.every(result => result.accepted) ? { accepted: true, errors: [] } : results.at(-1);
  }
  if (state.evidence !== 'TEST_FIXTURE' || !state.latest) return { accepted: false, errors: ['Load the valid test fixture first.'] };
  const next = state.sequence + 1, now = Date.now(), last = state.currentPosition || { latitudeDeg: 37.77562, longitudeDeg: -122.41881 };
  if (kind === 'invalid-gps') return acceptTelemetry(fixturePacket(next, now, null, null, 21, { gpsValid: false }));
  if (kind === 'stale') return acceptTelemetry(fixturePacket(next, now - 10 * 60_000, last.latitudeDeg, last.longitudeDeg, 21, { sample: false }));
  if (kind === 'sensor-fault') return acceptTelemetry(fixturePacket(next, now, null, null, 0, { gpsValid: false, sample: false, fault: true }));
  return { accepted: false, errors: [`Unknown test fixture: ${kind}`] };
}

function clearTestFixture() {
  if (state.evidence !== 'TEST_FIXTURE') return false;
  const bridge = state.bridge;
  clearStaleTimer(); state = emptyState(); state.bridge = bridge; return true;
}
