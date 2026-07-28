"""
backend/api.py

FastAPI backend for the neuromorphic core educational GUI. Exposes:

  POST /api/simulate/float   -- floating-point LIF reference simulation
  POST /api/simulate/fixed   -- bit-exact fixed-point (hardware-matching) simulation
  POST /api/hdl/generate     -- dynamic Verilog generation + heuristic resource estimate
  GET  /api/health           -- liveness check

Run locally:
  pip install -r requirements.txt
  uvicorn backend.api:app --reload --port 8000

This file wasn't executable in the sandbox this was built in (no network
access to install fastapi/uvicorn), so it is written carefully against
standard FastAPI/Pydantic v2 patterns but hasn't been live-tested here.
The underlying math (backend/core/lif_sim.py, backend/core/hdl_generator.py)
*was* smoke-tested directly with plain Python. Please run it locally and
file an issue if anything doesn't wire up cleanly.
"""

from __future__ import annotations
import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from backend.core.lif_sim import simulate_float, simulate_fixed_point, estimate_hardware_metrics
from backend.core.hdl_generator import generate_verilog
from backend.core.crossbar_sim import Crossbar, random_poisson_spike_trains
from backend.core.stdp import run_crossbar_with_stdp, build_stdp_lut
from backend.core.persistence import save_run, list_runs, delete_all_runs
from backend.models.schemas import (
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
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("neuromorphic-core")

app = FastAPI(
    title="Neuromorphic Core API",
    description="Educational LIF neuron simulation + dynamic HDL generation",
    version="0.1.0",
)

# Dev-friendly CORS for the Vite/React frontend on localhost:5173 and the
# static frontend served from anywhere. Tighten this before deploying.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"status": "ok"}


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
        return {
            "v_trace": result["v_trace"],
            "spikes": result["spikes"],
            "spike_count": result["spike_count"],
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
        trains = random_poisson_spike_trains(req.n_inputs, req.steps, p_spike=req.p_spike, seed=req.seed)
        result = cb.run(trains)
        total_spikes = sum(sum(row) for row in result["spike_history"])

        save_run("crossbar", req.model_dump(), {"total_spikes": total_spikes})

        return {
            "v_history": result["v_history"],
            "spike_history": result["spike_history"],
            "weights": result["weights"],
            "n_inputs": result["n_inputs"],
            "n_neurons": result["n_neurons"],
            "total_spikes": total_spikes,
        }
    except Exception as e:
        logger.exception("crossbar_simulate failed")
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/crossbar/stdp", response_model=StdpResponse)
def crossbar_stdp_endpoint(req: StdpRequest):
    try:
        cb = Crossbar(n_inputs=req.n_inputs, n_neurons=req.n_neurons,
                      width=req.width, shift_n=req.shift_n, seed=req.seed)
        trains = random_poisson_spike_trains(req.n_inputs, req.steps, p_spike=req.p_spike, seed=req.seed)
        lut = build_stdp_lut()
        result = run_crossbar_with_stdp(cb, trains, lut=lut, record_every=req.record_every)
        total_spikes = sum(sum(row) for row in result["spike_history"])

        save_run("crossbar_stdp", req.model_dump(), {"total_spikes": total_spikes})

        return {**result, "total_spikes": total_spikes}
    except Exception as e:
        logger.exception("crossbar_stdp failed")
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/runs", response_model=list[RunSummary])
def list_runs_endpoint(kind: str | None = None, limit: int = 50):
    try:
        return list_runs(kind=kind, limit=limit)
    except Exception as e:
        logger.exception("list_runs failed")
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/runs")
def clear_runs_endpoint():
    try:
        delete_all_runs()
        return {"status": "cleared"}
    except Exception as e:
        logger.exception("clear_runs failed")
        raise HTTPException(status_code=400, detail=str(e))
