# PolSo v1.2.1 firmware: a new decision every 5 s

v1.2.1 is v1.2 with one change: the board names the source **every 5 s instead of every 30 s**.
The model, the 60 s analysis window, the classes and the warm-up/baseline steps are the same as v1.2.

## What changed (3 files; line-by-line list in `changes_vs_v1.2.diff`)

| File | Change |
|---|---|
| `Core/Inc/model_params.h` | `FW_HOP_S` 30 → 5 (new decision every 5 s). `FW_PROB_EMA` 0.5 → 0.891 (= 0.5^(5/30)), so the smoothing still forgets half of the old answer every 30 s, as in v1.2 |
| `Core/Inc/polso_fw.h` | 5-min PM2.5 average and 10-min dominant source keep 60 / 120 decisions (were 10 / 20), so they still span 5 and 10 minutes |
| `Core/Src/polso_app.c` | own 10-min history 20 → 120; teaching (`c d s x o`) and TEST scoring use one window per 30 s, as before, because 5 s windows overlap by 55 s; WARMING / BASELINE progress printed every 10 s (was 30 s); messages say v1.2.1 |

Every other file in `Core/` is identical to v1.2.

## Checked on the PC (not yet on the board)

- Built with your project's CubeIDE Debug flags, HAL drivers and linker script: 0 errors, 0 warnings.
  Flash 90.8 KB of 512 KB (+0.1 KB). RAM 65.3 KB of 128 KB (+0.8 KB).
- Your real `polso_app.c` + `polso_fw.c` (v1.2 and v1.2.1) were run on the PC over the 22 labelled
  recordings, second by second:
  - at the moments when both versions decide, they give the same label in **641 / 670 (95.7 %)**;
  - decisions naming the session's labelled source: v1.2 **73.0 %** (471/645), v1.2.1 **71.0 %** (2777/3911).
    These count every decision of the whole session, including UNCERTAIN, and the model was trained on these
    same recordings, so they compare the two versions with each other; they are not a new accuracy figure;
  - label changes per hour: 13.1 (v1.2) vs 15.8 (v1.2.1), so the answer flickers only a little more.
- Compute: the same 2.6 ms per decision, now 12 times a minute instead of 2 (still well under 0.1 % of the CPU).

## Install

Same as v1.2 (see `../PolSo_v1.2_30s/HOW_TO_INSTALL_v1.2.md`). Close PuTTY, PolSo Studio and the dashboard bridge first.

- **Drag and drop:** drag `ready_to_flash/polso_v1.2.1_5s.bin` onto the `NOD_G474RE` drive.
- **CubeIDE:** copy `Core/Inc/model_params.h`, `Core/Inc/polso_fw.h` and `Core/Src/polso_app.c` into
  `C:\STM32\polso_v1\Core\...` (back up the project first), F5, Project → Clean, Build, Run.

After RESET you should see `>> PolSo v1.2.1 (5 s updates) model: ...`, WARMING every 10 s, BASELINE every 10 s,
then `baseline learned ... a decision every 5 s (first one after 60 s)` and a SOURCE line every 5 s.

**Go back to v1.2:** drag `../PolSo_v1.2_30s/ready_to_flash/polso_v1.2.bin` onto the same drive.
