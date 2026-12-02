import React, { useEffect, useState, useCallback } from "react";
import { synthDesigns, synth, generateHdl } from "../api/client.js";
import VerifyChip from "./VerifyChip.jsx";

// MK2: the three v0.10 designs the backend could always synthesise but the GUI never offered.
const DEFAULTS = {
  lif_neuron: (hw) => ({ WIDTH: hw.width, SHIFT_N: hw.shift_n, IN_WIDTH: hw.in_width }),
  crossbar_core: (hw, o) => ({ N_INPUTS: o.size, N_NEURONS: o.size, WIDTH: hw.width, SHIFT_N: hw.shift_n, LANES: o.lanes }),
  stdp_update: (hw, o) => ({ N_INPUTS: o.size, N_NEURONS: o.size, LANES: o.lanes }),
  aer_router: (hw, o) => ({ N_SRC: o.size, N_DST: o.size }),
  snn_tile: (hw, o) => ({ N_INPUTS: o.size, N_NEURONS: o.size, WIDTH: hw.width, SHIFT_N: hw.shift_n, LANES: o.lanes }),
  noc_router: (hw, o) => ({ XPOS: 0, YPOS: 0, DEPTH: o.depth }),
  noc_mesh: (hw, o) => ({ ROWS: o.size, COLS: o.size, DEPTH: o.depth }),
  serial_link: (hw, o) => ({ DATA_W: 16, DEPTH: o.depth, HALF: 1 }),      // MK3
  noc_router_serial: (hw, o) => ({ XPOS: 0, YPOS: 0, DEPTH: o.depth, HALF: 1 }),   // MK7: the placeable router
};
// sizes offered per design (2x2 mesh synthesises in ~20 s, 4x4 in ~110 s; both fit the server limit)
const SIZES = { lif_neuron: [], aer_router: [4, 8, 16], crossbar_core: [4, 8, 16], stdp_update: [4, 8, 16],
                snn_tile: [4, 8], noc_router: [], noc_mesh: [2, 4], serial_link: [], noc_router_serial: [] };
const LANED = new Set(["crossbar_core", "stdp_update", "snn_tile"]);
const SIZED_LABEL = { aer_router: "Sources and destinations", noc_mesh: "Rows and columns" };
const TARGET_NAMES = { generic: "generic gates", ice40: "Lattice iCE40", ecp5: "Lattice ECP5" };

