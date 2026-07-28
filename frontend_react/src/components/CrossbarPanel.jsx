import React, { useState, useCallback } from "react";
import {
  ScatterChart, Scatter, LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid,
} from "recharts";
import { crossbarStdp } from "../api/client.js";

const PALETTE = ["#7dd3fc", "#f97373", "#a78bfa", "#34d399", "#fbbf24", "#f472b6"];

export default function CrossbarPanel({ checkBackend, setStatus }) {
  const [params, setParams] = useState({ n_inputs: 8, n_neurons: 4, steps: 150 });
  const [raster, setRaster] = useState([]);
  const [weightSeries, setWeightSeries] = useState([]);
  const [totalSpikes, setTotalSpikes] = useState(null);

  const set = (key) => (e) => setParams((p) => ({ ...p, [key]: Number(e.target.value) }));

  const run = useCallback(async () => {
    if (!(await checkBackend())) return;
    try {
      const data = await crossbarStdp({
        n_inputs: params.n_inputs, n_neurons: params.n_neurons,
        width: 6, shift_n: 2, steps: params.steps, p_spike: 0.15, seed: 0,
        record_every: Math.max(1, Math.floor(params.steps / 20)),
      });

      const rasterPoints = [];
      data.spike_history.forEach((row, t) => row.forEach((s, n) => { if (s) rasterPoints.push({ t, n }); }));
      setRaster(rasterPoints);

      const series = Array.from({ length: params.n_neurons }, (_, i) => ({
        neuron: i,
        points: data.weight_history.map((snap, idx) => ({
          idx, meanAbs: snap[i].reduce((a, w) => a + Math.abs(w), 0) / snap[i].length,
        })),
      }));
      setWeightSeries(series);
      setTotalSpikes(data.total_spikes);
      setStatus({ message: `Backend: connected -- crossbar: ${data.total_spikes} post-spikes over ${params.steps} cycles`, error: false });
    } catch (e) {
      setStatus({ message: String(e.message || e), error: true });
    }
  }, [params, checkBackend, setStatus]);

  return (
    <>
      <div className="card">
        <h2>Crossbar + STDP (Phase 2)</h2>
        <label>Inputs: <span className="val">{params.n_inputs}</span></label>
        <input type="range" min={2} max={16} value={params.n_inputs} onChange={set("n_inputs")} />
        <label>Neurons: <span className="val">{params.n_neurons}</span></label>
        <input type="range" min={2} max={16} value={params.n_neurons} onChange={set("n_neurons")} />
        <label>Steps: <span className="val">{params.steps}</span></label>
        <input type="range" min={20} max={500} value={params.steps} onChange={set("steps")} />
        <button className="secondary" onClick={run}>Run crossbar + STDP</button>
        {totalSpikes !== null && <div className="status">total post-spikes: {totalSpikes}</div>}
      </div>

      <div className="card">
        <h2>Crossbar Spike Raster (post-synaptic)</h2>
        <ResponsiveContainer width="100%" height={200}>
          <ScatterChart>
            <CartesianGrid strokeDasharray="3 3" stroke="#2a2f3d" />
            <XAxis dataKey="t" name="cycle" tick={{ fill: "#8b93a7", fontSize: 11 }} />
            <YAxis dataKey="n" name="neuron" tick={{ fill: "#8b93a7", fontSize: 11 }} allowDecimals={false} />
            <Tooltip contentStyle={{ background: "#181b25", border: "1px solid #2a2f3d" }} cursor={{ strokeDasharray: "3 3" }} />
            <Scatter data={raster} fill="#a78bfa" />
          </ScatterChart>
        </ResponsiveContainer>
      </div>

      <div className="card">
        <h2>Synaptic Weight Evolution (mean |weight| per neuron)</h2>
        <ResponsiveContainer width="100%" height={200}>
          <LineChart>
            <CartesianGrid strokeDasharray="3 3" stroke="#2a2f3d" />
            <XAxis dataKey="idx" type="number" allowDuplicatedCategory={false} tick={{ fill: "#8b93a7", fontSize: 11 }} />
            <YAxis tick={{ fill: "#8b93a7", fontSize: 11 }} />
            <Tooltip contentStyle={{ background: "#181b25", border: "1px solid #2a2f3d" }} />
            {weightSeries.map((s, i) => (
              <Line key={s.neuron} data={s.points} dataKey="meanAbs" name={`neuron ${s.neuron}`}
                    stroke={PALETTE[i % PALETTE.length]} dot={false} type="monotone" />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </>
  );
}
