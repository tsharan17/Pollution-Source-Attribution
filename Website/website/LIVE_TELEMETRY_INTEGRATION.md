# PolSo-19 Live telemetry integration

## Current state

The Studio starts with an empty, disconnected Live store. It does not open a network socket, HTTP endpoint, serial port, or browser-to-board connection. No firmware transport or backend endpoint was present during inspection.

The Live application models **one mobile prototype**. Its validated state feeds the dashboard, Device Monitoring, geographic map, 3D view, attribution panel, Analytics, and CSV report. A second physical device ID is rejected. Sample GPS points are observations of where the prototype collected a sample; they are never interpreted as source-emitter coordinates.

The dashboard's **Load valid route fixture** button injects synthetic packets for UI verification. Fixture data has `provenance: "TEST_FIXTURE"`, uses an invented route, never marks transport connected, and is removable with **Clear fixture**. Invalid GPS, stale-packet, and sensor-fault buttons exercise state handling. These packets are not hardware readings.

The shared store is held in browser memory for the current page session. It is not persisted to disk or a backend, so a page reload starts disconnected and clears its observations and route. A deployed history that survives reloads requires an approved backend or local persistence design.

## Version 1 packet contract

The machine-readable contract is [`src/live/telemetry.schema.json`](src/live/telemetry.schema.json); validation and range checks are in [`src/live/telemetry.js`](src/live/telemetry.js). All expected keys are present, with `null` used for unavailable measurements instead of zero or fabricated values.

| Field | Type / unit | Meaning |
|---|---|---|
| `schemaVersion` | integer, currently `1` | Packet contract version. |
| `deviceId` | string | Stable identity for the single mobile prototype. |
| `bootId` | string | New value at each controller boot so a sequence counter may restart safely. |
| `sequence` | non-negative integer | Monotonic packet counter within one boot. Duplicate and older sequence values are rejected. |
| `timestamp` | ISO 8601 date-time | Packet creation time, preferably UTC from a synchronized clock. |
| `provenance` | `LIVE_MEASURED` or `TEST_FIXTURE` | Evidence status; transport adapters must set the status deliberately. |
| `firmware.version/status` | nullable string / status enum | Version and reported firmware state. |
| `health.*` | `ok`, `fault`, or `unknown` | Controller, PMS7003, BME688, GPS, and packet-integrity flags. Unknown is not treated as healthy. |
| `pm.pm1UgM3`, `pm.pm25UgM3`, `pm.pm10UgM3` | nullable number, µg/m³ | PMS7003 particulate channels. Values are range-checked; unusual ordering is retained rather than silently rewritten. |
| `bme688.gasResistanceOhm` | nullable number, Ω | Raw gas resistance, not a gas concentration. |
| `bme688.temperatureC` | nullable number, °C | Sensor temperature. |
| `bme688.relativeHumidityPct` | nullable number, % | Relative humidity. |
| `bme688.pressureHpa` | nullable number, hPa | Pressure; currently not emitted by the inspected software-in-loop output. |
| `bme688.heaterCycleStatus` | status enum | Heater-cycle state where firmware reports it. |
| `bme688.calibrationStatus` | `calibrated`, `uncalibrated`, or `unknown` | Calibration state. Raw resistance remains raw even when this says calibrated. |
| `gps.fixValid/fixStatus` | boolean / `no_fix`, `2d`, `3d`, `unknown` | Fix validity and receiver status. |
| `gps.latitudeDeg/longitudeDeg` | nullable degrees | WGS84 fix coordinates. Both are required for a valid fix. |
| `gps.timestamp` | nullable ISO 8601 date-time | Time of the location fix, separate from packet time. |
| `gps.horizontalAccuracyM`, `gps.hdop`, `gps.satellites` | nullable number / integer | Include only when the receiver supplies them. |
| `observation.complete` | boolean | Explicit indication that this packet closes a sample window. |
| `observation.sampleId` | nullable string | Unique sample/window ID. Required when `complete` is true. |
| `observation.windowStart/windowEnd` | nullable ISO 8601 date-time | Sampling interval, not merely browser receipt time. |
| `attribution` | nullable category, confidence, model version | Optional model prediction for this sample. It is not a verified emitter identity. |

### Optional MQ block (PolSo bridge, added Dec 2026)

Packets from `polso_bridge.py` also carry `health.mq` and

```json
"mq": { "outputMv": 1290.0, "cleanAirMv": 1283.0, "ratioToCleanAir": 1.005, "status": "ok", "phase": "running" }
```