export default function ResourceReport({ checkBackend, setStatus, hw }) {
  const [meta, setMeta] = useState(null);
  const [design, setDesign] = useState("lif_neuron");
  const [target, setTarget] = useState("ice40");
  const [res, setRes] = useState(null);
  const [heur, setHeur] = useState(null);
  const [busy, setBusy] = useState(false);
  const [doPnr, setDoPnr] = useState(false);
  const [freq, setFreq] = useState(50);
  const [size, setSize] = useState(4);
  const [lanes, setLanes] = useState(1);
  const [depth, setDepth] = useState(4);
  const error = hw.shift_n >= hw.width ? "shift_n must be less than width (change it in Neuron Lab)" : null;

  useEffect(() => { synthDesigns().then(setMeta).catch(() => {}); }, []);
  const sizes = SIZES[design] || [];
  const params = DEFAULTS[design](hw, { size, lanes, depth });

  const run = useCallback(async () => {
    if (error || !(await checkBackend())) return;
    setBusy(true); setRes(null);
    try {
      setRes(await synth({ design, target, params, pnr: doPnr, freq_mhz: freq }));
      if (design === "lif_neuron") {
        const h = await generateHdl({ ...hw, n_neurons: 1 });
        setHeur(h.hardware_estimate);
      } else setHeur(null);
    } catch (e) { setStatus({ message: String(e.message || e), error: true }); }
    finally { setBusy(false); }
  }, [design, target, params, hw, error, doPnr, freq, checkBackend, setStatus]);

  const cells = res && res.cells_by_type ? Object.entries(res.cells_by_type).sort((a, b) => b[1] - a[1]) : [];
  return (
    <main>
      <div className="panel">
        <div className="card">
          <h2>Resource Report</h2>
          <label>Design</label>
          <select aria-label="design" value={design} onChange={(e) => { setDesign(e.target.value); setRes(null); }}>
            {Object.keys(DEFAULTS).map((d) => <option key={d}>{d}</option>)}
          </select>
          <label>Target</label>
          <select aria-label="target" value={target} onChange={(e) => { setTarget(e.target.value); setRes(null); }}>
            {Object.keys(TARGET_NAMES).map((t) => <option key={t} value={t}>{TARGET_NAMES[t]}</option>)}
          </select>
          {sizes.length > 0 && (<>
            <label>{SIZED_LABEL[design] || "Inputs and neurons"}</label>
            <select aria-label="size" value={size} onChange={(e) => { setSize(Number(e.target.value)); setRes(null); }}>
              {sizes.map((s) => <option key={s} value={s}>{s}{design === "aer_router" ? "" : ` x ${s}`}</option>)}
            </select></>)}
          {LANED.has(design) && (<>
            <label>STDP lanes (parallel scanners)</label>
            <select aria-label="lanes" value={lanes} onChange={(e) => { setLanes(Number(e.target.value)); setRes(null); }}>
              {[1, 2, 4].map((l) => <option key={l} value={l}>{l}</option>)}
            </select></>)}
          {(design === "noc_router" || design === "noc_mesh" || design === "serial_link"
            || design === "noc_router_serial") && (<>
            <label>FIFO depth</label>
            <select aria-label="depth" value={depth} onChange={(e) => { setDepth(Number(e.target.value)); setRes(null); }}>
              {[2, 3, 4, 8].map((d) => <option key={d} value={d}>{d}</option>)}
            </select></>)}
          <label><input type="checkbox" data-testid="pnr-toggle" checked={doPnr} disabled={target !== "ice40"}
                         onChange={(e) => setDoPnr(e.target.checked)} /> Also place-and-route (iCE40 only, slower)</label>
          {doPnr && target === "ice40" && (<><label>Target clock: <span className="val">{freq} MHz</span></label>
            <input aria-label="freq" type="range" min={10} max={200} step={5} value={freq} onChange={(e) => setFreq(Number(e.target.value))} /></>)}
          <div className="status" data-testid="synth-params">Parameters: {Object.entries(params).map(([k, v]) => `${k}=${v}`).join(", ")}</div>
          <div className="inline-error" role="alert">{error || ""}</div>
          <button onClick={run} disabled={busy || !!error} data-testid="run-synth">{busy ? "Synthesising..." : "Synthesise"}</button>
          {meta && !meta.tool.available && <div className="status err">yosys is not installed on this server.</div>}
        </div>
      </div>
      <div className="content">
        <div className="card">
          <h2>Synthesis result {res && res.status === "ok" && <VerifyChip kind="synthesised" detail={res.label} />}</h2>
          {!res && <div className="status">Pick a design and target, then Synthesise.</div>}
          {res && res.status === "ok" && (
            <>
              <div className="metrics" data-testid="synth-metrics">
                <Metric n={res.luts ?? "n/a"} l={res.luts == null ? "LUTs (generic target has none)" : "LUTs"} />
                <Metric n={res.flip_flops} l="Flip-flops" />
                <Metric n={res.total_cells} l="Total cells" />
                <Metric n={res.design} l="Design" />
              </div>
              <div className="status">{res.note}</div>
              <table className="vtable"><thead><tr><th>cell type</th><th>count</th></tr></thead>
                <tbody>{cells.map(([k, n]) => <tr key={k}><td>{k}</td><td>{n}</td></tr>)}</tbody></table>
            </>
          )}
          {res && res.status === "timeout" && <div className="status err" data-testid="synth-timeout">Timed out: {res.message}</div>}
          {res && res.status === "error" && <div className="status err">Synthesis error: {res.message}</div>}
          {res && res.status === "unavailable" && <div className="status err">{res.message}</div>}
        </div>
        {res && res.pnr && (
          <div className="card" data-testid="pnr-card">
            <h2>Place and route {res.pnr.status === "ok" && <VerifyChip kind="place-and-route" detail={res.pnr.label} />}</h2>
            {res.pnr.status === "ok" ? (
              <>
                <div className="metrics" data-testid="pnr-metrics">
                  <Metric n={`${res.pnr.fmax_mhz.toFixed(1)} MHz`} l="Fmax (post-route)" />
                  <Metric n={res.pnr.meets_target ? "meets" : "misses"} l={`target ${res.pnr.freq_target_mhz} MHz`} />
                  <Metric n={`${res.pnr.logic_cells} / ${res.pnr.device_logic_cells}`} l="logic cells" />
                  <Metric n={res.pnr.device} l="device" />
                </div>
                <div className="status">{res.pnr.note}</div>
              </>
            ) : <div className="status err">{res.pnr.status}: {res.pnr.message}</div>}
          </div>
        )}
        {heur && (
          <div className="card">
            <h2>Old heuristic estimate, for comparison <VerifyChip kind="heuristic" /></h2>
            <div className="metrics">
              <Metric n={heur.estimated_flip_flops} l="Flip-flops" />
              <Metric n={heur.estimated_luts} l="LUTs" />
              <Metric n={heur.estimated_bram_kb} l="BRAM (kb)" />
              <Metric n={heur.estimated_power_uw} l="Power (uW)" />
            </div>
            <div className="status">Formula only. Compare with the synthesis result above; the synthesis numbers are the ones to trust.</div>
          </div>
        )}
      </div>
    </main>
  );
}

function Metric({ n, l }) {
  return <div className="metric"><div className="n">{n}</div><div className="l">{l}</div></div>;
}
