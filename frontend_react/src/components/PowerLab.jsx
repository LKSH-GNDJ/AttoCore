import React, { useState, useCallback } from "react";
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";
import { powerEstimate } from "../api/client.js";
import VerifyChip from "./VerifyChip.jsx";

const tip = { background: "#ffffff", border: "1px solid #c6cdc8", color: "#1c2528" };
const ax = { fill: "#566368", fontSize: 11 };

// MK2 screen: /api/power had no UI. Every number here is a heuristic and says so, twice:
// once on the chip and once in the note under it.
export default function PowerLab({ checkBackend, setStatus }) {
  const [f, setF] = useState({
    kind: "stdp", n: 4, lanes: 1, rows: 2, cols: 2, depth: 4,
    steps: 200, p_spike: 0.25, c_bit_ff: 5, vdd: 1.0, f_mhz: 40, sweep: false,
  });
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: k === "kind" ? e.target.value : Number(e.target.value) }));

  const run = useCallback(async () => {
    if (!(await checkBackend())) return;
    setBusy(true); setRes(null);
    try {
      const d = await powerEstimate({ ...f, seed: 81 });
      setRes(d);
      // MK32: when the EDA tool is not on the server's PATH the payload carries no energy field, and this line
      // printed "undefined pJ/cycle-equivalent" - the default state for anyone who has not installed iverilog.
      // Say what happened instead of printing undefined.
      if (d.point && d.point.available === false) {
        setStatus({ message: `Power: ${d.point.message || "the tool needed for this estimate is not installed"}`, error: true });
      } else {
        setStatus({ message: `Backend: connected -- power estimate: ${Number(d.point?.energy_pj ?? d.energy_pj ?? 0).toFixed(2)} pJ/cycle-equivalent`, error: false });
      }
    } catch (e) { setStatus({ message: String(e.message || e), error: true }); }
    finally { setBusy(false); }
  }, [f, checkBackend, setStatus]);

  const pt = res?.point;
  const groups = pt?.groups ? Object.entries(pt.groups) : [];
  const sweepRows = res?.sweep?.rows || [];          // rate_sweep returns {status, rows: [...]}
  const sweep = sweepRows.map((s) => ({
    p: Number((s.p_spike ?? 0).toFixed(2)),
    e: s.energy_pj,
    t: s.transitions,
  }));

  return (
    <main>
      <div className="panel">
        <div className="card">
          <h2>Power: switching activity from an RTL run</h2>
          <label>Design</label>
          <select aria-label="kind" value={f.kind} onChange={set("kind")}>
            <option value="stdp">crossbar + STDP engine</option>
            <option value="mesh">STDP tiles + NoC mesh</option>
          </select>
          {f.kind === "stdp" ? (
            <>
              <label>Inputs and neurons: <span className="val">{f.n} x {f.n}</span></label>
              <input aria-label="n" type="range" min={2} max={8} value={f.n} onChange={set("n")} />
              <label>STDP lanes: <span className="val">{f.lanes}</span></label>
              <input aria-label="lanes" type="range" min={1} max={4} value={f.lanes} onChange={set("lanes")} />
            </>
          ) : (
            <>
              <label>Tiles per side: <span className="val">{f.rows} x {f.cols}</span></label>
              <input aria-label="rows" type="range" min={1} max={3} value={f.rows} onChange={set("rows")} />
              <input aria-label="cols" type="range" min={1} max={3} value={f.cols} onChange={set("cols")} />
              <label>Neurons per tile: <span className="val">{f.n}</span></label>
              <input aria-label="n" type="range" min={2} max={6} value={f.n} onChange={set("n")} />
              <label>FIFO depth: <span className="val">{f.depth}</span></label>
              <input aria-label="depth" type="range" min={2} max={8} value={f.depth} onChange={set("depth")} />
            </>
          )}
          <label>Spike probability: <span className="val">{f.p_spike}</span></label>
          <input aria-label="pspike" type="range" min={0} max={1} step={0.05} value={f.p_spike} onChange={set("p_spike")} />
          <label>Assumed capacitance per net bit: <span className="val">{f.c_bit_ff} fF</span></label>
          <input aria-label="cbit" type="range" min={1} max={20} step={1} value={f.c_bit_ff} onChange={set("c_bit_ff")} />
          <label>Supply VDD: <span className="val">{f.vdd} V</span></label>
          <input aria-label="vdd" type="range" min={0.5} max={1.8} step={0.1} value={f.vdd} onChange={set("vdd")} />
          <label>Clock: <span className="val">{f.f_mhz} MHz</span></label>
          <input aria-label="fmhz" type="range" min={10} max={200} step={10} value={f.f_mhz} onChange={set("f_mhz")} />
          <label><input type="checkbox" data-testid="power-sweep" checked={f.sweep}
                        onChange={(e) => setF((x) => ({ ...x, sweep: e.target.checked }))} /> also sweep the spike rate</label>
          <button onClick={run} disabled={busy} data-testid="run-power">{busy ? "Simulating..." : "Estimate power"}</button>
          <div className="status">Transitions counted from a VCD written by a real Icarus Verilog run, times an assumed capacitance. No leakage, no clock tree, no I/O. Compare designs, not watts.</div>
        </div>
      </div>
      <div className="content">
        <div className="card">
          <h2>Estimate <VerifyChip kind="heuristic" detail="assumed C, VDD and clock" /></h2>
          {!res && <div className="status">Press Estimate power.</div>}
          {pt && pt.status !== "ok" && <div className="status err">{pt.status}: {pt.message}</div>}
          {pt && pt.status === "ok" && (
            <>
              <div className="metrics" data-testid="power-metrics">
                <Metric n={pt.transitions} l="net-bit transitions" />
                <Metric n={`${pt.energy_pj?.toFixed(2)} pJ`} l="dynamic energy" />
                <Metric n={`${pt.avg_power_uw?.toFixed(2)} uW`} l="dynamic power" />
                <Metric n={pt.post_spikes} l="post spikes in the run" />
                {pt.breakdown && <Metric n={`${pt.breakdown.total_uw?.toFixed(1)} uW`} l="whole budget (est.)" />}
              </div>
              <div className="status">{pt.message} Assumed: C = {pt.inputs?.c_bit_ff} fF per net bit, VDD = {pt.inputs?.vdd} V, {pt.inputs?.f_mhz} MHz.</div>
            </>
          )}
        </div>

        {groups.length > 0 && (
          <div className="card">
            <h2>Where the switching happens</h2>
            <table className="vtable" data-testid="power-groups">
              <thead><tr><th>block</th><th>transitions</th><th>energy (pJ)</th><th>share</th></tr></thead>
              <tbody>{groups.map(([k, v]) => (
                <tr key={k}><td>{k}</td><td>{v.transitions}</td><td>{v.energy_pj?.toFixed(3)}</td>
                  <td>{(100 * v.transitions / Math.max(1, pt.transitions)).toFixed(1)}%</td></tr>))}</tbody>
            </table>
            <div className="status">Groups come from the VCD scope hierarchy, so a block that is idle shows near zero: that is the useful signal here.</div>
          </div>
        )}

        {sweep.length > 0 && (
          <div className="card">
            <h2>Energy against spike rate <VerifyChip kind="heuristic" /></h2>
            <ResponsiveContainer width="100%" height={200}>
              <LineChart data={sweep}>
                <CartesianGrid strokeDasharray="3 3" stroke="#d5dad7" />
                <XAxis dataKey="p" tick={ax} label={{ value: "spike probability", fill: "#566368", fontSize: 11, position: "insideBottom", offset: -2 }} />
                <YAxis tick={ax} />
                <Tooltip contentStyle={tip} />
                <Line dataKey="e" stroke="#2b5f8e" dot={false} strokeWidth={2} isAnimationActive={false} name="energy (pJ)" />
              </LineChart>
            </ResponsiveContainer>
            <div className="status">Idle reads exactly zero because the clock and leakage are not modelled. The v0.10 notes record that energy was not monotonic in spike rate; read the shape, not the slope.</div>
          </div>
        )}
      </div>
    </main>
  );
}

