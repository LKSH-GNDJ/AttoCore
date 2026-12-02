"""
tools/param_coverage.py

MK57 / PRD R49: which parts of each parameter's range the tests actually exercise.

MK56 found that every recovery study used tox = 2.0 nm, which is why a generator that crashed below 1.9 nm went
unnoticed for fifty releases. That is a general failure mode, so this measures it generally: record the arguments
the tests pass to the core entry points, then report how much of each declared range they cover.

The output is a report, not a gate: a parameter with one value is not automatically a bug, but it is a place where
a whole class of defect can hide, and it should be a deliberate choice rather than an accident.

Usage:
    python tools/param_coverage.py                 # run the recorded set, print and write the report
    python tools/param_coverage.py --files a b c   # a narrower set
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
RECORD = ROOT / "data" / "param_coverage.json"

# Which schema declares the range for each entry point. The ranges are READ FROM THE MODELS, not typed here:
# the first version of this file carried a hand-written table and got `mosfet.params.na_cm3` wrong (1e14 where
# the model refuses below 1e15), which is the same drift this report exists to catch, one level up.
WATCHED = {
    "mosfet.params": "MosfetRequest",
    "tcad_mos.simulate": "MosRequest",
    "calibrate.recover": "CalibrateRecoverRequest",
    "calibrate.fit_iv": "IvFitRequest",
    "noc.Noc": "NocRequest",
    "power.breakdown": "PowerRequest",
}


# An accepted value outside the declared range is only acceptable with a reason, written here.
JUSTIFIED = {
    ("mosfet.params", "v_sat_cm_s"): "check 10 evaluates the v_sat -> infinity limit to show the model reduces to "
                                     "the square law; the API bounds it at 5e7, the model must not",
}


def declared_ranges() -> dict:
    """ge/le for every field of every named schema, read from pydantic rather than retyped."""
    import sys
    sys.path.insert(0, str(ROOT))
    from backend.models import schemas

    out = {}
    for target, model_name in WATCHED.items():
        model = getattr(schemas, model_name, None)
        if model is None:
            out[target] = {}
            continue
        fields = {}
        for fname, info in model.model_fields.items():
            ge = next((getattr(m, "ge", None) for m in info.metadata if getattr(m, "ge", None) is not None), None)
            le = next((getattr(m, "le", None) for m in info.metadata if getattr(m, "le", None) is not None), None)
            if ge is not None or le is not None:
                fields[fname] = (ge, le)
        out[target] = fields
    return out

RECORDER = r'''
import json, os, sys
sys.path.insert(0, %r)
RECORD = {}
REJECTED = {}
def note(target, kwargs):
    d = RECORD.setdefault(target, {})
    for k, v in kwargs.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            d.setdefault(k, []).append(float(v))

import backend.core.mosfet as mosfet
import backend.core.tcad_mos as tcad
import backend.core.calibrate as calibrate
import backend.core.noc as noc
import backend.core.power as power

for name, mod, fn in (("mosfet.params", mosfet, "params"), ("tcad_mos.simulate", tcad, "simulate"),
                      ("calibrate.recover", calibrate, "recover"), ("calibrate.fit_iv", calibrate, "fit_iv"),
                      ("power.breakdown", power, "breakdown")):
    orig = getattr(mod, fn)
    def make(orig=orig, name=name):
        def wrapper(*a, **kw):
            try:
                out = orig(*a, **kw)
            except Exception:
                note(name, kw)
                REJECTED.setdefault(name, {})
                for k, v in kw.items():
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        REJECTED[name].setdefault(k, []).append(float(v))
                raise
            note(name, kw)
            return out
        return wrapper
    setattr(mod, fn, make())

_noc_init = noc.Noc.__init__
def _init(self, *a, **kw):
    note("noc.Noc", kw)
    return _noc_init(self, *a, **kw)
noc.Noc.__init__ = _init

import pytest
code = pytest.main(sys.argv[1:])
with open(%r, "w") as f:
    json.dump({"accepted": RECORD, "rejected": REJECTED}, f)
sys.exit(code)
'''


def run(files: list[str], extra: list[str]) -> dict:
    script = RECORDER % (str(ROOT), str(RECORD))
    path = ROOT / "data" / "_record_run.py"
    path.parent.mkdir(exist_ok=True)
    path.write_text(script)
    cmd = [sys.executable, str(path), *files, "-q", "-p", "no:cacheprovider", "-m", "not slow and not gated",
           *extra]
    subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    path.unlink(missing_ok=True)
    if not RECORD.exists():
        return {}, {}
    data = json.loads(RECORD.read_text())
    return data.get("accepted", {}), data.get("rejected", {})


def report(record: dict, rejected: dict | None = None) -> str:
    rejected = rejected or {}
    lines = ["# Parameter-space coverage", "",
             "Generated by `tools/param_coverage.py`; checked for internal consistency by",
             "`tests/test_param_extremes.py`.", "",
             "MK56 found that every recovery study used one oxide thickness, which is why a generator that",
             "crashed below 1.9 nm went unnoticed for fifty releases. This measures the same thing generally:",
             "**how much of each declared range the tests actually visit.**", "",
             "A single value is not automatically a bug — but it is where a whole class of defect can hide, and it",
             "should be a decision rather than an accident.", "",
             "| entry point | parameter | values used | distinct | range visited | declared |",
             "|---|---|---|---|---|---|"]
    declared = declared_ranges()
    for target, params in sorted(record.items()):
        spec = declared.get(target, {})
        for name, values in sorted(params.items()):
            lo, hi = spec.get(name, (None, None))
            vmin, vmax = min(values), max(values)
            if lo is not None and hi is not None:
                decl = f"{lo:g} … {hi:g}"
            elif lo is not None:
                decl = f">= {lo:g}"
            elif hi is not None:
                decl = f"<= {hi:g}"
            else:
                decl = "(no schema bound)"
            visited = f"{vmin:g} … {vmax:g}"
            lines.append(f"| `{target}` | `{name}` | {len(values)} | **{len(set(values))}** | {visited} | {decl} |")

    thin = [(t, p, len(set(v))) for t, ps in record.items() for p, v in ps.items() if len(set(v)) == 1]
    lines += ["", "## Parameters the tests visit exactly once", "",
              "These are the ones to think about. Each is a range the code accepts and the tests never vary.", ""]
    if thin:
        for t, p, _n in sorted(thin):
            lines.append(f"* `{t}` / `{p}`")
    else:
        lines.append("* none")
    # MK58: an out-of-range value is not automatically a problem - it may be a rejection test. What would be a
    # problem is a value the model ACCEPTED while outside the range it declares.
    unjustified = []
    for target, params in sorted(record.items()):
        spec = declared.get(target, {})
        for name, values in sorted(params.items()):
            lo, hi = spec.get(name, (None, None))
            if lo is None and hi is None:
                continue
            rej_vals = set(rejected.get(target, {}).get(name, []))
            for v in sorted(set(values)):
                outside = (lo is not None and v < lo) or (hi is not None and v > hi)
                if outside and v not in rej_vals and (target, name) not in JUSTIFIED:
                    unjustified.append((target, name, v))
    lines += ["", "## Values outside the declared range", ""]
    if unjustified:
        lines.append("**Accepted by the model while outside the range its schema declares:**")
        lines.append("")
        for t, p, v in unjustified:
            lines.append(f"* `{t}` / `{p}` = {v:g}")
    else:
        lines.append("None. Every out-of-range value the tests pass is either rejected by the model, or listed in")
        lines.append("`JUSTIFIED` below with a reason.")
    lines += ["", "### Justified exceptions", ""]
    for (t, p), why in sorted(JUSTIFIED.items()):
        lines.append(f"* `{t}` / `{p}` — {why}")
    lines += ["", "## What this does not tell you", "",
              "* Coverage of a range is not correctness inside it — a parameter can be varied and still be wrong.",
              "* The recorded set is whatever the run was pointed at; a narrower run reports a narrower picture.",
              "* Values are recorded from keyword arguments, so a test that passes positionally is invisible here.",
              ""]
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", nargs="*", default=[
        "tests/test_mosfet.py", "tests/test_tcad_mos.py", "tests/test_temperature.py",
        "tests/test_error_budget.py", "tests/test_identifiability.py", "tests/test_power_breakdown.py",
        "tests/test_noc_deadlock.py", "tests/test_oxide_range.py"])
    args = ap.parse_args()
    rec, rej = run(args.files, [])
    out = ROOT / "docs" / "PARAM_COVERAGE.md"
    out.write_text(report(rec, rej))
    print(f"wrote {out.relative_to(ROOT)}: {sum(len(p) for p in rec.values())} parameters recorded")
    print(report(rec, rej).split("## Parameters")[0][-700:])
    sys.exit(0)
