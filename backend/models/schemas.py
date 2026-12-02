"""
backend/models/schemas.py

Pydantic v2 schemas for the simulation/HDL-generation API.
"""

from __future__ import annotations
from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    """MK17 (review F1): unknown fields are REJECTED, not silently ignored.

    A misspelled field used to be dropped and the default used, so a typo returned HTTP 200 with a
    well-formed simulation of the wrong thing - the highest-severity finding of the MK16 review. Response
    models stay on plain BaseModel; only what a client sends is strict.
    """
    model_config = ConfigDict(extra="forbid")


class SimulateFloatRequest(StrictModel):
    u: list[float] = Field(..., min_length=1, max_length=4096,
                            description="Input current trace, one value per time step")
    beta: float = Field(0.9, gt=0.0, lt=1.0)
    theta: float = Field(1.0, gt=0.0)


class _ShiftChecked(StrictModel):
    """Mixin: every schema with width + shift_n shares ONE validator, so
    the shift_n < width rule can't drift between endpoints again."""
    @field_validator("shift_n", check_fields=False)
    @classmethod
    def shift_less_than_width(cls, v, info):
        width = info.data.get("width", 6)
        if v >= width:
            raise ValueError("shift_n must be less than width")
        return v


class SimulateFixedRequest(_ShiftChecked):
    weighted_inputs: list[int] = Field(..., min_length=1, max_length=4096)
    width: int = Field(6, ge=2, le=32)
    shift_n: int = Field(2, ge=1)
    in_width: int = Field(8, ge=2, le=32,
                          description="MK2: the RTL input port width. Values outside its signed range "
                                      "are reported in input_fits_in_width instead of being accepted silently.")



class SimulateResponse(BaseModel):
    v_trace: list[float]
    spikes: list[int]
    spike_count: int
    input_fits_in_width: bool | None = None      # MK2, fixed-point only


class HdlRequest(_ShiftChecked):
    width: int = Field(6, ge=2, le=32)
    shift_n: int = Field(2, ge=1)
    in_width: int = Field(8, ge=2, le=32)
    n_neurons: int = Field(1, ge=1, le=1024,
                            description="Used only for the resource/power heuristic, "
                                        "Phase 1 core itself is single-neuron")



class HdlResponse(BaseModel):
    verilog: str
    hardware_estimate: dict


class CrossbarRequest(_ShiftChecked):
    n_inputs: int = Field(8, ge=1, le=64)
    n_neurons: int = Field(4, ge=1, le=64)
    width: int = Field(6, ge=2, le=32)
    shift_n: int = Field(2, ge=1)
    steps: int = Field(100, ge=1, le=2000)
    p_spike: float = Field(0.15, ge=0.0, le=1.0)
    rho: float = Field(0.0, ge=0.0, le=1.0,
                       description="MK8: pairwise input correlation. 0 = independent channels (unchanged default)")
    seed: int = Field(0, ge=0)



class CrossbarResponse(BaseModel):
    v_history: list[list[int]]
    spike_history: list[list[int]]
    weights: list[list[int]]
    n_inputs: int
    n_neurons: int
    total_spikes: int
    run_id: int | None = None


class StdpRequest(CrossbarRequest):
    record_every: int = Field(10, ge=1, le=500)


class StdpResponse(BaseModel):
    v_history: list[list[int]]
    spike_history: list[list[int]]
    weight_history: list[list[list[int]]]
    final_weights: list[list[int]]
    n_inputs: int
    n_neurons: int
    total_spikes: int
    run_id: int | None = None


class RunSummary(BaseModel):
    id: int
    kind: str
    created_at: float
    params: dict
    summary: dict
    has_trace: bool | None = None                # MK2: traces are optional on read


class CompareRequest(_ShiftChecked):
    weighted_inputs: list[int] = Field(..., min_length=1, max_length=4096)
    width: int = Field(6, ge=2, le=32)
    shift_n: int = Field(2, ge=1)
    in_width: int = Field(8, ge=2, le=32)


class VerifyRequest(StrictModel):
    seeds: list[int] = Field(default_factory=lambda: [11, 12, 13], min_length=1, max_length=20)
    big: bool = Field(False, description="sweep only: also run lanes > 4 and sizes up to 32x32 (slower)")


