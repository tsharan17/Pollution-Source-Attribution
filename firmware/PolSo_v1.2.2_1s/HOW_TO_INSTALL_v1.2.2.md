# PolSo v1.2.2 firmware: a new decision every 1 s

v1.2.2 is v1.2.1 with one change: the board names the source **every second instead of every 5 s**.
The model, the 60 s analysis window, the classes and the warm-up and baseline steps are the same as v1.2 and v1.2.1.
Each decision still looks at the last 60 s of data; it is just recomputed every second.

## What changed (3 files; line-by-line list in `changes_vs_v1.2.1.diff`)

| File | Change |
|---|---|
| `Core/Inc/model_params.h` | `FW_HOP_S` 5 → 1 (new decision every second). `FW_PROB_EMA` 0.891 → 0.97716 (= 0.5^(1/30)), so the smoothing still forgets half of the old answer every 30 s, as in v1.2 |
| `Core/Inc/polso_fw.h` | 5-min PM2.5 average and 10-min dominant source keep 300 / 600 decisions (were 60 / 120), so they still span 5 and 10 minutes; 10-min answer needs 180 answers (3 minutes, as before) |
| `Core/Src/polso_app.c` | own 10-min history 120 → 600; teaching (`c d s x o`) and TEST scoring still use one window per 30 s, because 1 s windows overlap by 59 s; messages say v1.2.2 |

Every other file in `Core/` is identical to v1.2.1.

## Checked on the PC (not yet on the board)

- Built with your project's CubeIDE Debug flags, HAL drivers and linker script: 0 errors, 0 warnings.
  Flash 90.9 KB of 512 KB (+0.1 KB vs v1.2.1). RAM 69.2 KB of 128 KB (+4.0 KB, the longer histories).
- Your real `polso_app.c` + `polso_fw.c` (v1.2, v1.2.1 and v1.2.2) were run on the PC over the 22 labelled
  recordings, second by second:
  - one decision every second, no gaps (19 601 decisions vs 3 911 for v1.2.1);
  - at the moments when v1.2.1 decides, v1.2.2 gives the same label **3878 / 3911 (99.2 %)**;
  - decisions naming the session's labelled source: v1.2 73.0 %, v1.2.1 71.0 %, v1.2.2 **70.9 %** (13 895 / 19 601).
    These count every decision of the whole session, including UNCERTAIN, and the model was trained on these
    same recordings, so they compare the versions with each other; they are not a new accuracy figure;
  - label changes per hour: 12.7 (v1.2), 15.6 (v1.2.1), 17.1 (v1.2.2).
- Compute: the same ~2.6 ms per decision, now 60 times a minute (about 0.3 % of the CPU).
  Serial output: one SOURCE line per second plus the raw `D` row, about 300 bytes/s of the 11 500 bytes/s the 115200-baud link can carry.

## Install

Close PuTTY, PolSo Studio and the dashboard bridge first (only one program can use the COM port).

- **Drag and drop:** drag `ready_to_flash/polso_v1.2.2_1s.bin` onto the `NOD_G474RE` drive.
- **CubeIDE:** copy `Core/Inc/model_params.h`, `Core/Inc/polso_fw.h` and `Core/Src/polso_app.c` into
  `C:\STM32\polso_v1\Core\...` (back up the project first), F5, Project → Clean, Build, Run.

After RESET you should see `>> PolSo v1.2.2 (1 s updates) model: ...`, WARMING every 10 s, BASELINE every 10 s,
then `baseline learned ... a decision every 1 s (first one after 60 s)` and a SOURCE line every second.
The dashboard then shows **LIVE · decision every second** instead of a countdown.

**Go back:** drag `../PolSo_v1.2.1_5s/ready_to_flash/polso_v1.2.1_5s.bin` (5 s) or
`../PolSo_v1.2_30s/ready_to_flash/polso_v1.2.bin` (30 s) onto the same drive. The dashboard works with all three.
