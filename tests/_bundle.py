"""One shared esbuild bundle of the GUI components for every test that needs it (audit F3).

Four test modules used to build and then delete the same file, `frontend_react/components.bundle.cjs`, each in its
own module-scoped fixture. Run serially that is fine; run in parallel (pytest -n) one module deleted the file while
another was importing it. Now the bundle is built at most once, under a file lock, and removed only when the whole
session ends (conftest.pytest_sessionfinish, controller process only)."""
from __future__ import annotations

import fcntl
import pathlib
import subprocess

FRONTEND = pathlib.Path(__file__).resolve().parent.parent / "frontend_react"
BUNDLE = FRONTEND / "components.bundle.cjs"
_LOCK = FRONTEND / ".components.bundle.lock"


def ensure_bundle() -> pathlib.Path:
    esbuild = FRONTEND / "node_modules" / ".bin" / "esbuild"
    with open(_LOCK, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            newest_src = max(p.stat().st_mtime for p in FRONTEND.glob("src/**/*.js*"))
            fresh = BUNDLE.exists() and BUNDLE.stat().st_mtime >= newest_src
            if not fresh:
                tmp = BUNDLE.with_suffix(".tmp.cjs")
                subprocess.run([str(esbuild), "components_entry.jsx", "--bundle", "--platform=node", "--format=cjs",
                                f"--outfile={tmp}", "--loader:.jsx=jsx", "--external:react", "--external:react-dom",
                                "--external:recharts", "--define:import.meta.env={\"VITE_API_BASE\":\"/api\"}",
                                "--log-level=error"], cwd=FRONTEND, check=True, capture_output=True)
                tmp.replace(BUNDLE)          # atomic: a reader never sees a half-written file
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
    return BUNDLE


def cleanup() -> None:
    BUNDLE.unlink(missing_ok=True)
    _LOCK.unlink(missing_ok=True)