class SynthRequest(StrictModel):
    design: str = Field("lif_neuron")
    target: str = Field("ice40")
    params: dict[str, int] = Field(default_factory=dict)
    pnr: bool = Field(False, description="Also place-and-route (iCE40 only): post-route Fmax")
    freq_mhz: float = Field(50.0, ge=1, le=500)
    pnr_seed: int = Field(1, ge=0, le=10000)


class AerRequest(StrictModel):
    n_cores: int = Field(2, ge=2, le=4)
    n_neurons: int = Field(8, ge=2, le=16)
    steps: int = Field(200, ge=10, le=2000)
    p_spike: float = Field(0.3, ge=0.0, le=1.0)
    seed: int = Field(5, ge=0, le=100000)
    fanout: int = Field(3, ge=1, le=16)


class PowerRequest(StrictModel):
    kind: str = Field("stdp", pattern="^(stdp|mesh)$")
    n: int = Field(4, ge=2, le=8, description="inputs = neurons per tile")
    lanes: int = Field(1, ge=1, le=8)
    rows: int = Field(2, ge=1, le=3)
    cols: int = Field(2, ge=1, le=3)
    depth: int = Field(4, ge=2, le=8)
    p_spike: float = Field(0.25, ge=0.0, le=1.0)
    steps: int = Field(200, ge=20, le=600)
    seed: int = Field(81, ge=0, le=100000)
    c_bit_ff: float = Field(5.0, gt=0, le=1000, description="ASSUMED switched capacitance per net bit, fF")
    vdd: float = Field(1.0, gt=0, le=5)
    f_mhz: float = Field(40.0, gt=0, le=1000)
    sweep: bool = Field(False, description="also sweep the spike rate")


class NocRequest(StrictModel):
    rows: int = Field(3, ge=1, le=8)
    cols: int = Field(3, ge=1, le=8)
    depth: int = Field(2, ge=2, le=15)
    cycles: int = Field(200, ge=10, le=2000)
    p_inject: float = Field(0.5, ge=0.0, le=1.0)
    mode: str = Field("uniform", pattern="^(uniform|hotspot)$")
    seed: int = Field(61, ge=0, le=100000)


class CalibrateRequest(StrictModel):
    csv: str = Field(..., min_length=10, max_length=400_000, description="two columns: gate voltage (V), capacitance")
    units: str = Field("uF_cm2", pattern="^(uF_cm2|c_over_cox)$")
    gate: str = Field("npoly", pattern="^(npoly|midgap)$")


class MosRequest(StrictModel):
    na_cm3: float = Field(1e17, ge=1e14, le=1e19)
    tox_nm: float = Field(2.0, ge=0.5, le=20)
    gate: str = Field("npoly", pattern="^(npoly|midgap)$")
    psis_view: float | None = Field(None, ge=-0.5, le=1.5)


class LinkRequest(StrictModel):
    """MK3: the off-chip serial link (docs/MULTICHIP.md)."""
    depth: int = Field(4, ge=2, le=16, description="packet FIFO depth at each end")
    half: int = Field(1, ge=1, le=8, description="half-period of the forwarded clock, in clk_tx cycles")
    packets: int = Field(24, ge=2, le=200, description="packets to present")
    gap_cycles: int = Field(40, ge=0, le=200, description="idle cycles between packets; 0 overloads the FIFO")
    seed: int = Field(7, ge=0, le=100000)
    f_mhz: float = Field(40.0, gt=0, le=1000, description="transmit clock, for the throughput figure")


class InputsRequest(StrictModel):
    """MK8: correlated population input (docs/INPUTS.md)."""
    n_inputs: int = Field(8, ge=2, le=64)
    n_neurons: int = Field(4, ge=1, le=64)
    steps: int = Field(2000, ge=50, le=8000)
    p_spike: float = Field(0.25, ge=0.0, le=1.0)
    rho: float = Field(0.5, ge=0.0, le=1.0)
    seed: int = Field(0, ge=0)


class KnobVgRequest(StrictModel):
    """MK24 / PRD R16: the knob map driven by gate voltage."""
    vg: float = Field(0.30, ge=-5.0, le=5.0, description="fixed gate voltage for the sweep")
    nt_cm2: float = Field(3e12, gt=0, le=1e14)
    et_spread_ev: float = Field(0.12, ge=0.0, le=0.5)


class KnobRequest(StrictModel):
    """MK23 / PRD R15: which device knobs actually move the weights."""
    nt_cm2: float = Field(3e12, gt=0, le=1e14)
    et_spread_ev: float = Field(0.12, ge=0.0, le=0.5)


