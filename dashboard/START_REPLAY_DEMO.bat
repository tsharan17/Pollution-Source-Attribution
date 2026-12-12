@echo off
setlocal EnableExtensions
cd /d "%~dp0"
where python >nul 2>&1
if errorlevel 1 (
  echo ERROR: Python was not found on PATH.
  pause & exit /b 1
)
echo Replaying a recorded power-up ^(warm-up, baseline, then decisions; 6x speed, repeats^). No board needed.
echo The page shows "TEST FIXTURE / REPLAY" on purpose: this is recorded data, not live.
python polso_bridge.py --replay replay_samples\dust_outside_with_warmup_raw.txt --speed 6 --loop
pause