function Breakdown({ b }) {
  if (!b) return null;
  const rows = Object.keys(b.terms_uw);
  return (
    <div style={{ marginTop: 12 }}>
      <h3>Where the power goes</h3>
      <div className="status">
        Only <b>switching</b> is measured, from the VCD. The other four are a stated constant times a count
        (see the constants beside each row) — relative comparisons are meaningful, absolute values are not.
      </div>
      <table>
        <thead><tr><th>term</th><th>uW</th><th>share</th><th>pJ/cycle</th></tr></thead>
        <tbody>
          {rows.map((k) => (
            <tr key={k}>
              <td>{k}</td>
              <td>{b.terms_uw[k].toFixed(3)}</td>
              <td>{(b.share[k] * 100).toFixed(1)}%</td>
              <td>{b.terms_pj[k].toFixed(2)}</td>
            </tr>
          ))}
          <tr><td><b>total</b></td><td><b>{b.total_uw.toFixed(3)}</b></td><td>100%</td><td><b>{b.total_pj.toFixed(2)}</b></td></tr>
        </tbody>
      </table>
      <div className="status">
        counts: {b.constants.n_ff} flip-flops, {b.constants.n_io} pads, {b.constants.mem_bits} array bits,
        {" "}{b.constants.n_cells} logic cells; clock {b.constants.f_mhz} MHz
      </div>
    </div>
  );
}

function Metric({ n, l }) { return <div className="metric"><div className="n" style={{ fontSize: 15 }}>{n}</div><div className="l">{l}</div></div>; }
