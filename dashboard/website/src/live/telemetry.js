export const TELEMETRY_SCHEMA_VERSION = 1;
export const STALE_AFTER_MS = 90_000;
export const MAX_SAMPLE_AGE_MS = 24 * 60 * 60 * 1000;
const healthStates = new Set(['ok', 'fault', 'unknown']);
const classes = new Set(['vehicle_exhaust', 'biomass_burning', 'dust', 'industrial', 'others', 'background', 'mixed', 'uncertain', 'unknown', 'fault', 'warmup']);

const isRecord = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const isNullableNumber = (value, min, max) => value === null || (typeof value === 'number' && Number.isFinite(value) && value >= min && value <= max);
const isIsoDate = value => typeof value === 'string' && Number.isFinite(Date.parse(value));

export function validateTelemetry(packet, { requirePosition = true } = {}) {
  const errors = [];
  if (!isRecord(packet)) return { valid: false, errors: ['Packet must be a JSON object.'] };
  const requireRecord = (key, required) => {
    if (!isRecord(packet[key])) { errors.push(`${key} must be an object.`); return false; }
    for (const prop of required) if (!(prop in packet[key])) errors.push(`${key}.${prop} is required.`);
    return true;
  };
  if (packet.schemaVersion !== TELEMETRY_SCHEMA_VERSION) errors.push(`Unsupported schemaVersion: expected ${TELEMETRY_SCHEMA_VERSION}.`);
  if (typeof packet.deviceId !== 'string' || !packet.deviceId.trim() || packet.deviceId.length > 80) errors.push('deviceId must be a non-empty string up to 80 characters.');
  if (typeof packet.bootId !== 'string' || !packet.bootId.trim() || packet.bootId.length > 80) errors.push('bootId must identify a device boot/session.');
  if (!Number.isInteger(packet.sequence) || packet.sequence < 0) errors.push('sequence must be a non-negative integer.');
  if (!isIsoDate(packet.timestamp)) errors.push('timestamp must be an ISO date-time.');
  else if (Date.parse(packet.timestamp) > Date.now() + 5 * 60_000) errors.push('timestamp is too far in the future.');
  if (!['LIVE_MEASURED', 'TEST_FIXTURE'].includes(packet.provenance)) errors.push('provenance must identify LIVE_MEASURED or TEST_FIXTURE explicitly.');

  if (requireRecord('firmware', ['version', 'status'])) {
    if (!(packet.firmware.version === null || (typeof packet.firmware.version === 'string' && packet.firmware.version.length <= 80))) errors.push('firmware.version must be a short string or null.');
    if (!healthStates.has(packet.firmware.status)) errors.push('firmware.status is invalid.');
  }
  if (requireRecord('health', ['controller', 'pms7003', 'bme688', 'gps', 'packetIntegrity'])) {
    for (const [key, value] of Object.entries(packet.health)) if (!healthStates.has(value)) errors.push(`health.${key} is invalid.`);
  }
  if (requireRecord('pm', ['pm1UgM3', 'pm25UgM3', 'pm10UgM3'])) {
    for (const key of ['pm1UgM3', 'pm25UgM3', 'pm10UgM3']) if (!isNullableNumber(packet.pm[key], 0, 100_000)) errors.push(`pm.${key} must be null or a finite non-negative µg/m³ value.`);
  }
  if (requireRecord('bme688', ['gasResistanceOhm', 'temperatureC', 'relativeHumidityPct', 'pressureHpa', 'heaterCycleStatus', 'calibrationStatus'])) {
    const limits = { gasResistanceOhm: [Number.MIN_VALUE, 1e9], temperatureC: [-80, 100], relativeHumidityPct: [0, 100], pressureHpa: [300, 1200] };
    for (const [key, [min, max]] of Object.entries(limits)) if (!isNullableNumber(packet.bme688[key], min, max)) errors.push(`bme688.${key} is outside its valid range.`);
    if (!healthStates.has(packet.bme688.heaterCycleStatus)) errors.push('bme688.heaterCycleStatus is invalid.');
    if (!['calibrated', 'uncalibrated', 'unknown'].includes(packet.bme688.calibrationStatus)) errors.push('bme688.calibrationStatus is invalid.');
  }
  if (requireRecord('gps', ['fixValid', 'fixStatus', 'latitudeDeg', 'longitudeDeg', 'timestamp', 'horizontalAccuracyM', 'hdop', 'satellites'])) {
    const gps = packet.gps;
    if (typeof gps.fixValid !== 'boolean') errors.push('gps.fixValid must be boolean.');
    if (!['no_fix', '2d', '3d', 'unknown'].includes(gps.fixStatus)) errors.push('gps.fixStatus is invalid.');
    if (!isNullableNumber(gps.latitudeDeg, -90, 90)) errors.push('gps.latitudeDeg must be null or within −90…90 degrees.');
    if (!isNullableNumber(gps.longitudeDeg, -180, 180)) errors.push('gps.longitudeDeg must be null or within −180…180 degrees.');
    if (!(gps.timestamp === null || isIsoDate(gps.timestamp))) errors.push('gps.timestamp must be an ISO date-time or null.');
    if (!isNullableNumber(gps.horizontalAccuracyM, 0, 100_000)) errors.push('gps.horizontalAccuracyM must be non-negative or null.');
    if (!isNullableNumber(gps.hdop, 0, 1000)) errors.push('gps.hdop must be non-negative or null.');
    if (!(gps.satellites === null || (Number.isInteger(gps.satellites) && gps.satellites >= 0 && gps.satellites <= 255))) errors.push('gps.satellites must be an integer or null.');
    if (gps.fixValid && (gps.latitudeDeg === null || gps.longitudeDeg === null || !gps.timestamp || gps.fixStatus === 'no_fix')) errors.push('A valid GPS fix requires coordinates, a timestamp and a non-no-fix status.');
    if (!gps.fixValid && gps.fixStatus !== 'no_fix' && gps.fixStatus !== 'unknown') errors.push('An invalid GPS fix cannot claim a 2D or 3D fix.');
  }
  if (isRecord(packet.gps) && packet.gps.source !== undefined && !['gps', 'laptop_os', 'laptop_browser', 'fixed_site'].includes(packet.gps.source)) errors.push('gps.source is invalid.');
  // optional MQ gas sensor block (PolSo bridge). Older packets without it stay valid.
  if (packet.mq !== undefined && packet.mq !== null) {
    const mq = packet.mq;
    if (!isRecord(mq)) errors.push('mq must be an object when present.');
    else {
      for (const key of ['outputMv', 'cleanAirMv']) if (!isNullableNumber(mq[key] ?? null, 0, 5_000)) errors.push(`mq.${key} must be null or 0-5000 mV.`);
      if (!isNullableNumber(mq.ratioToCleanAir ?? null, 0, 100)) errors.push('mq.ratioToCleanAir must be null or 0-100.');
      if (!healthStates.has(mq.status)) errors.push('mq.status is invalid.');
      if (mq.phase !== undefined && !['heating', 'baseline', 'running', 'unknown'].includes(mq.phase)) errors.push('mq.phase is invalid.');
    }
  }
  if (requireRecord('observation', ['complete', 'sampleId', 'windowStart', 'windowEnd'])) {
    const sample = packet.observation;
    if (typeof sample.complete !== 'boolean') errors.push('observation.complete must be boolean.');
    if (!(sample.sampleId === null || (typeof sample.sampleId === 'string' && sample.sampleId.length <= 100))) errors.push('observation.sampleId must be a short string or null.');
    if (!(sample.windowStart === null || isIsoDate(sample.windowStart))) errors.push('observation.windowStart must be an ISO date-time or null.');
    if (!(sample.windowEnd === null || isIsoDate(sample.windowEnd))) errors.push('observation.windowEnd must be an ISO date-time or null.');
    if (sample.complete && (!sample.sampleId || !sample.windowStart || !sample.windowEnd || Date.parse(sample.windowStart) > Date.parse(sample.windowEnd))) errors.push('A complete sample requires an ID and an ordered start/end window.');
  }
  if (packet.attribution !== null) {
    if (!isRecord(packet.attribution)) errors.push('attribution must be an object or null.');
    else {
      if (!classes.has(packet.attribution.category)) errors.push('attribution.category is invalid.');
      if (!(packet.attribution.confidence === null || (typeof packet.attribution.confidence === 'number' && Number.isFinite(packet.attribution.confidence) && packet.attribution.confidence >= 0 && packet.attribution.confidence <= 1))) errors.push('attribution.confidence must be between 0 and 1 or null.');
      if (!(packet.attribution.modelVersion === null || (typeof packet.attribution.modelVersion === 'string' && packet.attribution.modelVersion.length <= 80))) errors.push('attribution.modelVersion must be a short string or null.');
    }
  }
  if (packet.observation?.complete) {
    if (requirePosition && !packet.gps?.fixValid) errors.push('A recorded observation requires a valid GPS fix.');
    if (!packet.pm || ['pm1UgM3', 'pm25UgM3', 'pm10UgM3'].some(key => packet.pm[key] === null)) errors.push('A recorded observation requires all three PM channels.');
  }
  return { valid: errors.length === 0, errors };
}

export function haversineMeters(a, b) {
  const rad = d => d * Math.PI / 180;
  const dLat = rad(b.latitudeDeg - a.latitudeDeg), dLon = rad(b.longitudeDeg - a.longitudeDeg);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a.latitudeDeg)) * Math.cos(rad(b.latitudeDeg)) * Math.sin(dLon / 2) ** 2;
  return 6_371_000 * 2 * Math.atan2(Math.sqrt(h), Math.sqrt(1 - h));
}

export function freshness(timestamp, now = Date.now()) {
  if (!timestamp) return 'DATA UNAVAILABLE';
  const age = now - Date.parse(timestamp);
  if (!Number.isFinite(age) || age < -300_000) return 'INVALID TIMESTAMP';
  if (age > STALE_AFTER_MS) return 'STALE DATA';
  return 'CURRENT';
}
