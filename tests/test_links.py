"""
tests/test_links.py

MK63 / PRD R55: the documents' references still point somewhere.

A document that cites `docs/X.md` or `tests/test_y.py` is making a checkable claim about the tree. Rename a file
and the claim silently becomes false — the same decay as the stale counts and labels, in the one place nobody
looks: the pointer rather than the number.

Found five broken references on the first scan, three of them real:
  * `README.md` and `MK2_CHANGELOG.md` cited `docs/TRAP_SYNAPSE.md`, renamed to `SYNAPSE_DIRECTION.md`;
  * **my own generated `PARAM_COVERAGE.md` cited `tests/test_param_coverage.py`**, which does not exist — I wrote
    the guard as `test_param_extremes.py` two releases earlier and the document repeated the wrong name.

The other two are historical and are exempted with a reason: the audit log records the test that existed then, and
the changelog describes a directory that was a *bug* and must not exist.
"""
from __future__ import annotations

import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.link_check import EXEMPT, NOT_A_REFERENCE, scan   # noqa: E402


def test_every_reference_resolves_or_is_exempt():
    broken = scan()
    unjustified = [(d, t) for d, t in broken if (d, t) not in EXEMPT and t not in NOT_A_REFERENCE]
    assert not unjustified, f"broken reference(s) with no justification: {unjustified}"


def test_every_exemption_still_refers_to_a_real_break():
    """An exemption for something that now resolves is stale, and stale exemptions hide future breaks."""
    broken = set(scan())
    stale = [k for k in EXEMPT if k not in broken]
    assert not stale, f"exemption(s) no longer needed: {stale}"


def test_every_exemption_has_a_reason():
    for key, why in list(EXEMPT.items()) + list(NOT_A_REFERENCE.items()):
        assert isinstance(why, str) and len(why) > 20, key


def test_mentions_are_not_references():
    """A document writing ABOUT a path is not claiming it exists - the same distinction the backtick convention
    makes for numbers, applied to paths."""
    for path, why in NOT_A_REFERENCE.items():
        assert path.startswith(("docs/", "tests/", "backend/", "tools/")), path
        assert "placeholder" in why or "old name" in why or "wrong name" in why, why


def test_the_flag_means_what_it_says():
    """`--check` is a gate; without it the tool is a report. An unused flag is a flag that lies."""
    import subprocess
    report = subprocess.run([sys.executable, str(ROOT / "tools" / "link_check.py")],
                            cwd=ROOT, capture_output=True, text=True, timeout=120)
    check = subprocess.run([sys.executable, str(ROOT / "tools" / "link_check.py"), "--check"],
                           cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert report.returncode == 0, "the report form must not fail the shell"
    assert check.returncode == 0, check.stdout[-800:]
    assert "justified" in report.stdout


def test_the_check_command_agrees():
    res = subprocess.run([sys.executable, str(ROOT / "tools" / "link_check.py"), "--check"],
                         cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stdout[-1500:] + res.stderr[-500:]


def test_the_scan_actually_finds_references():
    """A scanner that silently matches nothing would pass every test above."""
    text = (ROOT / "README.md").read_text()
    assert "docs/" in text
    from tools.link_check import PATH_RE
    assert len(PATH_RE.findall(text)) > 5, "the README should reference several files"
