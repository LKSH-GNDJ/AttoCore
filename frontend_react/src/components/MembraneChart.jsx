import React from "react";
import {
  LineChart, Line, BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid,
} from "recharts";

export default function MembraneChart({ vTrace, spikes }) {
  const data = vTrace.map((v, i) => ({ t: i, v, spike: spikes[i] ?? 0 }));

  return (
    <>
      <div className="card">
        <h2>Membrane Potential (fixed-point, hardware-matching)</h2>
        <ResponsiveContainer width="100%" height={200}>
          <LineChart data={data}>
            <CartesianGrid strokeDasharray="3 3" stroke="#2a2f3d" />
            <XAxis dataKey="t" tick={false} />
            <YAxis tick={{ fill: "#8b93a7", fontSize: 11 }} />
            <Tooltip contentStyle={{ background: "#181b25", border: "1px solid #2a2f3d" }} />
            <Line type="monotone" dataKey="v" stroke="#7dd3fc" dot={false} strokeWidth={2} />
          </LineChart>
        </ResponsiveContainer>
      </div>

      <div className="card">
        <h2>Spike Raster</h2>
        <ResponsiveContainer width="100%" height={140}>
          <BarChart data={data}>
            <XAxis dataKey="t" tick={false} />
            <YAxis domain={[0, 1]} tick={{ fill: "#8b93a7", fontSize: 11 }} />
            <Tooltip contentStyle={{ background: "#181b25", border: "1px solid #2a2f3d" }} />
            <Bar dataKey="spike" fill="#f97373" />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </>
  );
}
