import React, { useState, useCallback } from "react";
import ParamPanel from "./components/ParamPanel.jsx";
import MembraneChart from "./components/MembraneChart.jsx";
import VerilogViewer from "./components/VerilogViewer.jsx";
import CrossbarPanel from "./components/CrossbarPanel.jsx";
import { simulateFixed, generateHdl, health } from "./api/client.js";

const CHOICES = [0, 1, 2, 3, 5, 8, 13, 21, 34, -2];
const randomWeightedInputs = (n) => Array.from({ length: n }, () => CHOICES[Math.floor(Math.random() * CHOICES.length)]);

export default function App() {
  const [params, setParams] = useState({ width: 6, shift_n: 2, in_width: 8, n_neurons: 16, steps: 64 });
  const [trace, setTrace] = useState({ vTrace: [], spikes: [] });
  const [hdl, setHdl] = useState({ verilog: "", estimate: null });
  const [status, setStatus] = useState({ message: "Backend: checking...", error: false });

  const checkBackend = useCallback(async () => {
    const ok = await health().catch(() => false);
    setStatus(ok
      ? { message: "Backend: connected", error: false }
      : { message: "Backend: not reachable -- start it with `uvicorn backend.api:app --reload`", error: true });
    return ok;
  }, []);

  const runSimulation = useCallback(async () => {
    if (!(await checkBackend())) return;
    try {
      const weighted_inputs = randomWeightedInputs(params.steps);
      const data = await simulateFixed({ weighted_inputs, width: params.width, shift_n: params.shift_n });
      setTrace({ vTrace: data.v_trace, spikes: data.spikes });
      setStatus({ message: `Backend: connected -- ${data.spike_count} spikes over ${params.steps} cycles`, error: false });
    } catch (e) {
      setStatus({ message: String(e.message || e), error: true });
    }
  }, [params, checkBackend]);

  const regenerateHdl = useCallback(async () => {
    if (!(await checkBackend())) return;
    try {
      const data = await generateHdl(params);
      setHdl({ verilog: data.verilog, estimate: data.hardware_estimate });
    } catch (e) {
      setStatus({ message: String(e.message || e), error: true });
    }
  }, [params, checkBackend]);

  React.useEffect(() => { checkBackend(); }, [checkBackend]);

  return (
    <>
      <header>
        <h1>NEUROMORPHIC CORE</h1>
        <span>interactive LIF neuron simulator + HDL generator -- Phase 1</span>
      </header>
      <main>
        <ParamPanel params={params} setParams={setParams} onRun={runSimulation} onGenerateHdl={regenerateHdl} status={status} />
        <div className="content">
          <MembraneChart vTrace={trace.vTrace} spikes={trace.spikes} />
          <CrossbarPanel checkBackend={checkBackend} setStatus={setStatus} />
          <VerilogViewer verilog={hdl.verilog} estimate={hdl.estimate} />
        </div>
      </main>
    </>
  );
}
