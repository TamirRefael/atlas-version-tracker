@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Atlas virtual environment was not found.
  echo Run: py -3 -m venv .venv
  echo.
  echo Online installation:
  echo   .\.venv\Scripts\pip install -r requirements.txt
  if exist "wheelhouse\" (
    echo.
    echo Offline installation:
    echo   .\.venv\Scripts\pip install --no-index --find-links wheelhouse -r requirements.txt
  )
  exit /b 1
)
".venv\Scripts\python.exe" -m Backend.app
