# PolSo STM32 firmware (NUCLEO-G474RE)

| Folder | Decision rate | Status |
|---|---|---|
| `PolSo_v1.2_30s/` | one source decision every 30 s | flashed and bench-tested on the board |
| `PolSo_v1.2.1_5s/` | one source decision every 5 s (same model, same 60 s window) | running on the board (12 Dec 2026) |
| `PolSo_v1.2.2_1s/` | one source decision every 1 s (same model, same 60 s window) | built and checked on the PC with the real recordings; not yet run on the board |

Each folder has `Core/` (sources), the linker script, `ready_to_flash/` (.bin / .hex to drag onto the `NOD_G474RE` drive)
and an install guide. The STM32 HAL `Drivers/` come from STM32CubeIDE and are not copied here.

Sensors: PMS7003 (UART), BME688 (I2C, 10-step heater 150-400 °C), MQ (ADC PA0 via 10k/15k divider).
After power-up: warm-up 180 s, clean-air baseline 200 s, then decisions (CLEAN, VEHICLE, BIOMASS, DUST, OTHERS).
The live dashboard and serial bridge are in `../dashboard/` (`START_POLSO_LIVE.bat`).
