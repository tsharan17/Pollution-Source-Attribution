@echo off
cd /d "%~dp0"
if not exist cloud_config.json (
  echo cloud_config.json not found. Copy cloud_config.example.json to cloud_config.json and fill it in. See CLOUD_SETUP.md.
  pause ^& exit /b 1
)
python polso_bridge.py --cloud-check
echo.
pause
