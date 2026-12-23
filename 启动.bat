@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "SILENT="
if /i "%~1"=="--silent" set "SILENT=1"

if not defined SILENT (
  chcp 65001 >nul
  title Melora
  echo.
  echo  Melora
  echo  Starting GPU mode...
  echo.
)

set "PY="
if not defined PY (
  py -3.12 -c "import PyQt6, numpy, PIL, soundcard, psutil, win32gui, winsdk" >nul 2>nul && set "PY=py -3.12"
)
if not defined PY (
  python -c "import PyQt6, numpy, PIL, soundcard, psutil, win32gui, winsdk" >nul 2>nul && set "PY=python"
)
if not defined PY (
  py -3.13 -c "import PyQt6, numpy, PIL, soundcard, psutil, win32gui, winsdk" >nul 2>nul && set "PY=py -3.13"
)
if not defined PY (
  py -3 -c "import PyQt6, numpy, PIL, soundcard, psutil, win32gui, winsdk" >nul 2>nul && set "PY=py -3"
)
if not defined PY (
  if not defined SILENT (
    echo Python 3 with Melora dependencies was not found.
    echo Use Melora-Setup.exe, or install requirements.txt with Python 3.12.
    pause
  )
  exit /b 2
)

%PY% main.py --gl
if not errorlevel 1 exit /b 0

if not defined SILENT (
  echo.
  echo Melora could not start. OpenGL is required.
  echo Check the Python error above.
  pause
)
exit /b 1
