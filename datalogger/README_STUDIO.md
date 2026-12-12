# PolSo Studio - dataset recording + model dashboard

Double-click **PolSo_Studio.bat**. Close PuTTY first.

| Menu | What it does |
|---|---|
| 1 Record | Asks what/where -> checks all 3 sensors -> runs the timers (**3 min before, 6 min source ON, 3 min after; clean = 10 min**) with beeps telling you when to start/stop the source -> saves -> says GOOD or REDO |
| 2 Dashboard | Builds **dashboard.html** (opens in your browser): readiness score with reasons, every session's sensor graphs, class fingerprints, and a model trained on your recordings with an honest test. Also saves the trained model to `polso_model.json` |
| 3 Next | Quick list in the window of what to record next |
| 4 Back up | Zips polso_data into polso_data_backup_<date>.zip |

Without the menu: `python polso_dashboard.py` builds and opens the dashboard.

## Files
- `polso_data/<session>/{raw.txt, data.csv, meta.json}` - your recordings (never changed by the tools)
- `polso_ml.py` - Python copy of the STM32's 25 window features (polso_fw.c), the training and the tests
- `model_params_twin.h` - copy of the model now on the board, used to show how it does on real data
- `standards.json` - reference values with sources, and the recording times (`protocol_minutes`)

Old recordings with the longer timers (5/10/10, clean 20) stay valid: the checks only ask for *at least* the new length.
Needs numpy (the .bat installs it if missing).
