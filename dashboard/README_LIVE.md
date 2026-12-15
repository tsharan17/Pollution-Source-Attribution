# PolSo live dashboard (v1.2 / v1.2.1 board -> PolSo-19 website)

Shows what the PolSo v1.2 board decides, on the PolSo-19 website's **Live** pages, on your laptop.
The board firmware is **not changed**.

## Run it

| You want | Do this |
|---|---|
| Live board | 1. Close PuTTY and PolSo Studio (only one program can own the COM port). 2. Double-click `START_POLSO_LIVE.bat`. 3. The browser opens on the Live Dashboard. |
| Try it without the board | Double-click `START_REPLAY_DEMO.bat` (plays a recorded session; the page labels it TEST FIXTURE / REPLAY). |
| Another port | Edit `PORT=COM4` at the top of `START_POLSO_LIVE.bat`. `python polso_bridge.py --list-ports` lists them. |
| Samples on the map | Put your site's `LAT` / `LON` in `START_POLSO_LIVE.bat`. They are shown as "FIXED SITE POSITION (NOT GPS)". |

Needs Python 3.9+ and `pyserial` (the launcher installs it). Internet is needed only for the map tiles, fonts and 3D view; the numbers and charts work offline.

## What happens

```
STM32 (COM4, 115200) --text--> polso_bridge.py --JSON packets--> browser (Live pages)
```

* The board prints one decision line every second with firmware v1.2.2, every 5 s with v1.2.1, every 30 s with v1.2 (`[t=..s] SOURCE: VEHICLE 87% | ...`) and, if its data log is on, one `D,...` line per second.
  The bridge sends the single character `g` only if no data lines arrive (same as PolSo Studio) so the raw values are available.
