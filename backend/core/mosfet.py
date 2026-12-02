"""
backend/core/mosfet.py

MK6 layer: a gradual-channel long-channel MOSFET with an I-V curve (docs/MOSFET_DIRECTION.md).

docs/TCAD_DIRECTION.md section 8 lists "2D MOSFET, transport, calibration" as the next device items.
This takes the first two at the smallest honest scale: a charge-sheet GCA model, constant mobility,
square-law saturation, exponential subthreshold. What it is NOT (no 2D Poisson, no velocity saturation,
no DIBL, no short-channel effects) is written in the doc and repeated in every payload.

The depletion charge and the threshold come from the same physics as tcad_mos, and check 1 compares the
closed-form Vt here against that solver's numeric Vt - two different computation paths for the same
quantity, which is the point.

Label: device-model. Checked against closed-form long-channel theory; not calibrated to measurement.
"""
from __future__ import annotations

from typing import Any
import math

from backend.core import tcad_mos as M

# ---- defaults (all stated assumptions, none calibrated)
DEFAULTS = {
    "na_cm3": 1e17,
    "tox_nm": 2.0,
    "gate": "npoly",
    "w_um": 10.0,
    "l_um": 1.0,          # long channel: GCA needs L >> the depletion depth
    "mu_cm2_vs": 400.0,   # effective electron mobility
    "t_k": 300.0,
    "vsb": 0.0,           # source-body bias
    # MK11: the two short-channel effects that made this model refuse L < 0.5 um.
    #   velocity saturation: carrier drift velocity saturates at v_sat, with the critical field
    #   Ec = 2 v_sat / mu. The saturation current becomes W Cox v_sat Vov^2 / (Vov + Ec L), which tends to
    #   the square law as L grows and to W Cox v_sat Vov as L shrinks. Derived, not fitted.
    #   DIBL: the drain lowers the source-side barrier. Modelled as Vt_eff = Vt - eta*Vds with
    #   eta = eta0 exp(-L / L0) - a STATED phenomenological form, not a 2D electrostatics result, which is
    #   why the doc says so.
    "v_sat_cm_s": 1.0e7,
    # MK12: DIBL comes from the natural-length analysis (backend/core/shortchannel.py) by default, so
    # neither constant below is used. eta = exp(-L/(2 lambda)) with lambda = sqrt((eps_si/eps_ox) tox Xj).
    # "fitted" keeps the MK11 form available so the two can be compared, and docs/SHORTCHANNEL.md reports
    # where they part company.
    "dibl_model": "natural_length",
    "xj_nm": 50.0,            # source/drain junction depth, for lambda
    "dibl_eta0": 0.15,        # only used when dibl_model == "fitted"
    "dibl_l0_um": 0.10,
    # A 1D capacitor model has no channel implant, so an n+ poly gate on p-Si lands at Vt < 0 (normally
    # on). Real NMOS devices get Vt ~ 0.4 V from a channel implant this model does not have; a flat-band
    # offset stands in for it, and is stated rather than hidden inside another constant.
    "vfb_offset_v": 0.45,
    "vgs_max": 1.8,
    "vds_max": 1.8,
}


def _check(args: dict) -> None:
    if not (1e15 <= args["na_cm3"] <= 1e19):
        raise ValueError("Na must be 1e15..1e19 cm^-3 (below that the GCA bulk charge is meaningless)")
    if not (0.5 <= args["tox_nm"] <= 20.0):
        raise ValueError("tox must be 0.5..20 nm")
    if not (1 <= args["w_um"] <= 10000):
        raise ValueError("W must be 1..10000 um")
    if not (0.01 <= args["l_um"] <= 10000):
        raise ValueError("L must be 0.01..10000 um")
    if args["l_um"] < 0.1:
        raise ValueError("L below 0.1 um: 2D electrostatics and source/drain tunnelling dominate there and are "
                         "not modelled; velocity saturation and DIBL alone would not describe the device")
    if not (50 <= args["mu_cm2_vs"] <= 1500):
        raise ValueError("mobility must be 50..1500 cm^2/Vs")
    if args["v_sat_cm_s"] <= 0:
        # MK17 (review F6): ec_v_cm = 2 v_sat / mu divides by this downstream
        raise ValueError("v_sat must be positive (it sets the critical field Ec = 2 v_sat / mu)")
    if not (200 <= args["t_k"] <= 500):
        raise ValueError("temperature must be 200..500 K")
    if not (0 <= args["vsb"] <= 5):
        raise ValueError("V_sb must be 0..5 V")


