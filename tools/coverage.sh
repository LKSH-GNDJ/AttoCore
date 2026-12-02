#!/bin/sh
# MK38 / PRD R30 (audit G8): measure backend coverage and enforce a floor.
#
#   tools/coverage.sh            the fast shard (a few minutes)
#   tools/coverage.sh all        fast + slow, in one coverage session (much longer)
#
# The floor applies to the selection being run, which is why it is stated per shard rather than globally: the
# slow tests are what cover tcad_sp, formal, jobs and rtl_verify, so a fast-only number understates them badly.
set -e
cd "$(dirname "$0")/.."

if [ "$1" = "all" ]; then
  echo "== coverage: whole suite =="
  python3 -m pytest tests -q -m "not gated" --cov=backend.core --cov-report=term:skip-covered --cov-fail-under=60
else
  echo "== coverage: fast shard (floor 60 %) =="
  python3 -m pytest tests -q -m "not slow and not gated" --ignore=tests/test_tcad_param_space.py \
      --cov=backend.core --cov-report=term:skip-covered --cov-fail-under=60
fi