class DeviceBenchmarkRequest(StrictModel):
    """MK22 / PRD R15: weights built from the trap model, accuracy against trap density."""
    nt_densities: list[float] = Field(default_factory=lambda: [1e11, 3e11, 1e12, 3e12, 1e13],
                                      description="trap densities (cm^-2) to sweep")
    et_spread_ev: float = Field(0.12, ge=0.0, le=0.5, description="trap-depth spread across devices")
    seed: int = Field(1, ge=0, le=100000)
    draws: int = Field(2, ge=1, le=6)


class BenchmarkRequest(StrictModel):
    """MK16: the task-level benchmark (docs/PRD.md R13)."""
    seed: int = Field(1, ge=0, le=100000, description="crossbar seed")
    # MK29: a spread cannot be measured from one draw, and with draws=1 two of the benchmark's checks fail on
    # seed noise alone (measured: 3/5 at draws=1, 5/5 at draws>=2). The parameter is now honest about needing
    # more than one sample.
    draws: int = Field(3, ge=2, le=8, description="independent weight draws per spread point (min 2)")
    sigmas: list[float] = Field(default_factory=lambda: [0.0, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0],
                                description="weight spreads (sigma of ln w) to sweep")


class JointFitRequest(StrictModel):
    """MK18 / PRD R14: fit a C-V table and an Id-Vg table against one parameter set."""
    cv_csv: str = Field(..., min_length=10, max_length=400_000, description="two columns: Vg (V), C")
    iv_csv: str = Field(..., min_length=10, max_length=400_000, description="two columns: Vg (V), Id (A)")
    units: str = Field("uF_cm2", pattern="^(uF_cm2|c_over_cox)$")
    gate: str = Field("npoly", pattern="^(npoly|midgap)$")
    vds: float = Field(1.0, gt=0, le=5)
    w_um: float = Field(10.0, gt=0, le=10000)
    l_um: float = Field(1.0, ge=0.1, le=10000)


class IdentifyRequest(StrictModel):
    """MK54: what a table determines, given the oxide uncertainty the user brings."""
    csv: str = Field(..., min_length=10, max_length=400_000, description="two columns: Vg (V), Id (A)")
    vds: float = Field(1.0, gt=0, le=5)
    tox_nm: float = Field(2.0, ge=0.5, le=20, description="the oxide thickness you are giving the fitter")
    tox_uncertainty_pct: float = Field(10.0, ge=0.0, le=40.0,
                                       description="how well you know it; 10 means plus or minus 10 percent")
    gate: str = Field("npoly", pattern="^(npoly|midgap)$")


class IvFitRequest(StrictModel):
    """MK15: fit an Id-Vg table with the MOSFET (docs/CALIBRATION_RECOVERY.md section 9)."""
    csv: str = Field(..., min_length=10, max_length=400_000, description="two columns: Vg (V), Id (A)")
    vds: float = Field(1.0, gt=0, le=5, description="the drain bias the table was measured at")
    gate: str = Field("npoly", pattern="^(npoly|midgap)$")
    tox_nm: float | None = Field(2.0, ge=0.5, le=20, description="oxide thickness from a C-V fit; null frees it")
    na_cm3: float | None = Field(None, ge=1e15, le=1e19, description="doping from a C-V fit; null frees it")
    w_um: float = Field(10.0, gt=0, le=10000)
    l_um: float = Field(1.0, ge=0.1, le=10000)


class RecoveryRequest(StrictModel):
    """MK13: one calibration-recovery run (docs/CALIBRATION_RECOVERY.md)."""
    na_cm3: float = Field(1e17, ge=1e15, le=1e19, description="true Na the synthetic table is generated from")
    tox_nm: float = Field(2.0, ge=0.5, le=20)
    dv_v: float = Field(0.0, ge=-2, le=2)
    noise_pct: float = Field(0.0, ge=0, le=20, description="multiplicative Gaussian noise added to the table")
    seed: int = Field(1, ge=0, le=100000)
    gate: str = Field("npoly", pattern="^(npoly|midgap)$")


class ShortChannelRequest(StrictModel):
    """MK12: natural-length short-channel analysis (docs/SHORTCHANNEL.md)."""
    tox_nm: float = Field(2.0, ge=0.5, le=20)
    xj_nm: float = Field(50.0, ge=5, le=500, description="source/drain junction depth")