def params(**kw) -> dict:
    """Closed-form device parameters. Everything the I-V model needs, derived once."""
    a = {**DEFAULTS, **kw}
    _check(a)
    na, tox = a["na_cm3"], a["tox_nm"]
    kt = M.KB * a["t_k"]
    # MK43: the solver's own block now carries temperature, so phif comes from ni(T) rather than from a frozen
    # 300 K constant. That single change flips the Vt temperature coefficient to the physical sign.
    p = M.params(na, tox, a["gate"], t_k=a["t_k"])
    phif = p["phif"]
    cox = p["cox"]                                    # F/cm^2
    gamma = math.sqrt(2 * M.Q * M.EPS_SI * na) / cox  # V^1/2
    vsb = a["vsb"]
    vfb = p["vfb"] + a["vfb_offset_v"]
    vt = vfb + 2 * phif + gamma * math.sqrt(2 * phif + vsb)
    n_id = 1.0 + gamma / (2.0 * math.sqrt(2 * phif + vsb))
    w_cm, l_cm = a["w_um"] * 1e-4, a["l_um"] * 1e-4
    # MK43: mobility and saturation velocity carry their temperature dependence. The exponents are STATED,
    # not fitted: -1.5 is the acoustic-phonon value for mobility, -0.5 for v_sat (docs/TEMPERATURE.md).
    t_ratio = a["t_k"] / 300.0
    mu = a["mu_cm2_vs"] * t_ratio ** -1.5
    v_sat = a["v_sat_cm_s"] * t_ratio ** -0.5
    beta = mu * cox * (w_cm / l_cm)                   # A/V^2
    ec_v_cm = 2.0 * v_sat / mu                        # critical field for velocity saturation
    # the ideal thermal limit; a body factor above 1 can only make the real swing worse
    swing_mv_dec = 60.0 * a["t_k"] / 300.0
    return {"a": a, "phif": phif, "cox": cox, "gamma": gamma, "vt": vt, "n": n_id, "beta": beta,
            "kt": kt, "w_cm": w_cm, "l_cm": l_cm, "vfb": vfb, "na": na, "ec_v_cm": ec_v_cm,
            "mu": mu, "v_sat": v_sat, "swing_mv_dec": swing_mv_dec, "ni": p["ni"]}


def dibl_eta(d: dict, l_um: float | None = None) -> float:
    """DIBL coefficient: how much the drain lowers the threshold, per volt of Vds.

    MK12 default: derived from the natural-length analysis, eta = exp(-L/(2 lambda)) with
    lambda = sqrt((eps_si/eps_ox) tox Xj) - no fitted constant. The MK11 phenomenological form
    (eta0 exp(-L/L0)) is kept as dibl_model="fitted" for comparison; the two agree at 0.1 um and diverge
    by more than 3x by 0.25 um, which docs/SHORTCHANNEL.md reports rather than hides.
    """
    L = d["a"]["l_um"] if l_um is None else l_um
    if d["a"].get("dibl_model", "natural_length") == "fitted":
        return d["a"]["dibl_eta0"] * math.exp(-L / d["a"]["dibl_l0_um"])
    from backend.core.shortchannel import dibl_eta as derived
    return derived(L, d["a"]["tox_nm"], d["a"]["xj_nm"])


def vt_eff(d: dict, vds: float) -> float:
    """Threshold with DIBL: the drain pulls it down as Vds rises."""
    return d["vt"] - dibl_eta(d) * max(0.0, vds)


