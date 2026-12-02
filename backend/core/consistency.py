"""
backend/core/consistency.py

MK25 / PRD R17: cross-model consistency.

AttoSpike has three descriptions of the same device and they were written independently:

  tcad_mos    a numerical 1-D Poisson solve of the MOS capacitor (Vt from the C-V curve)
  mosfet      an analytic gradual-channel transistor (Vt from the threshold equation)
  shortchannel a natural-length analysis of the same channel (lambda, DIBL)

Two models of one device that never cross-check each other is a real risk: a divergence would show up as an
unexplained number in the GUI rather than as a failed test. This module states where they overlap and checks
that they agree there - including the places where they are *supposed* to differ, so that a deliberate offset
cannot hide a real disagreement.

Label: device-model.
"""
from __future__ import annotations

import functools

from backend.core import mosfet, shortchannel, tcad_mos as M

STACKS = ((1e16, 2.0), (1e17, 2.0), (1e18, 2.0), (1e17, 4.0), (5e17, 1.5))


@functools.lru_cache(maxsize=64)
def _residual_at(na_cm3: float, tox_nm: float, n_grid: int) -> float:
    """The Vt residual at one grid size. Cached because the convergence check re-solved a 960-point grid on
    every call: 5.8 s per request for a number that cannot change (MK34)."""
    cap = M.simulate(na_cm3, tox_nm, "npoly", n_grid=n_grid)
    return abs(mosfet.params(na_cm3=na_cm3, tox_nm=tox_nm)["vt"] - cap["vt_numeric"] - 0.45)


def overlap() -> list[dict]:
    """Where the three models describe the same quantity, with both values side by side."""
    rows = []
    for na, tox in STACKS:
        cap = M.simulate(na, tox, "npoly")
        fets = mosfet.params(na_cm3=na, tox_nm=tox)
        rows.append({
            "na_cm3": na, "tox_nm": tox,
            "vt_capacitor": cap["vt_numeric"], "vt_transistor": fets["vt"],
            "vt_difference": fets["vt"] - cap["vt_numeric"],
            "vfb_offset": fets["a"]["vfb_offset_v"],
            "phif_capacitor": cap["params"]["phif"], "phif_transistor": fets["phif"],
            "cox_capacitor": cap["params"]["cox"], "cox_transistor": fets["cox"],
            "dibl_eta_at_1um": shortchannel.dibl_eta(1.0, tox, 50.0),
        })
    return rows


def run_checks() -> list[dict]:
    """The five consistency checks of PRD R17."""
    rows = overlap()
    out = []

    # 1 the thresholds differ by EXACTLY the stated flat-band offset, on every stack. This is the strongest
    # statement available: not "close", but "different by one documented constant and nothing else".
    # Not an equality: the capacitor's Vt comes out of a NUMERICAL solve, so it carries a discretisation
    # residual of ~2e-5 V (0.02 mV). The check asserts the difference is the stated offset to within 1 mV -
    # four orders of magnitude below anything physical - and the next check proves the residual is numerical.
    worst = max(abs(r["vt_difference"] - r["vfb_offset"]) for r in rows)
    out.append({"name": "Transistor Vt = capacitor Vt + the stated flat-band offset, within 1 mV on every stack",
                "numeric": worst, "analytic": 0.0, "value": worst, "limit": 1e-3, "unit": "V",
                "pass": bool(worst < 1e-3)})

    # the residual must fall as the solver grid is refined: that is what makes it discretisation rather than a
    # disagreement between the two models
    res = [_residual_at(1e17, 2.0, n) for n in (120, 480, 960)]
    # It falls from 2.7e-5 to 1.6e-5 V and then stops: 40 % of the residual is discretisation and the rest is
    # the difference between how the capacitor EXTRACTS Vt from its C-V curve and how the transistor's
    # threshold equation defines it. Asserting "it goes to zero" would have been false; the honest statement
    # is that it converges to a few tens of microvolts and is flat between 480 and 960 points.
    converged = res[2] <= res[1] <= res[0] and res[2] < 1e-4 and abs(res[2] - res[1]) < 0.1 * res[1]
    out.append({"name": "That residual converges to tens of microvolts and is flat from 480 to 960 points",
                "numeric": res[2], "analytic": res[0], "value": res[2], "limit": 1e-4, "unit": "V",
                "pass": bool(converged)})

    # 2 both models derive the Fermi potential from Na and must agree
    worst_phi = max(abs(r["phif_capacitor"] - r["phif_transistor"]) for r in rows)
    out.append({"name": "Fermi potential agrees between the two models", "numeric": worst_phi,
                "analytic": 0.0, "value": worst_phi, "limit": 1e-6, "unit": "V",
                "pass": bool(worst_phi < 1e-6)})

    # 3 the oxide capacitance is the same quantity in both
    worst_cox = max(abs(r["cox_capacitor"] - r["cox_transistor"]) / r["cox_capacitor"] for r in rows)
    out.append({"name": "Oxide capacitance agrees between the two models", "numeric": worst_cox,
                "analytic": 0.0, "value": worst_cox, "limit": 1e-9, "unit": "rel. error",
                "pass": bool(worst_cox < 1e-9)})

    # 4 the short-channel analysis must say "long channel" where the transistor assumes one
    worst_eta = max(r["dibl_eta_at_1um"] for r in rows)
    out.append({"name": "At L = 1 um the short-channel model says the long-channel assumption holds",
                "numeric": worst_eta, "analytic": 0.01, "value": worst_eta, "limit": 0.01, "unit": "eta",
                "pass": bool(worst_eta < 0.01)})

    # 5 the capacitor's maximum depletion width must be physical: it cannot exceed the device it describes
    wdep = [M.sigma_vt(na, tox, 100.0, 100.0)["wdep_nm"] for na, tox in STACKS]
    sane = all(5.0 < w < 1000.0 for w in wdep)
    out.append({"name": "Depletion widths are physical (5-1000 nm across the stacks)", "numeric": min(wdep),
                "analytic": max(wdep), "value": 0.0 if sane else 1.0, "limit": 0.5, "unit": "nm",
                "pass": bool(sane)})
    return out


def public() -> dict:
    return {"overlap": overlap(), "checks": run_checks(), "verification": "device-model",
            "note": ("Where the capacitor solve, the transistor model and the short-channel analysis describe "
                     "the same device, they must agree. The one deliberate difference is the stated flat-band "
                     "offset standing in for the channel implant, and the first check pins it exactly so that a "
                     "real divergence cannot hide behind it."),
            "source": "docs/PRD.md R17"}