class MosfetRequest(StrictModel):
    """MK6: gradual-channel long-channel MOSFET (docs/MOSFET_DIRECTION.md)."""
    na_cm3: float = Field(1e17, ge=1e15, le=1e19)
    tox_nm: float = Field(2.0, ge=0.5, le=20)
    gate: str = Field("npoly", pattern="^(npoly|midgap)$")
    w_um: float = Field(10.0, ge=1, le=10000)
    t_k: float = Field(300.0, ge=200, le=500,
                       description="MK43: temperature. Vt, mobility, v_sat and the subthreshold swing all carry "
                                   "their temperature dependence; at 300 K every number is unchanged")
    l_um: float = Field(1.0, ge=0.1, le=10000,
                        description="MK11: velocity saturation and DIBL are modelled, so short channels are "
                                    "allowed; below 0.1 um 2D electrostatics dominate and are refused")
    v_sat_cm_s: float = Field(1e7, ge=1e6, le=5e7, description="saturation velocity, for velocity saturation")
    dibl_eta0: float = Field(0.15, ge=0.0, le=1.0, description="DIBL prefactor, only for dibl_model='fitted'")
    dibl_model: str = Field("natural_length", pattern="^(natural_length|fitted)$",
                            description="MK12: derived from lambda = sqrt((eps_si/eps_ox) tox Xj), or the MK11 fit")
    xj_nm: float = Field(50.0, ge=5, le=500, description="junction depth, sets lambda")
    mu_cm2_vs: float = Field(400.0, ge=50, le=1500)
    vsb: float = Field(0.0, ge=0, le=5)
    vgs_max: float = Field(1.8, gt=0, le=5)
    vds_max: float = Field(1.8, gt=0, le=5)
    sigma_vt_mv: float = Field(30.0, gt=0, le=300, description="for the on-current spread section")


class TrapsRequest(StrictModel):
    """MK5: trap-based synapse physics (docs/SYNAPSE_DIRECTION.md)."""
    na_cm3: float = Field(1e17, ge=1e15, le=1e19)
    tox_nm: float = Field(2.0, ge=0.5, le=20)
    gate: str = Field("npoly", pattern="^(npoly|midgap)$")
    et_ev: float = Field(0.35, ge=0.05, le=1.0, description="trap depth below Ec")
    sigma_cm2: float = Field(1e-15, ge=1e-18, le=1e-12, description="capture cross-section")
    nt_cm2: float = Field(1e12, ge=1e8, le=1e14, description="trap density per unit area")
    alpha: float = Field(1.0, ge=0.0, le=10.0, description="read-out gain G/G0 = 1 + alpha*f")
    psi_write: float = Field(0.66, ge=-0.5, le=1.5, description="write-pulse surface potential (V)")
    psi_reset: float = Field(-0.30, ge=-0.5, le=1.5, description="between pulses (V)")
    t_pulse_s: float = Field(1e-6, gt=0, le=1e-2)
    t_gap_s: float = Field(1e-6, gt=0, le=1e-2)
    n_pulses: int = Field(20, ge=1, le=500)
    t_decay_s: float = Field(1e-5, gt=0, le=1.0)
    t_k: float = Field(300.0, ge=200, le=500)


class MultichipRequest(StrictModel):
    """MK4: a chain of chips routing packets to the right die (docs/MULTICHIP_ROUTING.md)."""
    n_chips: int = Field(3, ge=2, le=4, description="chips in the line")
    n: int = Field(4, ge=2, le=8, description="neurons per chip")
    forward_only: bool = Field(True, description="False addresses chips behind the sender, which the one-way chain drops")
    seed: int = Field(7, ge=0, le=100000)


class JobRequest(StrictModel):
    """Submit a long operation (MK2). `op` must be one of GET /api/jobs/ops; `payload` is the body the
    equivalent synchronous endpoint takes."""
    op: str = Field(..., min_length=1, max_length=40)
    payload: dict = Field(default_factory=dict)


class VariabilityRequest(StrictModel):
    na_cm3: float = Field(1e17, ge=1e14, le=1e19)
    tox_nm: float = Field(2.0, ge=0.5, le=20)
    w_nm: float = Field(100.0, ge=5, le=100000)
    l_nm: float = Field(50.0, ge=5, le=100000)
    slope_n: float = Field(1.3, ge=1.0, le=3.0)
    max_sigma_mV: float = Field(80.0, gt=0, le=300)
    draws: int = Field(20, ge=2, le=100)
    seed: int = Field(0, ge=0)
