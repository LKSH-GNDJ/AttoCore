import React, { useEffect, useState, useCallback } from "react";
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Legend } from "recharts";
import { listRuns, getRun } from "../api/client.js";
import VerifyChip from "./VerifyChip.jsx";
import { toCsv, download } from "./NeuronLab.jsx";

const tip = { background: "#ffffff", border: "1px solid #c6cdc8", color: "#1c2528" };
const KIND = { single_neuron: "Neuron Lab", crossbar: "Crossbar", crossbar_stdp: "Crossbar + STDP" };

// Turn a stored trace into [{x, y}] for the overlay.
function series(run) {
  const t = run.trace;
  if (!t) return null;
  if (run.kind === "single_neuron") return { label: "membrane v (fixed)", pts: t.v_fixed.map((y, x) => ({ x, y })) };
  if (run.kind === "crossbar_stdp") {
    const every = Math.max(1, Math.floor(run.params.steps / t.weight_history.length));
    return { label: "mean |weight| (all synapses)", pts: t.weight_history.map((W, i) => ({
      x: i * every, y: W.flat().reduce((a, w) => a + Math.abs(w), 0) / W.flat().length })) };
  }
  return null;
}

export default function RunHistory() {
  const [runs, setRuns] = useState(null);
  const [sel, setSel] = useState([]);
  const [loaded, setLoaded] = useState([]);
  const [err, setErr] = useState("");

  const refresh = useCallback(() => listRuns().then(setRuns).catch((e) => setErr(String(e.message || e))), []);
  useEffect(() => { refresh(); }, [refresh]);

  const toggle = (id) => setSel((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id].slice(-2)));
  useEffect(() => {
    Promise.all(sel.map(getRun)).then(setLoaded).catch((e) => setErr(String(e.message || e)));
  }, [sel]);

  const kinds = new Set(loaded.map((r) => r.kind));
  const compat = loaded.length === 2 && kinds.size === 1 && series(loaded[0]);
  let data = [];
  if (compat) {
    const [a, b] = loaded.map(series);
    const n = Math.max(a.pts.length, b.pts.length);
    data = Array.from({ length: n }, (_, i) => ({ x: a.pts[i]?.x ?? b.pts[i]?.x ?? i, [`run ${loaded[0].id}`]: a.pts[i]?.y, [`run ${loaded[1].id}`]: b.pts[i]?.y }));
  }
  const when = (t) => new Date(t * 1000).toLocaleString();

  return (
    <main>
      <div className="panel">
        <div className="card">
          <h2>Run History</h2>
          <div className="status">Every simulation is saved with its full trace. Tick two runs of the same kind to overlay them.</div>
          <button className="secondary" onClick={refresh}>Refresh</button>
          <button className="secondary" disabled={!compat} onClick={() => download("compare.csv", toCsv(data))}>Export overlay CSV</button>
        </div>
      </div>
      <div className="content">
        <div className="card">
          <h2>Overlay {compat && <VerifyChip kind="golden-model" detail="stored traces" />}</h2>
          {sel.length < 2 && <div className="status" data-testid="compare-hint">Select two runs below.</div>}
          {loaded.length === 2 && !compat && <div className="status err" data-testid="compare-error">These two runs are different kinds (or have no stored trace), so they cannot be overlaid.</div>}
          {compat && (
            <ResponsiveContainer width="100%" height={240}>
              <LineChart data={data} data-testid="overlay">
                <CartesianGrid strokeDasharray="3 3" stroke="#d5dad7" />
                <XAxis dataKey="x" tick={{ fill: "#566368", fontSize: 11 }} /><YAxis tick={{ fill: "#566368", fontSize: 11 }} />
                <Tooltip contentStyle={tip} /><Legend />
                <Line dataKey={`run ${loaded[0].id}`} stroke="#2b5f8e" dot={false} isAnimationActive={false} />
                <Line dataKey={`run ${loaded[1].id}`} stroke="#7d5510" dot={false} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          )}
          {compat && <div className="status">Y axis: {series(loaded[0]).label}</div>}
        </div>
        <div className="card">
          <h2>Saved runs</h2>
          {err && <div className="status err">{err}</div>}
          {runs && runs.length === 0 && <div className="status" data-testid="no-runs">No runs yet. Run something in Neuron Lab or Crossbar Lab.</div>}
          {runs && runs.length > 0 && (
            <table className="vtable" data-testid="runs-table"><thead><tr><th></th><th>id</th><th>kind</th><th>when</th><th>params</th><th>summary</th></tr></thead>
              <tbody>{runs.map((r) => (
                <tr key={r.id}>
                  <td><input type="checkbox" aria-label={`select run ${r.id}`} checked={sel.includes(r.id)} onChange={() => toggle(r.id)} /></td>
                  <td>{r.id}</td><td>{KIND[r.kind] || r.kind}</td><td>{when(r.created_at)}</td>
                  <td>{Object.entries(r.params).map(([k, v]) => `${k}=${v}`).join(" ")}</td>
                  <td>{Object.entries(r.summary).map(([k, v]) => `${k}=${v}`).join(" ")}</td>
                </tr>))}</tbody></table>
          )}
        </div>
      </div>
    </main>
  );
}
