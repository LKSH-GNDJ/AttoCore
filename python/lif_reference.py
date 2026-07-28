"""
lif_reference.py

Phase 1 - Software reference model of a single Leaky Integrate-and-Fire (LIF)
neuron, matching the math in the PRD:

    Continuous:   dv/dt = -(1/tau_v) * v(t) + u(t)
    Discretized:  v[t] = beta * v[t-1] + (1 - beta) * u[t] - theta * S[t]
                  S[t] = 1 if v[t] > theta else 0

This module is dependency-light on purpose (numpy + matplotlib only, both
BSD-licensed) so Phase 1 has zero license ambiguity. A PyTorch/snnTorch
version with identical behavior lives in lif_snntorch.py for anyone who has
those installed.

Original implementation -- not copied from any third-party codebase.
"""

from __future__ import annotations
import numpy as np
import matplotlib.pyplot as plt


class LIFNeuron:
    """Single LIF neuron, floating-point reference model.

    Parameters
    ----------
    beta : float
        Membrane decay factor in (0, 1). In the digital core this is
        constrained to inverse powers of two (beta = 2**-n) so the hardware
        can implement decay as a right-shift instead of a multiplier.
        The reference model allows any beta so you can see how much
        error the power-of-two constraint introduces vs. an arbitrary beta.
    theta : float
        Firing threshold.
    v_reset : float
        Potential the membrane is set to immediately after a spike.
    """

    def __init__(self, beta: float = 0.9, theta: float = 1.0, v_reset: float = 0.0):
        if not (0.0 < beta < 1.0):
            raise ValueError("beta must be in (0, 1)")
        self.beta = beta
        self.theta = theta
        self.v_reset = v_reset
        self.v = v_reset

    def reset_state(self):
        self.v = self.v_reset

    def step(self, u_t: float) -> tuple[float, int]:
        """Advance one discrete time step given input current u_t.

        Returns (membrane_potential_after_update, spike).
        """
        self.v = self.beta * self.v + (1 - self.beta) * u_t
        spike = 1 if self.v > self.theta else 0
        if spike:
            self.v = self.v_reset  # reset-to-zero (matches overflow-reset in HDL)
        return self.v, spike


def nearest_power_of_two_beta(beta: float) -> tuple[float, int]:
    """Round a desired beta to the nearest hardware-representable beta = 2**-n.

    Returns (beta_quantized, n).
    """
    if not (0.0 < beta < 1.0):
        raise ValueError("beta must be in (0, 1)")
    n = round(-np.log2(beta))
    n = max(n, 1)
    return 2.0 ** (-n), n


def simulate(u: np.ndarray, beta: float = 0.9, theta: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """Run a full input current trace through a fresh LIF neuron.

    Returns (v_trace, spike_trace), each the same length as u.
    """
    neuron = LIFNeuron(beta=beta, theta=theta)
    v_trace = np.zeros_like(u, dtype=float)
    s_trace = np.zeros_like(u, dtype=int)
    for t, u_t in enumerate(u):
        v_trace[t], s_trace[t] = neuron.step(u_t)
    return v_trace, s_trace


def demo():
    """Generate the two core educational plots described in the PRD:
    a membrane potential trace and an event raster (here, a single row
    since this is a single-neuron demo; the raster generalizes directly
    to a population in Phase 2)."""
    rng = np.random.default_rng(0)
    T = 200
    # Poisson-ish input current: mostly small, occasional bursts
    u = rng.poisson(lam=0.15, size=T).astype(float)

    beta_ideal = 0.9
    beta_hw, n = nearest_power_of_two_beta(beta_ideal)
    print(f"Requested beta={beta_ideal} -> hardware beta=2^-{n}={beta_hw:.4f} "
          f"(implemented in Verilog as `>> {n}`)")

    v_ideal, s_ideal = simulate(u, beta=beta_ideal, theta=1.0)
    v_hw, s_hw = simulate(u, beta=beta_hw, theta=1.0)

    fig, axes = plt.subplots(3, 1, figsize=(9, 7), sharex=True)

    axes[0].step(range(T), u, where="mid", color="tab:gray")
    axes[0].set_ylabel("input current u[t]")
    axes[0].set_title("LIF neuron reference simulation (Phase 1)")

    axes[1].plot(v_ideal, label=f"beta={beta_ideal} (ideal, float)", alpha=0.8)
    axes[1].plot(v_hw, label=f"beta=2^-{n} (hardware-constrained)", alpha=0.8, linestyle="--")
    axes[1].axhline(1.0, color="red", linestyle=":", label="threshold")
    axes[1].set_ylabel("membrane potential v[t]")
    axes[1].legend(loc="upper right", fontsize=8)

    spike_times_ideal = np.nonzero(s_ideal)[0]
    spike_times_hw = np.nonzero(s_hw)[0]
    axes[2].eventplot([spike_times_ideal, spike_times_hw],
                       lineoffsets=[1, 0], colors=["tab:blue", "tab:orange"])
    axes[2].set_yticks([0, 1])
    axes[2].set_yticklabels(["hw beta", "ideal beta"])
    axes[2].set_xlabel("time step")
    axes[2].set_ylabel("spikes")

    fig.tight_layout()
    out_path = "lif_reference_demo.png"
    fig.savefig(out_path, dpi=150)
    print(f"Saved plot to {out_path}")
    print(f"Ideal-beta spike count: {s_ideal.sum()}  |  HW-beta spike count: {s_hw.sum()}")


if __name__ == "__main__":
    demo()