def vdsat_of(d: dict, vov: float) -> float:
    """Saturation voltage with velocity saturation: Vov at long L, Ec*L at short L."""
    ec_l = d["ec_v_cm"] * d["l_cm"]
    if vov <= 0:
        return 0.0
    return (vov * ec_l) / (vov + ec_l)


def id_above(d: dict, vgs: float, vds: float) -> float:
    """Strong inversion with velocity saturation and DIBL.

    Linear:   Id = mu Cox (W/L) (Vov Vds - Vds^2/2) / (1 + Vds/(Ec L))
    Saturated: Id = W Cox v_sat Vov^2 / (Vov + Ec L)

    Both reduce to the square law as L grows (Ec L >> Vov), and to the velocity-saturated W Cox v_sat Vov
    as L shrinks (Vov >> Ec L). The old square law is the infinite-v_sat limit, which is check 10.
    """
    if vds <= 0.0:
        # MK17 (review F4): a negative Vds used to return a large NEGATIVE current (-289 A at -1 V), because
        # the linear branch is evaluated without a guard. Reverse operation (source/drain swapped) is out of
        # scope, so this returns zero rather than a number that looks like a measurement.
        return 0.0
    vov = vgs - vt_eff(d, vds)
    if vov <= 0:
        return 0.0
    ec_l = d["ec_v_cm"] * d["l_cm"]
    vdsat = (vov * ec_l) / (vov + ec_l)
    if vds < vdsat:
        return d["beta"] * (vov * vds - 0.5 * vds * vds) / (1.0 + vds / ec_l)
    # W Cox v_sat Vov^2 / (Vov + Ec L), written through beta so the two forms stay consistent:
    # beta = mu Cox W/L and v_sat = mu Ec / 2
    return 0.5 * d["beta"] * vov * vov / (1.0 + vov / ec_l)


def id_below(d: dict, vgs: float, vds: float) -> float:
    """Subthreshold: diffusion current with the ideality factor from the bulk charge.

    The overdrive is clamped at zero for the exponential: the diffusion form is only valid below Vt, and
    left unclamped it grows to ~1e6 A at Vov = 0.8 V, which the blend then leaks into the strong-inversion
    answer (the first version of this file returned 0.6 A instead of 2 mA for exactly that reason).
    """
    n, kt = d["n"], d["kt"]
    vov = min(vgs - vt_eff(d, vds), 0.0)
    return d["beta"] * (n - 1.0) * kt * kt * math.exp(vov / (n * kt)) * (1.0 - math.exp(-vds / kt))


def id_of(d: dict, vgs: float, vds: float) -> float:
    """The current, with the two regimes blended.

    The blend is an INTERPOLATION, not physics: a logistic weight over +/-2 kT/q removes the step at Vt
    so the curve is usable, and both asymptotes stay exact. Every check is done in an asymptotic region.
    """
    if vds <= 0.0:
        # MK17 (review F4): reverse operation (source/drain swapped) is out of scope, so this returns zero.
        # The guard belongs HERE, not only in id_above: the first fix put it in the strong-inversion branch
        # and the subthreshold branch still returned -1.7e10 A at Vds = -1 V, which the blend then turned
        # into -289 A. Guarding the public entry point covers both branches and any future one.
        return 0.0
    n, kt = d["n"], d["kt"]
    vov = vgs - d["vt"]
    w = 1.0 / (1.0 + math.exp(-vov / (2.0 * n * kt)))
    below = id_below(d, vgs, vds)
    above = id_above(d, vgs, vds)
    if math.isinf(below):
        return above
    return (1.0 - w) * below + w * above


def vt_at(d: dict, vsb: float) -> float:
    """Closed-form threshold at a source-body bias (used by the body-effect check)."""
    return d["vfb"] + 2 * d["phif"] + d["gamma"] * math.sqrt(2 * d["phif"] + vsb)


def sweep_vg(d: dict, vds: float, n: int = 37, vgs_max: float | None = None) -> list[dict]:
    vmax = vgs_max if vgs_max is not None else d["a"]["vgs_max"]
    out = []
    for i in range(n):
        vgs = vmax * i / (n - 1)
        cur = id_of(d, vgs, vds)
        out.append({"vgs": vgs, "id": cur})
    return out


