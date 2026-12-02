# Audit of v0.7.0 and the v0.7.1 fix list

Audit method: read every tracked non-source file, lint the Python (pyflakes), run the full test suite with skips reported, compare every claim in the docs with what the tests exercise, and check the scripts and workflows by reading them.

## Findings (defined before fixing)

| # | Finding | Severity | Fix in v0.7.1 |
|---|---|---|---|
| 1 | `start_backend.sh` runs bare `uvicorn`: the same failure as the Windows `No module named numpy` report (picks up another environment's interpreter). `run.sh` and CI also bind or call it loosely | bug | use `python -m uvicorn` everywhere |
| 2 | Server binds `0.0.0.0` and CORS allows `*`, while `/api/synth` starts a subprocess. Fine on a laptop, wrong default for a tool others may run on a network | hardening | bind `127.0.0.1` by default (`ATTOSPIKE_HOST` to override), CORS limited to the local Vite dev origins |
| 3 | `frontend_react/package-lock.json` still says 0.6.0 | inconsistency | regenerate |
| 4 | Release workflow publishes the whole `CHANGELOG.md` as every release's notes | bug | notes = the section for the tagged version |
| 5 | README is a build diary (Phase 2/3/4a, old file tree, "nothing is synthesised yet", a test file that no longer exists, "29 tests") | stale / wrong | rewrite as a short README; move history to `docs/AUDIT_LOG.md`; add `docs/RELEASE_MANUAL.md` |
| 6 | `frontend/` (zero-build page) and `start_frontend.sh`: untested, no new screens, needs a CDN | unneeded | remove |
| 7 | `.env.example`: nothing in the code reads any variable it lists | unneeded, misleading | remove (replace with the one real variable, documented in the manual) |
| 8 | `python/lif_reference.py` + PNG: needs numpy/matplotlib, not tested, not run by CI; here it fails to import numpy. Only a Phase 1 demo | unneeded, unverified | remove (stays in git history) |
| 9 | `docs/FLOW_AND_GUI.md` describes 6 steps; the GUI has 8 cards (Device Lab, Variability added); `docs/TCAD_DIRECTION.md` says "no quantum" | stale | update both |
| 10 | Lint: unused import/variable in 2 tests | minor | fix |
| 11 | CI never run on GitHub | cannot fix here | stated in the manual; verified instead with a clean clone in a fresh virtualenv |
| 12 | `requirements.txt` carries comments about torch/snntorch/norse/numpy that nothing uses | unneeded | trim |

## Not fixed (stated, not hidden)
- No place-and-route/Fmax, no formal checks, no AER/NoC routing.
- ~~STDP engine falls behind the ideal model under load~~ — **addressed in MK9 + MK10** (docs/STDP_FIDELITY.md): event counters fixed the undercount, then per-magnitude counters fixed the magnitude error MK9 introduced. At 8x8 the engine is within 2 of the ideal model at 4 lanes (was 65); at 16x16 it is backlog-limited, which is structural — the engine applies `lanes` updates per cycle against hundreds of events per cycle. 16x16 synthesis was fixed in v0.9.
- Device models are not calibrated to measurement.
- No authentication on the API (local-use tool).
