@echo off
rem One command on Windows: venv, install deps, build GUI (if npm exists), serve GUI + API on :8000.
cd /d "%~dp0"
if not exist .venv python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt --quiet
where npm >nul 2>nul
if %errorlevel%==0 (
  pushd frontend_react
  call npm install --silent
  call npm run build --silent
  popd
) else (
  echo npm not found: skipping GUI build ^(API only^).
)
echo AttoSpike: http://localhost:8000
python -m uvicorn backend.api:app --host 127.0.0.1 --port 8000
