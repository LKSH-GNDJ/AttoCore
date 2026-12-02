"""
tools/audit_status.py

Generate docs/AUDIT_STATUS.md from the findings in AttoSpike_Audit_Report.md (MK37).

The audit was a snapshot: B1-B12 and G1-G10, written once, fixed over many releases, and never revisited. By
MK37 it was actively misleading - G10 still said "no multi-chip/CDC links" four releases after MK3/MK4 built
them, and "the STDP engine still falls behind the ideal model" two releases after MK9/MK10 fixed it.

This turns the snapshot into a status: every finding, where it stands, which release closed it, and which test
keeps it closed. tests/test_audit_status.py fails when the two disagree.

Run: python tools/audit_status.py
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

# id, short title, status, release that closed it, what enforces it now
ENTRIES = [
    ("B1", "Input validation skipped when the tool is missing", "fixed", "MK2",
     "tests/test_audit_regressions.py::test_b1_validation_runs_before_the_tool_probe"),
    ("B2", "NoC latency metric instrumented but never computed", "fixed", "MK2",
     "tests/test_audit_regressions.py::test_b2_noc_latency_is_actually_computed"),
    ("B3", "NoC correctness check silently off in the default configuration", "fixed", "MK2",
     "tests/test_audit_regressions.py::test_b3_noc_properties_are_computed_at_the_default_load"),
    ("B4", "Run database grows without limit; limit=-1 returns every row", "fixed", "MK2",
     "tests/test_audit_regressions.py::test_b4_run_history_is_bounded_and_limit_is_clamped"),
    ("B5", "MOS solver fails its own checks at accepted parameters", "fixed", "MK2",
     "tests/test_audit_regressions.py::test_b5_b6_device_models_pass_their_own_checks_at_the_range_extremes"),
    ("B6", "Same class in the quantum solver", "fixed", "MK2",
     "tests/test_audit_regressions.py::test_b5_b6_device_models_pass_their_own_checks_at_the_range_extremes"),
    ("B7", "lif_neuron.v default SHIFT_N disagrees with the system", "fixed", "MK2",
     "tests/test_audit_regressions.py::test_b7_the_rtl_default_shift_n_matches_the_system_default"),
    ("B8", "Crossbar seeds weights and stimulus from the same value", "fixed", "MK2",
     "tests/test_audit_regressions.py::test_b8_stimulus_and_weights_use_different_streams"),
    ("B9", "/api/simulate/fixed accepts inputs the hardware cannot hold", "fixed", "MK2",
     "tests/test_audit_regressions.py::test_b9_fixed_point_inputs_are_checked_against_the_rtl_port_width"),
    ("B10", "snn_tile init port can swallow an STDP write", "fixed", "MK2",
     "tests/test_audit_regressions.py::test_b10_the_tile_init_port_yields_to_a_live_stdp_write"),
    ("B11", "Release packaging ships ignored files", "fixed", "MK2, hardened MK36",
     "tests/test_audit_regressions.py::test_b11_build_artefacts_are_ignored_and_the_nested_dist_is_gone"),
    ("B12", "Small consistency drift (test count, unguarded routes, dead logging)", "fixed", "MK2, count removed MK36",
     "tests/test_audit_regressions.py::test_b12_the_readme_does_not_state_a_current_test_count"),

    ("G1", "NoC and power had no GUI at all", "closed", "MK2",
     "tests/test_gui_coverage.py::test_every_number_producing_endpoint_has_a_screen"),
    ("G2", "The GUI could synthesise 3 of 7 designs", "closed", "MK2",
     "docs/COMPONENTS.md (Resource Report offers every entry in synth.DESIGNS)"),
    ("G3", "Device models validated on 3-4 points, not their allowed range", "closed", "MK4",
     "tests/test_tcad_param_space.py"),
    ("G4", "Long operations are synchronous HTTP", "closed", "MK2 (job queue), MK39 (hand-off)",
     "tests/test_endpoint_budget.py::test_a_long_endpoint_hands_off_instead_of_blocking"),
    ("G5", "No caching in the device solvers", "closed", "MK2, tightened MK34",
     "tests/test_endpoint_budget.py::test_a_repeat_call_to_a_table_endpoint_is_fast"),
    ("G6", "No retention or indexing for run history; persistence untested", "closed", "MK2",
     "tests/test_persistence_and_jobs.py"),
    ("G7", "Tests skip instead of failing when the toolchain is absent", "closed", "MK2",
     "tests/test_suite_shards.py"),
    ("G8", "No lint, type or coverage job", "closed", "MK2 (ruff), MK38 (coverage), MK40 (mypy)",
     "tests/test_coverage_floor.py, tests/test_type_check.py"),
    ("G9", "No packaging: cannot pip install this", "closed", "MK2 (pyproject), MK33 (py-modules fix)",
     "tests/test_install_and_serve.py"),
    ("G10", "Stated non-goals that bound what the numbers mean", "STALE — superseded", "see below",
     "the claims below were true at the audit and are not true now"),
]

# The parts of G10 that later releases closed. The audit still reads as if they were open, which is why this
# list exists: a non-goal that becomes a goal is the most misleading kind of stale document.
G10_RESOLVED = [
    ("no multi-chip / CDC links", "MK3 (serial_link, forwarded clock, toggle-handshake CDC), MK4 (chip_router, "
                                  "multichip_chain)", "docs/MULTICHIP.md, docs/MULTICHIP_ROUTING.md"),
    ("no virtual channels or multi-flit packets in the mesh", "still true", "docs/NOC_PLACEMENT.md"),
    ("no deadlock-freedom proof (observed only)",
     "MK45 — proved for the stated assumptions (dimension-order XY, single flit, back-pressure, no misrouting), "
     "with each premise checked against the implementation", "docs/NOC_DEADLOCK.md"),
    ("no static / clock-tree / I-O power", "still true", "the Power tab's label"),
    ("memory arrays not counted in the power VCD", "still true", "the Power tab's label"),
    ("no measured calibration data", "still true — this is the project's one outstanding input",
     "docs/CALIBRATION_RECOVERY.md"),
    ("the STDP engine still falls behind the ideal model under heavy load",
     "MK9 (event counters) and MK10 (per-magnitude counters) — distance at 8x8 is now 2 at four lanes",
     "docs/STDP_FIDELITY.md"),
]


def render() -> str:
    lines = [
        "# Audit status",
        "",
        "Generated by `tools/audit_status.py` from `AttoSpike_Audit_Report.md`; enforced by",
        "`tests/test_audit_status.py`. Do not edit by hand.",
        "",
        "The audit was a snapshot. This is its status: every finding, where it stands, which release closed it,",
        "and what keeps it closed.",
        "",
        "## Bugs (B1-B12)",
        "",
        "| id | finding | status | closed by | enforced by |",
        "|---|---|---|---|---|",
    ]
    for ident, title, status, release, enforced in ENTRIES:
        if ident.startswith("B"):
            lines.append(f"| {ident} | {title} | {status} | {release} | `{enforced}` |")
    lines += ["", "## Gaps (G1-G10)", "",
              "| id | finding | status | closed by | enforced by |", "|---|---|---|---|---|"]
    for ident, title, status, release, enforced in ENTRIES:
        if ident.startswith("G"):
            lines.append(f"| {ident} | {title} | {status} | {release} | {enforced} |")

    lines += ["", "## G10 in detail: a non-goal that became a goal", "",
              "The most misleading kind of stale document. Each line below was a stated limitation at the audit.",
              "", "| stated non-goal | now | where |", "|---|---|---|"]
    for claim, now, where in G10_RESOLVED:
        lines.append(f"| {claim} | {now} | {where} |")
    lines += ["", "The audit itself is left as written — it is a record of what was true in v0.10.0, and rewriting",
              "history would make the release notes unreadable. This table is the part that stays current.", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    out = ROOT / "docs" / "AUDIT_STATUS.md"
    out.write_text(render())
    print(f"wrote {out.relative_to(ROOT)}: {len(ENTRIES)} findings, {len(G10_RESOLVED)} non-goals")
    sys.exit(0)
