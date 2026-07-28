import React from "react";

export default function ParamPanel({ params, setParams, onRun, onGenerateHdl, status }) {
  const set = (key) => (e) => {
    const value = Number(e.target.value);
    setParams((p) => {
      const next = { ...p, [key]: value };
      // shift_n must stay < width (hardware constraint, see backend/models/schemas.py)
      if (key === "width" && next.shift_n >= value) {
        next.shift_n = Math.max(1, value - 1);
      }
      return next;
    });
  };
  const maxShift = Math.max(1, params.width - 1);

  return (
    <div className="panel">
      <div className="card">
        <h2>Hardware Parameters</h2>
        <label>Accumulator width (bits): <span className="val">{params.width}</span></label>
        <input type="range" min={4} max={16} value={params.width} onChange={set("width")} />

        <label>Decay shift N (beta = 2^-N): <span className="val">{params.shift_n}</span></label>
        <input type="range" min={1} max={maxShift} value={params.shift_n} onChange={set("shift_n")} />

        <label>Input width (bits): <span className="val">{params.in_width}</span></label>
        <input type="range" min={4} max={16} value={params.in_width} onChange={set("in_width")} />

        <label>Neurons (resource estimate): <span className="val">{params.n_neurons}</span></label>
        <input type="range" min={1} max={256} value={params.n_neurons} onChange={set("n_neurons")} />
      </div>

      <div className="card">
        <h2>Stimulus</h2>
        <label>Time steps: <span className="val">{params.steps}</span></label>
        <input type="range" min={16} max={256} value={params.steps} onChange={set("steps")} />
      </div>

      <button onClick={onRun}>Run simulation</button>
      <button className="secondary" onClick={onGenerateHdl}>Regenerate Verilog</button>
      <div className={`status ${status.error ? "err" : ""}`}>{status.message}</div>
    </div>
  );
}
