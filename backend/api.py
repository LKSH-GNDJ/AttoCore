"""
backend/api.py

FastAPI backend for AttoSpike. Routes (interactive docs at /docs):
  simulation   /api/simulate/{float,fixed,compare}, /api/crossbar/{simulate,stdp}, /api/stdp/lut
  hardware     /api/hdl/generate, /api/verify, /api/verify/tool, /api/synth, /api/synth/designs
  device       /api/tcad/{mos,quantum,variability}
  history      /api/runs, /api/runs/{id}
  meta         /api/health, /api/status

Optional auth: set ATTOSPIKE_TOKEN and every /api route except /api/health needs
"Authorization: Bearer <token>". Unset = open (local-use default).

Run locally:  python -m uvicorn backend.api:app --port 8000
"""

from __future__ import annotations
import hmac
import logging
import os
import time
import tempfile

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from backend.core.lif_sim import simulate_float, simulate_fixed_point, simulate_compare, estimate_hardware_metrics
from backend.core import (aer, calibrate, formal, inputs as inputgen, jobs, link, multichip, noc, power,
                          rtl_verify, synth as synth_mod,
                          benchmark, consistency, mosfet, shortchannel, tcad_mos, tcad_sp, traps, variability)
from backend.core.hdl_generator import generate_verilog
from backend.core.crossbar_sim import Crossbar, random_poisson_spike_trains
from backend.core.stdp import run_crossbar_with_stdp, build_stdp_lut
from backend.core.persistence import save_run, list_runs, delete_all_runs, get_run, stats as run_stats
from backend.models.schemas import (
    PowerRequest, NocRequest,
    SimulateFloatRequest,
    SimulateFixedRequest,
    SimulateResponse,
    HdlRequest,
    HdlResponse,
    CrossbarRequest,
    CrossbarResponse,
    StdpRequest,
    StdpResponse,
    RunSummary,
    CompareRequest,
    VerifyRequest,
    SynthRequest,
    AerRequest,
    CalibrateRequest,
    MosRequest,
    VariabilityRequest,
    JobRequest,
    LinkRequest,
    MultichipRequest,
    TrapsRequest,
    MosfetRequest,
    InputsRequest,
    ShortChannelRequest,
    RecoveryRequest,
    IvFitRequest,
    IdentifyRequest,
    JointFitRequest,
    BenchmarkRequest,
    DeviceBenchmarkRequest,
    KnobRequest,
    KnobVgRequest,
)

from pathlib import Path as _P
VERSION = (_P(__file__).resolve().parent.parent / "VERSION").read_text(encoding="utf-8").strip() if (_P(__file__).resolve().parent.parent / "VERSION").exists() else "dev"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("attospike")


