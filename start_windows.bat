@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python launcher was not found. Install Python 3.10 or newer and enable the PATH option.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  py -3 -m venv .venv
  if errorlevel 1 goto :error
)
echo Installing or checking requirements...
.venv\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto :error
echo Starting WorkSphere at http://localhost:8501 ...
.venv\Scripts\python.exe -m streamlit run app.py
if errorlevel 1 goto :error
goto :eof
:error
echo.
echo WorkSphere could not start. Read the error above and check that Python and internet access for the initial package install are available.
pause
exit /b 1
