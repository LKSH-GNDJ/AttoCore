#!/usr/bin/env bash
# Dev mode: API only, auto-reload, local access only. For the full GUI use ./run.sh.
set -e
cd "$(dirname "$0")"
python3 -m pip install -r requirements.txt pytest httpx --quiet
exec python3 -m uvicorn backend.api:app --reload --host "${ATTOSPIKE_HOST:-127.0.0.1}" --port 8000
