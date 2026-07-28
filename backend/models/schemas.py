"""
backend/models/schemas.py

Pydantic v2 schemas for the simulation/HDL-generation API.
"""

from __future__ import annotations
from pydantic import BaseModel, Field, field_validator


class SimulateFloatRequest(BaseModel):
    u: list[float] = Field(..., min_length=1, max_length=4096,
                            description="Input current trace, one value per time step")
    beta: float = Field(0.9, gt=0.0, lt=1.0)
    theta: float = Field(1.0, gt=0.0)


class SimulateFixedRequest(BaseModel):
    weighted_inputs: list[int] = Field(..., min_length=1, max_length=4096)
    width: int = Field(6, ge=2, le=32)
    shift_n: int = Field(2, ge=1)

    @field_validator("shift_n")
    @classmethod
    def shift_less_than_width(cls, v, info):
        width = info.data.get("width", 6)
        if v >= width:
            raise ValueError("shift_n must be less than width")
        return v


class SimulateResponse(BaseModel):
    v_trace: list[float]
    spikes: list[int]
    spike_count: int


class HdlRequest(BaseModel):
    width: int = Field(6, ge=2, le=32)
    shift_n: int = Field(2, ge=1)
    in_width: int = Field(8, ge=2, le=32)
    n_neurons: int = Field(1, ge=1, le=1024,
                            description="Used only for the resource/power heuristic, "
                                        "Phase 1 core itself is single-neuron")

    @field_validator("shift_n")
    @classmethod
    def shift_less_than_width(cls, v, info):
        width = info.data.get("width", 6)
        if v >= width:
            raise ValueError("shift_n must be less than width")
        return v


class HdlResponse(BaseModel):
    verilog: str
    hardware_estimate: dict


class CrossbarRequest(BaseModel):
    n_inputs: int = Field(8, ge=1, le=64)
    n_neurons: int = Field(4, ge=1, le=64)
    width: int = Field(6, ge=2, le=32)
    shift_n: int = Field(2, ge=1)
    steps: int = Field(100, ge=1, le=2000)
    p_spike: float = Field(0.15, ge=0.0, le=1.0)
    seed: int = Field(0, ge=0)

    @field_validator("shift_n")
    @classmethod
    def shift_less_than_width(cls, v, info):
        width = info.data.get("width", 6)
        if v >= width:
            raise ValueError("shift_n must be less than width")
        return v


class CrossbarResponse(BaseModel):
    v_history: list[list[int]]
    spike_history: list[list[int]]
    weights: list[list[int]]
    n_inputs: int
    n_neurons: int
    total_spikes: int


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


class RunSummary(BaseModel):
    id: int
    kind: str
    created_at: float
    params: dict
    summary: dict
