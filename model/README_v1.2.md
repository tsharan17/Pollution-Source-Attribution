# PolSo v1.2 - real-data model for the STM32

Trained on your 23 good recordings (412 one-minute windows), 5 classes:
CLEAN, VEHICLE, BIOMASS, DUST, OTHERS. Nothing runs on the PC at runtime.

## What changed (only 2 files)

| File | Put it in (your STM32CubeIDE project) | Change |
|---|---|---|
| `firmware/pc_head_params.h` | `Core/Inc` (new file) | the trained head: 110 weights + scaling + particle profiles + UNKNOWN statistics |
| `firmware/polso_app.c` | `Core/Src` (replace) | loads that head at boot; class 3 = OTHERS (key `o`, was `i` industrial); confidence threshold 0.95 -> 0.40; `r` resets to the PC model; flash format v2 so an old saved head is ignored |

Everything else (main.c, polso_fw.c, model_params.h, sensors, `g` data log) is unchanged.
Line-by-line changes: `firmware/polso_app_changes.diff`.

## Honest test (sessions never seen in training, full on-board decision chain)

- windows right: 86.7 %  (answered 96 %, rest UNCERTAIN/UNKNOWN)
- macro-F1: 0.80   (CLEAN 0.94, BIOMASS 0.92, VEHICLE 0.84, DUST 0.78, OTHERS 0.53)
- source sessions named correctly: 15 of 17

## Checks done on the PC
- Your real polso_fw.c + polso_app.c compiled on the PC and fed the recordings: features match Python within 0.00024; trunk identical in 621/624 windows (3 differ by one count, float rounding).
- With the new head: same top class as the Python model in 412/412 windows.
- Not done here: an ARM build. Build it in STM32CubeIDE; it uses no new functions or peripherals.

## Industrial
Not supported in v1.2. The UNKNOWN gate catches only part of never-seen air, so industrial air would most likely be labelled VEHICLE or OTHERS.

## Training files (reproducible)
`training/`: export.py (trains + writes pc_head_params.h), final.py, parity.py, harness.c (runs the real firmware on recordings), final_summary.json.
