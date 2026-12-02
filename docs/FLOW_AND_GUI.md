# AttoSpike: user flow and GUI definition (v0.3, device screens added in v0.6 and v0.7)

This is the contract the GUI is built to. Every screen answers one question, takes its inputs from one shared set of design parameters, and labels every number with how it was obtained.

## 1. The flow

One design carries through six steps. WIDTH, SHIFT_N and IN_WIDTH are chosen once (Neuron Lab) and reused by every later screen.

```
 1 EXPLORE ──► 2 LEARN ──► 3 GENERATE ──► 4 VERIFY ──► 5 SYNTHESISE ──► 6 COMPARE
 Neuron Lab   Crossbar &   Hardware      Golden vs     Resource        Run History
 float vs     STDP Lab     View          RTL (iverilog) Report (yosys)  overlay 2 runs
 fixed-point  weights      Verilog out   multi-seed    LUT/FF counts    + CSV
```

| Step | Question it answers | Backend | Label shown |
|---|---|---|---|
| 1 Explore | How does quantisation (shift-decay, overflow-as-spike) change the neuron? | `/api/simulate/compare` | golden-model |
| 2 Learn | Does STDP move weights toward correlated inputs? | `/api/crossbar/stdp`, `/api/stdp/lut` | golden-model |
| 3 Generate | What Verilog does this parameter set produce? | `/api/hdl/generate` | golden-model (template output) |
| 4 Verify | Does the RTL match the Python model, across seeds? | `/api/verify` | RTL simulated (tool, version) |
| 5 Synthesise | What does it cost in LUTs/FFs on a given target? | `/api/synth` | synthesised (tool, version, target) |
| 6 Compare | What changed between two runs? | `/api/runs`, `/api/runs/{id}` | as stored |

Rules that apply everywhere:
- Never show an unlabelled number. Labels: `golden-model`, `RTL simulated`, `synthesised`, `heuristic`.
- A failure is shown, not hidden: a synthesis timeout or a missing tool is a result with an explanation.
- Parameters are validated inline before any request (shift_n must be less than width).
- Every run is saved with its full per-step trace, so step 6 never re-simulates.

## 2. Screens

**Flow (home).** The six steps as a pipeline. Each card shows live state (last verification result, number of saved runs, tool availability) and a button that opens that screen. It is the first screen so a new user sees the whole path before any controls.

**Neuron Lab.** Left: WIDTH, IN_WIDTH, SHIFT_N, input pattern, amplitude, steps, Run, Export CSV. Right: fixed vs float membrane overlay, difference plot, input and spike raster, headroom panel (ACC_WIDTH, peak v, spike counts).

**Crossbar & STDP Lab.** Left: inputs, neurons, spike probability, steps, seed. Right: post-synaptic raster, weight heatmap with time slider, STDP lookup-table plot.

**Hardware View.** Generated Verilog with copy/download; "Run verification" runs golden vs RTL for 5 seeds and tabulates every testbench run.

**Resource Report.** Pick design (lif_neuron, crossbar_core, stdp_update) and target (generic, iCE40, ECP5). Shows LUTs, flip-flops, total cells, cells by type, and the tool/version/target label. Shows the old heuristic estimate beside it, clearly marked, so the gap is visible. A timeout is explained.

**Run History & Compare.** Table of saved runs (kind, time, params, summary). Tick two runs of the same kind to overlay: membrane traces for single-neuron runs, mean |weight| per neuron over time for STDP runs. Export CSV.

**Verification Dashboard.** Tool availability, the honest component table (level per component, with evidence), and the last verification result seen by the server, with a link to CI.

**Device Lab (v0.6, quantum section v0.7).** Left: doping, oxide thickness, gate, Solve, Solve quantum, profile slider. Right: Vt (numeric and analytic), potential profile, quasi-static C-V, closed-form checks. After Solve quantum: delta-Vt, electron density near the interface (classical vs quantum), C-V overlay, subband table, 12 checks. Label: device-model.

**Network (AER) (v0.9).** Cores in a chain, neurons per core, external spike probability, multicast fan-out, steps. Shows spikes per core, packets and lost events per router, and the first packets. Label: golden-model; the router itself is RTL-simulated standalone.

**Resource Report additions (v0.9).** Size (4, 8, 16), STDP lanes (1, 2, 4) and the `aer_router` design.

**Variability (v0.6).** Takes the Device Lab stack, W and L, and slope factor; gives analytic sigma_Vt, the stated link to weight spread, and a Monte Carlo of the crossbar's drift. Label: device-model, assumption-based.

## 3. Shared state and navigation

- App-level state: `hw = {width, shift_n, in_width}`, `dev = {na_exp, tox_nm, gate}` (shared by Device Lab and Variability), current tab, backend status.
- Tabs are ordered as the flow. The Flow screen links to them.
- The status bar under the header always shows backend connectivity.

## 4. Out of scope for this version

Power estimate, mesh and multi-hop AER topologies, the router inside the crossbar RTL and the correlated-input generator have all since been built (MK2, v0.10, MK8 — see docs/INPUTS.md). Still out of scope: ECP5 or ASIC timing, OpenLane.

## Look and layout

The GUI is a left rail plus the work area. The rail groups the screens bottom-up (Device, Circuit, System) with Start and Records at either end. Colour is quiet and meaningful: petrol is the one accent, red means a spike or a failure, and the evidence chips use line style (solid = a tool ran it, dashed = a model or estimate). Tokens live in `frontend_react/src/styles.css`; `tests/test_gui_theme.py` checks their contrast and that the retired dark/neon palette is gone. Fonts are IBM Plex (Sans and Mono), self-hosted.

