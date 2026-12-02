import React, { useState, useCallback } from "react";
import { generateHdl, verify } from "../api/client.js";
import VerifyChip from "./VerifyChip.jsx";
import { download } from "./NeuronLab.jsx";

export default function HardwareView({ checkBackend, setStatus, hw, setHw }) {
  const [n_neurons, setN] = useState(16);
  const p = { ...hw, n_neurons };
  const [hdl, setHdl] = useState({ verilog: "", estimate: null });
  const [ver, setVer] = useState(null);
  const [busy, setBusy] = useState(false);
  const error = p.shift_n >= p.width ? "shift_n must be less than width" : null;
  const set = (k) => (e) => (k === "n_neurons" ? setN(Number(e.target.value)) : setHw((q) => ({ ...q, [k]: Number(e.target.value) })));

  const gen = useCallback(async () => {
    if (error || !(await checkBackend())) return;
    try { const d = await generateHdl(p); setHdl({ verilog: d.verilog, estimate: d.hardware_estimate }); }
    catch (e) { setStatus({ message: String(e.message || e), error: true }); }
  }, [p, error, checkBackend, setStatus]);

  const runVerify = useCallback(async () => {
    if (!(await checkBackend())) return;
    setBusy(true); setVer(null);
    try { setVer(await verify([11, 12, 13, 14, 15])); }
    catch (e) { setStatus({ message: String(e.message || e), error: true }); }
    finally { setBusy(false); }
  }, [checkBackend, setStatus]);

  const est = hdl.estimate;
  return (
    <main>
      <div className="panel">
        <div className="card">
          <h2>Hardware View</h2>
          <label>WIDTH: <span className="val">{p.width}</span></label>
          <input aria-label="hw-width" type="range" min={4} max={16} value={p.width} onChange={set("width")} />
          <label>SHIFT_N: <span className="val">{p.shift_n}</span></label>
          <input aria-label="hw-shift" type="range" min={1} max={15} value={p.shift_n} onChange={set("shift_n")} />
          <label>IN_WIDTH: <span className="val">{p.in_width}</span></label>
          <input aria-label="hw-inwidth" type="range" min={4} max={16} value={p.in_width} onChange={set("in_width")} />
          <label>Neurons (heuristic only): <span className="val">{p.n_neurons}</span></label>
          <input aria-label="hw-neurons" type="range" min={1} max={256} value={p.n_neurons} onChange={set("n_neurons")} />
          <div className="inline-error" role="alert">{error || ""}</div>
          <button onClick={gen} disabled={!!error}>Generate Verilog</button>
          <button className="secondary" disabled={!hdl.verilog} onClick={() => navigator.clipboard?.writeText(hdl.verilog)}>Copy</button>
          <button className="secondary" disabled={!hdl.verilog} onClick={() => download("lif_neuron.v", hdl.verilog)}>Download .v</button>
        </div>
      </div>
      <div className="content">
        <div className="card">
          <h2>Golden model vs RTL simulation {ver ? <VerifyChip kind={ver.status === "pass" ? "rtl-simulated" : "golden-model"} detail={ver.tool ? `${ver.tool} ${ver.version}` : ""} /> : null}</h2>
          <div className="status">Regenerates golden vectors for 5 seeds, runs the 3 Verilog testbenches in Icarus Verilog, and diffs spike rasters and final weights.</div>
          <button onClick={runVerify} disabled={busy} data-testid="run-verify">{busy ? "Running..." : "Run verification"}</button>
          {ver && (
            <>
              <div className={`status ${ver.status === "pass" ? "ok" : "err"}`} data-testid="verify-summary">{ver.status.toUpperCase()}: {ver.message}</div>
              <table className="vtable"><thead><tr><th>seed</th><th>testbench</th><th>scope</th><th>result</th></tr></thead>
                <tbody>{ver.results.map((r, i) => (
                  <tr key={i}><td>{r.seed}</td><td>{r.testbench}</td><td>{r.scope}</td><td className={r.passed ? "ok" : "err"}>{r.passed ? "PASS" : r.detail}</td></tr>
                ))}</tbody></table>
            </>
          )}
        </div>
        <div className="card">
          <h2>Resource / power estimate <VerifyChip kind="heuristic" /></h2>
          <div className="metrics">
            <Metric n={est ? est.estimated_flip_flops : "--"} l="Flip-flops" />
            <Metric n={est ? est.estimated_luts : "--"} l="LUTs" />
            <Metric n={est ? est.estimated_bram_kb : "--"} l="BRAM (kb)" />
            <Metric n={est ? est.estimated_power_uw : "--"} l="Power (uW)" />
          </div>
          <div className="status">Rule-of-thumb formula, not a synthesis result. A yosys-based report is planned.</div>
        </div>
        <div className="card">
          <h2>Generated Verilog (lif_neuron.v) <VerifyChip kind="golden-model" detail="template output" /></h2>
          <pre data-testid="verilog">{hdl.verilog || '// click "Generate Verilog"'}</pre>
        </div>
      </div>
    </main>
  );
}

function Metric({ n, l }) {
  return <div className="metric"><div className="n">{n}</div><div className="l">{l}</div></div>;
}