def sweep_vd(d: dict, vgs: float, n: int = 31, vds_max: float | None = None) -> list[dict]:
    vmax = vds_max if vds_max is not None else d["a"]["vds_max"]
    return [{"vds": vmax * i / (n - 1), "id": id_of(d, vgs, vmax * i / (n - 1))} for i in range(n)]


# ---------------------------------------------------------------- checks
def temperature_checks() -> list[dict]:
    """MK43 (PRD R35): the three things temperature must get right.

    Before this, `t_k` was validated and inert: ni was frozen at 300 K, so Vt ROSE with temperature at
    +2.93 mV/K. Real silicon falls. See docs/TEMPERATURE.md.
    """
    out = []
    vt300 = params(t_k=300.0)["vt"]
    vt400 = params(t_k=400.0)["vt"]
    tempco = (vt400 - vt300) / 100.0 * 1000.0                      # mV/K
    out.append({"name": "Vt falls with temperature (300 -> 400 K)", "numeric": tempco,
                "analytic": -0.51, "value": tempco, "limit": [-2.5, -0.2], "unit": "mV/K",
                "pass": bool(-2.5 <= tempco <= -0.2)})

    swing = params(t_k=350.0)["swing_mv_dec"]
    out.append({"name": "subthreshold swing at 350 K is the thermal limit", "numeric": swing,
                "analytic": 70.0, "value": swing, "limit": 6.0, "unit": "mV/dec",
                "pass": bool(abs(swing - 70.0) <= 6.0)})

    ratio = M.ni_at(400.0) / M.ni_at(300.0)
    out.append({"name": "intrinsic carrier density grows ~300x from 300 to 400 K", "numeric": ratio,
                "analytic": 303.0, "value": ratio, "limit": [250, 450], "unit": "ratio",
                "pass": bool(250 <= ratio <= 450)})
    return out


