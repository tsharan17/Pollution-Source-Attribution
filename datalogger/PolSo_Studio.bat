@echo off
title PolSo Studio
cd /d "%~dp0"
set PY=
where python >nul 2>nul && set PY=python
if "%PY%"=="" if exist "%USERPROFILE%\miniconda3\python.exe" set PY="%USERPROFILE%\miniconda3\python.exe"
if "%PY%"=="" if exist "%USERPROFILE%\anaconda3\python.exe" set PY="%USERPROFILE%\anaconda3\python.exe"
if "%PY%"=="" (
  echo Python not found. Open Anaconda Prompt, cd to this folder and run: python polso_studio.py
  pause
  exit /b
)
%PY% -c "import serial" 2>nul || %PY% -m pip install pyserial
%PY% -c "import numpy" 2>nul || %PY% -m pip install numpy
%PY% polso_studio.py
pause
