import React, { useState, useCallback, useEffect } from "react";
import {
  ScatterChart, Scatter, BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Legend,
} from "recharts";
import { crossbarStdp, stdpLut, inputsCorrelated } from "../api/client.js";
import VerifyChip from "./VerifyChip.jsx";

const tip = { background: "#ffffff", border: "1px solid #c6cdc8", color: "#1c2528" };

// diverging colour for weights -7..7: red (negative) -> pale -> blue (positive); text flips to white on the dark ends
const cellInk = (w) => (Math.abs(w) / 7 > 0.55 ? "#ffffff" : "#1c2528");
function weightColor(w) {
  const a = Math.min(1, Math.abs(w) / 7);
  return w >= 0 ? `rgba(43,95,142,${0.10 + 0.90 * a})` : `rgba(176,51,46,${0.10 + 0.90 * a})`;
}

export default function CrossbarLab({ checkBackend, setStatus, hw }) {
  const [p, setP] = useState({ n_inputs: 8, n_neurons: 4, steps: 200, p_spike: 0.15, rho: 0.0, seed: 0 });
  const [res, setRes] = useState(null);
  const [frame, setFrame] = useState(0);
  const [lut, setLut] = useState(null);
  const set = (k) => (e) => setP((q) => ({ ...q, [k]: Number(e.target.value) }));

  useEffect(() => { stdpLut().then(setLut).catch(() => {}); }, []);

  const run = useCallback(async () => {
    if (hw.shift_n >= hw.width || !(await checkBackend())) return;
    try {
      const d = await crossbarStdp({ ...p, width: hw.width, shift_n: hw.shift_n, record_every: Math.max(1, Math.floor(p.steps / 40)) });
      setRes(d); setFrame(d.weight_history.length - 1);
      setStatus({ message: `Backend: connected -- crossbar: ${d.total_spikes} post-spikes over ${p.steps} cycles`, error: false });
    } catch (e) {
      setStatus({ message: String(e.message || e), error: true });
    }
  }, [p, hw, checkBackend, setStatus]);

  const raster = [];
  if (res) res.spike_history.forEach((row, t) => row.forEach((s, n) => { if (s) raster.push({ t, n }); }));
  const W = res ? res.weight_history[frame] : null;
  const delta = res ? res.final_weights.map((row, i) => row.map((w, j) => w - res.weight_history[0][i][j])) : null;
  const changed = delta ? delta.flat().filter((d) => d !== 0).length : 0;

  return (
    <main>
      <div className="panel">
        <div className="card">
          <h2>Crossbar &amp; STDP Lab</h2>
          <label>Inputs: <span className="val">{p.n_inputs}</span></label>
          <input aria-label="inputs" type="range" min={2} max={16} value={p.n_inputs} onChange={set("n_inputs")} />
          <label>Neurons: <span className="val">{p.n_neurons}</span></label>
          <input aria-label="neurons" type="range" min={2} max={16} value={p.n_neurons} onChange={set("n_neurons")} />
          <label>Input spike probability / cycle: <span className="val">{p.p_spike}</span></label>
          <input aria-label="rate" type="range" min={0.02} max={0.5} step={0.01} value={p.p_spike} onChange={set("p_spike")} />
          <label>Input correlation rho: <span className="val">{p.rho.toFixed(2)}</span></label>
          <input aria-label="rho" type="range" min={0} max={1} step={0.05} value={p.rho} onChange={set("rho")} />
          <div className="status">rho is the exact pairwise correlation of the input channels (MK8): with probability rho every channel takes the same draw, otherwise they draw independently, so the marginal rate is unchanged. Correlation moves the output's <em>variance</em>, not its mean.</div>
          <label>Steps: <span className="val">{p.steps}</span></label>
          <input aria-label="steps" type="range" min={20} max={500} value={p.steps} onChange={set("steps")} />
          <label>Seed: <span className="val">{p.seed}</span></label>
          <input aria-label="seed" type="range" min={0} max={50} value={p.seed} onChange={set("seed")} />
          <div className="status">Neuron parameters (from Neuron Lab): WIDTH={hw.width}, SHIFT_N={hw.shift_n}</div>
          <div className="inline-error" role="alert">{hw.shift_n >= hw.width ? "shift_n must be less than width (change it in Neuron Lab)" : ""}</div>
          <button onClick={run} disabled={hw.shift_n >= hw.width}>Run crossbar + STDP</button>
          <div className="status">Input generator is exchangeable Bernoulli: rho = 0 gives independent channels, rho = 1 makes them identical.</div>
        </div>
      </div>
      <div className="content">
        <div className="card">
          <h2>Post-synaptic spike raster <VerifyChip kind="golden-model" detail="immediate-update STDP" /></h2>
          <ResponsiveContainer width="100%" height={180}>
            <ScatterChart>
              <CartesianGrid strokeDasharray="3 3" stroke="#d5dad7" />
              <XAxis dataKey="t" name="cycle" type="number" tick={{ fill: "#566368", fontSize: 11 }} />
              <YAxis dataKey="n" name="neuron" type="number" allowDecimals={false} tick={{ fill: "#566368", fontSize: 11 }} />
              <Tooltip contentStyle={tip} />
              <Scatter data={raster} fill="#6e5494" isAnimationActive={false} />
            </ScatterChart>
          </ResponsiveContainer>
        </div>
        <div className="card">
          <h2>Weight matrix (rows = neurons, cols = inputs) <VerifyChip kind="golden-model" /></h2>
          {W ? (
            <>
              <div className="heatmap" data-testid="heatmap" style={{ gridTemplateColumns: `repeat(${W[0].length}, 36px)` }}>
                {W.flatMap((row, i) => row.map((w, j) => (
                  <div key={`${i}-${j}`} className="cell" style={{ background: weightColor(w), color: cellInk(w) }} title={`neuron ${i}, input ${j}: ${w}`}>{w}</div>
                )))}
              </div>
              <label>Snapshot {frame + 1} / {res.weight_history.length}</label>
              <input aria-label="time" type="range" min={0} max={res.weight_history.length - 1} value={frame} onChange={(e) => setFrame(Number(e.target.value))} />
              <div className="status" data-testid="weights-changed">{changed} of {delta.flat().length} weights changed from the initial matrix.</div>
            </>
          ) : <div className="status">Run a simulation to see weights.</div>}
        </div>
        <div className="card">
          <h2>STDP lookup table (bucketed |dt|, cycles) <VerifyChip kind="golden-model" /></h2>
          {lut ? (
            <ResponsiveContainer width="100%" height={150}>
              <BarChart data={lut.ltp.map((v, b) => ({ dt: b, LTP: v, LTD: -lut.ltd[b] }))}>
                <CartesianGrid strokeDasharray="3 3" stroke="#d5dad7" />
                <XAxis dataKey="dt" tick={{ fill: "#566368", fontSize: 11 }} /><YAxis tick={{ fill: "#566368", fontSize: 11 }} />
                <Tooltip contentStyle={tip} /><Legend />
                <Bar dataKey="LTP" fill="#2e7452" isAnimationActive={false} /><Bar dataKey="LTD" fill="#b0332e" isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          ) : <div className="status">Loading LUT from backend...</div>}
        </div>
      </div>
    </main>
  );
}
