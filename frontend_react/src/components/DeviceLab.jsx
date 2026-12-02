import React, { useState, useCallback, useEffect } from "react";
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, ReferenceLine } from "recharts";
import { tcadMos, tcadQuantum, tcadCalibrate, tcadTraps, tcadMosfet } from "../api/client.js";
import VerifyChip from "./VerifyChip.jsx";

const tip = { background: "#ffffff", border: "1px solid #c6cdc8", color: "#1c2528" };
const ax = { fill: "#566368", fontSize: 11 };

export default function DeviceLab({ checkBackend, setStatus, dev, setDev }) {
  const [res, setRes] = useState(null);
  const [view, setView] = useState(null);       // surface potential for the profile plot
  const [busy, setBusy] = useState(false);
  const [q, setQ] = useState(null);
  const [qbusy, setQbusy] = useState(false);
  const [cal, setCal] = useState(null);
  const [calText, setCalText] = useState("");
  const [calUnits, setCalUnits] = useState("uF_cm2");
  const [calBusy, setCalBusy] = useState(false);
  const [calErr, setCalErr] = useState("");
  // MK5: trap-based synapse
  const [tp, setTp] = useState({ et_ev: 0.35, n_pulses: 20, t_pulse_us: 1.0 });
  const [trRes, setTrRes] = useState(null);
  const [trBusy, setTrBusy] = useState(false);
  // MK6: the transistor
  const [mf, setMf] = useState({ l_um: 1.0, mu_cm2_vs: 400, vgs_max: 1.8, t_k: 300 });
  const [mfRes, setMfRes] = useState(null);
  const [mfBusy, setMfBusy] = useState(false);
  const setMfx = (k) => (e) => setMf((x) => ({ ...x, [k]: Number(e.target.value) }));
  const setTr = (k) => (e) => setTp((x) => ({ ...x, [k]: Number(e.target.value) }));
  const set = (k) => (e) => setDev((d) => ({ ...d, [k]: k === "gate" ? e.target.value : Number(e.target.value) }));
  const na = Math.pow(10, dev.na_exp);

  const run = useCallback(async (psis_view = null) => {
    if (!(await checkBackend())) return;
    setBusy(true);
    try {
      const d = await tcadMos({ na_cm3: na, tox_nm: dev.tox_nm, gate: dev.gate, psis_view });
      setRes(d); setView(d.profile.psis);
      setStatus({ message: `Backend: connected -- MOS solved: Vt = ${d.vt_numeric.toFixed(3)} V`, error: false });
    } catch (e) { setStatus({ message: String(e.message || e), error: true }); }
    finally { setBusy(false); }
  }, [na, dev, checkBackend, setStatus]);

  const runQ = useCallback(async () => {
    if (!(await checkBackend())) return;
    setQbusy(true);
    try {
      const d = await tcadQuantum({ na_cm3: na, tox_nm: dev.tox_nm, gate: dev.gate });
      setQ(d);
      setStatus({ message: `Backend: connected -- Schrodinger-Poisson: dVt = ${d.delta_vt_V == null ? "n/a" : (d.delta_vt_V * 1000).toFixed(1) + " mV"}`, error: false });
    } catch (e) { setStatus({ message: String(e.message || e), error: true }); }
    finally { setQbusy(false); }
  }, [na, dev, checkBackend, setStatus]);

  const runCal = useCallback(async () => {
    if (!(await checkBackend())) return;
    setCalBusy(true); setCalErr("");
    try { setCal(await tcadCalibrate({ csv: calText, units: calUnits, gate: dev.gate })); }
    catch (e) { setCal(null); setCalErr(String(e.message || e)); }
    finally { setCalBusy(false); }
  }, [calText, calUnits, dev.gate, checkBackend]);
  const runTraps = useCallback(async () => {
    if (!(await checkBackend())) return;
    setTrBusy(true);
    try {
      const d = await tcadTraps({
        na_cm3: na, tox_nm: dev.tox_nm, gate: dev.gate,
        et_ev: tp.et_ev, n_pulses: tp.n_pulses, t_pulse_s: tp.t_pulse_us * 1e-6, t_gap_s: tp.t_pulse_us * 1e-6,
      });
      setTrRes(d);
      setStatus({ message: `Backend: connected -- trap synapse: tau = ${(d.train.tau_high_s * 1e9).toFixed(0)} ns, G/G0 to ${d.train.g_over_g0_max.toFixed(2)}`, error: false });
    } catch (e) { setStatus({ message: String(e.message || e), error: true }); }
    finally { setTrBusy(false); }
  }, [na, dev, tp, checkBackend, setStatus]);
  const runMosfet = useCallback(async () => {
    if (!(await checkBackend())) return;
    setMfBusy(true);
    try {
      const d = await tcadMosfet({ na_cm3: na, tox_nm: dev.tox_nm, gate: dev.gate, ...mf });
      setMfRes(d);
      setStatus({ message: `Backend: connected -- MOSFET: Vt = ${d.scalars.vt.toFixed(3)} V, Ion = ${(d.scalars.i_on_a * 1e6).toFixed(0)} uA, ${d.scalars.on_off_decades.toFixed(1)} decades`, error: false });
    } catch (e) { setStatus({ message: String(e.message || e), error: true }); }
    finally { setMfBusy(false); }
  }, [na, dev, mf, checkBackend, setStatus]);
  const onFile = (e) => { const f = e.target.files[0]; if (f) f.text().then(setCalText); };
  const calRows = cal ? cal.data.vg.map((v, i) => ({ vg: v, data: cal.data.c[i], fit: cal.fit.c[i] })).sort((a, b) => a.vg - b.vg) : [];

  const qcv = q ? q.psis.map((_, i) => ({ vg: Number(q.vg_quantum[i].toFixed(3)), cq: Number(q.c_quantum[i].toFixed(4)), cc: Number(q.c_classical[i].toFixed(4)) })).sort((a, b) => a.vg - b.vg) : [];
  const qprof = q ? q.profile.x_nm.map((x, i) => ({ x: Number(x.toFixed(2)), nq: q.profile.n_quantum[i], nc: q.profile.n_classical[i] })).filter((p) => p.x <= 12) : [];
  const qPass = q ? q.checks.filter((c) => c.pass).length : 0;

  const cv = res ? res.vg.map((v, i) => ({ vg: Number(v.toFixed(3)), c: Number(res.c_over_cox[i].toFixed(4)), q: Number(res.qs_uC_cm2[i].toFixed(4)), psis: res.psis[i] })) : [];
  const prof = res ? res.profile.x_nm.map((x, i) => ({ x: Number(x.toFixed(2)), psi: res.profile.psi[i] })).filter((p) => p.x <= 4 * res.params.wdmax_nm) : [];
  const nPass = res ? res.checks.filter((c) => c.pass).length : 0;

  return (
    <main>
      <div className="panel">
        <div className="card">
          <h2>Device Lab: MOS capacitor</h2>
          <label>Doping Na: <span className="val">1e{dev.na_exp.toFixed(1)} cm^-3</span></label>
          <input aria-label="na" type="range" min={15} max={18} step={0.1} value={dev.na_exp} onChange={set("na_exp")} />
          <label>Oxide thickness tox: <span className="val">{dev.tox_nm} nm</span></label>
          <input aria-label="tox" type="range" min={0.5} max={10} step={0.5} value={dev.tox_nm} onChange={set("tox_nm")} />
          <label>Gate</label>
          <select aria-label="gate" value={dev.gate} onChange={set("gate")}>
            <option value="npoly">n+ poly</option><option value="midgap">midgap metal</option>
          </select>
          <button onClick={() => run(null)} disabled={busy} data-testid="run-mos">{busy ? "Solving..." : "Solve"}</button>
          {res && (
            <>
              <label>Profile at surface potential: <span className="val">{(view ?? 0).toFixed(2)} V</span></label>
              <input aria-label="psis" type="range" min={-0.3} max={2 * res.params.phif + 0.2} step={0.01} value={view ?? 0}
                     onChange={(e) => setView(Number(e.target.value))} onMouseUp={() => run(view)} onKeyUp={() => run(view)} />
            </>
          )}
          <button onClick={runQ} disabled={qbusy} data-testid="run-sp">{qbusy ? "Solving..." : "Solve quantum (Schrodinger-Poisson)"}</button>
          <h3 style={{ marginTop: 14 }}>MOSFET (I-V)</h3>
          <label>Channel length: <span className="val">{mf.l_um.toFixed(2)} um</span></label>
          <input aria-label="lch" type="range" min={0.1} max={5} step={0.05} value={mf.l_um} onChange={setMfx("l_um")} />
          <label>Mobility: <span className="val">{mf.mu_cm2_vs} cm2/Vs</span></label>
          <input aria-label="mu" type="range" min={100} max={800} step={50} value={mf.mu_cm2_vs} onChange={setMfx("mu_cm2_vs")} />
          <label>Vgs range: <span className="val">{mf.vgs_max.toFixed(1)} V</span></label>
          <input aria-label="vgsmax" type="range" min={0.6} max={3} step={0.1} value={mf.vgs_max} onChange={setMfx("vgs_max")} />
          <label>Temperature: <span className="val">{mf.t_k} K</span></label>
          <input aria-label="temp" type="range" min={200} max={500} step={10} value={mf.t_k} onChange={setMfx("t_k")} />
          <button onClick={runMosfet} disabled={mfBusy} data-testid="run-mosfet">{mfBusy ? "Solving..." : "Sweep the transistor"}</button>
          <div className="status">Gradual channel: charge sheet, exponential subthreshold. MK11 adds velocity saturation and DIBL, so short channels are modelled down to 0.1 um — below that 2D electrostatics dominate and the model refuses rather than extrapolating. MK43 adds temperature: Vt falls, mobility and v_sat fall, the swing widens to 60·T/300 mV/dec. No gate leakage, no self-heating.</div>

          <h3 style={{ marginTop: 14 }}>Trap-based synapse</h3>
          <label>Trap depth E<sub>t</sub> below E<sub>c</sub>: <span className="val">{tp.et_ev.toFixed(2)} eV</span></label>
          <input aria-label="et" type="range" min={0.1} max={0.7} step={0.05} value={tp.et_ev} onChange={setTr("et_ev")} />
          <label>Write pulses: <span className="val">{tp.n_pulses}</span></label>
          <input aria-label="npulses" type="range" min={1} max={60} value={tp.n_pulses} onChange={setTr("n_pulses")} />
          <label>Pulse width: <span className="val">{tp.t_pulse_us.toFixed(2)} us</span></label>
          <input aria-label="tpulse" type="range" min={0.1} max={5} step={0.1} value={tp.t_pulse_us} onChange={setTr("t_pulse_us")} />
          <button onClick={runTraps} disabled={trBusy} data-testid="run-traps">{trBusy ? "Solving..." : "Pulse the synapse"}</button>
          <div className="status">Interface traps with capture and emission times, driven by the surface potential this solver returns. Detailed balance is built in, so the steady state is the Fermi-Dirac occupancy rather than a fitted curve.</div>
          <div className="status">1D Poisson, Boltzmann statistics, 300 K, ni = 1e10 cm^-3, no quantum effects, zero fixed charge.</div>
        </div>
      </div>
      <div className="content">
        <div className="card">
          <h2>Result <VerifyChip kind="device-model" detail="1D Poisson" /></h2>
          {res ? (
            <div className="metrics" data-testid="mos-metrics">
              <Metric n={`${res.vt_numeric.toFixed(3)} V`} l="Vt (numeric, psi_s = 2 phiF)" />
              <Metric n={`${res.vt_analytic.toFixed(3)} V`} l="Vt (analytic)" />
              <Metric n={`${(res.params.phif).toFixed(3)} V`} l="phiF" />
              <Metric n={`${res.params.wdmax_nm.toFixed(0)} nm`} l="max depletion width" />
            </div>
          ) : <div className="status">Press Solve.</div>}
        </div>
        {res && (
          <>
            <div className="card">
              <h2>Potential profile psi(x) <VerifyChip kind="device-model" /></h2>
              <ResponsiveContainer width="100%" height={200}>
                <LineChart data={prof}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#d5dad7" />
                  <XAxis dataKey="x" type="number" tick={ax} label={{ value: "depth into Si (nm)", fill: "#566368", fontSize: 11, position: "insideBottom", offset: -2 }} />
                  <YAxis tick={ax} /><Tooltip contentStyle={tip} />
                  <ReferenceLine x={res.params.wdmax_nm} stroke="#7d5510" strokeDasharray="4 3" label={{ value: "analytic Wdmax", fill: "#7d5510", fontSize: 10 }} />
                  <Line dataKey="psi" stroke="#2b5f8e" dot={false} strokeWidth={2} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
              <div className="status">Band bending psi (V) at psi_s = {res.profile.psis.toFixed(2)} V. Dashed line: analytic maximum depletion width.</div>
            </div>
            <div className="card">
              <h2>Quasi-static C-V <VerifyChip kind="device-model" /></h2>
              <ResponsiveContainer width="100%" height={200}>
                <LineChart data={cv}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#d5dad7" />
                  <XAxis dataKey="vg" type="number" domain={["dataMin", "dataMax"]} tick={ax} label={{ value: "Vg (V)", fill: "#566368", fontSize: 11, position: "insideBottom", offset: -2 }} />
                  <YAxis domain={[0, 1.05]} tick={ax} /><Tooltip contentStyle={tip} />
                  <ReferenceLine x={res.vt_numeric} stroke="#a23e6b" strokeDasharray="4 3" label={{ value: "Vt", fill: "#a23e6b", fontSize: 10 }} />
                  <Line dataKey="c" name="C/Cox" stroke="#6e5494" dot={false} strokeWidth={2} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
            <div className="card">
              <h2>Checks against closed-form theory ({nPass}/{res.checks.length} pass) <VerifyChip kind="device-model" /></h2>
              <table className="vtable" data-testid="mos-checks"><thead><tr><th>check</th><th>numeric</th><th>analytic / ref</th><th>error</th><th>limit</th><th></th></tr></thead>
                <tbody>{res.checks.map((c) => (
                  <tr key={c.name}><td>{c.name}</td><td>{fmt(c.numeric)}</td><td>{fmt(c.analytic)}</td>
                    <td>{c.value.toExponential(2)}</td><td>{c.limit}</td><td className={c.pass ? "pass" : "fail"}>{c.pass ? "PASS" : "FAIL"}</td></tr>
                ))}</tbody></table>
              <div className="status">{res.note}</div>
            </div>
          </>
        )}
        {q && (
          <>
            <div className="card">
              <h2>Quantum confinement <VerifyChip kind="device-model" detail="Schrodinger-Poisson" /></h2>
              <div className="metrics" data-testid="sp-metrics">
                <Metric n={q.delta_vt_V == null ? "n/a" : `${(q.delta_vt_V * 1000).toFixed(1)} mV`} l="delta Vt (quantum - classical)" />
                <Metric n={`${q.profile.centroid_quantum_nm.toFixed(2)} nm`} l="electron centroid (quantum)" />
                <Metric n={`${q.profile.centroid_classical_nm.toFixed(2)} nm`} l="electron centroid (classical)" />
                <Metric n={`${q.sp_iterations.max}`} l="max SP iterations" />
              </div>
              <div className="status">Delta Vt is taken at equal inversion charge: the Vg at which the quantum electron sheet density equals the classical one at psi_s = 2 phiF.</div>
            </div>
            <div className="card">
              <h2>Electron density near the interface (psi_s = {q.profile.psis.toFixed(2)} V)</h2>
              <ResponsiveContainer width="100%" height={200}>
                <LineChart data={qprof}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#d5dad7" />
                  <XAxis dataKey="x" type="number" tick={ax} label={{ value: "depth into Si (nm)", fill: "#566368", fontSize: 11, position: "insideBottom", offset: -2 }} />
                  <YAxis tick={ax} tickFormatter={(v) => v.toExponential(0)} /><Tooltip contentStyle={tip} />
                  <Line dataKey="nc" name="classical" stroke="#7d5510" dot={false} strokeWidth={2} isAnimationActive={false} />
                  <Line dataKey="nq" name="quantum" stroke="#2e7452" dot={false} strokeWidth={2} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
              <div className="status">Classical charge piles up at the interface; the quantum wavefunction is zero there, so the peak moves inward.</div>
            </div>
            <div className="card">
              <h2>C-V: quantum vs classical</h2>
              <ResponsiveContainer width="100%" height={200}>
                <LineChart data={qcv}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#d5dad7" />
                  <XAxis dataKey="vg" type="number" domain={["dataMin", "dataMax"]} tick={ax} />
                  <YAxis domain={[0, 1.05]} tick={ax} /><Tooltip contentStyle={tip} />
                  <Line dataKey="cc" name="classical" stroke="#7d5510" dot={false} strokeWidth={2} isAnimationActive={false} />
                  <Line dataKey="cq" name="quantum" stroke="#2e7452" dot={false} strokeWidth={2} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
              <div className="status">Accumulation and depletion are classical in both curves (holes are not quantised here).</div>
            </div>
            <div className="card">
              <h2>Subbands</h2>
              <table className="vtable"><thead><tr><th>valley</th><th>#</th><th>E - EF (meV)</th><th>n2D (cm^-2)</th></tr></thead>
                <tbody>{q.profile.subbands.map((s) => (<tr key={s.valley + s.index}><td>{s.valley}</td><td>{s.index}</td><td>{s.E_meV.toFixed(1)}</td><td>{s.n2d_cm2.toExponential(2)}</td></tr>))}</tbody></table>
            </div>
            <div className="card">
              <h2>Quantum checks ({qPass}/{q.checks.length} pass) <VerifyChip kind="device-model" /></h2>
              <table className="vtable" data-testid="sp-checks"><thead><tr><th>check</th><th>numeric</th><th>analytic / ref</th><th>error</th><th>limit</th><th></th></tr></thead>
                <tbody>{q.checks.map((c) => (
                  <tr key={c.name}><td>{c.name}</td><td>{fmt(c.numeric)}</td><td>{fmt(c.analytic)}</td>
                    <td>{c.value.toExponential(2)}</td><td>{c.limit}</td><td className={c.pass ? "pass" : "fail"}>{c.pass ? "PASS" : "FAIL"}</td></tr>
                ))}</tbody></table>
              <div className="status">{q.note}</div>
            </div>
          </>
        )}
        <div className="card">
          <h2>Fit to your C-V data <VerifyChip kind="device-model" detail="fitting tool" /></h2>
          <div className="status">Paste or load two columns: gate voltage (V) and capacitance. Fits Na, tox and a voltage offset of the classical model. No measured data ships with AttoSpike, so nothing is calibrated until you supply some.</div>
          <textarea aria-label="cv-data" rows={5} style={{ width: "100%" }} value={calText} onChange={(e) => setCalText(e.target.value)} placeholder={"vg,c\n-1.0,1.70\n..."} />
          <input type="file" accept=".csv,.txt" onChange={onFile} aria-label="cv-file" />
          <select aria-label="cv-units" value={calUnits} onChange={(e) => setCalUnits(e.target.value)}>
            <option value="uF_cm2">C in uF/cm^2</option><option value="c_over_cox">C / Cox (normalised)</option>
          </select>
          <button onClick={runCal} disabled={calBusy || calText.length < 10} data-testid="run-cal">{calBusy ? "Fitting (about 10 s)..." : "Fit"}</button>
          {calErr && <div className="status err" data-testid="cal-error">{calErr}</div>}
          {cal && (
            <div data-testid="cal-result">
              <div className="metrics">
                <Metric n={`${cal.params.na_cm3.toExponential(2)} cm^-3`} l={`Na${cal.std_err ? ` (+/- ${cal.std_err.log10_na.toFixed(2)} dex)` : ""}`} />
                <Metric n={`${cal.params.tox_nm.toFixed(2)} nm`} l={`tox${cal.std_err ? ` (+/- ${cal.std_err.tox_nm.toFixed(3)})` : ""}`} />
                <Metric n={`${(cal.params.dv_V * 1000).toFixed(0)} mV`} l="gate-voltage offset" />
                <Metric n={`${(cal.rms_rel * 100).toFixed(2)} %`} l="rms residual (of max C)" />
              </div>
              {cal.warnings.map((w) => <div className="status err" key={w}>{w}</div>)}
              <ResponsiveContainer width="100%" height={200}>
                <LineChart data={calRows}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#d5dad7" />
                  <XAxis dataKey="vg" type="number" domain={["dataMin", "dataMax"]} tick={ax} />
                  <YAxis tick={ax} /><Tooltip contentStyle={tip} />
                  <Line dataKey="data" name="your data" stroke="#7d5510" dot={{ r: 2 }} strokeWidth={0} isAnimationActive={false} />
                  <Line dataKey="fit" name="fit" stroke="#2e7452" dot={false} strokeWidth={2} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
              <div className="status">{cal.note}</div>
            </div>
          )}
        </div>

        {mfRes && (
          <>
            <div className="card">
              <h2>MOSFET <VerifyChip kind="device-model" detail="gradual channel" /></h2>
              <div className="metrics" data-testid="mosfet-metrics">
                <Metric n={`${mfRes.scalars.vt.toFixed(3)} V`} l="Vt" />
                <Metric n={`${mfRes.scalars.on_off_decades.toFixed(1)}`} l="decades on/off" />
                <Metric n={`${(mfRes.scalars.i_on_a * 1e6).toFixed(0)} uA`} l="Ion" />
                <Metric n={`${(mfRes.scalars.gm_max_s * 1e6).toFixed(0)} uS`} l="peak gm" />
              </div>
              <ResponsiveContainer width="100%" height={210}>
                <LineChart data={mfRes.idvg.map((q) => ({ vgs: Number(q.vgs.toFixed(3)), id: q.id, log: Math.log10(Math.max(q.id, 1e-18)) }))}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#d5dad7" />
                  <XAxis dataKey="vgs" type="number" tick={ax} label={{ value: "Vgs (V)", fill: "#566368", fontSize: 11, position: "insideBottom", offset: -2 }} />
                  <YAxis tick={ax} label={{ value: "log10 Id (A)", fill: "#566368", fontSize: 11, angle: -90 }} />
                  <Tooltip contentStyle={tip} />
                  <Line dataKey="log" name="log10 Id" stroke="#2b5f8e" dot={false} strokeWidth={2} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
              <div className="status">Subthreshold slope {(((mfRes.params.n * 0.02585 * Math.log(10)) * 1000)).toFixed(0)} mV/decade at n = {mfRes.params.n.toFixed(3)}. Vt includes a stated +0.45 V flat-band offset standing in for the channel implant this model does not have.
                {mfRes.validity.short_channel && <> Velocity saturation: Ec·L = {mfRes.validity.short_channel.ec_l_v.toFixed(2)} V; DIBL eta = {mfRes.validity.short_channel.eta_at_this_length.toFixed(4)}.</>}</div>
            </div>
            <div className="card">
              <h2>Output characteristics</h2>
              <ResponsiveContainer width="100%" height={210}>
                <LineChart data={mfRes.idvd[0].points.map((_, i) => ({
                  vds: Number(mfRes.idvd[0].points[i].vds.toFixed(3)),
                  a: mfRes.idvd[0].points[i].id * 1e3,
                  b: mfRes.idvd[1].points[i].id * 1e3,
                  c: mfRes.idvd[2].points[i].id * 1e3,
                }))}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#d5dad7" />
                  <XAxis dataKey="vds" type="number" tick={ax} label={{ value: "Vds (V)", fill: "#566368", fontSize: 11, position: "insideBottom", offset: -2 }} />
                  <YAxis tick={ax} label={{ value: "Id (mA)", fill: "#566368", fontSize: 11, angle: -90 }} />
                  <Tooltip contentStyle={tip} />
                  <Line dataKey="a" name={`Vgs = ${mfRes.idvd[0].vgs.toFixed(2)} V`} stroke="#2b5f8e" dot={false} strokeWidth={2} isAnimationActive={false} />
                  <Line dataKey="b" name={`Vgs = ${mfRes.idvd[1].vgs.toFixed(2)} V`} stroke="#2e7452" dot={false} strokeWidth={2} isAnimationActive={false} />
                  <Line dataKey="c" name={`Vgs = ${mfRes.idvd[2].vgs.toFixed(2)} V`} stroke="#7d5510" dot={false} strokeWidth={2} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
              <div className="status">
                Vt spread of {mfRes.spread.sigma_vt_mv.toFixed(0)} mV gives {(mfRes.spread.subthreshold.relative_spread * 100).toFixed(0)} %
                on-current spread below threshold and {(mfRes.spread.above_threshold.relative_spread * 100).toFixed(1)} % above it:
                the same device spread the Variability screen turns into a weight spread, derived here from the transistor.
              </div>
            </div>
            <div className="card">
              <h2>MOSFET checks <VerifyChip kind="device-model" /></h2>
              <table className="vtable" data-testid="mosfet-checks"><thead><tr><th>check</th><th>numeric</th><th>reference</th><th>result</th></tr></thead>
                <tbody>{mfRes.checks.map((c) => (
                  <tr key={c.name}><td>{c.name}</td><td>{fmt(c.numeric)}</td><td>{fmt(c.analytic)}</td>
                    <td className={c.pass ? "pass" : "fail"}>{c.pass ? "PASS" : "FAIL"}</td></tr>))}</tbody>
              </table>
              <div className="status">{mfRes.note}</div>
            </div>
          </>
        )}
        {trRes && (
          <>
            <div className="card">
              <h2>Trap synapse <VerifyChip kind="device-model" detail="capture / emission" /></h2>
              <div className="metrics" data-testid="trap-metrics">
                <Metric n={`${(trRes.train.tau_high_s * 1e9).toFixed(0)} ns`} l="write time constant" />
                <Metric n={trRes.train.f_high.toFixed(3)} l="steady occupancy at write bias" />
                <Metric n={`${trRes.train.g_over_g0_max.toFixed(2)}x`} l="conductance after the train" />
                <Metric n={`${trRes.train.g_over_g0_end.toFixed(2)}x`} l="after decay" />
              </div>
              <ResponsiveContainer width="100%" height={200}>
                <LineChart data={trRes.train.trajectory.map((q, i) => ({ i, g: q.g_over_g0, f: q.f }))}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#d5dad7" />
                  <XAxis dataKey="i" tick={ax} label={{ value: "half-pulse (write, gap)", fill: "#566368", fontSize: 11, position: "insideBottom", offset: -2 }} />
                  <YAxis tick={ax} />
                  <Tooltip contentStyle={tip} />
                  <Line dataKey="g" name="G/G0" stroke="#2b5f8e" dot={false} strokeWidth={2} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
              <div className="status">
                Gate voltage for the write bias: {trRes.train.vg_high.toFixed(2)} V (from the same solve, so it can be
                checked against the C-V curve above). Surface potential {trRes.train.psi_s_high.toFixed(2)} V, i.e. weak
                inversion: at strong inversion the direct capture rate switches a trap in under a nanosecond.
              </div>
            </div>
            <div className="card">
              <h2>Trap checks <VerifyChip kind="device-model" /></h2>
              <table className="vtable" data-testid="trap-checks"><thead><tr><th>check</th><th>numeric</th><th>reference</th><th>result</th></tr></thead>
                <tbody>{trRes.checks.map((c) => (
                  <tr key={c.name}><td>{c.name}</td>
                    <td>{typeof c.numeric === "number" ? fmt(c.numeric) : Array.isArray(c.numeric) ? c.numeric.map(fmt).join(" .. ") : String(c.numeric)}</td>
                    <td>{typeof c.analytic === "number" ? fmt(c.analytic) : Array.isArray(c.analytic) ? c.analytic.map(fmt).join(" .. ") : String(c.analytic)}</td>
                    <td className={c.pass ? "pass" : "fail"}>{c.pass ? "PASS" : "FAIL"}</td></tr>))}</tbody>
              </table>
              <div className="status">{trRes.note}</div>
            </div>
          </>
        )}
      </div>
    </main>
  );
}

const fmt = (v) => (Math.abs(v) >= 1e-3 && Math.abs(v) < 1e4 ? v.toFixed(4) : v.toExponential(3));
function Metric({ n, l }) { return <div className="metric"><div className="n" style={{ fontSize: 15 }}>{n}</div><div className="l">{l}</div></div>; }
