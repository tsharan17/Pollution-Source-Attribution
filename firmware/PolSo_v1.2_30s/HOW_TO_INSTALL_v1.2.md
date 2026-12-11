# PolSo v1.2 firmware: what it is and how to install it

v1.2 = your current v1.1 firmware + the model trained on your 23 real recordings.
Classes: CLEAN, VEHICLE, BIOMASS, DUST, OTHERS (+ UNCERTAIN / UNKNOWN / SENSOR-FAULT).

## What changed compared with the firmware now on the board

| File | Status |
|---|---|
| `Core/Inc/pc_head_params.h` | **NEW**: the trained model (head weights, scaling, particle profiles, UNKNOWN statistics) |
| `Core/Src/polso_app.c` | **CHANGED**: loads that model at boot; class 3 = OTHERS (key `o`, was `i`); confidence threshold 0.95 -> 0.40; `r` = reset to this model; flash format v2 (an old saved head is ignored) |
| every other file in `Core/` | identical to your `C:\STM32\polso_v1` project (copies included only for completeness) |

Line-by-line change list: `polso_app_changes.diff`.

## Verified before delivery (on the PC, not yet on the board)

- Built for the STM32G474 with your project's exact CubeIDE Debug flags, your HAL drivers and your linker script: **0 errors, 0 warnings**.
- Flash 90.9 KB of 512 KB (+1.7 KB vs v1.1). RAM: same as v1.1 (about 63 KB of 128 KB).
- Your real `polso_fw.c` + `polso_app.c`, run on the PC with your recordings, give the same answer as the trained model in 412/412 windows.
- Expected accuracy (sessions never seen in training, full board logic): 86.7 % of windows right, macro-F1 0.80, 15/17 source sessions.

---

## Install: method A, STM32CubeIDE (recommended)

1. **Close PuTTY and PolSo Studio** (they hold COM4; the ST-LINK needs the board).
2. **Back up the project**: in File Explorer copy `C:\STM32\polso_v1` to `C:\STM32\polso_v1_backup_v1.1`.
3. **Copy 2 files** from this package into the project:
   - `firmware\Core\Inc\pc_head_params.h` -> `C:\STM32\polso_v1\Core\Inc\`
   - `firmware\Core\Src\polso_app.c` -> `C:\STM32\polso_v1\Core\Src\` (Replace)
4. In **STM32CubeIDE**: click the project `polso_v1` in Project Explorer, press **F5** (Refresh).
5. **Project -> Clean...** -> Clean, then **Project -> Build Project** (hammer).
   The Console must end with `0 errors` and show a size line with `text` about 88,000-91,000.
6. Plug in the NUCLEO board (USB), then **Run -> Run** (green play button).
   If it asks for a launch configuration: STM32 C/C++ Application -> OK.
   The Console ends with `Download verified successfully`.

## Install: method B, drag and drop (no build)

1. Close PuTTY / Studio. Plug in the board.
2. In File Explorer a USB drive called **`NOD_G474RE`** appears (the ST-LINK on the NUCLEO).
3. Drag **`firmware\ready_to_flash\polso_v1.2.bin`** onto that drive.
   The ST-LINK LED blinks, the drive disconnects and reconnects, the board restarts with v1.2.
   (This .bin is the build verified above; it was compiled with GCC 13.2, which is the only difference from a CubeIDE build.)

## Check it booted correctly

Open PuTTY (COM4, 115200). Press the black **RESET** button on the board. You must see:

```
>> PolSo v1.2 model: trained on 412 real windows (CLEAN VEHICLE BIOMASS DUST OTHERS)
>> phase 1/3 WARMING (180 s): ...
PolSo v1.2 keys:  c clean  d dust  s smoke  x exhaust  o others  u unknown-test  n stop
```

Then WARMING (3 min), BASELINE (about 3.3 min, keep the air clean), then a line every 30 s:

```
[t=...s] SOURCE: CLEAN 93% | shares ... | PM2.5 ... | 10-min: ...
```

PolSo Studio (`g` data log) works exactly as before.

## Undo (go back to v1.1)

- Method A: copy `polso_app.c` back from `C:\STM32\polso_v1_backup_v1.1\Core\Src\`, delete `Core\Inc\pc_head_params.h`, Clean, Build, Run.
- Method B: drag `firmware\ready_to_flash\polso_v1.1_rollback.bin` onto `NOD_G474RE`.

## Keys in v1.2

| Key | Action |
|---|---|
| `c` `x` `s` `d` `o` | label the air now: clean / exhaust (vehicle) / smoke (biomass) / dust / others |
| `u` | test a source that was never taught |
| `n` | stop labelling |
| `m` | switch TEACH / TEST (TEST = the board scores itself against your label) |
| `p` | status: timing (us per decision), TEST confusion table |
| `b` | re-learn the clean-air baseline (do it in clean air before a demo) |
| `r` | reset to the PC-trained model |
| `t` / `w` / `l` | train on the chip / save / load (only as a fallback) |
| `g` | data lines for PolSo Studio |
| `1 2 3 4` | sensor lines / SCAN lines / feature dump / twin details |
| `h` | help |

## Limits to state honestly
- Industrial is not supported in v1.2 (no recordings). The UNKNOWN check catches only part of never-seen air.
- OTHERS is the weakest class (learned mostly from sanitiser; only one cooking session).
