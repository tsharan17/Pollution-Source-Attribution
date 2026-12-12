@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

REM ===== settings you may change =====================================
set PORT=COM4
REM This board has no GPS. To show samples on the map, type the place where the node sits
REM (decimal degrees, e.g. LAT=17.3850 LON=78.4867). Leave both empty for "no position".
set LAT=
set LON=
REM ====================================================================

where python >nul 2>&1
if errorlevel 1 (
  echo ERROR: Python was not found on PATH. Install Python 3.9+ and tick "Add to PATH".
  pause & exit /b 1
)
python -c "import serial" >nul 2>&1
if errorlevel 1 (
  echo Installing pyserial ^(one small package^)...
  python -m pip install pyserial
)

echo.
echo  PolSo live dashboard
echo  --------------------
echo  Board port : %PORT%
echo  CLOSE PuTTY and PolSo Studio first - only one program can use the port.
echo  The board needs ~3 min warm-up + ~3 min clean-air baseline after power-up.
if exist cloud_config.json (echo  Cloud     : ON - opens your Vercel link (same link on phone and laptop)) else (echo  Cloud     : off - the local page opens instead (see CLOUD_SETUP.md))
echo.

set EXTRA=
if not "%LAT%"=="" if not "%LON%"=="" set EXTRA=--lat %LAT% --lon %LON%
python polso_bridge.py --port %PORT% %EXTRA%
echo.
echo The bridge stopped.
pause
