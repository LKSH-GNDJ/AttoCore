import React, { useState, useCallback, useMemo } from "react";
import {
  LineChart, Line, BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Legend,
} from "recharts";
import { simulateCompare } from "../api/client.js";
import VerifyChip from "./VerifyChip.jsx";

const PATTERNS = {
  constant: (n, amp) => Array.from({ length: n }, () => amp),
  random: (n, amp, rnd) => Array.from({ length: n }, () => Math.round(rnd() * 2 * amp)),
  pulses: (n, amp) => Array.from({ length: n }, (_, i) => (i % 8 < 3 ? amp * 3 : 0)),
  ramp: (n, amp) => Array.from({ length: n }, (_, i) => Math.round((i / Math.max(1, n - 1)) * amp * 2)),
};

// small seeded PRNG so "random" is reproducible between runs
function mulberry(seed) {
  let a = seed >>> 0;
  return () => { a |= 0; a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

const grid = "#d5dad7";
const tip = { background: "#ffffff", border: "1px solid #c6cdc8", color: "#1c2528" };

const HW_KEYS = ["width", "shift_n", "in_width"];

export default function NeuronLab({ checkBackend, setStatus, hw, setHw }) {
  // WIDTH / SHIFT_N / IN_WIDTH live in App so every later screen reuses them.
  const [loc, setLoc] = useState({ steps: 64, pattern: "random", amp: 13 });
  const p = { ...hw, ...loc };
  const [res, setRes] = useState(null);

  const error = p.shift_n >= p.width ? `shift_n (${p.shift_n}) must be less than width (${p.width})` : null;
  const set = (k) => (e) => {
    const v = k === "pattern" ? e.target.value : Number(e.target.value);
    if (HW_KEYS.includes(k)) setHw((q) => ({ ...q, [k]: v }));
    else setLoc((q) => ({ ...q, [k]: v }));
  };
  const inputs = useMemo(() => PATTERNS[p.pattern](p.steps, p.amp, mulberry(7)), [p.pattern, p.steps, p.amp]);

  const run = useCallback(async () => {
    if (error) return;
    if (!(await checkBackend())) return;
    try {
      const d = await simulateCompare({ weighted_inputs: inputs, width: p.width, shift_n: p.shift_n, in_width: p.in_width });
      setRes(d);
      setStatus({ message: `Backend: connected -- ${d.spike_count_fixed} spikes (fixed) over ${p.steps} cycles`, error: false });
    } catch (e) {
      setStatus({ message: String(e.message || e), error: true });
    }
  }, [p, inputs, error, checkBackend, setStatus]);

  const data = res ? res.v_fixed.map((v, t) => ({
    t, fixed: v, float: Number(res.v_float[t].toFixed(3)), diff: Number(res.v_diff[t].toFixed(3)),
    spike: res.spikes_fixed[t], input: inputs[t],
  })) : [];

  return (
    <main>
      <div className="panel">
        <div className="card">
          <h2>Neuron Lab</h2>
          <label>WIDTH (bits): <span className="val">{p.width}</span></label>
          <input aria-label="width" type="range" min={4} max={16} value={p.width} onChange={set("width")} />
          <label>IN_WIDTH (bits): <span className="val">{p.in_width}</span></label>
          <input aria-label="in_width" type="range" min={4} max={16} value={p.in_width} onChange={set("in_width")} />
          <label>SHIFT_N (beta = 1 - 2^-N): <span className="val">{p.shift_n}</span></label>
          <input aria-label="shift_n" type="range" min={1} max={15} value={p.shift_n} onChange={set("shift_n")} />
          <div className="inline-error" role="alert" data-testid="shift-error">{error || ""}</div>
          <label>Input pattern</label>
          <select aria-label="pattern" value={p.pattern} onChange={set("pattern")}>
            {Object.keys(PATTERNS).map((k) => <option key={k}>{k}</option>)}
          </select>
          <label>Input amplitude: <span className="val">{p.amp}</span></label>
          <input aria-label="amp" type="range" min={1} max={20} value={p.amp} onChange={set("amp")} />
          <label>Steps: <span className="val">{p.steps}</span></label>
          <input aria-label="steps" type="range" min={16} max={256} value={p.steps} onChange={set("steps")} />
          <div className="status">Threshold is implicit: 2^WIDTH - 1 = {(1 << p.width) - 1} (overflow = spike).</div>
          <button onClick={run} disabled={!!error}>Run</button>
          <button className="secondary" disabled={!res} onClick={() => download("neuron_lab.csv", toCsv(data))}>Export CSV</button>
        </div>
      </div>
      <div className="content">
        <div className="card">
          <h2>Membrane potential: fixed-point vs float shadow <VerifyChip kind="golden-model" /></h2>
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke={grid} />
              <XAxis dataKey="t" tick={{ fill: "#566368", fontSize: 11 }} />
              <YAxis tick={{ fill: "#566368", fontSize: 11 }} />
              <Tooltip contentStyle={tip} /><Legend />
              <Line type="stepAfter" dataKey="fixed" name="fixed (hardware-exact)" stroke="#2b5f8e" dot={false} strokeWidth={2} isAnimationActive={false} />
              <Line type="stepAfter" dataKey="float" name="float shadow" stroke="#7d5510" dot={false} strokeDasharray="4 3" isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
          <h2 style={{ marginTop: 12 }}>Difference (fixed - float): effect of the shift truncation</h2>
          <ResponsiveContainer width="100%" height={110}>
            <LineChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke={grid} />
              <XAxis dataKey="t" tick={false} /><YAxis tick={{ fill: "#566368", fontSize: 11 }} />
              <Tooltip contentStyle={tip} />
              <Line type="monotone" dataKey="diff" stroke="#6e5494" dot={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
        <div className="card">
          <h2>Input and spike raster <VerifyChip kind="golden-model" /></h2>
          <ResponsiveContainer width="100%" height={110}>
            <BarChart data={data}>
              <XAxis dataKey="t" tick={false} /><YAxis tick={{ fill: "#566368", fontSize: 11 }} />
              <Tooltip contentStyle={tip} />
              <Bar dataKey="input" fill="#2e7452" isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
          <ResponsiveContainer width="100%" height={70}>
            <BarChart data={data}>
              <XAxis dataKey="t" tick={false} /><YAxis domain={[0, 1]} ticks={[0, 1]} tick={{ fill: "#566368", fontSize: 11 }} />
              <Bar dataKey="spike" fill="#b0332e" isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <div className="card">
          <h2>Headroom <VerifyChip kind="golden-model" /></h2>
          <div className="metrics" data-testid="headroom">
            <Metric n={res ? res.acc_width : "--"} l="ACC_WIDTH (RTL)" />
            <Metric n={res ? res.peak_v : "--"} l={`peak v (max ${res ? res.max_val : "--"})`} />
            <Metric n={res ? res.spike_count_fixed : "--"} l="spikes (fixed)" />
            <Metric n={res ? res.spike_count_float : "--"} l="spikes (float)" />
          </div>
          {res && !res.input_fits_in_width && (
            <div className="status err">Some inputs do not fit in IN_WIDTH={p.in_width} signed bits; the RTL port would truncate them.</div>
          )}
        </div>
      </div>
    </main>
  );
}

function Metric({ n, l }) {
  return <div className="metric"><div className="n">{n}</div><div className="l">{l}</div></div>;
}

// MK64: this used to join values with commas and nothing else. A value containing a comma produced an extra
// COLUMN, a quote or a newline broke the file, and a row whose keys differed from the first row was silently
// dropped. The callers happen to pass numeric rows today; it is an exported helper, so that is luck rather than
// safety. Escaping is RFC 4180: quote a field if it contains a comma, a quote, CR or LF, and double the quotes.
function csvField(v) {
  if (v === null || v === undefined) return "";
  const s = String(v);
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export function toCsv(rows) {
  if (!rows || !rows.length) return "";
  // the union of keys, in first-seen order: a row must not lose its data because another row lacked a field
  const keys = [];
  for (const r of rows) for (const k of Object.keys(r || {})) if (!keys.includes(k)) keys.push(k);
  return [keys.map(csvField).join(","), ...rows.map((r) => keys.map((k) => csvField((r || {})[k])).join(","))].join("\n");
}

export function download(name, text) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
  const a = document.createElement("a");
  a.href = url; a.download = name; a.click();
  URL.revokeObjectURL(url);
}
