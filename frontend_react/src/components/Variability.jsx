import React, { useState, useCallback } from "react";
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Legend, ReferenceLine } from "recharts";
import { tcadVariability } from "../api/client.js";
import VerifyChip from "./VerifyChip.jsx";

const tip = { background: "#ffffff", border: "1px solid #c6cdc8", color: "#1c2528" };
const ax = { fill: "#566368", fontSize: 11 };

export default function Variability({ checkBackend, setStatus, dev }) {
  const [p, setP] = useState({ w_nm: 100, l_nm: 50, slope_n: 1.3, max_sigma_mV: 80, draws: 20 });
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setP((q) => ({ ...q, [k]: Number(e.target.value) }));

  const run = useCallback(async () => {
    if (!(await checkBackend())) return;
    setBusy(true); setRes(null);
    try {
      const d = await tcadVariability({ na_cm3: Math.pow(10, dev.na_exp), tox_nm: dev.tox_nm, ...p, seed: 0 });
      setRes(d);
      setStatus({ message: `Backend: connected -- device sigma_Vt = ${d.device.sigma_vt_mV.toFixed(1)} mV`, error: false });
    } catch (e) { setStatus({ message: String(e.message || e), error: true }); }
    finally { setBusy(false); }
  }, [p, dev, checkBackend, setStatus]);

  const data = res ? res.points.map((q) => ({ s: Number(q.sigma_vt_mV.toFixed(1)), mismatch: q.mismatch_mean, mstd: q.mismatch_std, count: q.count_dev_mean })) : [];
  return (
    <main>
      <div className="panel">
        <div className="card">
          <h2>Variability: device to network</h2>
          <div className="status" data-testid="var-device">Device (from Device Lab): Na = 1e{dev.na_exp.toFixed(1)}, tox = {dev.tox_nm} nm</div>
          <label>Width W: <span className="val">{p.w_nm} nm</span></label>
          <input aria-label="w" type="range" min={20} max={1000} step={10} value={p.w_nm} onChange={set("w_nm")} />
          <label>Length L: <span className="val">{p.l_nm} nm</span></label>
          <input aria-label="l" type="range" min={20} max={1000} step={10} value={p.l_nm} onChange={set("l_nm")} />
          <label>Slope factor n: <span className="val">{p.slope_n}</span></label>
          <input aria-label="n" type="range" min={1} max={2} step={0.05} value={p.slope_n} onChange={set("slope_n")} />
          <label>Sweep up to sigma_Vt: <span className="val">{p.max_sigma_mV} mV</span></label>
          <input aria-label="maxsigma" type="range" min={10} max={150} step={5} value={p.max_sigma_mV} onChange={set("max_sigma_mV")} />
          <label>Monte Carlo draws per point: <span className="val">{p.draws}</span></label>
          <input aria-label="draws" type="range" min={5} max={60} step={5} value={p.draws} onChange={set("draws")} />
          <button onClick={run} disabled={busy} data-testid="run-var">{busy ? "Running..." : "Run Monte Carlo"}</button>
        </div>
      </div>
      <div className="content">
        <div className="card">
          <h2>Device spread <VerifyChip kind="device-model" detail="analytic RDF" /></h2>
          {res ? (
            <div className="metrics" data-testid="var-metrics">
              <Metric n={`${res.device.sigma_vt_mV.toFixed(1)} mV`} l="sigma_Vt (this device)" />
              <Metric n={res.device.sigma_ln_weight.toFixed(2)} l="sigma of ln(weight)" />
              <Metric n={`${res.device.wdep_nm.toFixed(0)} nm`} l="depletion width" />
              <Metric n={res.reference_spikes} l="reference spikes" />
            </div>
          ) : <div className="status">Run the Monte Carlo.</div>}
          <div className="status" data-testid="var-assumption">{res ? res.assumption : "Link assumption is shown here after a run: it is a stated assumption, not a derived result."}</div>
        </div>
        {res && (
          <div className="card">
            <h2>Network output drift vs sigma_Vt <VerifyChip kind="device-model" detail="assumption-based link" /></h2>
            <ResponsiveContainer width="100%" height={240}>
              <LineChart data={data}>
                <CartesianGrid strokeDasharray="3 3" stroke="#d5dad7" />
                <XAxis dataKey="s" type="number" domain={[0, "dataMax"]} tick={ax} label={{ value: "sigma_Vt (mV)", fill: "#566368", fontSize: 11, position: "insideBottom", offset: -2 }} />
                <YAxis domain={[0, 1]} tick={ax} /><Tooltip contentStyle={tip} /><Legend />
                <ReferenceLine x={res.device.sigma_vt_mV} stroke="#a23e6b" strokeDasharray="4 3" label={{ value: "this device", fill: "#a23e6b", fontSize: 10 }} />
                <Line dataKey="mismatch" name="fraction of outputs that differ" stroke="#2b5f8e" strokeWidth={2} isAnimationActive={false} />
                <Line dataKey="count" name="relative spike-count change" stroke="#7d5510" strokeWidth={2} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
            <div className="status">Mean over {res.draws} draws per point. Weights are small integers (4 bit), so rounding alone moves some weights even at modest sigma. Valid only for subthreshold-style synapses.</div>
          </div>
        )}
      </div>
    </main>
  );
}

function Metric({ n, l }) { return <div className="metric"><div className="n" style={{ fontSize: 15 }}>{n}</div><div className="l">{l}</div></div>; }
