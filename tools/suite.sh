#!/bin/sh
# MK27 / PRD R12: run the whole suite in shards that each fit a CI timeout.
#
#   tools/suite.sh          fast shard only
#   tools/suite.sh all      fast + slow
#   tools/suite.sh full     fast + slow + gated (the full mutation run)
#
# Measured on a 2-core pod, 2026-11: fast ~6 min (367 tests), slow ~5 min (41), gated ~3 min (2).
# The fast shard is the majority of the TESTS but not of the time - most of the wall clock is a long tail of
# medium tests (2-6 s each: parametrised TCAD checks), not a few big ones. Stated so nobody assumes "-m
# 'not slow'" means "quick"; it means "no single test dominates".
#
# Each shard exits non-zero on failure, so `set -e` stops at the first one that breaks.
set -e
cd "$(dirname "$0")/.."

echo "== shard 1: fast (not slow, not gated) =="
# MK71: the result is recorded into docs/SUITE_STATUS.md, so shipping without a full run is visible rather than
# assumed. `set -e` still stops on the first failing shard; the record is written by the wrapper below.
python3 tools/run_shard.py fast "not slow and not gated"

if [ "$1" = "all" ] || [ "$1" = "full" ]; then
  echo "== shard 2: slow =="
  python3 tools/run_shard.py slow "slow and not gated"
fi

if [ "$1" = "full" ]; then
  # the gated shard is the full mutation run: about 3 minutes
  echo "== shard 3: gated (full mutation run) =="
  ATTOSPIKE_SLOW=1 python3 tools/run_shard.py gated "gated"
fi

echo "== done =="
