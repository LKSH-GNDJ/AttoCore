#!/usr/bin/env bash
# One command: install deps, build the React GUI, serve GUI + API on :8000.
# Needs python3 and (for the GUI build) node/npm. Without npm the API still runs.
set -e
cd "$(dirname "$0")"
python3 -m pip install -r requirements.txt --quiet
if command -v npm >/dev/null 2>&1; then
  (cd frontend_react && npm install --silent && npm run build --silent)
else
  echo "npm not found: skipping GUI build (API only)."
fi
echo "AttoSpike: http://localhost:8000"
exec python3 -m uvicorn backend.api:app --host "${ATTOSPIKE_HOST:-127.0.0.1}" --port 8000
