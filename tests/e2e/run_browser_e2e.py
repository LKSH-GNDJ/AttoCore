"""Real-browser end-to-end test (Playwright/Chromium) against a RUNNING server
(default http://localhost:8000, built GUI served by FastAPI). Run: python3 tests/e2e/run_browser_e2e.py"""
import os
import sys
from playwright.sync_api import sync_playwright

URL = os.environ.get("ATTOSPIKE_URL", "http://localhost:8000")
OUT = os.environ.get("E2E_OUT", "/tmp/e2e")
os.makedirs(OUT, exist_ok=True)
fails = []
def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name, extra)
    if not cond: fails.append(name)

with sync_playwright() as pw:
    b = pw.chromium.launch(); pg = b.new_page(viewport={"width": 1280, "height": 900})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    TOKEN = os.environ.get("ATTOSPIKE_E2E_TOKEN")   # set when the server runs with ATTOSPIKE_TOKEN
    if TOKEN:
        pg.on("dialog", lambda d: d.accept(TOKEN))
    pg.goto(URL); pg.wait_for_selector("text=Backend: connected", timeout=10000)
    check("backend connected", True)

    # --- tabs (MK2 added Mesh (NoC) and Power)
    # The expected count comes from the source of truth (the TABS array in App.jsx), not a number that drifts (audit F4).
    import pathlib
    import re
    _app = (pathlib.Path(__file__).resolve().parent.parent.parent / "frontend_react" / "src" / "App.jsx").read_text()
    _tabs = re.search(r"const TABS = \[(.*?)\];", _app, re.S).group(1)
    n_tabs = len(re.findall(r'"[^"]+"', _tabs))
    check(f"tabs: {n_tabs} screens (from App.jsx)", pg.locator("nav[role=tablist] button").count() == n_tabs)
    # --- Flow home
    check("flow: 9 pipeline steps shown (2 device + 6 digital + network)", pg.locator(".pipeline .step").count() == 9)
    pg.wait_for_function("document.querySelector('[data-testid=live-5]') && document.querySelector('[data-testid=live-5]').innerText.trim().length > 0", timeout=15000)   # the live line fills in after /api/status answers
    check("flow: live yosys state shown", "yosys" in pg.locator("[data-testid=live-5]").inner_text())
    # --- Device Lab
    pg.get_by_role("button", name="Open Device Lab").click()
    pg.get_by_test_id("run-mos").click()
    pg.wait_for_selector("[data-testid=mos-checks]", timeout=30000)
    rows = pg.locator("[data-testid=mos-checks] tbody tr")
    verdicts = pg.locator("[data-testid=mos-checks] tbody td:last-child").all_inner_texts()
    check("device: 7 checks shown, all PASS", len(verdicts) == 7 and all(v == "PASS" for v in verdicts), verdicts)
    vt = pg.locator("[data-testid=mos-metrics] .n").all_inner_texts()
    check("device: Vt numeric and analytic shown", vt[0].endswith("V") and vt[1].endswith("V"), vt)
    check("device: labelled device model", pg.locator(".chip-device-model").count() >= 3)
    check("device: potential and C-V charts drawn", pg.locator(".recharts-line-curve").count() >= 2)
    pg.get_by_label("na").fill("16"); pg.get_by_test_id("run-mos").click()
    pg.wait_for_function("document.querySelector('[data-testid=mos-metrics] .n').innerText !== '%s'" % vt[0], timeout=30000)
    check("device: changing doping changes Vt", True)
    pg.get_by_label("na").fill("17"); pg.get_by_test_id("run-mos").click()
    pg.wait_for_function("document.querySelector('[data-testid=mos-metrics] .n').innerText === '%s'" % vt[0], timeout=30000)
    pg.get_by_test_id("run-sp").click()
    pg.wait_for_selector("[data-testid=sp-checks]", timeout=60000)
    sp = pg.locator("[data-testid=sp-checks] tbody td:last-child").all_inner_texts()
    check("quantum: all Schrodinger-Poisson checks PASS", len(sp) >= 12 and all(v == "PASS" for v in sp), sp)
    dv = pg.locator("[data-testid=sp-metrics] .n").all_inner_texts()
    check("quantum: delta Vt shown in mV", dv[0].endswith("mV"), dv)
    # calibration tool: synthetic C-V generated from known parameters (tests the tool, not a real device)
    import pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
    from backend.core import tcad_mos as _M, calibrate as _C
    _r = _M.simulate(3e17, 1.8, "npoly"); _pairs = sorted(zip(_r["vg"], _r["c_over_cox"]))
    _rows = ["vg,c"] + [f"{-1.2 + 2.6 * i / 39:.4f},{_C._interp([a for a, _ in _pairs], [b for _, b in _pairs], -1.2 + 2.6 * i / 39 - 0.05) * _r['params']['cox'] * 1e6:.5f}" for i in range(40)]
    pg.get_by_label("cv-data").fill("\n".join(_rows))
    pg.get_by_test_id("run-cal").click()
    pg.wait_for_selector("[data-testid=cal-result]", timeout=90000)
    cm = pg.locator("[data-testid=cal-result] .n").all_inner_texts()
    check("calibration: recovers tox 1.8 nm from synthetic data", abs(float(cm[1].split()[0]) - 1.8) < 0.1, cm)
    check("calibration: says no measured data ships", "no measured data ships" in pg.locator("[data-testid=cal-result]").inner_text().lower())
    pg.get_by_label("cv-data").fill("not,a\ntable")
    pg.get_by_test_id("run-cal").click()
    pg.wait_for_selector("[data-testid=cal-error]", timeout=30000)
    check("calibration: bad table reported, not hidden", True)
    errs[:] = [e for e in errs if "422" not in e]       # the deliberate bad table above logs one expected 422
    pg.screenshot(path=f"{OUT}/device_lab.png", full_page=True)

    # --- Variability (uses device params from Device Lab)
    pg.get_by_role("tab", name="Variability").click()
    check("variability: shares device params", "Na = 1e17.0" in pg.get_by_test_id("var-device").inner_text())
    pg.get_by_test_id("run-var").click()
    pg.wait_for_selector("[data-testid=var-metrics]", timeout=60000)
    check("variability: assumption stated on screen", "not derived" in pg.get_by_test_id("var-assumption").inner_text())
    check("variability: drift chart drawn", pg.locator(".recharts-line-curve").count() >= 2)
    pg.screenshot(path=f"{OUT}/variability.png", full_page=True)
    pg.get_by_role("tab", name="Flow").click()
    pg.get_by_role("button", name="Open Neuron Lab").click()

    # --- Neuron Lab
    pg.get_by_role("button", name="Run", exact=True).click()
    pg.wait_for_function("document.querySelector('[data-testid=headroom] .n').innerText !== '--'", timeout=10000)
    acc = pg.locator("[data-testid=headroom] .metric .n").first.inner_text()
    check("neuron lab: ACC_WIDTH shown = max(6,8)+3 = 11", acc == "11", acc)
    check("neuron lab: verification chip present", pg.locator("[data-testid=verify-chip]").count() >= 3)
    check("neuron lab: chart rendered", pg.locator(".recharts-line-curve").count() >= 2)
    pg.screenshot(path=f"{OUT}/neuron_lab.png")
    # inline validation: drive shift_n up past width
    sl = pg.get_by_label("shift_n"); sl.fill("7")
    check("neuron lab: inline shift error", "must be less than width" in pg.locator("[data-testid=shift-error]").inner_text())
    check("neuron lab: Run disabled on invalid", pg.get_by_role("button", name="Run", exact=True).is_disabled())
    sl.fill("2")

    # --- Crossbar Lab
    pg.get_by_role("tab", name="Crossbar & STDP Lab").click()
    pg.wait_for_selector("text=STDP lookup table"); pg.wait_for_selector(".recharts-bar-rectangle", timeout=10000)
    check("crossbar: LUT chart loaded from backend", True)
    pg.get_by_role("button", name="Run crossbar + STDP").click()
    pg.wait_for_selector("[data-testid=heatmap] .cell", timeout=15000)
    n_cells = pg.locator("[data-testid=heatmap] .cell").count()
    check("crossbar: heatmap 4x8=32 cells", n_cells == 32, n_cells)
    txt = pg.locator("[data-testid=weights-changed]").inner_text()
    check("crossbar: learning changed weights", not txt.startswith("0 of"), txt)
    first = pg.locator("[data-testid=heatmap] .cell").all_inner_texts()
    pg.get_by_label("time").fill("0")
    zero = pg.locator("[data-testid=heatmap] .cell").all_inner_texts()
    check("crossbar: time slider changes heatmap", first != zero)
    pg.screenshot(path=f"{OUT}/crossbar_lab.png")

    # --- Hardware View
    pg.get_by_role("tab", name="Hardware View").click()
    pg.get_by_role("button", name="Generate Verilog").click()
    pg.wait_for_function("document.querySelector('[data-testid=verilog]').innerText.includes('module lif_neuron')", timeout=10000)
    check("hardware: generated Verilog shown", True)
    pg.get_by_test_id("run-verify").click()
    pg.wait_for_selector("[data-testid=verify-summary]", timeout=90000)
    summ = pg.locator("[data-testid=verify-summary]").inner_text()
    check("hardware: golden vs RTL verification passes", summ.startswith("PASS"), summ)
    check("hardware: chip says RTL simulated with tool+version", "iverilog" in pg.locator(".chip-rtl-simulated").inner_text())
    check("hardware: heuristic chip on estimate", pg.locator(".chip-heuristic").count() == 1)
    pg.screenshot(path=f"{OUT}/hardware_view.png", full_page=True)

    # --- Resource Report (uses shared params from Neuron Lab)
    pg.get_by_role("tab", name="Resource Report").click()
    check("synth: shared params reach Resource Report", "WIDTH=6" in pg.get_by_test_id("synth-params").inner_text())
    pg.get_by_test_id("run-synth").click()
    pg.wait_for_selector("[data-testid=synth-metrics]", timeout=60000)
    m = pg.locator("[data-testid=synth-metrics] .n").all_inner_texts()
    check("synth: lif_neuron iCE40 plausible (30-80 LUTs, 7 FFs)", 30 <= int(m[0]) <= 80 and m[1] == "7", m)
    check("synth: labelled synthesised with tool/version", "yosys" in pg.locator(".chip-synthesised").inner_text())
    check("synth: heuristic shown separately and labelled", pg.locator(".chip-heuristic").count() == 1)
    pg.get_by_test_id("pnr-toggle").check()
    pg.get_by_test_id("run-synth").click()
    pg.wait_for_selector("[data-testid=pnr-metrics]", timeout=90000)
    pm = pg.locator("[data-testid=pnr-metrics] .n").all_inner_texts()
    check("pnr: Fmax shown in MHz and labelled place-and-route", pm[0].endswith("MHz") and pg.locator(".chip-place-and-route").count() == 1, pm)
    pg.get_by_test_id("pnr-toggle").uncheck()
    pg.get_by_label("design").select_option("stdp_update")
    pg.get_by_test_id("run-synth").click()
    pg.wait_for_function("document.querySelectorAll('[data-testid=synth-metrics] .metric')[3] && document.querySelectorAll('[data-testid=synth-metrics] .metric')[3].innerText.includes('stdp_update')", timeout=60000)
    m2 = pg.locator("[data-testid=synth-metrics] .n").all_inner_texts()
    check("synth: stdp_update now synthesises (no timeout), 100-300 FFs", m2[3] == "stdp_update" and 100 <= int(m2[1]) <= 300 and int(m2[0]) > 0, m2)
    # lanes and the larger size are selectable and reach the server
    # 8x8 with the MK10 counter engine needs 11915+ LUTs and minutes of Yosys time (audit F8), so the lanes control is
    # exercised at 4x4 with 2 lanes (about 5562 LUTs, 41 s).
    pg.get_by_label("lanes").select_option("2")
    check("synth: lanes and size shown in parameters", "LANES=2" in pg.get_by_test_id("synth-params").inner_text() and "N_INPUTS=4" in pg.get_by_test_id("synth-params").inner_text())
    pg.get_by_test_id("run-synth").click()
    pg.wait_for_function("document.querySelectorAll('[data-testid=synth-metrics] .metric')[3] && document.querySelectorAll('[data-testid=synth-metrics] .metric')[3].innerText.includes('stdp_update')", timeout=120000)
    m3 = pg.locator("[data-testid=synth-metrics] .n").all_inner_texts()
    check("synth: stdp_update 4x4 with 2 lanes synthesises (4500-6500 LUTs)", 4500 <= int(m3[0]) <= 6500, m3)
    pg.get_by_label("design").select_option("aer_router")
    pg.get_by_test_id("run-synth").click()
    pg.wait_for_function("document.querySelectorAll('[data-testid=synth-metrics] .metric')[3] && document.querySelectorAll('[data-testid=synth-metrics] .metric')[3].innerText.includes('aer_router')", timeout=60000)
    check("synth: aer_router synthesises", int(pg.locator("[data-testid=synth-metrics] .n").all_inner_texts()[0]) > 0)
    pg.screenshot(path=f"{OUT}/resource_report.png")

    # --- Network (AER)
    pg.get_by_role("tab", name="Network (AER)").click()
    pg.get_by_test_id("run-aer").click()
    pg.wait_for_selector("[data-testid=aer-metrics]", timeout=30000)
    am = pg.locator("[data-testid=aer-metrics] .n").all_inner_texts()
    check("network: spikes, packets and drops reported per core/router", len(am) == 4 and am[0].count("/") == 2 and am[1].count("/") == 1, am)
    check("network: packet table shown", pg.locator("[data-testid=aer-packets] tbody tr").count() >= 5)
    check("network: labelled golden-model", pg.locator(".chip-golden-model").count() >= 1)

    # --- Run History & Compare
    pg.get_by_role("tab", name="Run History").click()
    pg.wait_for_selector("[data-testid=runs-table]")
    check("history: runs saved with full traces", pg.locator("[data-testid=runs-table] tbody tr").count() >= 2)
    boxes = pg.locator("[data-testid=runs-table] input[type=checkbox]")
    # pick one neuron run + one stdp run first -> must be refused
    kinds = pg.locator("[data-testid=runs-table] tbody tr td:nth-child(3)").all_inner_texts()
    ni, si = kinds.index("Neuron Lab"), kinds.index("Crossbar + STDP")
    boxes.nth(ni).check(); boxes.nth(si).check()
    pg.wait_for_selector("[data-testid=compare-error]", timeout=10000)
    check("history: mixed kinds refused with a reason", True)
    boxes.nth(si).uncheck()
    # now two runs of the same kind: make a second neuron run
    pg.get_by_role("tab", name="Neuron Lab").click()
    pg.get_by_label("amp").fill("8")
    pg.get_by_role("button", name="Run", exact=True).click()
    pg.wait_for_function("document.querySelector('[data-testid=status]').innerText.includes('spikes')", timeout=10000)
    pg.get_by_role("tab", name="Run History").click()
    pg.wait_for_selector("[data-testid=runs-table]")
    kinds = pg.locator("[data-testid=runs-table] tbody tr td:nth-child(3)").all_inner_texts()
    idx = [i for i, k in enumerate(kinds) if k == "Neuron Lab"][:2]
    boxes = pg.locator("[data-testid=runs-table] input[type=checkbox]")
    for i in idx: boxes.nth(i).check()
    pg.wait_for_selector(".recharts-line-curve", timeout=10000)
    check("history: two same-kind runs overlaid", pg.locator(".recharts-line-curve").count() == 2)
    pg.screenshot(path=f"{OUT}/run_history.png")

    # --- Verification dashboard
    pg.get_by_role("tab", name="Verification").click()
    pg.wait_for_selector("[data-testid=components]")
    lv = pg.get_by_test_id("last-verify").inner_text()
    check("dashboard: shows the verification run done earlier in this session", lv.startswith("PASS"), lv)
    # Every component is implemented at MK78 (GET /api/status lists none as not-implemented), so the old check that
    # looked for that chip was stale. What must hold is that each component is listed with its evidence level.
    comp_txt = pg.get_by_test_id("components").inner_text().lower()
    check("dashboard: components listed with an evidence level", "noc" in comp_txt or "mesh" in comp_txt)
    pg.get_by_test_id("run-formal").click()
    pg.wait_for_selector("[data-testid=formal-result]", timeout=120000)
    ft = pg.get_by_test_id("formal-result").inner_text()
    check("formal: all properties proven and every mutant caught", "PASS" in ft and "proven" in ft and "FAIL" not in ft, ft[:120])
    pg.get_by_test_id("run-sweep").click()
    pg.wait_for_selector("[data-testid=sweep-result]", timeout=280000)
    st_ = pg.get_by_test_id("sweep-result").inner_text()
    import re as _re
    _m = _re.search(r"(\d+)/(\d+) mutants caught", st_)      # the mutant count grows with the suite: require all caught, not a fixed number
    check("sweep: configuration sweep passes and every mutant is caught", "PASS" in st_ and bool(_m) and _m.group(1) == _m.group(2), st_[:160])
    pg.screenshot(path=f"{OUT}/dashboard.png", full_page=True)

    # mobile-width sanity
    pg.set_viewport_size({"width": 420, "height": 800}); pg.screenshot(path=f"{OUT}/mobile.png")
    if TOKEN:   # before the token is entered the browser logs the expected 401s; any other error still counts
        errs[:] = [e for e in errs if "401" not in e]
    check("no console/page errors", not errs, errs[:3])
    b.close()
sys.exit(1 if fails else 0)
