@echo off
REM Carryover - Windows launcher.
REM Creates a private Python environment in a SHORT folder (avoids the Windows
REM 260-character path limit hit by Microsoft Store Python), installs the
REM requirements once, then starts the app.
setlocal
cd /d "%~dp0"
REM Not under AppData: Microsoft Store Python silently redirects AppData writes into its own deep folder.
set "VENV=%USERPROFILE%\cv"

where python >nul 2>nul
if errorlevel 1 (
  where py >nul 2>nul
  if errorlevel 1 (
    echo Python was not found. Install it from https://www.python.org/downloads/
    echo and tick "Add python.exe to PATH" on the first screen of the installer.
    pause
    exit /b 1
  )
  set "PY=py"
) else (
  set "PY=python"
)

if not exist "%VENV%\Scripts\python.exe" (
  echo Creating Python environment in %VENV% ...
  %PY% -m venv "%VENV%" || goto :fail
)

"%VENV%\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt || goto :fail
"%VENV%\Scripts\python.exe" -m streamlit run app.py
exit /b 0

:fail
echo.
echo Setup failed. Copy the error above and send it to the team.
pause
exit /b 1
