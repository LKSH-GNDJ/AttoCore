"""
tools/run_shard.py

MK71: run one shard and record the outcome into docs/SUITE_STATUS.md.

`tools/suite.sh` calls this for each shard. Splitting it out means the record is written by the same code that runs
the shard, so the two cannot drift - and a shard that fails still records, which is what makes a red run visible
rather than merely absent.
"""
from __future__ import annotations

import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools import suite_status   # noqa: E402


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: run_shard.py <shard> <marker-expression>")
        return 2
    shard, marker = sys.argv[1], sys.argv[2]
    res = subprocess.run([sys.executable, "-m", "pytest", "tests", "-q", "-m", marker],
                         cwd=ROOT, capture_output=True, text=True)
    out = res.stdout + res.stderr
    sys.stdout.write(out)
    counts = {k: int(v) for k, v in re.findall(r"(\d+) (passed|failed|skipped|error)", out)}
    got = re.search(r"(\d+) (?:/|of) (\d+) tests collected", out)
    suite_status.record(shard, counts.get("passed", 0), counts.get("failed", 0) + counts.get("error", 0),
                        counts.get("skipped", 0), int(got.group(2)) if got else None)
    return res.returncode


if __name__ == "__main__":
    sys.exit(main())