def run_checks(**kw) -> list[dict]:
    """The eight checks of docs/MOSFET_DIRECTION.md section 3, plus the three of docs/TEMPERATURE.md."""
    d = params(**kw)
    a = d["a"]
    out = []

    # 1 threshold: closed form here vs the existing solver's numeric Vt (different computation path)
    # the solver has no channel implant, so the reference is its numeric Vt plus the stated flat-band
    # offset this model carries (docs/MOSFET_DIRECTION.md section 2)
    # MK43: the reference must be solved at the SAME temperature, or the check compares 400 K with 300 K
    ref = M.simulate(a["na_cm3"], a["tox_nm"], a["gate"], t_k=a["t_k"])["vt_numeric"] + a["vfb_offset_v"]
    err1 = abs(d["vt"] - ref) / abs(ref)
    out.append({"name": "Vt (closed form here) vs the MOS solver's numeric Vt", "numeric": d["vt"],
                "analytic": ref, "value": err1, "limit": 0.02, "unit": "rel. error", "pass": bool(err1 <= 0.02)})

    out.extend(temperature_checks())

    # 2 subthreshold slope over four decades below Vt
    vt = d["vt"]
    lo, hi = vt - 0.50, vt - 0.30                    # deep subthreshold: the blend weight there is ~0.4 %
    i_lo, i_hi = id_of(d, lo, 0.5), id_of(d, hi, 0.5)
    slope = (hi - lo) / math.log10(i_hi / i_lo) * 1000.0        # mV/decade
    ideal = d["n"] * d["kt"] * math.log(10) * 1000.0
    err2 = abs(slope - ideal) / ideal
    out.append({"name": "Subthreshold slope = n x 60 mV/decade", "numeric": slope, "analytic": ideal,
                "value": err2, "limit": 0.02, "unit": "rel. error (mV/dec)", "pass": bool(err2 <= 0.02)})

    # 3 square law in saturation - evaluated at L = 10 um, where velocity saturation is negligible
    # (Ec*L = 50 V against Vov ~ 0.6 V). It is a LIMIT of the model, not the model, since MK11.
    d_long = params(**{**kw, "l_um": 10.0})
    v1, v2 = d_long["vt"] + 0.4, d_long["vt"] + 0.8
    r = id_of(d_long, v2, 1.5) / id_of(d_long, v1, 1.5)
    want = ((v2 - d_long["vt"]) / (v1 - d_long["vt"])) ** 2
    err3 = abs(r - want) / want
    out.append({"name": "Square law at L = 10 um (its long-channel limit)", "numeric": r, "analytic": want,
                "value": err3, "limit": 0.02, "unit": "rel. error", "pass": bool(err3 <= 0.02)})

    # 4 linear region conductance
    vov = 0.6
    g = id_of(d, vt + vov, 0.01) / 0.01
    want_g = d["beta"] * (vov - 0.005)               # the Vds^2/2 term at 10 mV is 0.5 % of Vov*Vds
    err4 = abs(g - want_g) / want_g
    out.append({"name": "Linear region: Id/Vds = mu Cox (W/L) Vov", "numeric": g, "analytic": want_g,
                "value": err4, "limit": 0.02, "unit": "rel. error", "pass": bool(err4 <= 0.02)})

    # 5 saturation is flat with DIBL off - the long-channel limit. With DIBL on it is NOT flat, and that is
    # physics (output conductance), not a defect: check 14 tests the slope instead.
    # "DIBL off" means the fitted model with eta0 = 0 (MK12: the derived model has no such switch)
    d_nodibl = params(**{**kw, "dibl_model": "fitted", "dibl_eta0": 0.0})
    vgs = d_nodibl["vt"] + 0.8
    i_sat = id_of(d_nodibl, vgs, 0.8)
    i_over = id_of(d_nodibl, vgs, 1.8)
    err5 = abs(i_over - i_sat) / i_sat
    out.append({"name": "Saturation is flat beyond Vdsat with DIBL off", "numeric": i_over, "analytic": i_sat,
                "value": err5, "limit": 0.02, "unit": "rel. change", "pass": bool(err5 <= 0.02)})

    # 14 DIBL shows up as output conductance in saturation: dId/dVds = gm * eta
    vg = vt_eff(d, 1.5) + 0.6
    h2 = 1e-4
    gds = (id_of(d, vg, 1.5 + h2) - id_of(d, vg, 1.5 - h2)) / (2 * h2)
    gm_d = (id_of(d, vg + h2, 1.5) - id_of(d, vg - h2, 1.5)) / (2 * h2)
    want14 = gm_d * dibl_eta(d)
    # at long channel eta is ~1e-13: there is nothing to compare, and gds must be ~0
    err14 = abs(gds - want14) / want14 if want14 > 1e-9 else abs(gds)
    out.append({"name": "DIBL gives output conductance gds = gm x eta in saturation", "numeric": gds,
                "analytic": want14, "value": err14, "limit": 0.05, "unit": "rel. error",
                "pass": bool(err14 <= 0.05)})

    # 6 body effect: numeric dVt/dVsb vs the analytic derivative
    vsb0, h = 0.5, 1e-4
    num = (vt_at(d, vsb0 + h) - vt_at(d, vsb0 - h)) / (2 * h)
    ana = d["gamma"] / (2.0 * math.sqrt(2 * d["phif"] + vsb0))
    err6 = abs(num - ana) / ana
    out.append({"name": "Body effect: dVt/dVsb = gamma/(2 sqrt(2 phiF + Vsb))", "numeric": num, "analytic": ana,
                "value": err6, "limit": 0.01, "unit": "rel. error", "pass": bool(err6 <= 0.01)})

    # 7 off/on ratio and the decade slope of Ioff in Vt
    i_off = id_of(d, 0.0, a["vds_max"])
    i_on = id_of(d, vt + 0.8, a["vds_max"])
    dec = math.log10(i_on / max(i_off, 1e-300))
    out.append({"name": "Off/on ratio is at least six decades", "numeric": dec, "analytic": 6.0,
                "value": 0.0 if dec >= 6.0 else 1.0, "limit": 0.5, "unit": "decades",
                "pass": bool(dec >= 6.0)})
    # Ioff slope in Vt: shifting Vt by 60 mV must move log10(Ioff) by 1/(n) decades
    d2 = dict(d); d2["vt"] = d["vt"] + 0.06
    shift = math.log10(id_of(d, 0.0, 0.5) / max(id_of(d2, 0.0, 0.5), 1e-300))
    want_shift = 0.06 / (d["n"] * d["kt"] * math.log(10))
    err7 = abs(shift - want_shift) / want_shift
    out.append({"name": "Ioff decade slope in Vt is 1/(n x 60 mV)", "numeric": shift, "analytic": want_shift,
                "value": err7, "limit": 0.02, "unit": "rel. error", "pass": bool(err7 <= 0.02)})

    # 9 velocity saturation: the local exponent d(log Id)/d(log Vov) of the saturated current must equal
    # (Vov + 2 EcL)/(Vov + EcL), which tends to 2 (square law) at long L and to 1 (linear, W Cox v_sat Vov)
    # at short L. Comparing ratios at two fixed overdrives was the first version of this check and it was
    # wrong: at L = 0.1 um the device is in the TRANSITION (EcL = 0.5 V against Vov = 0.6 V), not in the
    # limit, so the "linear" reference I compared against was not the model's own asymptote.
    d_s = params(**{**kw, "l_um": 0.1})
    e = d_s["ec_v_cm"] * d_s["l_cm"]
    hh = 1e-4
    exps = []
    for vov_nom in (0.6, 2.0):
        # the OVERDRIVE, not the gate voltage: DIBL moves Vt by eta*Vds, so Vgs = Vt + vov is not Vov = vov
        vov = d_s["vt"] + vov_nom - vt_eff(d_s, 1.5)
        hi = id_of(d_s, d_s["vt"] + vov_nom + hh, 1.5)
        lo = id_of(d_s, d_s["vt"] + vov_nom - hh, 1.5)
        exps.append(math.log(hi / lo) / math.log((vov + hh) / (vov - hh)))
    vov = d_s["vt"] + 0.6 - vt_eff(d_s, 1.5)
    want_exp = (vov + 2 * e) / (vov + e)
    err9 = abs(exps[0] - want_exp) / want_exp
    out.append({"name": "Velocity saturation: d(log Id)/d(log Vov) matches (Vov+2EcL)/(Vov+EcL)",
                "numeric": exps[0], "analytic": want_exp, "value": err9, "limit": 0.02,
                "unit": "rel. error", "pass": bool(err9 <= 0.02 and exps[1] < exps[0])})

    # 10 the old square law is exactly the v_sat -> infinity, eta -> 0 limit
    d_inf = params(**{**kw, "v_sat_cm_s": 1e13, "dibl_eta0": 0.0, "l_um": 1.0})
    vov = 0.6
    got = id_of(d_inf, d_inf["vt"] + vov, 1.5)
    want10 = 0.5 * d_inf["beta"] * vov * vov
    err10 = abs(got - want10) / want10
    out.append({"name": "Square law recovered as v_sat -> infinity and DIBL -> 0", "numeric": got,
                "analytic": want10, "value": err10, "limit": 1e-3, "unit": "rel. error",
                "pass": bool(err10 <= 1e-3)})

    # 11 DIBL: the threshold falls with Vds by eta, and eta vanishes with length
    h = 1e-4
    num_d = (vt_eff(d_s, 1.0 + h) - vt_eff(d_s, 1.0 - h)) / (2 * h)
    ana_d = -dibl_eta(d_s)
    err11 = abs(num_d - ana_d) / abs(ana_d)
    ratio = dibl_eta(d, 10.0) / dibl_eta(d_s) if dibl_eta(d_s) > 0 else 0.0
    out.append({"name": "DIBL: dVt/dVds = -eta, and eta -> 0 with length", "numeric": num_d,
                "analytic": ana_d, "value": err11, "limit": 0.01, "unit": "rel. error",
                "pass": bool(err11 <= 0.01 and ratio < 1e-2)})

    # 12 a short device drives more current than a long one at the same bias (the trend that matters)
    i_short = id_of(d_s, d_s["vt"] + 0.6, 1.5)
    i_long = id_of(d_long, d_long["vt"] + 0.6, 1.5)
    out.append({"name": "Short channel drives more current at the same bias (trend)", "numeric": i_short,
                "analytic": i_long, "value": 0.0 if i_short > i_long else 1.0, "limit": 0.5,
                "unit": "qualitative", "pass": bool(i_short > i_long)})

    # 8 the blend behaves: monotone in Vgs, and never outside the two branches it interpolates between.
    # (A "no step" test on log10(Id) is not well posed - the subthreshold region legitimately changes by
    # more than a decade between adjacent bias points, so that test flagged physics as a bug.)
    pts = sweep_vg(d, 0.5, n=61)
    mono = all(y["id"] >= x["id"] - 1e-30 for x, y in zip(pts, pts[1:]))
    bounded = True
    for q in pts:
        below = id_below(d, q["vgs"], 0.5)
        above = id_above(d, q["vgs"], 0.5)
        lo_b, hi_b = min(below, above), max(below, above)
        if not (lo_b - 1e-30 <= q["id"] <= hi_b + 1e-30):
            bounded = False
    out.append({"name": "Blend is monotone and stays between its two branches", "numeric": float(mono),
                "analytic": 1.0, "value": 0.0 if (mono and bounded) else 1.0, "limit": 0.5,
                "unit": "boolean", "pass": bool(mono and bounded)})
    return out