`outputMv` is the MQ ADC pin voltage (after the 10 kΩ / 15 kΩ divider) averaged over the packet's rows;
`cleanAirMv` is the level the board learned in its baseline step (null if unseen); `phase` is
`heating`, `baseline`, `running` or `unknown`. Values are raw voltages, not concentrations.
Packets without the block remain valid.

### Observation and route rules

- Store a sample only when the telemetry packet validates, the sample window is explicitly complete and uniquely identified, all PM1/PM2.5/PM10 readings are present, and a valid GPS fix with its own timestamp accompanies the sample.
- Keep packet sequence and sample ID separate. A packet may update device health without creating a measurement observation.
- Add a route point only from a valid, fresh GPS fix. Do not append invalid or stale coordinates. Preserve the last valid point and show its age/status when a later fix is invalid or stale.
- Keep point observations discrete. No heatmap or continuous 3D concentration surface is generated. The 3D building geometry is simplified context, not surveyed geography or a scale model.
- Do not calculate AQI from these short windows. A future implementation must name an AQI standard, pollutant breakpoints, units, and required averaging period before producing an index.

## What the checked-in firmware currently produces

The inspected [`environment_simulation/firmware_c/sil_main.c`](../environment_simulation/firmware_c/sil_main.c) is a software-in-loop harness, not a browser transport. Its input replay calls `fw_uart_rx()` and `fw_tick()` with PMS UART bytes, raw gas resistance, heater step/validity, temperature, and humidity. Its CSV output contains `t_end`, class label, five class probabilities, 25 features, `pm_raw`, `pm_corr`, `pm5`, and `label10`.

`t_end` is an uptime/window counter, not UTC. The reporting layer comments describe a five-minute corrected PM2.5 average and a ten-minute dominant source. The harness output does **not** currently emit a versioned JSON packet, boot ID, sequence number, device ID, UTC timestamp, PM1, PM10, BME688 raw resistance/T/RH/pressure as separate telemetry fields, GPS coordinates/fix quality, or packet/sensor health flags. The portable core accepts temperature and humidity as inputs; the checked-in output does not expose them. Pressure and GPS parsing/transport are not in this SIL harness. The portable firmware header describes hardware glue hooks but no deployed transport implementation was found in the inspected Studio/repository paths.

These missing fields require firmware and/or backend support before the UI can display them as measured values. In particular, UTC time/boot identity, PM1 and PM10 passthrough, individual BME688 fields and status, GPS fix/time/quality, health flags, and an explicit completed-sample window need to be agreed and emitted by the integration layer. A calibrated gas concentration would additionally require a documented calibration model and validation; it is not part of this schema.

## Transport adapter boundary

[`src/live/adapters.js`](src/live/adapters.js) defines common ingress adapters for HTTP, WebSocket, and a serial-to-local-gateway connector. They accept an **externally configured** object with `subscribe(callback)` and validate every packet through the same store. They open no endpoint, socket, serial port, or hardware connection themselves. This keeps future transport selection and any protocol approval outside the current frontend until a real firmware/backend contract exists.

## Map provider

The Live map requests only visible OpenStreetMap raster tiles from `https://tile.openstreetmap.org/{z}/{x}/{y}.png`, shows visible `© OpenStreetMap contributors` attribution and the map-issue link, and does not prefetch or provide offline tile downloads. `window.POLSO_MAP_TILE_URL` can select a replacement tile provider without changing the map code. Browser requests use the browser's user-agent and page referrer. OpenStreetMap tile service availability is best-effort; production hosting should review the [current OSM Foundation Tile Usage Policy](https://operations.osmfoundation.org/policies/tiles/) and configure a suitable provider/contact path for the deployed service.

## Run and verify

From the `PolSo19_Website_Studio` folder:

1. Double-click `START_POLSO_WEBSITE.bat` to select a free local port, start the standard-library Python server, verify the page, and open the browser.
2. Or run `python website/server.py --port 8768` and visit `http://127.0.0.1:8768/`.
3. On Live Dashboard, load the valid route fixture to exercise shared consumers; use the invalid GPS, stale packet, and sensor fault controls to inspect integrity states. Clear the fixture to return to the disconnected state.
4. Run `node --test website/tests/live-store.test.mjs` from the Studio folder for validator/store tests.

Physical hardware integration remains pending. The test fixture is the only generated Live data in this frontend.
