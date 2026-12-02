# What a table determines

**Layer:** MK54 · **PRD:** R46 · **Status:** measured; `heuristic`

## The question this answers

MK53 measured that a 10 % error in the oxide thickness biases Na by ~0.1 dex while the residual stays at 0.0018 —
indistinguishable from a clean fit. The obvious follow-on is whether the fit can **detect** that it was given the
wrong oxide.

## The answer: no

Measured. The residual profile in Na, with the right tox and with a 10 %-wrong tox:

| Na pinned | rms, tox = 2.0 (right) | rms, tox = 1.8 (wrong) |
|---|---|---|
| −0.15 dex | 0.0409 | 0.0408 |
| −0.05 dex | 0.0145 | 0.0145 |
| fitted value | **0.0003** | **0.0018** |
| +0.05 dex | 0.0152 | 0.0154 |
| +0.15 dex | 0.0484 | 0.0485 |

The two profiles are the same curve, shifted by the parameter error. **The fit is confidently wrong, not visibly
uncertain.** No statistic computed from one I-V curve can tell you the oxide you supplied was wrong — the
information simply is not in the data.

That is worth stating plainly, because "check the residual" is the advice a user would otherwise be given, and it
does not work.

## What is knowable, and therefore reported

1. **How sharply this table pins Na**, with the oxide held where you put it. The residual is profiled by pinning
   Na at offsets and re-optimising the rest; the half-width at which the residual doubles is reported as
   `profile_half_width_dex`. For a 30-point curve with 2 % noise it is ≈ 0.07 dex.
2. **How far your own oxide uncertainty moves the answer.** The fit is repeated at tox ± your stated uncertainty,
   and the Na and mobility movement is reported as a band.

**If the band is wider than the profile, the oxide is what limits your fit** — and the payload says so, in those
words, with the mitigation: measure the oxide, or fit a C-V table together with this one.

**A caveat on that mitigation, measured in MK55:** the joint fit removes the need for a *prior* on tox, not
*error* in the C-V measurement. Handed a C-V curve from a device with the wrong oxide, it returns that oxide
faithfully — tox 1.798 and Na 0.1 dex off for a 10 % error, with a good residual. The C-V table has to be the
same device, measured well; otherwise the joint fit is as wrong as the I-V-only fit and quieter about it.

Measured on a clean 30-point table:

| your tox uncertainty | Na band | profile width | limiting factor |
|---|---|---|---|
| 2 % | 0.019 dex | 0.075 dex | this table |
| 10 % | 0.099 dex | 0.075 dex | **the oxide** |

## What this does not do

* It does not make the fit right. It makes its **uncertainty** visible, which is a different and smaller claim.
* It does not detect a wrong oxide (above).
* It is `heuristic`: the numbers are exact for the model, and the model is not a device.

## Reproducing it

`POST /api/tcad/calibrate/identify` with `{"csv": ..., "tox_nm": 2.0, "tox_uncertainty_pct": 10}`, and
`tests/test_identifiability.py`, which asserts the four properties: a wide uncertainty is named as the limit, a
narrow one is not, the band has the physical sign, and the profile is genuinely peaked rather than flat.
