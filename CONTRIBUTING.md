# Contributing

Verify before extending. A change to RTL is not done until it passes the real simulator.

```bash
python -m pip install -r requirements.txt pytest httpx
# install Icarus Verilog and Yosys for the RTL/synthesis tests (they skip without them)
python -m pytest tests/ -v
```

Rules this project follows:
- Every number shown in the GUI carries a label: golden-model, RTL simulated, synthesised, or heuristic. Do not add unlabelled numbers.
- RTL changes need the golden model updated and the multi-seed sweep passing (`tests/test_rtl_simulation.py`).
- Do not claim more than was run. If something was not tested, say so in the README and in section 6 of `docs/RELEASE_MANUAL.md`.
- Original code only; no third-party source copied. Dependencies must be permissively licensed.

Browser end-to-end test: build the GUI, start the server, then `python tests/e2e/run_browser_e2e.py` (needs `pip install playwright` and `playwright install chromium`).
