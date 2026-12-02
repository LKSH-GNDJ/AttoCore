"""
tools/link_check.py

MK63 / PRD R55: the documents' references still point somewhere.

A document that cites `docs/X.md` or `tests/test_y.py` is making a checkable claim about the tree. Rename a file
and the claim silently becomes false — the same decay as the stale counts and the stale labels, in the one place
nobody looks: the pointer rather than the number.

Historical documents are allowed to reference things that no longer exist, because that is what history is. Each
such reference is listed with a reason, so an exemption is a deliberate act.

Usage:
    python tools/link_check.py           # report
    python tools/link_check.py --check   # exit 1 on an unjustified broken reference
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

# References that are deliberately to things that no longer exist, with the reason. A broken pointer in a
# historical document is not a defect; a broken pointer in a current one is.
EXEMPT = {
    ("AUDIT_LOG.md", "tests/test_stdp_queue_mechanics.py"):
        "the audit log records the test that existed then; it was renamed in MK9",
    ("MK2_CHANGELOG.md", "frontend_react/dist/dist/"):
        "the changelog describes a directory that was a BUG (a nested build duplicate); it must not exist",
}

# Paths that documents WRITE ABOUT rather than link to: placeholders in prose, and old names quoted while
# explaining that they are old. Keyed by the path alone, because a mention is a property of the string, not of
# the file that mentions it. Writing about a path is not a claim that it exists.
NOT_A_REFERENCE = {
    "docs/X.md": "a placeholder used in the PRD to explain what a reference looks like",
    "tests/test_y.py": "a placeholder used in the PRD to explain what a reference looks like",
    "docs/TRAP_SYNAPSE.md": "the old name of SYNAPSE_DIRECTION.md, quoted where the rename is described",
    "tests/test_param_coverage.py": "a wrong name this project wrote and then corrected; quoted as such",
}

# `data/` is deliberately NOT scanned: it holds runtime state (the run database, the last-verify file) which
# exists only after the suite has run. A reference to it is a reference to something that may legitimately be
# absent - and a check whose result depends on whether you have run the tests is not a check.
PATH_RE = re.compile(r"`((?:docs/|backend/|tests/|tools/|frontend_react/|hdl/)[\w./-]+)`")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)#][^)]*)\)")


def scan() -> list[tuple[str, str]]:
    broken = []
    docs = sorted(ROOT.glob("docs/*.md")) + [ROOT / "README.md", ROOT / "MK2_CHANGELOG.md"]
    for d in docs:
        text = d.read_text()
        for m in LINK_RE.finditer(text):
            target = m.group(1).strip()
            if target.startswith("http") or target.startswith("#"):
                continue
            if not (d.parent / target).exists():
                broken.append((d.name, target))
        for m in PATH_RE.finditer(text):
            target = m.group(1)
            if not (ROOT / target).exists():
                broken.append((d.name, target))
    seen, out = set(), []
    for d, t in broken:
        if (d, t) not in seen:
            seen.add((d, t))
            out.append((d, t))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    broken = scan()
    unjustified = [(d, t) for d, t in broken if (d, t) not in EXEMPT and t not in NOT_A_REFERENCE]
    for d, t in broken:
        why = EXEMPT.get((d, t)) or NOT_A_REFERENCE.get(t)
        print(f"  {'ok  ' if why else 'BROKEN'} {d}: {t}" + (f"  ({why})" if why else ""))
    print(f"{len(broken) - len(unjustified)}/{len(broken)} broken reference(s) are justified")
    if unjustified:
        print("UNJUSTIFIED:", unjustified)
    # without --check this is a report: it prints and exits 0. With --check it is a gate.
    return (0 if not unjustified else 1) if args.check else 0


if __name__ == "__main__":
    sys.exit(main())
