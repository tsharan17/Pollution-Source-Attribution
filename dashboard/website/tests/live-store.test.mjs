import test from 'node:test';
import assert from 'node:assert/strict';
import { acceptTelemetry, getLiveState, loadLiveTestFixture, resetTestFixture } from '../src/live/store.js';
import { freshness, validateTelemetry } from '../src/live/telemetry.js';

test('default Live state is disconnected and contains one device slot', () => {
  resetTestFixture();
  const state = getLiveState();
  assert.equal(state.connectionStatus, 'NOT CONNECTED');
  assert.equal(state.deviceId, null);
  assert.equal(state.observations.length, 0);
});

test('explicit valid fixture creates three location-linked observations and a route', () => {
  resetTestFixture();
  assert.equal(loadLiveTestFixture('valid').accepted, true);
  const state = getLiveState();
  assert.equal(state.evidence, 'TEST_FIXTURE');
  assert.equal(state.transport.status, 'NOT CONNECTED');
  assert.equal(state.deviceId, 'TEST-DEVICE-001');
  assert.equal(state.observations.length, 3);
  assert.equal(state.route.length, 3);
  assert.equal(state.observations[0].provenance, 'TEST_FIXTURE');
});

test('invalid GPS keeps the last valid position and does not add an observation', () => {
  resetTestFixture(); loadLiveTestFixture('valid');
  const before = getLiveState();
  assert.equal(loadLiveTestFixture('invalid-gps').accepted, true);
  const after = getLiveState();
  assert.deepEqual(after.currentPosition, before.currentPosition);
  assert.equal(after.gpsStatus, 'NO FIX · LAST VALID POSITION RETAINED');
  assert.equal(after.observations.length, before.observations.length);
});

test('stale telemetry is labeled stale and does not replace the last valid GPS position', () => {
  resetTestFixture(); loadLiveTestFixture('valid');
  const before = getLiveState();
  assert.equal(loadLiveTestFixture('stale').accepted, true);
  const after = getLiveState();
  assert.equal(after.freshness, 'STALE DATA');
  assert.deepEqual(after.currentPosition, before.currentPosition);
});

test('a completed observation with a stale GPS fix is not location-linked into history', () => {
  resetTestFixture(); loadLiveTestFixture('valid');
  const before = getLiveState();
  const packet = structuredClone(before.latest);
  const now = Date.now();
  packet.sequence += 1;
  packet.timestamp = new Date(now).toISOString();
  packet.gps.timestamp = new Date(now - 10 * 60_000).toISOString();
  packet.observation = {
    complete: true,
    sampleId: 'TEST-SAMPLE-STALE-GPS',
    windowStart: new Date(now - 60_000).toISOString(),
    windowEnd: new Date(now).toISOString()
  };
  assert.equal(acceptTelemetry(packet).accepted, true);
  const after = getLiveState();
  assert.equal(after.observations.length, before.observations.length);
  assert.deepEqual(after.currentPosition, before.currentPosition);
});

test('one-device invariant rejects a second device ID', () => {
  resetTestFixture(); loadLiveTestFixture('valid');
  const packet = structuredClone(getLiveState().latest);
  packet.deviceId = 'SECOND-DEVICE'; packet.sequence += 1;
  const result = acceptTelemetry(packet);
  assert.equal(result.accepted, false);
  assert.match(result.errors[0], /one mobile prototype/);
});

test('sequence counters may restart only when the boot ID changes', () => {
  resetTestFixture(); loadLiveTestFixture('valid');
  const packet = structuredClone(getLiveState().latest);
  packet.bootId = 'TEST-BOOT-002'; packet.sequence = 1; packet.timestamp = new Date().toISOString();
  packet.gps.timestamp = packet.timestamp; packet.observation = { complete: false, sampleId: null, windowStart: null, windowEnd: null };
  assert.equal(acceptTelemetry(packet).accepted, true);
  const sameBoot = structuredClone(packet); sameBoot.sequence = 1;
  assert.equal(acceptTelemetry(sameBoot).accepted, false);
});

test('fault fixture is visible as a fault and does not fabricate sample history', () => {
  resetTestFixture(); loadLiveTestFixture('valid');
  const count = getLiveState().observations.length;
  assert.equal(loadLiveTestFixture('sensor-fault').accepted, true);
  const state = getLiveState();
  assert.equal(state.health.pms7003, 'fault');
  assert.equal(state.observations.length, count);
  assert.equal(state.faultHistory.length, 1);
});

test('schema rejects impossible GPS coordinates and missing PM channels', () => {
  resetTestFixture(); loadLiveTestFixture('valid');
  const packet = structuredClone(getLiveState().latest);
  packet.sequence += 1; packet.gps.latitudeDeg = 190; packet.pm.pm25UgM3 = undefined;
  const result = validateTelemetry(packet);
  assert.equal(result.valid, false);
  assert.ok(result.errors.some(error => error.includes('latitudeDeg')));
  assert.ok(result.errors.some(error => error.includes('pm25UgM3')));
});

test('freshness derives from packet time rather than receipt time', () => {
  assert.equal(freshness(new Date(Date.now() - 10 * 60_000).toISOString()), 'STALE DATA');
  assert.equal(freshness(new Date().toISOString()), 'CURRENT');
});
