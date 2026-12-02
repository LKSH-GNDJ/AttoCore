"""
backend/core/shortchannel.py

MK12 layer: short-channel electrostatics from the natural-length model (docs/SHORTCHANNEL.md).

MK11 gave the MOSFET a DIBL coefficient of the form eta = eta0 exp(-L/L0) with eta0 = 0.15 and
L0 = 0.1 um - both numbers picked by hand and labelled "phenomenological". This replaces them with a
derived quantity, which is the same move MK5 made for the trap synapse: a stated constant becomes a
computed one.

The model is the classical natural-length (charge-sharing) analysis. The lateral field in the channel is
treated as a 1D eigenvalue problem whose decay length is

    lambda = sqrt( (eps_si / eps_ox) * tox * Xj )

with Xj the source/drain junction depth. The barrier at the source end is lowered by

    dVt(L, Vds) = (Vbi + Vds) * exp( -L / (2 lambda) )

so the threshold of a short device is lower than a long one even at Vds = 0 (roll-off), and falls further
as the drain bias rises (DIBL), with

    eta(L) = d(dVt)/dVds = exp( -L / (2 lambda) )

- no fitted constants at all. Verified against the analytic scalings (section 4 of docs/SHORTCHANNEL.md);
NOT a numerical 2D Poisson solve, which is the honest distinction.

Label: device-model. Analytic theory, not a solved field.
"""
from __future__ import annotations
import math

from backend.core import tcad_mos as M

# silicon / oxide permittivities come from the MOS solver so there is one set of constants
EPS_RATIO = M.EPS_SI / M.EPS_OX


def natural_length_m(tox_nm: float, xj_nm: float) -> float:
    """lambda in metres: sqrt((eps_si/eps_ox) * tox * Xj)."""
    if tox_nm <= 0 or xj_nm <= 0:
        raise ValueError("tox and Xj must be positive")
    return math.sqrt(EPS_RATIO * (tox_nm * 1e-9) * (xj_nm * 1e-9))


def _check_l(l_um: float) -> None:
    """MK17 (review F7): L = 0 gave eta = 1.0 - full drain control - which is a limit, not a device."""
    if not (0.01 <= l_um <= 10000):
        raise ValueError("L must be 0.01..10000 um")


def dibl_eta(l_um: float, tox_nm: float, xj_nm: float) -> float:
    """DIBL coefficient: how much the threshold falls per volt of drain bias."""
    _check_l(l_um)
    lam = natural_length_m(tox_nm, xj_nm)
    return math.exp(-(l_um * 1e-6) / (2.0 * lam))


def barrier_lowering_v(l_um: float, tox_nm: float, xj_nm: float, vbi: float, vds: float) -> float:
    """How much the source-side barrier is pulled down: (Vbi + Vds) exp(-L/2lambda).

    At Vds = 0 this is the roll-off (a short device has a lower threshold than a long one); the part that
    grows with Vds is DIBL. They are the same exponential, which is why one lambda explains both.
    """
    _check_l(l_um)
    if not (-1.0 <= vds <= 20.0):
        raise ValueError("Vds must be -1..20 V (beyond that the natural-length analysis says nothing)")
    lam = natural_length_m(tox_nm, xj_nm)
    return (vbi + max(0.0, vds)) * math.exp(-(l_um * 1e-6) / (2.0 * lam))


def fitted_eta(l_um: float, eta0: float = 0.15, l0_um: float = 0.10) -> float:
    """The MK11 phenomenological form, kept so the derived model can be checked against it."""
    return eta0 * math.exp(-l_um / l0_um)