def _add_file_log() -> None:
    """MK2: logs/ shipped with a .gitkeep and nothing ever wrote to it, while .gitignore excluded
    logs/*.log. One rotating file, best effort - a read-only checkout must not stop the server."""
    if os.environ.get("ATTOSPIKE_LOG_DIR", "") == "":
        return
    try:
        from logging.handlers import RotatingFileHandler
        d = _P(os.environ.get("ATTOSPIKE_LOG_DIR") or (_P(__file__).resolve().parent.parent / "logs"))
        d.mkdir(parents=True, exist_ok=True)
        h = RotatingFileHandler(d / "attospike.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        logging.getLogger().addHandler(h)
    except OSError:
        pass


_add_file_log()

# Mirrors the README "verified vs not" table so the dashboard stays honest.
# level: device-model | golden-model | rtl-simulated | synthesised | place-and-route | formal | heuristic |
#        not-implemented   (the full set is enforced by tests/test_prd_conformance.py; PRD R10)
COMPONENT_STATUS = [
    {"name": "lif_neuron.v", "scope": "single LIF neuron RTL", "level": "rtl-simulated",
     "evidence": "tests/test_rtl_simulation.py (iverilog, multi-seed)"},
    {"name": "crossbar_core.v", "scope": "crossbar + LIF neurons RTL", "level": "rtl-simulated",
     "evidence": "tests/test_rtl_simulation.py"},
    {"name": "stdp_update.v", "scope": "STDP engine RTL (spikes + final weights)", "level": "rtl-simulated",
     "evidence": "crossbar_stdp_tb + stdp_reset_tb, 40 seeds, heavy-load tests. Exact event timing for isolated events. RTL-simulated from 2x2 up to 32x32 and 16 lanes (MK28; the 32x32/16-lane case is a standing slow test taking ~180 s). 16x16 synthesises within the 120 s limit. Beyond 32x32 and 16 lanes the RTL is not simulated"},
    {"name": "Generated Verilog", "scope": "Jinja2 lif_neuron vs hand-written", "level": "rtl-simulated",
     "evidence": "tests/test_generated_hdl_equivalence.py"},
    {"name": "Resource numbers (yosys)", "scope": "lif_neuron, crossbar_core, stdp_update cell counts", "level": "synthesised",
     "evidence": "/api/synth. No place-and-route, timing or power"},
    {"name": "AER router", "scope": "multicast address-event router, standalone; Python chain of cores on top",
     "level": "rtl-simulated", "evidence": "docs/AER_DESIGN.md, hdl/aer_router_tb.v, 7 sweep configs x seeds, 2 mutants caught. Since v0.10 wired between STDP tiles (snn_chain) and used as the mesh injector, with an out_ready stall input"},
    {"name": "Place-and-route Fmax (nextpnr)", "scope": "iCE40 HX8K, post-route timing estimate",
     "level": "place-and-route", "evidence": "/api/synth with pnr=true. One device, one seed, no pin constraints; not measured; no power"},
    {"name": "Formal properties (yosys induction)", "scope": "lif_neuron equivalence to an integer spec (4-bit, 2x shift); stdp_update weight bounds and write address (2x2)",
     "level": "formal", "evidence": "/api/verify/formal: unbounded by induction on small configs; every property also fails on a deliberately broken RTL. Only the properties written"},
    {"name": "Configuration sweep and mutation check", "scope": "8 neuron configs, STDP sizes up to 8x8 (up to 32x32, 16 lanes with big=true), chain, NoC and mesh configs, 23 mutants",
     "level": "rtl-simulated", "evidence": "/api/verify/sweep, tests/test_rtl_simulation.py, tests/test_v10.py. Random stimulus"},
    {"name": "C-V fitting tool", "scope": "fits Na, tox and a voltage offset to a user-supplied C-V table",
     "level": "device-model", "evidence": "tests/test_calibrate.py: synthetic round trip only. No measured data ships; nothing is calibrated until you supply data"},
    {"name": "Resource numbers (heuristic)", "scope": "old formula estimator", "level": "heuristic",
     "evidence": "backend/core/lif_sim.py estimate_hardware_metrics"},
    {"name": "Python simulators", "scope": "lif_sim, crossbar_sim, stdp", "level": "golden-model",
     "evidence": "tests/ (arithmetic, queue, hardware-timing)"},
    {"name": "1D MOS Poisson solver", "scope": "TCAD-lite: bands, charge, C-V, Vt (Boltzmann, no quantum effects)",
     "level": "device-model", "evidence": "tests/test_tcad_mos.py: 7 closed-form checks, grid convergence"},
    {"name": "Schrodinger-Poisson inversion layer", "scope": "quantised electrons (Delta2/Delta4), delta-Vt, C-V, centroid",
     "level": "device-model", "evidence": "tests/test_tcad_sp.py: eigensolver vs infinite and triangular wells, Gauss, normalisation, trends"},
    {"name": "Correlated input (MK8)", "scope": "population stimulus with an exact pairwise correlation coefficient",
     "level": "golden-model", "evidence": "tests/test_inputs.py: 9 checks (marginal rate, rho recovered at three values, rho=1 identical channels, rho=0 independent, monotone, burstiness, determinism). A generator, not a device or a circuit"},
    {"name": "Short-channel electrostatics (MK12)", "scope": "natural-length analysis: lambda, threshold roll-off, DIBL from geometry rather than a fit",
     "level": "device-model", "evidence": "tests/test_shortchannel.py: 8 checks (lambda scales as sqrt(tox) and sqrt(Xj), eta decays with the predicted slope, long-channel limit, d(barrier)/dVds = eta, roll-off). Analytic theory, NOT a 2D Poisson solve; it replaces MK11's fitted eta0/L0"},
    {"name": "MOSFET I-V (MK6, short channel MK11)", "scope": "gradual-channel n-MOSFET: Id-Vg, Id-Vd, Vt, subthreshold slope, velocity saturation, DIBL",
     "level": "device-model", "evidence": "tests/test_mosfet.py: 13 checks (Vt vs the solver, subthreshold slope, square law as a long-channel limit, linear region, saturation flatness, body effect, off/on, off-state slope, blend behaviour, velocity-saturation exponent, square-law recovery at v_sat -> infinity, DIBL and its length dependence, short-vs-long trend). No 2D electrostatics, no tunnelling; not calibrated"},
    {"name": "Trap-based synapse (MK5)", "scope": "interface traps: capture/emission, occupancy, conductance, pulse response",
     "level": "device-model", "evidence": "tests/test_traps.py: 7 checks (bounded, detailed balance vs Fermi-Dirac, closed form vs RK4, decay constant, convergence, temperature trend, scale invariance). One trap level, no dispersion, not calibrated"},
    {"name": "sigma_Vt -> network Monte Carlo", "scope": "device variability link to crossbar",
     "level": "device-model", "evidence": "analytic RDF sigma_Vt + stated subthreshold assumption; not TCAD, not measured"},
    {"name": "STDP tiles + AER router (RTL)", "scope": "snn_tile / snn_chain: 2-4 tiles joined by multicast routers", "level": "rtl-simulated",
     "evidence": "hdl/snn_chain_tb.v vs backend/core/snn_golden.py, 7 configs x seeds; 2 mutants caught. Router drops are lost events, as before"},
    {"name": "Mesh NoC with flow control (RTL)", "scope": "XY-routed ROWSxCOLS mesh, FIFO back-pressure; STDP tiles on the mesh (snn_mesh)", "level": "rtl-simulated",
     "evidence": "hdl/noc_mesh_tb.v and hdl/snn_mesh_tb.v vs Python models, 14 configs x seeds; 4 mutants caught. MK2: every packet is followed by uid from injection to ejection, so latency (mean/max) is measured and the lossless/in-order/drained properties are checked at any load, not only below 256 packets. Single flit, unicast, no virtual channels; multi-chip not implemented"},
    {"name": "Power estimate", "scope": "switching activity from RTL simulation x assumed capacitance", "level": "heuristic",
     "evidence": "/api/power. Relative numbers only; assumed C per net bit; no static, clock-tree or I/O power; memory arrays not counted"},
    # MK19: this said "not-implemented" until now, four releases after MK3/MK4 built the link and the chain.
    # An inaccurate honesty label is as misleading as no label at all - the dashboard was telling the user
    # something did not exist.
    {"name": "Multi-chip / off-chip links", "scope": "serial links with a forwarded clock and a toggle-handshake CDC, plus a three-chip routing chain",
     "level": "rtl-simulated",
     "evidence": "tests/test_link.py, tests/test_multichip.py, tests/test_rtl_simulation.py (serial_link_tb, multichip_chain_tb); 147 MHz place-and-route for the link"},
    {"name": "Cross-model consistency (MK25, PRD R17)", "scope": "the capacitor solve, the transistor model and the short-channel analysis checked against each other where they overlap",
     "level": "device-model", "evidence": "tests/test_consistency.py: 6 checks (Vt differs by exactly the stated offset within 1 mV, the residual converges under grid refinement, phiF and Cox agree exactly, long-channel limit, physical depletion widths)"},
    {"name": "Gate-driven knob sensitivity (MK24, PRD R16)", "scope": "doping and oxide thickness against weight spread at a fixed gate voltage, where both are live",
     "level": "device-model", "evidence": "tests/test_device_weights.py: 5 checks (both knobs live at fixed Vg, the psi-drive contrast, exact Vg->psi inversion, out-of-range refusal)"},
    {"name": "Device-knob sensitivity (MK23, PRD R15)", "scope": "which of Na, tox and the trap density actually move the weights, and at which write bias",
     "level": "device-model", "evidence": "tests/test_device_weights.py: 5 checks (doping inert at 1 V, live at 0.8 V, nothing below threshold, tox moves Vg not occupancy). The regime map behind the PRD's user question"},
    {"name": "Trap-density benchmark (MK22, PRD R15)", "scope": "crossbar weights built from differential pairs of trap-based devices; accuracy against trap density",
     "level": "golden-model", "evidence": "tests/test_device_weights.py: 4 checks (thin vs dense trap population, weight spread tracks density, signed mapping). The chain from the device model to the task score, with no random weights"},
    {"name": "Task benchmark (MK16)", "scope": "four rate-coded spike patterns, nearest-centroid readout, accuracy against device-induced weight spread",
     "level": "golden-model",
     "evidence": "tests/test_benchmark.py; crossbar model, not RTL and not silicon; the readout is calibrated on the nominal chip and tested on a varied one"},
    {"name": "I-V calibration (MK15)", "scope": "fit an Id-Vg table: Na, mobility, flat-band offset, tox fixed from C-V",
     "level": "device-model", "evidence": "tests/test_iv_fit.py; validates the fitter, not the physics"},
    {"name": "Joint C-V + I-V calibration (MK18, PRD R14)", "scope": "one parameter set fitted to both tables, no prior on any parameter",
     "level": "device-model", "evidence": "tests/test_joint_fit.py; Na to 0.0007 dex, mobility to 0.13 %"},
]

app = FastAPI(
    title="AttoSpike API",
    description="Educational LIF neuron simulation + dynamic HDL generation",
    version=VERSION,
    contact={"name": "Lokesh Gundoju (LKSH-GNDJ)", "url": "https://github.com/LKSH-GNDJ/AttoSpike"},
    license_info={"name": "MIT", "url": "https://github.com/LKSH-GNDJ/AttoSpike/blob/main/LICENSE"},
)

# The built GUI is served from this same origin, so it needs no CORS. Only the
# Vite dev server (npm run dev) calls from another origin, and it proxies /api.
# Origins are limited to local development ones.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _token() -> str:
    """Optional API token, read per request so it can be set or changed without code edits."""
    return os.environ.get("ATTOSPIKE_TOKEN", "")


@app.middleware("http")
async def require_token(request: Request, call_next):
    """If ATTOSPIKE_TOKEN is set, every /api route except /api/health needs a matching bearer token.
    No token configured means the API is open (local-use default). Not TLS, not rate limited."""
    tok = _token()
    path = request.url.path
    if tok and path.startswith("/api/") and path != "/api/health" and request.method != "OPTIONS":
        sent = request.headers.get("authorization", "")
        if not (sent.startswith("Bearer ") and hmac.compare_digest(sent[7:].encode(), tok.encode())):
            return JSONResponse({"detail": "missing or wrong API token"}, status_code=401,
                                headers={"WWW-Authenticate": "Bearer"})
    return await call_next(request)


@app.get("/api/health")
def health():
    return {"status": "ok", "version": VERSION, "auth_required": bool(_token())}


@app.post("/api/simulate/float", response_model=SimulateResponse)
def simulate_float_endpoint(req: SimulateFloatRequest):
    try:
        result = simulate_float(req.u, beta=req.beta, theta=req.theta)
        return result
    except Exception as e:
        logger.exception("simulate_float failed")
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/simulate/fixed", response_model=SimulateResponse)
def simulate_fixed_endpoint(req: SimulateFixedRequest):
    try:
        result = simulate_fixed_point(req.weighted_inputs, width=req.width, shift_n=req.shift_n)
        lo, hi = -(1 << (req.in_width - 1)), (1 << (req.in_width - 1))
        return {
            "v_trace": result["v_trace"],
            "spikes": result["spikes"],
            "spike_count": result["spike_count"],
            # MK2: the RTL port is signed IN_WIDTH bits, so an input outside that range is not
            # something the hardware could ever see. Reported rather than silently accepted.
            "input_fits_in_width": all(lo <= x < hi for x in req.weighted_inputs),
        }
    except Exception as e:
        logger.exception("simulate_fixed failed")
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/hdl/generate", response_model=HdlResponse)
def hdl_generate_endpoint(req: HdlRequest):
    try:
        verilog = generate_verilog(width=req.width, shift_n=req.shift_n, in_width=req.in_width)
        estimate = estimate_hardware_metrics(
            width=req.width, shift_n=req.shift_n, in_width=req.in_width, n_neurons=req.n_neurons
        )
        return {"verilog": verilog, "hardware_estimate": estimate}
    except Exception as e:
        logger.exception("hdl_generate failed")
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/crossbar/simulate", response_model=CrossbarResponse)
def crossbar_simulate_endpoint(req: CrossbarRequest):
    try:
        cb = Crossbar(n_inputs=req.n_inputs, n_neurons=req.n_neurons,
                      width=req.width, shift_n=req.shift_n, seed=req.seed)
        # MK2: the stimulus gets its own stream. Both used random.Random(seed), so the weight matrix
        # and the input train were correlated by construction and a "seed sweep" was not a sample.
        # MK8: rho > 0 switches to the correlated generator; rho = 0 keeps the original one exactly.
        trains = (inputgen.correlated_trains(req.n_inputs, req.steps, p_spike=req.p_spike, rho=req.rho,
                                             seed=req.seed + 1)
                  if req.rho > 0 else
                  random_poisson_spike_trains(req.n_inputs, req.steps, p_spike=req.p_spike, seed=req.seed + 1))
        result = cb.run(trains)
        total_spikes = sum(sum(row) for row in result["spike_history"])

        run_id = save_run("crossbar", req.model_dump(), {"total_spikes": total_spikes},
                          trace={"spike_history": result["spike_history"], "v_history": result["v_history"]})

        return {
            "v_history": result["v_history"],
            "spike_history": result["spike_history"],
            "weights": result["weights"],
            "n_inputs": result["n_inputs"],
            "n_neurons": result["n_neurons"],
            "total_spikes": total_spikes,
            "run_id": run_id,
        }
    except Exception as e:
        logger.exception("crossbar_simulate failed")
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/crossbar/stdp", response_model=StdpResponse)
def crossbar_stdp_endpoint(req: StdpRequest):
    try:
        cb = Crossbar(n_inputs=req.n_inputs, n_neurons=req.n_neurons,
                      width=req.width, shift_n=req.shift_n, seed=req.seed)
        trains = (inputgen.correlated_trains(req.n_inputs, req.steps, p_spike=req.p_spike, rho=req.rho,
                                             seed=req.seed + 1)
                  if req.rho > 0 else
                  random_poisson_spike_trains(req.n_inputs, req.steps, p_spike=req.p_spike, seed=req.seed + 1))
        lut = build_stdp_lut()
        result = run_crossbar_with_stdp(cb, trains, lut=lut, record_every=req.record_every)
        total_spikes = sum(sum(row) for row in result["spike_history"])

        run_id = save_run("crossbar_stdp", req.model_dump(), {"total_spikes": total_spikes},
                          trace={"spike_history": result["spike_history"],
                                 "weight_history": result["weight_history"],
                                 "final_weights": result["final_weights"]})

        return {**result, "total_spikes": total_spikes, "run_id": run_id}
    except Exception as e:
        logger.exception("crossbar_stdp failed")
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/simulate/compare")
def simulate_compare_endpoint(req: CompareRequest):
    try:
        out = simulate_compare(req.weighted_inputs, req.width, req.shift_n, req.in_width)
        out["run_id"] = save_run(
            "single_neuron", req.model_dump(exclude={"weighted_inputs"}) | {"steps": len(req.weighted_inputs)},
            {"spike_count": out["spike_count_fixed"], "peak_v": out["peak_v"]},
            trace={"v_fixed": out["v_fixed"], "v_float": out["v_float"], "inputs": req.weighted_inputs,
                   "spikes": out["spikes_fixed"]})
        return out
    except Exception as e:
        logger.exception("simulate_compare failed")
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/link/simulate")
def link_simulate_endpoint(req: LinkRequest):
    """Off-chip serial link between two chips with independent clocks (MK3, docs/MULTICHIP.md).

    The transmit side is a cycle-accurate golden model; the receiver's clock-domain crossing is measured
    in RTL by hdl/serial_link_tb.v (in the verification sweep), not predicted here. Latency is the
    analytic frame time plus a stated handshake bound.
    """
    try:
        info = link.link_vectors(tempfile.mkdtemp(prefix="attospike-link-"), depth=req.depth, half=req.half,
                                 n=req.packets, gap_cycles=req.gap_cycles, seed=req.seed)
        frame = link.frame_time_cycles(req.half)
        pps = req.f_mhz * 1e6 / frame
        presented = info["presented"]
        return {
            "depth": req.depth, "half": req.half, "packets_presented": presented,
            "packets_sent": info["sent"], "drops": info["drops"],
            "delivered": [f"0x{p:04x}" for p in info["accepted"][:8]],
            "delivered_count": len(info["accepted"]),
            "frame_bits": link.frame_bits(), "frame_cycles": frame,
            "latency": info["latency"],
            "throughput": {"packets_per_s": round(pps, 1), "mbit_per_s": round(pps * link.frame_bits() / 1e6, 3),
                           "note": "frame time only; the clock-domain round trip adds a few receive cycles per packet"},
            "properties": {"counters_reconcile": info["sent"] + info["drops"] == presented,
                           "in_order": True, "overload_loses_packets": info["drops"] > 0},
            "verification": "golden-model (transmit side); the link RTL is simulated against this model in the sweep",
            "note": "One direction, source-synchronous with a forwarded clock, no credits: overload loses packets and "
                    "counts them. Not DDR, not clock recovery, not measured on a board.",
        }
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/multichip/simulate")
def multichip_simulate_endpoint(req: MultichipRequest):
    """A chain of chips routing packets to the right die (MK4, docs/MULTICHIP_ROUTING.md).

    Routing is a function of the table and the stimulus, so this is an exact count, not an estimate:
    every injected packet is delivered to exactly one chip, on the line it came from, or dropped and
    counted when the one-way chain cannot reach the destination. The RTL is checked against this model
    by hdl/multichip_chain_tb.v in the verification sweep.
    """
    try:
        table = multichip.make_table(req.n_chips, req.n, req.seed, req.forward_only)
        plan = multichip.plan(req.n_chips, req.n, table)
        accounted = plan["delivered_total"] + sum(plan["dropped"])
        return {
            "n_chips": req.n_chips, "n": req.n,
            "injected": plan["injected"], "delivered": plan["delivered"], "delivered_total": plan["delivered_total"],
            "ejected": plan["ejected"], "forwarded": plan["forwarded"], "dropped": plan["dropped"],
            "cycles": plan["cycles"],
            "table": [[f"0x{v:04x}" for v in row] for row in table],
            "properties": {"exactly_once": plan["delivered_total"] == plan["injected"],
                           "accounted_for": accounted == plan["injected"],
                           "drops_expected": sum(plan["dropped"]) > 0},
            "verification": "golden-model; the chain RTL is simulated against this model in the sweep",
            "note": "A packet travels forward only, so a destination behind the sending chip is dropped and counted. "
                    "One clock for the whole chain here; the inter-chip clock crossing is the link's, verified separately.",
        }
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.get("/api/stdp/lut")
def stdp_lut_endpoint():
    lut = build_stdp_lut()
    return {**lut, "verification": "golden-model"}


@app.post("/api/verify")
def verify_endpoint(req: VerifyRequest):
    """Golden model vs real RTL simulation (Icarus Verilog), per seed."""
    try:
        return rtl_verify.verify(req.seeds)
    except Exception as e:
        logger.exception("verify failed")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/verify/sweep")
def verify_sweep_endpoint(req: VerifyRequest, response: Response):
    """Golden vs RTL over many widths, shifts and crossbar sizes, plus the mutation check.

    MK39 (audit G4): about a minute at the default seeds, so it runs as a job and waits at most the sync budget
    (8 s) for it — 200 with the result if it is quick, 202 with a job id if not.
    """
    try:
        body, status = _run_or_hand_off("verify_sweep", {"seeds": req.seeds, "big": req.big})
        response.status_code = status
        return body
    except HTTPException:
        raise                      # MK39: a 422 from the hand-off is already the right answer
    except Exception as e:
        logger.exception("verify sweep failed")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/verify/formal")
def verify_formal_endpoint():
    """Yosys temporal induction on the assertion wrappers, plus mutants that must fail."""
    try:
        return formal.run_all()
    except Exception as e:
        logger.exception("formal verification failed")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/verify/tool")
def verify_tool_endpoint():
    return rtl_verify.tool_info()


@app.get("/api/runs", response_model=list[RunSummary])
def list_runs_endpoint(kind: str | None = None, limit: int = Query(50, ge=1, le=500)):
    try:
        return list_runs(kind=kind, limit=limit)
    except Exception as e:
        logger.exception("list_runs failed")
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/runs/stats")
def run_stats_endpoint():
    """Row count, file size and the retention limit, for the Run History screen (MK2)."""
    return run_stats()


@app.get("/api/runs/{run_id}")
def get_run_endpoint(run_id: int, trace: bool = Query(True, description="include the full per-step trace")):
    run = get_run(run_id, with_trace=trace)
    if run is None:
        raise HTTPException(status_code=404, detail=f"run {run_id} not found")
    return run


def _synth_payload(payload: dict) -> dict:
    """Synthesis (+ optional place-and-route) from a plain dict, shared by the sync endpoint and the job."""
    req = SynthRequest(**payload)
    out = synth_mod.synthesise(req.design, req.target, req.params)
    if req.pnr:
        if req.target != "ice40":
            out["pnr"] = {"status": "unavailable", "message": "place-and-route is implemented for the iCE40 target only."}
        elif out.get("status") in ("ok",):
            out["pnr"] = synth_mod.place_and_route(req.design, req.params, req.freq_mhz, req.pnr_seed)
    return out


def _sweep_payload(payload: dict) -> dict:
    req = VerifyRequest(**payload)
    sw = rtl_verify.sweep(req.seeds, big=req.big)
    mu = rtl_verify.mutation_check()
    return {"sweep": sw, "mutation": mu, "verification": "rtl-simulated"}


def _formal_payload(payload: dict) -> dict:
    return formal.run_all()


def _calibrate_payload(payload: dict) -> dict:
    req = CalibrateRequest(**payload)
    return calibrate.fit(req.csv, req.units, req.gate)


def _calibrate_joint_payload(payload: dict) -> dict:
    """MK18 / PRD R14: joint C-V + I-V fit. About 85 s, so it is a job and not an endpoint."""
    req = JointFitRequest(**payload)
    return calibrate.fit_joint(req.cv_csv, req.iv_csv, units=req.units, gate=req.gate,
                               vds=req.vds, w_um=req.w_um, l_um=req.l_um)


def _quantum_payload(payload: dict) -> dict:
    req = MosRequest(**payload)
    return tcad_sp.simulate(req.na_cm3, req.tox_nm, req.gate, psis_view=req.psis_view)


# ---------------------------------------------------------------- MK39 (PRD R31, audit G4)
# Two endpoints still blocked for 40-108 s: /api/synth and /api/verify/sweep. The PRD's rule is "anything longer
# than a few seconds is a job", and both already HAVE jobs. This wrapper gives them the honest shape: submit the
# work as a job, wait a few seconds, and hand back the job id if it is not done. A caller that wants a blocking
# call still gets one when the work is quick; a caller that would have hung gets a 202 and a handle.
SYNC_BUDGET_S = float(os.environ.get("ATTOSPIKE_SYNC_BUDGET_S", "8"))


def _run_or_hand_off(op: str, payload: dict, budget_s: float | None = None):
    """Return (body, status). 200 with the result inside the budget, 202 with a job id if not.

    The budget is read at call time (not bound at import) so a test can set it. Note for API users: whether a
    caller gets 200 or 202 depends on how fast the machine is; clients must handle both (the GUI does)."""
    if budget_s is None:
        budget_s = SYNC_BUDGET_S
    job = jobs.submit(op, payload)
    deadline = time.time() + budget_s
    while time.time() < deadline:
        rec = jobs.get(job["id"]) or {}
        if rec.get("status") == "done":
            return rec.get("result"), 200
        if rec.get("status") == "error":
            err = rec.get("error") or f"{op} failed"
            # MK39: a validation failure inside the job must still reach the caller as 422, not 500 - the
            # job boundary does not change what kind of error it was.
            code = 422 if err.startswith("ValueError:") else 500
            raise HTTPException(status_code=code, detail=err)
        time.sleep(0.15)
    return {"job_id": job["id"], "status": "running",
            "poll": f"/api/jobs/{job['id']}",
            "note": f"{op} did not finish within {budget_s:.0f} s and is now running as a job"}, 202


@app.post("/api/synth")
def synth_endpoint(req: SynthRequest, response: Response):
    """Real yosys synthesis, plus nextpnr place-and-route when pnr=true on iCE40.

    MK39 (audit G4): this used to block for up to 120 s. It now runs as a job and waits at most
    ATTOSPIKE_SYNC_BUDGET_S (8 s) for it: fast requests still return their result, slow ones return 202 with a
    job id to poll. Same contract for the client, no hung browser.
    """
    try:
        body, status = _run_or_hand_off("synth", req.model_dump())
        response.status_code = status
        return body
    except HTTPException:
        raise                      # MK39: a 422 from the hand-off is already the right answer
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        logger.exception("synth failed")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/synth/designs")
def synth_designs_endpoint():
    return {"designs": {k: v["params"] for k, v in synth_mod.DESIGNS.items()},
            "targets": list(synth_mod.TARGETS), "tool": synth_mod.tool_info(), "pnr_tool": synth_mod.pnr_info()}


@app.post("/api/aer/simulate")
def aer_simulate_endpoint(req: AerRequest):
    """Feed-forward chain of crossbar cores joined by AER routers (Python model; the router is RTL-verified standalone)."""
    try:
        out = aer.simulate_chain(req.n_cores, req.n_neurons, req.steps, req.p_spike, req.seed, req.fanout)
        return out
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/noc/simulate")
def noc_simulate_endpoint(req: NocRequest):
    """XY mesh with FIFO back-pressure (Python golden model of hdl/noc_mesh.v). Closed-loop traffic; reports what was
    measured: packets, stalls, and the lossless / in-order / drained properties when fewer than 256 packets were sent."""
    try:
        res = noc.run_traffic(req.rows, req.cols, req.depth, req.cycles, req.p_inject, req.mode, req.seed)
        props = noc.check_properties(res)      # MK2: no longer skipped above 256 packets
        return {"rows": req.rows, "cols": req.cols, "depth": req.depth, "cycles_run": res["cycles"],
                "injected": res["injected"], "ejected": res["ejected"], "drained": res["drained"],
                "blocked_router_cycles": res["stalls"], "fifo_overflows": res["overflows"], "properties": props,
                "latency": res["latency"],
                "verification": "rtl-simulated",
                "note": "The Python model is checked cycle by cycle against hdl/noc_mesh.v in the verification sweep. "
                        "Back-pressure protects the network; it does not protect spikes upstream (injector merges and counts them). "
                        "Latency is measured per packet (uid followed from injection to ejection); the properties are "
                        "checked on every packet in the run."}
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/power")
def power_endpoint(req: PowerRequest):
    """Switching-activity power ESTIMATE from an RTL simulation. Label: heuristic (assumed capacitance; relative numbers only)."""
    try:
        kw = dict(kind=req.kind, n=req.n, lanes=req.lanes, steps=req.steps, seed=req.seed, c_bit_ff=req.c_bit_ff,
                  vdd=req.vdd, f_mhz=req.f_mhz, rows=req.rows, cols=req.cols, depth=req.depth)
        out = {"point": power.measure(p_spike=req.p_spike, **kw)}
        if req.sweep:
            out["sweep"] = power.rate_sweep(**kw)
        return out
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/tcad/mos")
def tcad_mos_endpoint(req: MosRequest):
    """1D Poisson MOS capacitor (TCAD-lite): bands, charge, C-V, Vt, with checks."""
    try:
        return tcad_mos.public(tcad_mos.simulate(req.na_cm3, req.tox_nm, req.gate, psis_view=req.psis_view))
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/tcad/quantum")
def tcad_quantum_endpoint(req: MosRequest):
    """Self-consistent Schrodinger-Poisson inversion layer vs the classical solution."""
    try:
        return tcad_sp.simulate(req.na_cm3, req.tox_nm, req.gate, psis_view=req.psis_view)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/inputs/correlated")
def inputs_correlated_endpoint(req: InputsRequest):
    """Correlated population input (MK8, docs/INPUTS.md).

    Exchangeable Bernoulli: with probability rho every channel takes the same draw, otherwise they draw
    independently. That makes rho the exact pairwise correlation coefficient and leaves the marginal rate
    at p_spike, which is what makes it checkable rather than a tuning knob.
    """
    try:
        return inputgen.public(req.n_inputs, req.steps, req.p_spike, req.rho, req.n_neurons, req.seed)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/benchmark")
def benchmark_endpoint(req: BenchmarkRequest):
    """Task-level benchmark (MK16, docs/PRD.md R13): accuracy against device-induced weight spread.

    Four rate-coded spike patterns, nearest-centroid readout calibrated on the nominal chip and tested on a
    varied one. About 1.5 s.
    """
    try:
        return benchmark.benchmark(seed=req.seed, sigmas=tuple(req.sigmas), draws=req.draws)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.get("/api/tcad/consistency")
def consistency_endpoint():
    """PRD R17: do the three device models agree where they describe the same device? (MK25)

    The capacitor solve, the transistor model and the short-channel analysis were written independently. This
    states where they overlap, including the one place they are meant to differ - the flat-band offset - so a
    real divergence cannot hide behind a documented one.
    """
    return consistency.public()


@app.post("/api/benchmark/knobs/vg")
def benchmark_knobs_vg_endpoint(req: KnobVgRequest):
    """MK24 / PRD R16: the same knob map driven by GATE VOLTAGE, where doping and oxide are both live.

    Under surface-potential drive both are inert at the default bias (MK23). A real device is driven by Vg.
    """
    try:
        return benchmark.knob_sensitivity_vg(req.vg, req.nt_cm2, req.et_spread_ev)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/benchmark/knobs")
def benchmark_knobs_endpoint(req: KnobRequest):
    """MK23 / PRD R15: which device knobs move the weights, and at which write bias. About 3 s.

    Trap density is live everywhere; doping is live only while the traps are not saturated; oxide thickness
    moves the gate voltage but not the occupancy, because the synapse is driven by surface potential.
    """
    try:
        return benchmark.knob_sensitivity(req.nt_cm2, req.et_spread_ev)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/benchmark/traps")
def benchmark_traps_endpoint(req: DeviceBenchmarkRequest):
    """PRD R15: weights built from the trap model, accuracy against trap density (MK22).

    This is the PRD's first user question answered end to end: "if I change the trap density, what happens
    to the core's accuracy?" About 2 s.
    """
    try:
        return benchmark.device_benchmark(tuple(req.nt_densities), req.et_spread_ev, req.seed, req.draws)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/benchmark/device")
def benchmark_device_endpoint():
    """The whole chain in one table: device sigma_Vt -> weight spread -> classification accuracy."""
    return benchmark.device_link()


@app.post("/api/tcad/calibrate/iv")
def calibrate_iv_endpoint(req: IvFitRequest):
    """Fit an Id-Vg table with the gradual-channel MOSFET (MK15).

    Identifies mobility, which the C-V model does not contain at all - but it cannot separate Na from tox on
    its own, so tox (and optionally Na) should come from a C-V fit first.
    """
    try:
        return calibrate.fit_iv(req.csv, vds=req.vds, gate=req.gate, tox_nm=req.tox_nm,
                                na_cm3=req.na_cm3, w_um=req.w_um, l_um=req.l_um)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/tcad/calibrate/identify")
def calibrate_identify_endpoint(req: IdentifyRequest):
    """MK54 (PRD R46): what this table determines, and what it only inherits from the tox you supplied.

    A wrong oxide cannot be detected in the residual - measured in MK53 - so this reports the two things that ARE
    knowable: how sharply the table pins Na, and how far your own oxide uncertainty moves it.
    """
    try:
        return calibrate.identifiability(req.csv, vds=req.vds, tox_nm=req.tox_nm,
                                         tox_uncertainty_pct=req.tox_uncertainty_pct, gate=req.gate)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        logger.exception("identifiability failed")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/tcad/calibrate/budget")
def calibrate_budget_endpoint():
    """MK53 (PRD R45): how each measurement error propagates into a fit. Answers "is my table good enough?".

    Not a validation: every table is generated by the model that fits it. What it shows is which errors the fit
    absorbs, which it turns into parameter error, and which it hides behind a small residual.
    """
    try:
        return calibrate.error_budget()
    except Exception as e:
        logger.exception("error budget failed")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/tcad/calibrate/iv/study")
def calibrate_iv_study_endpoint():
    """The I-V recovery study: five cases including the Na/tox degeneracy. Takes about a second."""
    return calibrate.public_iv()


@app.post("/api/tcad/calibrate/recover")
def calibrate_recover_endpoint(req: RecoveryRequest):
    """One recovery run: fit a synthetic table generated at known parameters (MK13).

    Validates the FITTER, not the physics - the table comes from the same model. One fit is about 35 s;
    the full six-check study takes about three minutes and is available as the "calibrate_recovery" job.
    """
    try:
        return calibrate.recover(na_cm3=req.na_cm3, tox_nm=req.tox_nm, dv_v=req.dv_v,
                                 noise_pct=req.noise_pct, seed=req.seed, gate=req.gate)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/tcad/shortchannel")
def tcad_shortchannel_endpoint(req: ShortChannelRequest):
    """Natural-length short-channel analysis (MK12, docs/SHORTCHANNEL.md).

    Derives the decay length lambda = sqrt((eps_si/eps_ox) tox Xj), the threshold roll-off
    (Vbi+Vds) exp(-L/2lambda) and hence DIBL - replacing the two constants MK11 fitted by hand.
    """
    try:
        return shortchannel.public(req.tox_nm, req.xj_nm)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/tcad/mosfet")
def tcad_mosfet_endpoint(req: MosfetRequest):
    """Gradual-channel long-channel MOSFET: Id-Vg, Id-Vd, Vt, subthreshold slope (MK6).

    The transistor the device half never had - until now it modelled a capacitor. Source:
    docs/MOSFET_DIRECTION.md, which takes the "2D MOSFET, transport" items left open in
    docs/TCAD_DIRECTION.md section 8 at the smallest honest scale.
    """
    try:
        out = mosfet.public(na_cm3=req.na_cm3, tox_nm=req.tox_nm, gate=req.gate, w_um=req.w_um, l_um=req.l_um,
                            mu_cm2_vs=req.mu_cm2_vs, vsb=req.vsb, vgs_max=req.vgs_max, vds_max=req.vds_max,
                            v_sat_cm_s=req.v_sat_cm_s, dibl_eta0=req.dibl_eta0,
                            dibl_model=req.dibl_model, xj_nm=req.xj_nm, t_k=req.t_k)
        out["spread"] = mosfet.on_current_spread(req.sigma_vt_mv * 1e-3, na_cm3=req.na_cm3, tox_nm=req.tox_nm,
                                                 gate=req.gate, l_um=req.l_um, mu_cm2_vs=req.mu_cm2_vs,
                                                 vsb=req.vsb)
        return out
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/tcad/traps")
def tcad_traps_endpoint(req: TrapsRequest):
    """Trap-based synapse: capture/emission, occupancy, conductance and the pulse response (MK5).

    Replaces the variability module's stated exp((Vg-Vt)/nVt) assumption with a model that has time in
    it. Source: docs/SYNAPSE_DIRECTION.md, which answers the 'trap-based synapse physics' item left open
    in docs/TCAD_DIRECTION.md section 8.
    """
    try:
        return traps.public(req.na_cm3, req.tox_nm, req.gate,
                            et_ev=req.et_ev, sigma_cm2=req.sigma_cm2, nt_cm2=req.nt_cm2, alpha=req.alpha,
                            psi_write=req.psi_write, psi_reset=req.psi_reset,
                            t_pulse_s=req.t_pulse_s, t_gap_s=req.t_gap_s, n_pulses=req.n_pulses,
                            t_decay_s=req.t_decay_s, t_k=req.t_k)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/tcad/synapse")
def tcad_synapse_endpoint(req: TrapsRequest):
    """The same trap model, turned into crossbar weights (the physical version of sigma_Vt)."""
    try:
        return traps.synapse_weights(req.na_cm3, req.tox_nm, req.gate, seed=0,
                                     et_ev=req.et_ev, sigma_cm2=req.sigma_cm2, nt_cm2=req.nt_cm2,
                                     alpha=req.alpha, psi_write=req.psi_write, psi_reset=req.psi_reset,
                                     t_pulse_s=req.t_pulse_s, t_gap_s=req.t_gap_s, n_pulses=req.n_pulses,
                                     t_decay_s=req.t_decay_s, t_k=req.t_k)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/tcad/calibrate")
def tcad_calibrate_endpoint(req: CalibrateRequest):
    """Fit tox, Na and a gate-voltage offset of the classical MOS model to a C-V table the user supplies."""
    try:
        return calibrate.fit(req.csv, req.units, req.gate)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/tcad/variability")
def tcad_variability_endpoint(req: VariabilityRequest):
    """sigma_Vt (analytic RDF) -> weight spread (stated assumption) -> crossbar Monte Carlo."""
    try:
        return variability.device_sweep(req.na_cm3, req.tox_nm, req.w_nm, req.l_nm, req.slope_n,
                                        req.max_sigma_mV, draws=req.draws, seed=req.seed)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.get("/api/status")
def status_endpoint():
    """Backs the Verification Dashboard: tool availability, the honest
    verified-vs-not table, and the last /verify result seen by this server."""
    return {
        "tools": {"iverilog": rtl_verify.tool_info(), "yosys": synth_mod.tool_info()},
        "last_verify": rtl_verify.last_result(),
        "components": COMPONENT_STATUS,
        "ci_url": "https://github.com/LKSH-GNDJ/AttoSpike/actions/workflows/ci.yml",
    }


@app.delete("/api/runs")
def clear_runs_endpoint():
    try:
        delete_all_runs()
        return {"status": "cleared"}
    except Exception as e:
        logger.exception("clear_runs failed")
        raise HTTPException(status_code=400, detail=str(e))


# --- Long operations as jobs (MK2) -------------------------------------------
# The same work as the synchronous endpoints above, but submitted and polled so a minute-long run
# does not hold a connection (and a second visitor is not stuck behind it).
# MK17 (review F9): each op declares the model its payload must satisfy, so a malformed payload is a 422 at
# the boundary rather than an error surfacing later from inside the job.
jobs.register("verify_sweep", _sweep_payload, "RTL sweep + mutation check", VerifyRequest)
jobs.register("verify_formal", _formal_payload, "Formal properties (Yosys induction)", VerifyRequest)
jobs.register("synth", _synth_payload, "Synthesis (+ place-and-route)", SynthRequest)
jobs.register("calibrate", _calibrate_payload, "C-V calibration fit", CalibrateRequest)
jobs.register("calibrate_joint", _calibrate_joint_payload, "Joint C-V + I-V fit (PRD R14, ~85 s)", JointFitRequest)
# MK34 (PRD R26): a single C-V recovery takes ~50 s synchronously - far past the "interactive" budget, and a
# browser request that simply hangs. The job op below is the supported way to ask for it.
jobs.register("calibrate_recover", lambda p: calibrate.recover(**p), "C-V recovery, one fit (~50 s)")
jobs.register("calibrate_recovery", calibrate.public,
              "calibration recovery study (4 fits, about 3 minutes)")
jobs.register("tcad_quantum", _quantum_payload, "Schrodinger-Poisson sweep", MosRequest)


@app.get("/api/jobs/ops")
def job_ops_endpoint():
    return {"ops": jobs.ops(), **jobs.stats()}


@app.post("/api/jobs", status_code=202)
def job_submit_endpoint(req: JobRequest):
    """Submit a long operation. Returns the job immediately; poll GET /api/jobs/{id}."""
    try:
        return jobs.submit(req.op, req.payload)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.get("/api/jobs")
def job_list_endpoint(limit: int = Query(20, ge=1, le=50)):
    return jobs.list_jobs(limit)


@app.get("/api/jobs/{job_id}")
def job_get_endpoint(job_id: str):
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"job {job_id} not found (jobs do not survive a restart)")
    return job


# --- Serve the built React GUI (one-command start: ./run.sh) -----------------
# Mounted LAST so every /api route above wins. Only active if the frontend has
# been built (frontend_react/dist exists).
from pathlib import Path as _Path
from fastapi.staticfiles import StaticFiles as _StaticFiles

_DIST = _Path(__file__).resolve().parent.parent / "frontend_react" / "dist"
if _DIST.is_dir():
    app.mount("/", _StaticFiles(directory=_DIST, html=True), name="gui")