def public(**kw) -> dict:
    """Curves, scalars and checks, for the API and the GUI."""
    d = params(**kw)
    a = d["a"]
    vgs_curve = sweep_vg(d, a["vds_max"] * 0.5)
    vd_curves = [{"vgs": vt_v, "points": sweep_vd(d, vt_v)}
                 for vt_v in (d["vt"] + 0.2, d["vt"] + 0.5, d["vt"] + 0.8)]
    i_off = id_of(d, 0.0, a["vds_max"])
    i_on = id_of(d, d["vt"] + 0.8, a["vds_max"])
    gm_max = 0.0
    for x, y in zip(vgs_curve, vgs_curve[1:]):
        if y["vgs"] > x["vgs"]:
            gm_max = max(gm_max, (y["id"] - x["id"]) / (y["vgs"] - x["vgs"]))
    checks = run_checks(**kw)
    return {
        "params": {**a, "vt": d["vt"], "n": d["n"], "gamma": d["gamma"], "cox_f_cm2": d["cox"],
                   "beta_a_v2": d["beta"], "phif": d["phif"]},
        "idvg": vgs_curve, "idvd": vd_curves,
        "scalars": {"vt": d["vt"], "n": d["n"], "i_on_a": i_on, "i_off_a": i_off,
                    "on_off_decades": math.log10(i_on / max(i_off, 1e-300)), "gm_max_s": gm_max,
                    "i_on_ua_per_um": i_on / a["w_um"] * 1e6,
                    # MK43: temperature is a real knob now, so its effects are reported, not just applied
                    "t_k": a["t_k"], "swing_mv_dec": d["swing_mv_dec"], "ni_cm3": d["ni"],
                    "mu_cm2_vs": d["mu"]},
        "checks": checks,
        "validity": {"gca": True, "min_l_um": 0.1,
                     "short_channel": {"velocity_saturation": True, "dibl": True,
                                       "dibl_model": a.get("dibl_model", "natural_length"),
                                       "eta_at_this_length": dibl_eta(d),
                                       "ec_l_v": d["ec_v_cm"] * d["l_cm"]},
                     "warnings": ([] if a["l_um"] >= 1.0 else
                                  ["L below 1 um: velocity saturation and DIBL are modelled (MK11), but 2D "
                                   "electrostatics, source/drain tunnelling and gate leakage are not. The "
                                   "square law is a long-channel limit and does not apply here."])},
        "verification": "device-model",
        "note": ("Gradual-channel MOSFET: charge sheet, square-law saturation, exponential subthreshold with the "
                 "bulk-charge ideality factor, velocity saturation and DIBL for short channels (MK11), and "
                 "temperature dependence of Vt, mobility, v_sat and the swing (MK43). No 2D electrostatics, no "
                 "gate leakage, no self-heating. Checked against closed-form theory; not calibrated."),
        "source": "docs/MOSFET_DIRECTION.md (TCAD_DIRECTION section 8, '2D MOSFET, transport')",
    }