# ---------------------------------------------------------------- checks
def run_checks(tox_nm: float = 2.0, xj_nm: float = 50.0) -> list[dict]:
    """The seven checks of docs/SHORTCHANNEL.md section 4."""
    out = []
    lam = natural_length_m(tox_nm, xj_nm)

    # 1 lambda scales as sqrt(tox)
    lam2 = natural_length_m(tox_nm * 4.0, xj_nm)
    ratio = lam2 / lam
    out.append({"name": "lambda scales as sqrt(tox)", "numeric": ratio, "analytic": 2.0, "value": abs(ratio - 2.0),
                "limit": 1e-9, "unit": "abs. error", "pass": bool(abs(ratio - 2.0) <= 1e-9)})

    # 2 lambda scales as sqrt(Xj)
    lam3 = natural_length_m(tox_nm, xj_nm * 9.0)
    r3 = lam3 / lam
    out.append({"name": "lambda scales as sqrt(Xj)", "numeric": r3, "analytic": 3.0, "value": abs(r3 - 3.0),
                "limit": 1e-9, "unit": "abs. error", "pass": bool(abs(r3 - 3.0) <= 1e-9)})

    # 3 eta is exponential in L with the predicted slope -1/(2 lambda)
    l1, l2 = 0.10, 0.20
    slope = (math.log(dibl_eta(l2, tox_nm, xj_nm)) - math.log(dibl_eta(l1, tox_nm, xj_nm))) / (l2 - l1)
    want = -1.0 / (2.0 * lam * 1e6)
    err3 = abs(slope - want) / abs(want)
    out.append({"name": "eta(L) decays with the predicted slope -1/(2 lambda)", "numeric": slope,
                "analytic": want, "value": err3, "limit": 1e-9, "unit": "rel. error (1/um)",
                "pass": bool(err3 <= 1e-9)})

    # 4 long-channel limit: no DIBL
    out.append({"name": "eta vanishes in the long-channel limit (10 um)", "numeric": dibl_eta(10.0, tox_nm, xj_nm),
                "analytic": 0.0, "value": dibl_eta(10.0, tox_nm, xj_nm), "limit": 1e-9, "unit": "abs. value",
                "pass": bool(dibl_eta(10.0, tox_nm, xj_nm) <= 1e-9)})

    # 5 the derived model against the MK11 fit. They agree at 0.1 um - the length the fit was tuned at -
    # and diverge sharply elsewhere: the fit's L0 = 0.1 um decays far more slowly than the physics, whose
    # 2*lambda is 35 nm. Reported as a disagreement, because that is what it is.
    at_tuned = abs(dibl_eta(0.10, tox_nm, xj_nm) - fitted_eta(0.10)) / fitted_eta(0.10)
    away = fitted_eta(0.25) / max(dibl_eta(0.25, tox_nm, xj_nm), 1e-12)
    out.append({"name": "Derived eta matches the MK11 fit at 0.1 um (the length it was tuned at)",
                "numeric": dibl_eta(0.10, tox_nm, xj_nm), "analytic": fitted_eta(0.10), "value": at_tuned,
                "limit": 0.05, "unit": "rel. error", "pass": bool(at_tuned <= 0.05)})
    out.append({"name": "and disagrees by >3x at 0.25 um: the fit's L0 was too long", "numeric": away,
                "analytic": 3.0, "value": 0.0 if away > 3.0 else 1.0, "limit": 0.5, "unit": "ratio fit/derived",
                "pass": bool(away > 3.0)})

    # 6 roll-off: a short device has a lower threshold even with no drain bias
    vbi = 0.9
    roll = barrier_lowering_v(0.1, tox_nm, xj_nm, vbi, 0.0)
    roll_long = barrier_lowering_v(5.0, tox_nm, xj_nm, vbi, 0.0)
    out.append({"name": "Roll-off at Vds = 0 falls with length (0.1 um vs 5 um)", "numeric": roll,
                "analytic": roll_long, "value": 0.0 if roll > 10 * roll_long else 1.0, "limit": 0.5,
                "unit": "qualitative", "pass": bool(roll > 10 * roll_long)})

    # 7 DIBL is the Vds-dependent part of the same exponential: d(barrier)/dVds = eta
    h = 1e-4
    num = (barrier_lowering_v(0.15, tox_nm, xj_nm, vbi, 1.0 + h)
           - barrier_lowering_v(0.15, tox_nm, xj_nm, vbi, 1.0 - h)) / (2 * h)
    ana = dibl_eta(0.15, tox_nm, xj_nm)
    err7 = abs(num - ana) / ana
    out.append({"name": "d(barrier)/dVds equals eta", "numeric": num, "analytic": ana, "value": err7,
                "limit": 1e-6, "unit": "rel. error", "pass": bool(err7 <= 1e-6)})
    return out


def public(tox_nm: float = 2.0, xj_nm: float = 50.0) -> dict:
    lam = natural_length_m(tox_nm, xj_nm)
    lengths = [0.1, 0.15, 0.25, 0.4, 0.7, 1.0, 2.0]
    curve = [{"l_um": l, "eta_derived": dibl_eta(l, tox_nm, xj_nm), "eta_fitted_mk11": fitted_eta(l),
              "rolloff_v": barrier_lowering_v(l, tox_nm, xj_nm, 0.9, 0.0)} for l in lengths]
    return {"params": {"tox_nm": tox_nm, "xj_nm": xj_nm},
            "lambda_nm": lam * 1e9, "two_lambda_nm": 2 * lam * 1e9,
            "curve": curve, "checks": run_checks(tox_nm, xj_nm),
            "verification": "device-model",
            "note": ("Natural-length (charge-sharing) analysis: lambda = sqrt((eps_si/eps_ox) tox Xj), "
                     "threshold lowering (Vbi+Vds) exp(-L/2lambda), so DIBL and roll-off are the same "
                     "exponential and neither is fitted. Analytic theory, NOT a numerical 2D Poisson solve."),
            "source": "docs/SHORTCHANNEL.md (MOSFET_DIRECTION section 6, '2D electrostatics')"}
