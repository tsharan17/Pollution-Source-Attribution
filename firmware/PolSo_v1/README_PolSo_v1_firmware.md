# PolSo v1 firmware package (STM32 + PMS7003 + BME688 + MQ)

Everything runs on the NUCLEO-G474RE. The laptop only shows text (PuTTY) and sends key presses.

## Files

| File | Put in | What it is |
|---|---|---|
| main.c | Core/Src (replace) | sensors (PMS7003 UART, BME688 10-step parallel, MQ ADC) + hooks into PolSo |
| polso_app.c | Core/Src | on-chip layer: clean-air baseline, MQ + NMF features, head training, "unknown" gate, teach/test, flash save, output |
| polso_fw.c | Core/Src | digital-twin firmware core (unchanged): 25 features, int8 trunk, reporting |
| pms7003.c | Core/Src | twin's PMS7003 frame parser (unchanged) |
| polso_app.h | Core/Inc | |
| polso_fw.h, pms7003.h | Core/Inc | (unchanged from the twin) |
| model_params.h, pm_cal_params.h, fastmath.h | Core/Inc | trained twin model + PM correction (unchanged) |

Already in the project from earlier steps: bme68x.c, bme68x_port.c (Core/Src), bme68x.h, bme68x_defs.h, bme68x_port.h (Core/Inc).
No CubeMX changes are needed.

## Start-up (about 7.5 minutes, keep the air clean)

1. WARMING 180 s: MQ heater and BME688 hot plate settle.
2. BASELINE 200 s: learns the clean-air value of each heater step and the MQ clean voltage.
3. RUNNING: one decision every 30 s (60 s window).

## Keys (type in PuTTY)

| Key | Action |
|---|---|
| c d s x i | the air now is: clean / dust / smoke (biomass) / exhaust (vehicle) / industrial |
| u | unknown-source test (sanitiser, incense, cooking); never used for training |
| n | stop labelling |
| m | switch TEACH (windows stored) and TEST (windows scored) |
| t | train the head on the STM32, then save it to flash |
| w / l | save to / load from flash |
| r | reset the head to the twin model |
| b | re-learn the clean-air baseline |
| 1 2 3 4 | toggle sensor lines / SCAN lines / feature dump / twin details |
| p | status: stored windows, timings, TEST confusion matrix |
| h | help |

After a label key, the first 60 s are skipped while the old air clears.
Teach at least 8 windows (about 5 minutes) per class before pressing t.

## Settings at the top of polso_app.c

- APP_EXTRA_SELF_HEAT_C 6.5: measured on our unit (parallel mode heats the T/RH sensor by about 8 C, the twin assumed 1.5 C).
- APP_NOVELTY_STRICT 1: once taught, anything far from every taught class is reported as UNKNOWN.
- NMF end-members start as placeholders and are replaced by the mean size profile of the taught dust / smoke / exhaust windows when you press t.
