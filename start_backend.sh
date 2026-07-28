#!/usr/bin/env bash
# Start the FastAPI backend (dev mode, auto-reload).
set -e
cd "$(dirname "$0")"
pip install -r requirements.txt --quiet
uvicorn backend.api:app --reload --host 0.0.0.0 --port 8000
