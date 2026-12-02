import React, { useEffect, useState } from "react";
import VerifyChip from "./VerifyChip.jsx";
import { getStatus, listRuns } from "../api/client.js";

const STEPS = [
  { n: 7, title: "Device", tab: "Device Lab", q: "What are the bands, charge, C-V and Vt of this MOS stack?", chip: "device-model" },
  { n: 8, title: "Variability", tab: "Variability", q: "If Vt varies by sigma, how far does the network drift?", chip: "device-model" },
  { n: 1, title: "Explore", tab: "Neuron Lab", q: "How does quantisation change the neuron?", chip: "golden-model" },
  { n: 2, title: "Learn", tab: "Crossbar & STDP Lab", q: "Does STDP move weights toward correlated inputs?", chip: "golden-model" },
  { n: 3, title: "Generate", tab: "Hardware View", q: "What Verilog does this parameter set produce?", chip: "golden-model" },
  { n: 4, title: "Verify", tab: "Hardware View", q: "Does the RTL match the Python model across seeds?", chip: "rtl-simulated" },
  { n: 5, title: "Synthesise", tab: "Resource Report", q: "What does it cost in LUTs and flip-flops?", chip: "synthesised" },
  { n: 9, title: "Network", tab: "Network (AER)", q: "How do spikes travel between cores as address-event packets?", chip: "golden-model" },
  { n: 6, title: "Compare", tab: "Run History", q: "What changed between two runs?", chip: "golden-model" },
];

export default function FlowHome({ goTo, hw }) {
  const [st, setSt] = useState(null);
  const [runs, setRuns] = useState(null);
  useEffect(() => {
    getStatus().then(setSt).catch(() => setSt(null));
    listRuns().then(setRuns).catch(() => setRuns(null));
  }, []);

  const lv = st && st.last_verify;
  const live = {
    4: lv ? `Last run: ${lv.status.toUpperCase()} (${lv.message})` : "Not run in this server session yet",
    5: st ? (st.tools.yosys.available ? `yosys ${st.tools.yosys.version} available` : "yosys not installed here") : "",
    6: runs ? `${runs.length} saved run${runs.length === 1 ? "" : "s"}` : "",
    3: st ? (st.tools.iverilog.available ? `iverilog ${st.tools.iverilog.version} available` : "iverilog not installed here") : "",
  };

  return (
    <div className="flow" data-testid="flow-home">
      <h2 className="flow-title">From neuron to verified, costed hardware</h2>
      <p className="flow-sub">
        One design (WIDTH={hw.width}, SHIFT_N={hw.shift_n}, IN_WIDTH={hw.in_width}) carries through steps 1 to 6. Change it in Neuron Lab and every later step follows. Steps 7 and 8 are the device side (Device Lab, Variability).
      </p>
      <div className="pipeline">
        {STEPS.map((s) => (
          <div className="step" key={s.n}>
            <div className="num">{s.n > 6 ? `D${s.n - 6}` : s.n}</div>
            <h3>{s.title} <VerifyChip kind={s.chip} /></h3>
            <p>{s.q}</p>
            <div className="live" data-testid={`live-${s.n}`}>{live[s.n] || " "}</div>
            <button className="secondary" onClick={() => goTo(s.tab)}>Open {s.tab}</button>
          </div>
        ))}
      </div>
      <div className="card" style={{ marginTop: 16 }}>
        <h2>How to read the labels</h2>
        <div className="status">
          <VerifyChip kind="golden-model" /> checked against the Python model only &nbsp;
          <VerifyChip kind="rtl-simulated" /> run in a Verilog simulator and diffed &nbsp;
          <VerifyChip kind="synthesised" /> cell counts from a synthesis tool (no place-and-route, timing or power) &nbsp;
          <VerifyChip kind="device-model" /> a 1D solver or analytic model checked against closed-form theory, not calibrated to measurement &nbsp;
          <VerifyChip kind="heuristic" /> a formula, not a tool result
        </div>
      </div>
    </div>
  );
}
