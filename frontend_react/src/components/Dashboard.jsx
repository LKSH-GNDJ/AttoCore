import React, { useEffect, useState } from "react";
import { getStatus } from "../api/client.js";
import VerifyChip from "./VerifyChip.jsx";
import Assurance from "./Assurance.jsx";

const LEVEL_KIND = { "device-model": "device-model", "golden-model": "golden-model", "rtl-simulated": "rtl-simulated", synthesised: "synthesised", heuristic: "heuristic", "place-and-route": "place-and-route", formal: "formal" };

export default function Dashboard() {
  const [st, setSt] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => { getStatus().then(setSt).catch((e) => setErr(String(e.message || e))); }, []);
  if (err) return <div className="content"><div className="status err">{err}</div></div>;
  if (!st) return <div className="content"><div className="status">Loading...</div></div>;
  const lv = st.last_verify;
  return (
    <div className="content" style={{ maxWidth: 1100, margin: "0 auto" }}>
      <div className="card">
        <h2>Tools on this server</h2>
        <div className="metrics" data-testid="tools">
          {Object.entries(st.tools).map(([k, t]) => (
            <div className="metric" key={k}>
              <div className="n" style={{ fontSize: 14 }}>{t.available ? `${t.tool} ${t.version}` : "missing"}</div>
              <div className="l">{k}</div>
            </div>
          ))}
        </div>
      </div>
      <div className="card">
        <h2>Last RTL verification seen by this server</h2>
        {lv ? (
          <div className={`status ${lv.status === "pass" ? "ok" : "err"}`} data-testid="last-verify">
            {lv.status.toUpperCase()}: {lv.message} (seeds {lv.seeds.join(", ")}; {new Date(lv.finished_at * 1000).toLocaleString()})
          </div>
        ) : <div className="status" data-testid="last-verify">None yet. Run it from Hardware View. CI runs it on every push.</div>}
        <div className="status"><a href={st.ci_url} target="_blank" rel="noreferrer" style={{ color: "var(--accent)" }}>CI workflow runs</a></div>
      </div>
      <Assurance />
      <div className="card">
        <h2>What is verified, and how</h2>
        <table className="vtable" data-testid="components"><thead><tr><th>component</th><th>scope</th><th>level</th><th>evidence</th></tr></thead>
          <tbody>{st.components.map((c) => (
            <tr key={c.name}><td>{c.name}</td><td>{c.scope}</td>
              <td>{LEVEL_KIND[c.level] ? <VerifyChip kind={LEVEL_KIND[c.level]} /> : <span className="chip">{c.level}</span>}</td>
              <td>{c.evidence}</td></tr>))}</tbody></table>
      </div>
    </div>
  );
}
