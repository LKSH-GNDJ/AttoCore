#!/usr/bin/env bash
# Start the recommended React (Vite) frontend. Requires: npm install first.
set -e
cd "$(dirname "$0")"
npm install
npm run dev
