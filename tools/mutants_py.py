"""
tools/mutants_py.py

MK48 / PRD R40: mutation testing for the PYTHON tests, not just the RTL.

The project has 23 RTL mutants, and the PRD's non-functional section says "every check can fail". That has been
enforced for the Verilog and never once for the Python: forty releases of backend tests have been trusted.

A mutant here is a deliberate, semantic change to a backend function - a flipped operator, an off-by-one, a
dropped guard - together with the tests that MUST fail when it is applied. A mutant that survives is a hole in
the suite, and that is the point of the exercise.

Usage:
    python tools/mutants_py.py              # run every mutant, restore the tree, report
    python tools/mutants_py.py --list       # show them without running
    python tools/mutants_py.py --only 3     # run one

Safety: every mutation is applied to a copy of the file's text and restored in a `finally`, and the file's
SHA-256 is verified after restoration. Nothing is left changed.
"""
from __future__ import annotations

import argparse
import hashlib
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

# (id, file, exact original, mutated, [tests that must fail])
MUTANTS = [
    ("M1", "backend/core/mosfet.py",
     "vt = vfb + 2 * phif + gamma * math.sqrt(2 * phif + vsb)",
     "vt = vfb + 2 * phif - gamma * math.sqrt(2 * phif + vsb)",
     ["tests/test_mosfet.py::test_all_checks_pass"]),

    ("M2", "backend/core/mosfet.py",
     'swing_mv_dec = 60.0 * a["t_k"] / 300.0',
     'swing_mv_dec = 60.0 * 300.0 / a["t_k"]',
     ["tests/test_temperature.py::test_the_subthreshold_swing_follows_the_thermal_limit"]),

    ("M3", "backend/core/tcad_mos.py",
     "return NI * (t_k / T_REF) ** 1.5 * math.exp(-(eg_at(t_k) / (2 * KB)) * (1.0 / t_k - 1.0 / T_REF))",
     "return NI",
     ["tests/test_temperature.py::test_the_threshold_falls_with_temperature"]),

    ("M4", "backend/core/noc.py",
     "        if dc > c: return E",
     "        if dc > c: return W",
     ["tests/test_noc_deadlock.py::test_routing_is_dimension_order_by_construction"]),

    ("M5", "backend/core/noc.py",
     "        if dc > c: return E\n        if dc < c: return W\n        if dr > r: return S",
     "        if dr > r: return S\n        if dc > c: return E\n        if dc < c: return W",
     ["tests/test_noc_deadlock.py::test_routing_is_dimension_order_by_construction"]),

    ("M6", "backend/core/power.py",
     'p_leak_w = n_cells * st["i_leak_na_per_cell"] * 1e-9 * vdd',
     'p_leak_w = n_cells * st["i_leak_na_per_cell"] * 1e-9 * vdd * f_hz',
     ["tests/test_power_breakdown.py::test_static_power_does_not_depend_on_frequency_or_activity"]),

    ("M7", "backend/core/power.py",
     "frac = (min(1.0, transitions / mem_bits) if mem_bits else 0.0) if mem_write_frac is None else mem_write_frac",
     "frac = 1.0 if mem_write_frac is None else mem_write_frac",
     ["tests/test_power_breakdown.py::test_memory_costs_nothing_when_nothing_is_written"]),

    ("M8", "backend/core/traps.py",
     'max(float(pt["g_over_g0"]) for pt in traj)',
     'min(float(pt["g_over_g0"]) for pt in traj)',
     ["tests/test_traps.py"]),

    ("M9", "backend/core/jobs.py",
     "def get(job_id: str) -> dict | None:",
     "def get(job_id: str) -> dict:",
     ["tests/test_type_check.py::test_the_two_real_defects_it_found_stay_fixed"]),

    ("M10", "backend/core/synth.py",
     "    if not pi[\"available\"] or pnr is None:",
     "    if not pi[\"available\"]:",
     ["tests/test_type_check.py::test_the_two_real_defects_it_found_stay_fixed"]),

    ("M11", "backend/core/consistency.py",
     "return abs(mosfet.params(na_cm3=na_cm3, tox_nm=tox_nm)[\"vt\"] - cap[\"vt_numeric\"] - 0.45)",
     "return abs(mosfet.params(na_cm3=na_cm3, tox_nm=tox_nm)[\"vt\"] - cap[\"vt_numeric\"] - 0.55)",
     ["tests/test_consistency.py"]),

    # ---- MK49: the API surface and the fitters, where the tests are thinnest
    ("M12", "backend/models/schemas.py",
     "class MosRequest(StrictModel):\n    na_cm3: float = Field(1e17, ge=1e14, le=1e19)",
     "class MosRequest(StrictModel):\n    na_cm3: float = Field(1e17, ge=1e14, le=1e18)",
     ["tests/test_schema_bounds.py"]),

    ("M13", "backend/models/schemas.py",
     "class MosRequest(StrictModel):\n    na_cm3: float = Field(1e17, ge=1e14, le=1e19)",
     "class MosRequest(StrictModel):\n    na_cm3: float = Field(1e17, ge=1e13, le=1e19)",
     ["tests/test_schema_bounds.py"]),

    # M14: MK76 found this mutant APPLIED in the shipped tree - the job hand-off returned 500 for a validation
    # error, which is exactly what M14 does. The line it originally targeted had been replaced by the mutant
    # itself, so it reported "stale" and the corruption looked like drift. It targets the real line again.
    ("M14", "backend/api.py",
     '            code = 422 if err.startswith("ValueError:") else 500',
     "            code = 500",
     ["tests/test_api_validation.py"]),

    ("M15", "backend/core/benchmark.py",
     "        runs = [evaluate(base.weights, s, seed=d) for d in range(1, draws + 1)]",
     "        runs = [evaluate(base.weights, s, seed=1) for d in range(1, draws + 1)]",
     ["tests/test_benchmark.py"]),

    ("M16", "backend/core/calibrate.py",
     "def recover(",
     "def recover_unused(",
     ["tests/test_calibration_recovery.py"]),

    ("M17", "backend/core/power.py",
     "    total_w = sum(power_w.values())",
     "    total_w = power_w[\"switching\"]",
     ["tests/test_power_breakdown.py::test_every_term_is_present_and_the_total_is_the_sum"]),

    ("M18", "backend/core/tcad_mos.py",
     "    if t_k == T_REF:\n        return NI",
     "    if t_k == T_REF:\n        return NI * 1.0001",
     ["tests/test_temperature.py::test_nothing_moves_at_300_k"]),

    ("M19", "backend/core/noc.py",
     "        return len(self.fifo[node][port]) < self.depth - (1 if port == L else 0)",
     "        return len(self.fifo[node][port]) <= self.depth - (1 if port == L else 0)",
     ["tests/test_noc_deadlock.py"]),
    ("M20", "backend/core/calibrate.py",
     "            fields = [f.replace(\",\", \".\") for f in fields]",
     "            fields = list(fields)",
     ["tests/test_table_formats.py::test_decimal_commas_from_a_spreadsheet_parse"]),
    # a route rename: the GUI would break on click, and only on click - this is the static guard for that class
    ("M21", "backend/api.py",
     '@app.post("/api/power")',
     '@app.post("/api/power-estimate")',
     ["tests/test_client_routes.py::test_every_client_call_reaches_a_real_route"]),
    # a dropped response key: the GUI reads these, and a missing one breaks a tab silently until clicked
    # M22 drops a field the GUI reads. It targets `avg_power_uw`, which is always present, rather than
    # `energy_per_post_spike_pj`, which is conditional on there being post-spikes and therefore not a contract.
    ("M22", "backend/core/power.py",
     '            "avg_power_uw": round(e_pj * 1e-12 / t_s * 1e6, 4) if t_s else None,\n', "",
     ["tests/test_api_shape.py::test_a_power_row_keeps_the_field_the_gui_reads"]),
    # nondeterminism: the seeded RNG becomes unseeded. MK66 listed test_determinism.py as the one guard with no
    # negative control; this is it.
    ("M23", "backend/core/crossbar_sim.py",
     "        rng = random.Random(seed)",
     "        rng = random.Random()",
     ["tests/test_determinism.py::test_the_crossbar_weights_repeat_for_a_seed"]),
]

