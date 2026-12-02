import React, { useState, useCallback } from "react";
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Legend, ReferenceLine } from "recharts";
import { runBenchmark, runBenchmarkDevice } from "../api/client.js";
import VerifyChip from "./VerifyChip.jsx";

const tip = { background: "#ffffff", border: "1px solid #c6cdc8", color: "#1c2528" };
const ax = { fill: "#566368", fontSize: 11 };

export default function Benchmark({ checkBackend, setStatus }) {
  const [draws, setDraws] = useState(3);
  const [res, setRes] = useState(null);
  const [chain, setChain] = useState(null);
  const [busy, setBusy] = useState(false);

  const run = useCallback(async () => {
    if (!(await checkBackend())) return;
    setBusy(true); setRes(null); setChain(null);
    try {
      const [b, d] = await Promise.all([runBenchmark({ draws }), runBenchmarkDevice()]);
      setRes(b); setChain(d);
      setStatus({ message: `Benchmark: ideal accuracy ${(b.ideal_accuracy * 100).toFixed(1)} %`, error: false });
    } catch (e) { setStatus({ message: String(e.message || e), error: true }); }
    finally { setBusy(false); }
  }, [draws, checkBackend, setStatus]);

  const acc = res ? res.rows.map((r) => ({
    s: r.sigma_ln, acc: Number((r.accuracy_mean * 100).toFixed(1)),
    lo: Number((r.accuracy_min * 100).toFixed(1)), hi: Number((r.accuracy_max * 100).toFixed(1)),
  })) : [];
  const dev = chain ? chain.rows.map((r) => ({
    mv: r.sigma_vt_mv, acc: Number((r.accuracy_mean * 100).toFixed(1)), s: Number(r.sigma_ln.toFixed(3)),
  })) : [];

  return (
    <main>
      <div className="panel">
        <div className="card">
          <h2>Task benchmark: accuracy against device spread</h2>
          <div className="status">
            {res ? <>Task: {res.task.classes} classes, {res.task.inputs} inputs, {res.task.steps} cycles per
              presentation; readout = {res.task.readout}; chance = {(res.task.chance * 100).toFixed(1)} %.</>
                  : <>Four rate-coded spike patterns, nearest-centroid readout. Centroids are built on the
                     nominal chip and the test presentations run on a varied one, so the number answers
                     "does my network still work on this chip?" rather than "is this chip consistent with
                     itself?".</>}
          </div>
          <label>Weight draws per point: <span className="val">{draws}</span></label>
          <input aria-label="draws" type="range" min={2} max={6} step={1} value={draws} onChange={(e) => setDraws(Number(e.target.value))} />
          <button onClick={run} disabled={busy}>{busy ? "running..." : "Run benchmark"}</button>
          {res && (
            <div className="status">
              Ideal (sigma = 0) accuracy {(res.ideal_accuracy * 100).toFixed(1)} %.
              {res.checks.map((c) => <span key={c.name}> {c.pass ? "PASS" : "FAIL"} {c.name}.</span>)}
            </div>
          )}
          <VerifyChip level={res ? res.verification : null} />
        </div>
        {acc.length > 0 && (
          <div className="card">
            <h3>Accuracy vs weight spread</h3>
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={acc} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
                <CartesianGrid stroke="#dce1de" />
                <XAxis dataKey="s" stroke="#566368" tick={ax} label={{ value: "sigma of ln w", fill: "#566368", fontSize: 11, position: "insideBottom", offset: -4 }} />
                <YAxis stroke="#566368" tick={ax} domain={[0, 100]} unit=" %" />
                <Tooltip contentStyle={tip} />
                <Legend />
                <ReferenceLine y={25} stroke="#b0332e" strokeDasharray="4 4" label={{ value: "chance", fill: "#b0332e", fontSize: 10 }} />
                <Line type="monotone" dataKey="acc" name="mean" stroke="#2b5f8e" dot />
                <Line type="monotone" dataKey="lo" name="worst draw" stroke="#566368" strokeDasharray="4 4" dot={false} />
                <Line type="monotone" dataKey="hi" name="best draw" stroke="#566368" strokeDasharray="4 4" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
        {dev.length > 0 && (
          <div className="card">
            <h3>Device to accuracy, in one table</h3>
            <div className="status">
              A 100 x 100 nm device at Na = 1e17 has sigma_Vt = {chain.nominal_sigma_vt_mv.toFixed(1)} mV from
              random dopant fluctuation alone.
            </div>
            <table>
              <thead><tr><th>sigma_Vt (mV)</th><th>sigma ln w</th><th>accuracy</th></tr></thead>
              <tbody>
                {dev.map((r) => <tr key={r.mv}><td>{r.mv}</td><td>{r.s}</td><td>{r.acc} %</td></tr>)}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </main>
  );
}
