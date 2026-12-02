import React, { useState } from "react";
import { runJob } from "../api/client.js";
import VerifyChip from "./VerifyChip.jsx";

export default function Assurance() {
  const [sw, setSw] = useState(null);
  const [fm, setFm] = useState(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [prog, setProg] = useState("");
  // MK2: these take ~1 minute (sweep) and run as a job, so the page stays responsive and shows
  // progress instead of a spinner on a blocked request.
  const run = async (which) => {
    setBusy(which); setErr(""); setProg("");
    const t0 = Date.now();
    const onTick = (j) => setProg(`${j.status} ${Math.round((Date.now() - t0) / 1000)}s`);
    try {
      if (which === "sweep") setSw(await runJob("verify_sweep", { seeds: [31, 32] }, { onTick }));
      else setFm(await runJob("verify_formal", {}, { onTick }));
    } catch (e) { setErr(String(e.message || e)); } finally { setBusy(""); setProg(""); }
  };
  const swn = sw ? sw.sweep.results.filter((r) => r.passed).length : 0;
  return (
    <div className="card">
      <h2>Wider checks</h2>
      <div className="status">The configuration sweep runs the RTL at many widths, shifts and crossbar sizes (not only 6/2/4x4) and then breaks the RTL on purpose to prove the checks notice. The formal run proves a few properties for all inputs by induction.</div>
      <button onClick={() => run("sweep")} disabled={!!busy} data-testid="run-sweep">{busy === "sweep" ? "Running (job)..." : "Run configuration sweep"}</button>{" "}
      <button onClick={() => run("formal")} disabled={!!busy} data-testid="run-formal">{busy === "formal" ? "Running (job)..." : "Run formal proofs"}</button>
      {prog && <div className="status" data-testid="job-progress">{prog}</div>}
      {err && <div className="status err">{err}</div>}
      {sw && (
        <div data-testid="sweep-result">
          <h3>Configuration sweep <VerifyChip kind="rtl-simulated" detail={`${sw.sweep.tool} ${sw.sweep.version}`} /></h3>
          <div className={`status ${sw.sweep.status === "pass" ? "ok" : "err"}`}>{sw.sweep.status.toUpperCase()}: {sw.sweep.message}. Mutation check: {sw.mutation.message}.</div>
          <table className="vtable"><thead><tr><th>mutant (deliberately broken RTL)</th><th>testbench</th><th>caught</th></tr></thead>
            <tbody>{sw.mutation.results.map((m) => (<tr key={m.mutant}><td>{m.mutant}</td><td>{m.testbench}</td><td className={m.caught ? "pass" : "fail"}>{m.caught ? "CAUGHT" : "MISSED"}</td></tr>))}</tbody></table>
          <div className="status">{swn} of {sw.sweep.results.length} configuration runs pass. Random stimulus; sizes above 8x8 are not run.</div>
        </div>
      )}
      {fm && (
        <div data-testid="formal-result">
          <h3>Formal proofs <VerifyChip kind="formal" detail={fm.available ? `${fm.tool} ${fm.version}` : ""} /></h3>
          <div className={`status ${fm.status === "pass" ? "ok" : "err"}`}>{fm.status.toUpperCase()}: {fm.message}</div>
          <table className="vtable"><thead><tr><th>property</th><th>claim</th><th>result</th><th>mutants caught</th></tr></thead>
            <tbody>{fm.results.map((r) => (<tr key={r.property}><td>{r.property}</td><td>{r.claim}</td>
              <td className={r.status === "proven" ? "pass" : "fail"}>{r.status}</td>
              <td>{r.mutants.filter((m) => m.caught).length}/{r.mutants.length}</td></tr>))}</tbody></table>
          <div className="status">Holds for all reachable states and inputs of the small configuration named in the claim. Not full functional correctness.</div>
        </div>
      )}
    </div>
  );
}
