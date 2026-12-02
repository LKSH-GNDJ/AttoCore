"""
tools/make_archive.py

Build a release archive that cannot contain build debris (audit F5; the same class as the v0.10 audit's B11).

The archive is made from the tree by applying the rules in .gitignore plus a fixed deny list, so a working tree that
has been through `pip install -e .`, a test run or a frontend build still produces a clean archive. Directories that
are ignored are skipped whole (so `build/lib/backend` can never sneak in through a nested path).

Usage:
    python tools/make_archive.py OUT.zip [--with-gui]     # --with-gui keeps frontend_react/dist (prebuilt GUI bundle)
"""
from __future__ import annotations

import argparse
import fnmatch
import pathlib
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
ALWAYS_DENIED = {".git", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", "build", "node_modules",
                 ".venv", "venv", "dist-release", ".coverage"}
ALWAYS_DENIED_GLOBS = ["*.pyc", "*.egg-info", "*.db", "*.sqlite", "components.bundle.cjs", ".components.bundle.lock",
                       "last_verify.json", "release-notes.md"]


def _gitignore_globs() -> list[str]:
    out = []
    gi = ROOT / ".gitignore"
    if gi.exists():
        for line in gi.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith(("#", "!")):
                out.append(line.rstrip("/"))
    return out


def _denied(rel: pathlib.PurePosixPath, with_gui: bool) -> bool:
    parts = rel.parts
    for part in parts:
        if part in ALWAYS_DENIED or any(fnmatch.fnmatch(part, g) for g in ALWAYS_DENIED_GLOBS):
            return True
    if parts[:2] == ("frontend_react", "dist"):
        return not with_gui
    rels = rel.as_posix()
    for g in _gitignore_globs():
        if g in ("frontend_react/dist",):
            continue
        if fnmatch.fnmatch(rels, g) or any(fnmatch.fnmatch(p, g) for p in parts) or any(
                fnmatch.fnmatch("/".join(parts[:i + 1]), g) for i in range(len(parts))):
            return True
    return False


def files(with_gui: bool = False) -> list[pathlib.Path]:
    out = []
    for p in sorted(ROOT.rglob("*")):
        if p.is_file() and not _denied(pathlib.PurePosixPath(p.relative_to(ROOT).as_posix()), with_gui):
            out.append(p)
    return out


def build(out: pathlib.Path, with_gui: bool = False, prefix: str = "attospike") -> int:
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files(with_gui):
            z.write(p, f"{prefix}/{p.relative_to(ROOT).as_posix()}")
            n += 1
    return n


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--with-gui", action="store_true")
    a = ap.parse_args()
    print(f"wrote {build(pathlib.Path(a.out), a.with_gui)} files to {a.out}")
    sys.exit(0)
