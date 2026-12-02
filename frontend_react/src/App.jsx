import React, { useState, useCallback, useEffect } from "react";
import FlowHome from "./components/FlowHome.jsx";
import NeuronLab from "./components/NeuronLab.jsx";
import CrossbarLab from "./components/CrossbarLab.jsx";
import HardwareView from "./components/HardwareView.jsx";
import ResourceReport from "./components/ResourceReport.jsx";
import RunHistory from "./components/RunHistory.jsx";
import Dashboard from "./components/Dashboard.jsx";
import DeviceLab from "./components/DeviceLab.jsx";
import Network from "./components/Network.jsx";
import MeshLab from "./components/MeshLab.jsx";
import PowerLab from "./components/PowerLab.jsx";
import Variability from "./components/Variability.jsx";
import Benchmark from "./components/Benchmark.jsx";
import DeviceChain from "./components/DeviceChain.jsx";
import { health } from "./api/client.js";

// Tab order follows the flow documented in docs/FLOW_AND_GUI.md
const TABS = ["Flow", "Device Lab", "Device Chain", "Variability", "Benchmark", "Neuron Lab", "Crossbar & STDP Lab", "Hardware View", "Resource Report", "Network (AER)", "Mesh (NoC)", "Power", "Run History", "Verification"];

// Sidebar grouping, bottom-up: the device, the circuits built from it, the system built from those. A tab that is
// not listed here still appears (under "More"), so adding a tab to TABS cannot make it unreachable.
const GROUPS = [
  { name: "Start", tabs: ["Flow"] },
  { name: "Device", tabs: ["Device Lab", "Device Chain", "Variability", "Benchmark"] },
  { name: "Circuit", tabs: ["Neuron Lab", "Crossbar & STDP Lab", "Hardware View", "Resource Report"] },
  { name: "System", tabs: ["Network (AER)", "Mesh (NoC)", "Power"] },
  { name: "Records", tabs: ["Run History", "Verification"] },
];
const grouped = () => {
  const listed = new Set(GROUPS.flatMap((g) => g.tabs));
  const rest = TABS.filter((t) => !listed.has(t));
  return rest.length ? [...GROUPS, { name: "More", tabs: rest }] : GROUPS;
};

export default function App() {
  const [tab, setTab] = useState(TABS[0]);
  const [hw, setHw] = useState({ width: 6, shift_n: 2, in_width: 8 }); // shared design parameters
  const [dev, setDev] = useState({ na_exp: 17, tox_nm: 2, gate: "npoly" }); // shared device parameters
  const [status, setStatus] = useState({ message: "Backend: checking...", error: false });

  const checkBackend = useCallback(async () => {
    const ok = await health().catch(() => false);
    if (!ok) setStatus({ message: "Backend: not reachable -- start it with ./run.sh", error: true });
    return ok;
  }, []);

  useEffect(() => {
    checkBackend().then((ok) => ok && setStatus({ message: "Backend: connected", error: false }));
  }, [checkBackend]);

  const common = { checkBackend, setStatus, hw, setHw, dev, setDev };
  return (
    <div className="shell">
      <aside className="side">
        <header>
          <h1>AttoSpike</h1>
          <p>Educational LIF, crossbar and STDP simulator with generated Verilog</p>
        </header>
        <nav role="tablist" aria-orientation="vertical" aria-label="Screens">
          {grouped().map((g) => (
            <div className="group" key={g.name} role="presentation">
              <span className="group-name">{g.name}</span>
              {g.tabs.map((t) => (
                <button key={t} role="tab" aria-selected={t === tab} className={t === tab ? "tab active" : "tab"} onClick={() => setTab(t)}>{t}</button>
              ))}
            </div>
          ))}
        </nav>
        <footer className="about">
          <span>Lokesh Gundoju</span>
          <a href="https://github.com/LKSH-GNDJ/AttoSpike" target="_blank" rel="noopener noreferrer">github.com/LKSH-GNDJ/AttoSpike</a>
        </footer>
      </aside>
      <div className="work">
      <div className={`statusbar ${status.error ? "err" : ""}`} data-testid="status">{status.message}</div>
      {tab === "Flow" && <FlowHome goTo={setTab} hw={hw} />}
      {tab === "Device Lab" && <DeviceLab {...common} />}
      {tab === "Variability" && <Variability {...common} />}
      {tab === "Benchmark" && <Benchmark {...common} />}
      {tab === "Device Chain" && <DeviceChain {...common} />}
      {tab === "Neuron Lab" && <NeuronLab {...common} />}
      {tab === "Crossbar & STDP Lab" && <CrossbarLab {...common} />}
      {tab === "Hardware View" && <HardwareView {...common} />}
      {tab === "Resource Report" && <ResourceReport {...common} />}
      {tab === "Network (AER)" && <Network {...common} />}
      {tab === "Mesh (NoC)" && <MeshLab {...common} />}
      {tab === "Power" && <PowerLab {...common} />}
      {tab === "Run History" && <RunHistory />}
      {tab === "Verification" && <Dashboard />}
      </div>
    </div>
  );
}
