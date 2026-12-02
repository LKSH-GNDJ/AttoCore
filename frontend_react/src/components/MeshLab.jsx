import React, { useState, useCallback } from "react";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";
import { nocSimulate } from "../api/client.js";
import VerifyChip from "./VerifyChip.jsx";

const tip = { background: "#ffffff", border: "1px solid #c6cdc8", color: "#1c2528" };
const ax = { fill: "#566368", fontSize: 11 };

// MK2 screen: the XY mesh NoC model was reachable only through the API before this.
export default function MeshLab({ checkBackend, setStatus }) {
  const [f, setF] = useState({ rows: 3, cols: 3, depth: 2, cycles: 200, p_inject: 0.5, mode: "uniform", seed: 61 });
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: k === "mode" ? e.target.value : Number(e.target.value) }));

  const run = useCallback(async () => {
    if (!(await checkBackend())) return;
    setBusy(true);
    try {
      const d = await nocSimulate(f);
      setRes(d);
      setStatus({
        message: `Backend: connected -- mesh ${d.rows}x${d.cols}: ${d.injected} packets, mean latency ${d.latency.mean?.toFixed(2)} cycles`,
        error: false,
      });
    } catch (e) { setStatus({ message: String(e.message || e), error: true }); }
    finally { setBusy(false); }
  }, [f, checkBackend, setStatus]);

  const p = res?.properties;
  const bars = res ? [
    { name: "stalled cycles", n: res.blocked_router_cycles },
    { name: "injected", n: res.injected },
    { name: "ejected", n: res.ejected },
  ] : [];

  return (
    <main>
      <div className="panel">
        <div className="card">
          <h2>Network on chip: XY mesh with flow control</h2>
          <label>Rows: <span className="val">{f.rows}</span></label>
          <input aria-label="rows" type="range" min={1} max={6} value={f.rows} onChange={set("rows")} />
          <label>Columns: <span className="val">{f.cols}</span></label>
          <input aria-label="cols" type="range" min={1} max={6} value={f.cols} onChange={set("cols")} />
          <label>FIFO depth per input: <span className="val">{f.depth}</span></label>
          <input aria-label="depth" type="range" min={2} max={8} value={f.depth} onChange={set("depth")} />
          <label>Injection probability: <span className="val">{f.p_inject}</span></label>
          <input aria-label="pinject" type="range" min={0} max={1} step={0.05} value={f.p_inject} onChange={set("p_inject")} />
          <label>Traffic</label>
          <select aria-label="mode" value={f.mode} onChange={set("mode")}>
            <option value="uniform">uniform</option>
            <option value="hotspot">hotspot (80% to node 0)</option>
          </select>
          <label>Cycles: <span className="val">{f.cycles}</span></label>
          <input aria-label="cycles" type="range" min={50} max={800} step={50} value={f.cycles} onChange={set("cycles")} />
          <button onClick={run} disabled={busy} data-testid="run-noc">{busy ? "Running..." : "Run mesh"}</button>
          <div className="status">Cycle-accurate Python model of hdl/noc_router.v and hdl/noc_mesh.v, matched per cycle against the RTL in the verification sweep. Single-flit, unicast, no virtual channels.</div>
        </div>
      </div>
      <div className="content">
        <div className="card">
          <h2>Result <VerifyChip kind="rtl-simulated" detail="model matched to the RTL" /></h2>
          {!res && <div className="status">Press Run mesh.</div>}
          {res && (
            <>
              <div className="metrics" data-testid="noc-metrics">
                <Metric n={res.injected} l="packets injected" />
                <Metric n={res.ejected} l="packets ejected" />
                <Metric n={res.latency.mean == null ? "n/a" : res.latency.mean.toFixed(2)} l="mean latency (cycles)" />
                <Metric n={res.latency.max == null ? "n/a" : res.latency.max} l="max latency (cycles)" />
              </div>
              <div className="metrics">
                <Metric n={res.blocked_router_cycles} l="blocked router cycles" />
                <Metric n={res.fifo_overflows} l="FIFO overflows" />
                <Metric n={res.drained ? "yes" : "no"} l="network drained" />
                <Metric n={res.latency.measured} l="latency samples" />
              </div>
              <div className="status">{res.note}</div>
            </>
          )}
        </div>

        {p && (
          <div className="card">
            <h2>Properties, checked on every packet</h2>
            <table className="vtable" data-testid="noc-properties">
              <thead><tr><th>property</th><th>result</th></tr></thead>
              <tbody>
                <Row label="no packet lost" v={p.lost} bad={p.lost !== 0} />
                <Row label="no packet duplicated" v={p.duplicated} bad={p.duplicated !== 0} />
                <Row label="no packet misdelivered" v={p.misdelivered} bad={p.misdelivered !== 0} />
                <Row label="per (source, destination) order preserved" v={p.in_order ? "yes" : "no"} bad={!p.in_order} />
                <Row label="FIFO overflows" v={p.overflows} bad={p.overflows !== 0} />
                <Row label="network drains after injection stops" v={p.drained ? "yes" : "no"} bad={!p.drained} />
              </tbody>
            </table>
            <div className="status">
              {p.checked} of {p.injected} packets checked. Each packet is followed by a uid from injection to
              ejection, so the check holds at any load - it is not a sample.
            </div>
          </div>
        )}

        {res && (
          <div className="card">
            <h2>Traffic</h2>
            <ResponsiveContainer width="100%" height={180}>
              <BarChart data={bars}>
                <CartesianGrid strokeDasharray="3 3" stroke="#d5dad7" />
                <XAxis dataKey="name" tick={ax} />
                <YAxis tick={ax} />
                <Tooltip contentStyle={tip} />
                <Bar dataKey="n" fill="#2b5f8e" isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
            <div className="status">Blocked router cycles count a packet that wanted an output whose downstream FIFO was full: back-pressure working, not an error.</div>
          </div>
        )}
      </div>
    </main>
  );
}

function Metric({ n, l }) { return <div className="metric"><div className="n" style={{ fontSize: 15 }}>{n}</div><div className="l">{l}</div></div>; }
function Row({ label, v, bad }) {
  return <tr><td>{label}</td><td className={bad ? "fail" : "pass"}>{v}</td></tr>;
}