* Each decision becomes one packet: source + confidence from the decision line (the board's own 60 s window), plus the CURRENT readings (PM1/PM2.5/PM10, gas resistance, T, RH, pressure, MQ; last 3 s). With v1.2.1/v1.2 a packet with the current readings is also sent every second between decisions; with v1.2.2 the decisions themselves arrive every second.
* During warm-up and baseline a packet with the current readings is sent every second.
* The board's raw text is saved in `bridge_logs\` (so nothing is lost while the bridge owns the port).
* If the board restarts (banner, or its clock going backwards) a new boot id is started automatically.

## What the pages mean here (read before presenting)

* **Source Attribution** shows the board's own v1.2 decision. Categories: vehicle exhaust, biomass burning, dust, others, background (= CLEAN), uncertain, unknown (= novelty gate). *Industrial is not supported in v1.2.*
* **PM values** are the PMS7003 *atmospheric* channels over the last 3 s (not the board's calibrated 5-min PM2.5 shown in PuTTY).
* **Gas resistance** is the median of the valid heater steps in the window. It is raw resistance, not a concentration, and it depends on the heater step.
* **Temperature** is the BME688 reading, which is self-heated (the firmware subtracts about 6.5 C internally; the dashboard shows the raw sensor value).
* **Windows overlap**: each decision uses the last 60 s, so consecutive decisions share data (59 s of overlap with v1.2.2, 55 s with v1.2.1, 30 s with v1.2). The cloud history stores one decision sample per 30 s.
* **No GPS**: this node has none. Samples are listed, charted and exported without coordinates unless you give a fixed site position. The map and 3D view only draw positioned samples.
* **Replay** packets are real recorded data but not live, so they are labelled TEST FIXTURE. The recorded session was made with the v1.1 firmware (its decisions are the old simulation-only model).
* The Twin pages (digital-twin simulation) are the collaborator's simulation and are unrelated to the board.

## Dashboard status, MQ sensor, architecture (added 11 Dec 2026)

* **Board status panel** at the top of Live Dashboard: 3 steps (warm-up 180 s → clean-air baseline 200 s → running),
  a large countdown and progress bar, then the latest source, its confidence, the 10-min dominant source,
  the board's corrected 5-min PM2.5 and the dust / combustion / diesel size shares, with a "next decision" timer.
  The countdown is driven by the board's own `>> WARMING n/180 s` and `>> BASELINE n/200 s` lines
  (every 10 s with v1.2.1, every 30 s with v1.2) and counts on by itself in between.
* **MQ gas sensor**: the bridge takes `mq_mV` / `mq_ok` from the `D,...` lines and the clean-air level from
  `>> baseline learned (MQ clean N mV)`, and sends an optional `mq` block with every packet
  (`outputMv`, `cleanAirMv`, `ratioToCleanAir`, `status`, `phase`) plus `health.mq`.
  It is the ADC pin voltage after the 10k/15k divider, not a gas concentration.
  Shown on Dashboard (card + panel with trend), Device Monitoring, Reports table and CSV.
  The clean-air level is only known if the bridge was running when the board finished its baseline.
* **System Architecture** page redrawn for the real system: the three sensors, the STM32 firmware steps,
  USB serial, `polso_bridge.py`, SSE link, validation/store and pages, each with its live state.

## Position = the laptop's location (added 12 Dec 2026)

The board has no GPS. In live (COM port) mode the bridge gives every packet the position of the laptop it is plugged into:

1. **Windows Location Services**, read with PowerShell every 2 min (Wi-Fi / network based, or the laptop's own GPS if it has one).
   Needs *Settings → Privacy & security → Location*: "Location services" **on** and "Let desktop apps access your location" **on**.
2. **The browser**, as a backup: the dashboard asks once ("127.0.0.1 wants to know your location" → Allow) and posts the answer to the bridge.

The more accurate of the two is used; a position older than 30 min is dropped. Packets carry it as `gps` with
`fixStatus: "unknown"`, `horizontalAccuracyM` and `source: "laptop_os" | "laptop_browser"` (or `"fixed_site"` with `--lat/--lon`),
and every page labels it "LAPTOP LOCATION (NOT GPS)". The map draws the accuracy circle; Reports/CSV include `position_source`.
`/api/position` shows the reader's state. Replays never get a position (the recording was made elsewhere).
Turn it off with `--no-location`; type a fixed site with `--lat 17.385 --lon 78.4867`.

## What was changed in the website (vs. the collaborator's PolSo19_Website_Studio)

| File | Change |
|---|---|
| `src/live/bridge-client.js` (new) | Connects to the bridge if it is serving the page; shows a status pill at the bottom left. Does nothing with the plain preview server. |
| `src/live/store.js` | Opt-in `setPositionRequired(false)`: samples without GPS are stored with `gps = null`. A configured site position never goes stale. Default behaviour is unchanged (strict). |
| `src/live/telemetry.js`, `telemetry.schema.json` | New categories `others`, `unknown`; position requirement is optional. |
| `src/app.js`, `pages/live/live-map.js`, `pages/live/environmental-scene.js` | Null-safe position handling; Reports table gets a "Model source" column; three labels no longer say GPS is required. |
| `tests/live-bridge.test.mjs` (new) | 5 tests for the above. The original 10 tests still pass. |

## Tests

```
cd website && node --test tests/live-store.test.mjs tests/live-bridge.test.mjs     (15 tests)
python tests_bridge.py                                                              (9 tests)
```


## Update rate

The live readings (PM1/2.5/10, BME688, MQ) refresh **every 1 s**. With firmware v1.2.2 the source label and confidence also change every second (each decision still uses the last 60 s); with v1.2.1 they change every 5 s. Change the refresh with `--update-s N` (for example `EXTRA=--update-s 2` in the launcher).


## View on your phone (Vercel + Firebase)

See **CLOUD_SETUP.md**. With a `cloud_config.json` next to the bridge, every packet is also copied to Firebase, and the dashboard hosted on Vercel shows it on any phone at a fixed link (read-only). The Geographic Map also shows the surrounding outdoor air: an Open-Meteo model estimate (no key) and measured OpenAQ and CPCB stations (keys stay on the server).

Tests: `python tests_bridge.py`, `python tests_cloud.py`, `node --test website/tests/*.mjs`.
