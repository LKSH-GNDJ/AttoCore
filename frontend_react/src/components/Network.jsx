import React, { useState, useCallback } from "react";
import { aerSimulate, linkSimulate, multichipSimulate } from "../api/client.js";
import VerifyChip from "./VerifyChip.jsx";

export default function Network({ checkBackend, setStatus }) {
  const [f, setF] = useState({ n_cores: 3, n_neurons: 8, steps: 200, p_spike: 0.3, fanout: 3, seed: 5 });
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  // MK3: the off-chip link between two chips with independent clocks
  const [lk, setLk] = useState({ depth: 4, half: 1, packets: 24, gap_cycles: 40, f_mhz: 40 });
  const [linkRes, setLinkRes] = useState(null);
  const [linkBusy, setLinkBusy] = useState(false);
  // MK4: a chain of chips routing to the right die
  const [mc, setMc] = useState({ n_chips: 3, n: 4, forward_only: true });
  const [mcRes, setMcRes] = useState(null);
  const [mcBusy, setMcBusy] = useState(false);

  const runMc = useCallback(async () => {
    if (!(await checkBackend())) return;
    setMcBusy(true);
    try {
      const d = await multichipSimulate({ ...mc, seed: 7 });
      setMcRes(d);
      setStatus({ message: `Backend: connected -- ${d.n_chips} chips: ${d.delivered_total} delivered, ${d.dropped.reduce((a, b) => a + b, 0)} dropped`, error: false });
    } catch (e) { setStatus({ message: String(e.message || e), error: true }); }
    finally { setMcBusy(false); }
  }, [mc, checkBackend, setStatus]);
  const setLink = (k) => (e) => setLk((x) => ({ ...x, [k]: Number(e.target.value) }));

  const runLink = useCallback(async () => {
    if (!(await checkBackend())) return;
    setLinkBusy(true);
    try {
      const d = await linkSimulate(lk);
      setLinkRes(d);
      setStatus({ message: `Backend: connected -- link: ${d.packets_sent} sent, ${d.drops} dropped, ${d.throughput.mbit_per_s} Mbit/s at ${lk.f_mhz} MHz`, error: false });
    } catch (e) { setStatus({ message: String(e.message || e), error: true }); }
    finally { setLinkBusy(false); }
  }, [lk, checkBackend, setStatus]);
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: Number(e.target.value) }));

  const run = useCallback(async () => {
    if (!(await checkBackend())) return;
    setBusy(true);
    try {
      const d = await aerSimulate(f);
      setRes(d);
      setStatus({ message: `Backend: connected -- AER chain: ${d.packets_total} packets, drops ${d.drops.join("/")}`, error: false });
    } catch (e) { setStatus({ message: String(e.message || e), error: true }); }
    finally { setBusy(false); }
  }, [f, checkBackend, setStatus]);

  return (
    <main>
      <div className="panel">
        <div className="card">
          <h2>Network: AER routing</h2>
          <label>Cores in chain: <span className="val">{f.n_cores}</span></label>
          <input aria-label="cores" type="range" min={2} max={4} value={f.n_cores} onChange={set("n_cores")} />
          <label>Neurons per core: <span className="val">{f.n_neurons}</span></label>
          <input aria-label="neurons" type="range" min={2} max={16} value={f.n_neurons} onChange={set("n_neurons")} />
          <label>External spike probability: <span className="val">{f.p_spike}</span></label>
          <input aria-label="pspike" type="range" min={0} max={1} step={0.05} value={f.p_spike} onChange={set("p_spike")} />
          <label>Multicast fan-out: <span className="val">{f.fanout}</span></label>
          <input aria-label="fanout" type="range" min={1} max={16} value={f.fanout} onChange={set("fanout")} />
          <label>Steps: <span className="val">{f.steps}</span></label>
          <input aria-label="steps" type="range" min={50} max={1000} step={50} value={f.steps} onChange={set("steps")} />
          <button onClick={run} disabled={busy} data-testid="run-aer">{busy ? "Running..." : "Run network"}</button>
          <div className="status">Feed-forward chain of crossbar cores joined by AER routers. The router is RTL-verified on its own; the chain is a Python model only.</div>
        </div>

        <div className="card">
          <h2>Chip-to-chip link</h2>
          <div className="status">One unidirectional link carrying AER flits between two chips with independent clocks: start bit, payload, even parity, source-synchronous forwarded clock, toggle handshake across the boundary. The RTL is in <code>hdl/serial_link.v</code> and is simulated against this model in the verification sweep.</div>
          <label>Packet FIFO depth: <span className="val">{lk.depth}</span></label>
          <input aria-label="link-depth" type="range" min={2} max={16} value={lk.depth} onChange={setLink("depth")} />
          <label>Forwarded clock half-period (tx cycles): <span className="val">{lk.half}</span></label>
          <input aria-label="link-half" type="range" min={1} max={8} value={lk.half} onChange={setLink("half")} />
          <label>Packets presented: <span className="val">{lk.packets}</span></label>
          <input aria-label="link-packets" type="range" min={2} max={120} step={2} value={lk.packets} onChange={setLink("packets")} />
          <label>Idle cycles between packets: <span className="val">{lk.gap_cycles}</span></label>
          <input aria-label="link-gap" type="range" min={0} max={120} step={5} value={lk.gap_cycles} onChange={setLink("gap_cycles")} />
          <label>Transmit clock: <span className="val">{lk.f_mhz} MHz</span></label>
          <input aria-label="link-freq" type="range" min={10} max={200} step={10} value={lk.f_mhz} onChange={setLink("f_mhz")} />
          <button onClick={runLink} disabled={linkBusy} data-testid="run-link">{linkBusy ? "Running..." : "Run link"}</button>
          <div className="status">Gap below one frame time ({(lk.half * 2 * 18)} cycles at this setting) overloads the FIFO on purpose: the drops counter is the point of that test.</div>
        </div>
      </div>
      <div className="content">
        <div className="card">
          <h2>Multi-chip chain</h2>
          <div className="status">Chips in a line, each packetising its own spikes and routing 16-bit packets {"{dest, line}"} to the right die over the verified link. A packet can only travel forward, so a destination behind the sender is dropped and counted.</div>
          <label>Chips: <span className="val">{mc.n_chips}</span></label>
          <input aria-label="mc-chips" type="range" min={2} max={4} value={mc.n_chips} onChange={(e) => setMc((x) => ({ ...x, n_chips: Number(e.target.value) }))} />
          <label>Neurons per chip: <span className="val">{mc.n}</span></label>
          <input aria-label="mc-n" type="range" min={2} max={8} value={mc.n} onChange={(e) => setMc((x) => ({ ...x, n: Number(e.target.value) }))} />
          <label><input type="checkbox" data-testid="mc-fwd" checked={mc.forward_only}
                        onChange={(e) => setMc((x) => ({ ...x, forward_only: e.target.checked }))} /> only address chips ahead (uncheck to exercise the drop path)</label>
          <button onClick={runMc} disabled={mcBusy} data-testid="run-multichip">{mcBusy ? "Routing..." : "Route packets"}</button>
        </div>
      </div>
      <div className="content">
        {mcRes && (
          <div className="card">
            <h2>Multi-chip result <VerifyChip kind="rtl-simulated" detail="model matched to hdl/multichip_chain.v" /></h2>
            <div className="metrics" data-testid="mc-metrics">
              <Metric n={mcRes.injected} l="packets injected" />
              <Metric n={mcRes.delivered_total} l="delivered" />
              <Metric n={mcRes.dropped.reduce((a, b) => a + b, 0)} l="dropped (wrong direction)" />
              <Metric n={mcRes.n_chips} l="chips" />
            </div>
            <table className="vtable" data-testid="mc-matrix">
              <thead><tr><th>chip</th><th>ejected</th><th>forwarded</th><th>dropped</th><th>delivered per line</th></tr></thead>
              <tbody>{mcRes.delivered.map((row, c) => (
                <tr key={c}><td>{c}</td><td>{mcRes.ejected[c]}</td><td>{mcRes.forwarded[c]}</td><td>{mcRes.dropped[c]}</td>
                  <td>{row.join(" / ")}</td></tr>))}</tbody>
            </table>
            <div className="status">
              exactly once: {mcRes.properties.exactly_once ? "yes" : "no (expected with a backward table)"} ·
              accounted for: {mcRes.properties.accounted_for ? "yes" : "no"} ·
              {mcRes.verification}
            </div>
            <div className="status">{mcRes.note}</div>
          </div>
        )}
        {linkRes && (
          <div className="card">
            <h2>Chip link result <VerifyChip kind="rtl-simulated" detail="model matched to hdl/serial_link.v" /></h2>
            <div className="metrics" data-testid="link-metrics">
              <Metric n={linkRes.packets_sent} l={`sent of ${linkRes.packets_presented} presented`} />
              <Metric n={linkRes.drops} l="dropped (FIFO full)" />
              <Metric n={`${linkRes.throughput.mbit_per_s} Mbit/s`} l="serial rate" />
              <Metric n={`${linkRes.latency.min_cycles}-${linkRes.latency.max_cycles}`} l="latency window (tx cycles)" />
            </div>
            <table className="vtable" data-testid="link-properties"><thead><tr><th>property</th><th>result</th></tr></thead>
              <tbody>
                <tr><td>sent + drops = presented</td><td className={linkRes.properties.counters_reconcile ? "pass" : "fail"}>{linkRes.properties.counters_reconcile ? "yes" : "no"}</td></tr>
                <tr><td>delivered in order</td><td className={linkRes.properties.in_order ? "pass" : "fail"}>{linkRes.properties.in_order ? "yes" : "no"}</td></tr>
                <tr><td>overload loses packets (counted)</td><td className={linkRes.properties.overload_loses_packets ? "fail" : "pass"}>{linkRes.properties.overload_loses_packets ? "yes" : "no"}</td></tr>
              </tbody>
            </table>
            <div className="status">{linkRes.note}</div>
            <div className="status">{linkRes.latency.note}</div>
          </div>
        )}
        <div className="card">
          <h2>AER chain result <VerifyChip kind="golden-model" detail="router also RTL simulated standalone" /></h2>
          {!res && <div className="status">Press Run network.</div>}
          {res && (
            <>
              <div className="metrics" data-testid="aer-metrics">
                <Metric n={res.post_spikes.join(" / ")} l="post spikes per core" />
                <Metric n={res.packets_sent.join(" / ")} l="packets sent per router" />
                <Metric n={res.drops.join(" / ")} l="events lost per router" />
                <Metric n={res.packets_total} l="packets total" />
              </div>
              <div className="status">{res.note} Lost events are counted, not hidden: a source that spikes again before its earlier event was sent merges with it.</div>
              <h3>First packets</h3>
              <table className="vtable" data-testid="aer-packets"><thead><tr><th>cycle</th><th>router</th><th>source</th><th>destination mask</th></tr></thead>
                <tbody>{res.packets.slice(0, 20).map((p, i) => (
                  <tr key={i}><td>{p.cycle}</td><td>{p.router}</td><td>{p.src}</td><td>{p.mask.toString(2).padStart(res.n_neurons, "0")}</td></tr>))}</tbody></table>
            </>
          )}
        </div>
      </div>
    </main>
  );
}

function Metric({ n, l }) { return <div className="metric"><div className="n" style={{ fontSize: 15 }}>{n}</div><div className="l">{l}</div></div>; }
