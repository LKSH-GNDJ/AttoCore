# The power budget

**Layer:** MK44 · **PRD:** R36 · **Status:** implemented, shape-checked

## What this replaces

The model measured switching energy from a real VCD and then said, in its own assumptions, that *"static,
clock-tree and I/O power are not modelled"* and *"unpacked memory arrays are not in the VCD, so their cell flips
are not counted"*. Honest, and incomplete: at low activity a real budget is dominated by the clock tree and by
leakage, so the number could be right while the picture was wrong.

## The five terms

| term | how it is computed | measured? |
|---|---|---|
| switching | VCD transitions × ½·C_bit·VDD² | **yes** |
| memory | array bits written × ½·C_bit·VDD² | no — arrays are invisible to the VCD |
| clock | α_clk · (n_ff · C_clk_ff) · VDD² · f | no |
| I/O | α_io · (n_io · C_io) · VDD² · f | no |
| static | n_cells · I_leak · VDD | no |

Every constant is a **stated placeholder**, in the same sense as `C_BIT` has always been: 5 nA of leakage per
logic cell, 3 fF of clock tree per flip-flop, 0.5 pF per on-chip pad, α_clk = 2 (a clock switches on both
edges), α_io = 0.5. They are reported with the numbers they produced (`breakdown.constants`), because a number
whose constant is invisible cannot be argued with.

The counts — flip-flops, pads, array bits, cells — are derived from the configuration and also reported. They
are **structural estimates, not synthesis results**; a caller that has run `synth` should pass the real
flip-flop count.

## Two units, on purpose

The first version of this function reported everything as energy per cycle, and it was wrong: leakage
"per cycle" falls as frequency rises, which is meaningless. So each term is given twice:

* **`terms_pj`** — energy per cycle. Consistent, and what a per-cycle comparison wants.
* **`terms_uw`** — power. The natural unit for leakage, the clock tree and I/O, and the one where the scaling
  laws are visible: static does not move with frequency, clock and I/O scale linearly with it.

They agree through `f`, and the tests check both.

## The two scoping decisions

* **I/O is on-chip only by default (0.5 pF).** A package pin or a board trace is 5–20 pF, and at 16 pads that
  swamps a core estimate by three orders of magnitude. A caller who wants the board in the budget passes
  `c_io_pf` and owns the choice.
* **Memory is charged only for writes that happen.** The first version wrote every array bit every cycle, so
  the arrays cost full price with the clock stopped. The default write fraction is the share of array bits that
  actually flip, bounded at 1.

## What the checks assert

The **shape**, never an absolute value — an absolute value would need a process:

* static power is identical at 10 MHz and 100 MHz, and with 10⁶ transitions or none;
* the clock term scales 4× when frequency scales 4×, and 3× when the flip-flop count does;
* the I/O term scales with the pad count;
* the memory term is zero when nothing is written and linear in the bit count;
* the terms sum to the total, in both units;
* with the clock stopped the switching share is exactly 0, and at full activity it is above 0.9.

## Still not modelled

Interconnect RC, glitches beyond what the simulator shows, and any absolute accuracy — the constants are not
tied to a process, so the output is a relative instrument and says so in every payload.
