# PolSo-19: Pollution Source Attribution

Low-cost edge sensor node that tells **what kind of source** is polluting the air (clean, vehicle exhaust, biomass burning, dust, other)
on the microcontroller itself. Hardware: STM32 NUCLEO-G474RE, PMS7003 particle sensor, BME688 gas sensor (10-step heater profile), MQ gas sensor.

**Live dashboard:** https://pollution-source-attribution-websit.vercel.app

## Repository layout

| Folder | Contents |
|---|---|
| `dashboard/` | Serial bridge, Firebase upload and the website (Vercel root `dashboard/website`). Start with `START_POLSO_LIVE.bat` |
| `firmware/` | STM32 firmware: `PolSo_v1`, `PolSo_v1.2_30s`, `PolSo_v1.2.1_5s` (decision every 5 s), `PolSo_v1.2.2_1s` (newest, decision every second), each with `ready_to_flash/` |
| `model/` | v1.2 model training/export (`training/`), firmware build sources and the green-computing study |
| `datalogger/` | PolSo Studio v1.1: logger, labelled recordings (`polso_data/`), dashboards and checks |
| `simulation/` | Environment digital twin (`environment_simulation/`, start with `START_SIMULATION.bat`), CFD (`cfd/`), SciPy and Simulink models |
| `tools/` | STM32 G474 emulator, DSP demo, early dashboard |
| `docs/` | Build guide, presentation guide, project handoff, reports, slides and figures |
| `data/` | Serial (PuTTY) logs |
| `archive/` | Earlier packaged releases (Website Studio ZIP, supporting archive, simulation archives) |

Third-party papers, news clippings and vendor photos live in `docs/third_party/` on the laptop only. They are excluded from
this public repository for copyright reasons.

## Quick start (live)

1. Plug the board in and close PuTTY / PolSo Studio.
2. Run `dashboard/START_POLSO_LIVE.bat`. The dashboard opens and phones can follow on the same link.
3. Warm-up 180 s, clean-air baseline 200 s, then a source decision every second (v1.2.2; every 5 s with v1.2.1).

## Licence

See `LICENSE`.