def on_current_spread(sigma_vt_v: float, **kw) -> dict:
    """The device -> network link in its transistor form: a Vt spread is an on-current spread.

    Two regimes, two laws, both checked:
      * subthreshold (where a synaptic device sits): Id ~ exp(-Vt/(n kT/q)), so the fractional spread
        is sigma_Vt/(n kT/q) - the same number the variability module turns into a weight spread, but
        derived here from the transistor instead of asserted;
      * above threshold: Id ~ (Vgs - Vt)^2, so the fractional spread is 2 sigma_Vt/Vov.
    """
    d = params(**kw)
    # MK76: the payload is heterogeneous - scalars at the top, dicts below - so `dict[str, float]` was wrong.
    out: dict[str, Any] = {"sigma_vt_mv": sigma_vt_v * 1e3}

    # subthreshold: 400 mV below Vt, deep enough that the blend weight is ~0.1 % and the exponential law
    # is what is being measured (at 200 mV below the blend still contributes 2.5 % of the square-law branch)
    vg_sub = d["vt"] - 0.40
    i0 = id_of(d, vg_sub, 1.0)
    d_lo, d_hi = dict(d), dict(d)
    d_lo["vt"], d_hi["vt"] = d["vt"] - sigma_vt_v, d["vt"] + sigma_vt_v
    lo, hi = id_of(d_lo, vg_sub, 1.0), id_of(d_hi, vg_sub, 1.0)
    nkt = d["n"] * d["kt"]
    out["subthreshold"] = {
        "i_nominal_a": i0, "i_low_vt_a": lo, "i_high_vt_a": hi,
        "relative_spread": abs((hi - lo) / (2 * i0)),
        # exact for an exponential: |(e^-x - e^x)/2| = sinh(x) with x = sigma/(n kT). The textbook
        # sigma/(n kT) is its small-sigma limit and is 20 % off at sigma = 30 mV, which is what the first
        # version of this function compared against (and then looked wrong by that much).
        "analytic": math.sinh(sigma_vt_v / nkt),
        "small_sigma_limit": sigma_vt_v / nkt,
        "note": "Id ~ exp(-Vt/(n kT/q)): fractional spread = sinh(sigma_Vt/(n kT/q)), "
                "which tends to sigma_Vt/(n kT/q) for small sigma"}

    # above threshold: 500 mV overdrive, saturation
    vov = 0.5
    vg_ab = d["vt"] + vov
    i0a = id_of(d, vg_ab, 1.5)
    loa, hia = id_of(d_lo, vg_ab, 1.5), id_of(d_hi, vg_ab, 1.5)
    # Id ~ Vov^2/(Vov + EcL) above threshold, so d(ln Id)/dVov = 2/Vov - 1/(Vov + EcL); the textbook
    # 2 sigma/Vov is the limit of that as the velocity-saturation field goes away.
    e = d["ec_v_cm"] * d["l_cm"]
    out["above_threshold"] = {
        "i_nominal_a": i0a, "i_low_vt_a": loa, "i_high_vt_a": hia,
        "relative_spread": abs((hia - loa) / (2 * i0a)),
        "analytic": sigma_vt_v * (2.0 / vov - 1.0 / (vov + e)),
        "small_sigma_limit": 2.0 * sigma_vt_v / vov,
        "note": "Id ~ Vov^2/(Vov + EcL): fractional spread = sigma_Vt (2/Vov - 1/(Vov+EcL)), "
                "which tends to 2 sigma_Vt/Vov without velocity saturation"}
    return out