# A CONTROL is the opposite of a mutant: a change that must NOT be caught, because it changes no behaviour.
# Without one, a harness that reports everything as "caught" looks perfect. This is how the suite proves it can
# tell the difference.
CONTROLS = [
    ("C1", "backend/core/benchmark.py", "import math", "import math  # comment only",
     ["tests/test_benchmark.py"]),
]


def _sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_one(mid: str, rel: str, old: str, new: str, tests: list[str], timeout: int = 280) -> dict:
    """Apply a change, run the named tests, and put the file back - verifying that it went back.

    MK76: a mutant was found APPLIED in a shipped tree. The restore is now compared by hash, and a mismatch stops
    the run rather than leaving a corrupted tree behind.
    """
    path = ROOT / rel
    original = path.read_text()
    before = _sha(path)
    if old not in original:
        return {"id": mid, "status": "stale", "detail": "the original text was not found - update the mutant"}
    if original.count(old) != 1:
        return {"id": mid, "status": "ambiguous", "detail": f"{original.count(old)} matches"}
    try:
        path.write_text(original.replace(old, new, 1))
        cmd = [sys.executable, "-m", "pytest", *tests, "-x", "-q", "-p", "no:cacheprovider"]
        try:
            res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return {"id": mid, "status": "timeout", "detail": "tests did not finish"}
        caught = res.returncode != 0
        detail = "caught" if caught else "SURVIVED - the named tests passed with the change applied"
        return {"id": mid, "status": "caught" if caught else "survived", "detail": detail}
    finally:
        path.write_text(original)
        if _sha(path) != before:
            print(f"  CORRUPTED {rel}: the restore did not match the original")
            raise RuntimeError(f"{rel} was NOT restored correctly - check it before continuing")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--only", default=None)
    args = ap.parse_args()
    all_cases = [(m, "mutant") for m in MUTANTS] + [(c, "control") for c in CONTROLS]
    chosen = [(m, kind) for (m, kind) in all_cases if args.only is None or m[0] == args.only]
    if args.list:
        for (mid, rel, old, new, tests), _kind in chosen:
            print(f"{mid}: {rel}: {old[:60]!r} -> {new[:60]!r}  ({tests[0]})")
        return 0
    results = [(run_one(*m), kind) for m, kind in chosen]
    for r, kind in results:
        print(f"{r['id']:>3}  {kind:<7} {r['status']:<9} {r['detail']}")

    mutants = [(r, k) for r, k in results if k == "mutant"]
    controls = [(r, k) for r, k in results if k == "control"]
    caught = [r["id"] for r, _ in mutants if r["status"] == "caught"]
    survived = [r["id"] for r, _ in mutants if r["status"] == "survived"]
    other = [r["id"] for r, _ in mutants if r["status"] not in ("caught", "survived")]
    ctrl_bad = [r["id"] for r, _ in controls if r["status"] != "survived"]

    print(f"\nmutants:  {len(caught)}/{len(mutants)} caught")
    print(f"controls: {len(controls) - len(ctrl_bad)}/{len(controls)} survived, as they must")
    if survived:
        print("SURVIVORS (holes in the suite):", survived)
    if ctrl_bad:
        print("CONTROLS CAUGHT (the harness is over-reporting):", ctrl_bad)
    if other:
        print("NOT RUN:", other)
    return 0 if not survived and not other and not ctrl_bad else 1


if __name__ == "__main__":
    sys.exit(main())
