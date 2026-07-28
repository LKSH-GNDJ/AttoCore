#!/usr/bin/env bash
# Serve the zero-build static frontend (no npm required).
set -e
cd "$(dirname "$0")/frontend"
python3 -m http.server 5500
