import React, { useState, useCallback } from "react";
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Legend } from "recharts";
import {
  tcadConsistency, tcadShortChannel, runBenchmarkTraps, runBenchmarkKnobs, runBenchmarkKnobsVg,
  fitIv, ivStudy, runJob, errorBudget, identifyFit,
} from "../api/client.js";
import VerifyChip from "./VerifyChip.jsx";

const tip = { background: "#ffffff", border: "1px solid #c6cdc8", color: "#1c2528" };
const ax = { fill: "#566368", fontSize: 11 };

/**
 * Device Chain (MK26): the device-side layers that had endpoints but no screen.
 *
 * Everything here answers the PRD's first user - "if I change Na, tox or the trap density, what happens to
 * the core's accuracy?" - and the reviewer's - "do the three models agree?" - with a number and a label.
 */
export default function DeviceChain({ checkBackend, setStatus }) {
  const [cons, setCons] = useState(null);
  const [traps, setTraps] = useState(null);
  const [knobsPsi, setKnobsPsi] = useState(null);
  const [knobsVg, setKnobsVg] = useState(null);
  const [shortch, setShortch] = useState(null);
  const [busy, setBusy] = useState(false);
  // MK26: the calibration card. A user pastes a measured table here - it is the only place in the product
  // where their own data can enter.
  const [csv, setCsv] = useState("");
  const [ivRes, setIvRes] = useState(null);
  const [ivStudyRes, setIvStudyRes] = useState(null);
  const [recoverRes, setRecoverRes] = useState(null);
  const [calBusy, setCalBusy] = useState(false);
  const [budgetRes, setBudgetRes] = useState(null);   // MK53: the error budget
  const [identRes, setIdentRes] = useState(null);     // MK54: what the table determines

  const runCal = useCallback(async (kind) => {
    if (!(await checkBackend())) return;
    setCalBusy(true);
    try {
      if (kind === "budget") {
        // MK53: the error budget - how each measurement error propagates. Reachable only from its own button.
        setBudgetRes(await errorBudget());
      } else if (kind === "identify") {
        // MK54/MK70: what this table determines, and whether the oxide or the table is the limit.
        setIdentRes(await identifyFit({ csv, tox_nm: 2.0, tox_uncertainty_pct: 10 }));
      } else if (kind === "fit") {
        const r = await fitIv({ csv, vds: 1.0 });
        setIvRes(r);
        setStatus({ message: `I-V fit: Na ${r.params.na_cm3.toExponential(2)}, mu ${r.params.mu_cm2_vs.toFixed(0)} cm2/Vs`, error: false });
      } else if (kind === "study") {
        const r = await ivStudy();
        setIvStudyRes(r);
        setStatus({ message: `I-V study: ${r.checks.filter((c) => c.pass).length}/${r.checks.length} checks`, error: false });
      } else {
        // MK34: this fit takes ~50 s. It is submitted as a JOB so the request returns immediately and the
        // button does not look like a hung browser.
        const r = await runJob("calibrate_recover", { noise_pct: 1.0, seed: 3 });
        setRecoverRes(r);
        setStatus({ message: `Recovery: Na error ${Math.abs(r.error.log10_na_dex).toFixed(4)} dex at 1 % noise`, error: false });
      }
    } catch (e) { setStatus({ message: String(e.message || e), error: true }); }
    finally { setCalBusy(false); }
  }, [csv, checkBackend, setStatus]);

  const run = useCallback(async () => {
    if (!(await checkBackend())) return;
    setBusy(true); setCons(null); setTraps(null); setKnobsPsi(null); setKnobsVg(null); setShortch(null);
    try {
      const [c, t, kp, kv, sc] = await Promise.all([
        tcadConsistency(), runBenchmarkTraps({ draws: 1 }), runBenchmarkKnobs({}),
        runBenchmarkKnobsVg({}), tcadShortChannel({}),
      ]);
      setCons(c); setTraps(t); setKnobsPsi(kp); setKnobsVg(kv); setShortch(sc);
      const passing = [c, t, kp, kv, sc].reduce((n, r) => n + r.checks.filter((x) => x.pass).length, 0);
      const total = [c, t, kp, kv, sc].reduce((n, r) => n + r.checks.length, 0);
      setStatus({ message: `Device chain: ${passing}/${total} checks pass`, error: false });
    } catch (e) { setStatus({ message: String(e.message || e), error: true }); }
    finally { setBusy(false); }
  }, [checkBackend, setStatus]);

  const trapCurve = traps ? traps.rows.map((r) => ({
    nt: Number(Math.log10(r.nt_cm2).toFixed(1)),
    acc: Number((r.accuracy_mean * 100).toFixed(1)),
    spread: Number(r.weight_std.toFixed(2)),
  })) : [];

  const vgCurve = knobsVg ? knobsVg.rows.map((r) => ({
    label: `1e${Math.log10(r.na_cm3).toFixed(0)}/${r.tox_nm}nm`,
    spread: Number(r.weight_std.toFixed(2)),
  })) : [];

  const checks = (res) => res && (
    <div className="status">
      {res.checks.map((c) => (
        <span key={c.name}>{c.pass ? "PASS" : "FAIL"} {c.name}. </span>
      ))}
    </div>
  );

  return (
    <main>
      <div className="panel">
        <div className="card">
          <h2>Device chain: from doping and traps to accuracy</h2>
          <div className="status">
            Eight releases of device work (MK12-MK25) were reachable only from the API until this tab. Every
            number here carries the level at which it was obtained.
          </div>
          <button onClick={run} disabled={busy}>{busy ? "running..." : "Run the device chain"}</button>
          <VerifyChip level="device-model" />
        </div>

        {cons && (
          <div className="card">
            <h3>Cross-model consistency</h3>
            <div className="status">
              The capacitor solve, the transistor model and the short-channel analysis describe the same
              device. Their thresholds differ by the stated flat-band offset and nothing else.
            </div>
            <table>
              <thead>
                <tr><th>Na (cm⁻³)</th><th>tox (nm)</th><th>Vt capacitor</th><th>Vt transistor</th><th>difference</th></tr>
              </thead>
              <tbody>
                {cons.overlap.map((r) => (
                  <tr key={`${r.na_cm3}-${r.tox_nm}`}>
                    <td>1e{Math.log10(r.na_cm3).toFixed(0)}</td><td>{r.tox_nm}</td>
                    <td>{r.vt_capacitor.toFixed(4)}</td><td>{r.vt_transistor.toFixed(4)}</td>
                    <td>{r.vt_difference.toFixed(6)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {checks(cons)}
          </div>
        )}

        {traps && (
          <div className="card">
            <h3>Accuracy against trap density</h3>
            <div className="status">
              Weights built from differential pairs of trap-based devices. Traps set the programmable
              conductance range, so a thin population leaves the weights below one quantisation level.
            </div>
            <ResponsiveContainer width="100%" height={240}>
              <LineChart data={trapCurve} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
                <CartesianGrid stroke="#dce1de" />
                <XAxis dataKey="nt" stroke="#566368" tick={ax} unit=" log10"
                       label={{ value: "log10 trap density (cm⁻²)", fill: "#566368", fontSize: 11, position: "insideBottom", offset: -4 }} />
                <YAxis stroke="#566368" tick={ax} domain={[0, 100]} unit=" %" />
                <Tooltip contentStyle={tip} />
                <Legend />
                <Line type="monotone" dataKey="acc" name="accuracy %" stroke="#2b5f8e" dot />
              </LineChart>
            </ResponsiveContainer>
            {checks(traps)}
          </div>
        )}

        {knobsPsi && knobsVg && (
          <div className="card">
            <h3>Which knobs are live: surface-potential drive vs gate-voltage drive</h3>
            <div className="status">
              Under surface-potential drive (the model default) doping and oxide are inert at 1 V because every
              trap is full. Driven by gate voltage they are both live — the same device, a different interface.
            </div>
            <table>
              <thead><tr><th>bias</th><th>knob</th><th>value</th><th>weight spread</th></tr></thead>
              <tbody>
                {knobsPsi.rows.filter((r) => r.psi_write === 1.0).map((r, i) => (
                  <tr key={i}><td>{r.psi_write} V (psi)</td><td>{r.knob}</td>
                    <td>{r.knob === "na_cm3" ? `1e${Math.log10(r.value).toFixed(0)}` : r.value}</td>
                    <td>{r.weight_std.toFixed(2)}</td></tr>
                ))}
              </tbody>
            </table>
            <ResponsiveContainer width="100%" height={200}>
              <LineChart data={vgCurve} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
                <CartesianGrid stroke="#dce1de" />
                <XAxis dataKey="label" stroke="#566368" tick={{ ...ax, fontSize: 9 }} />
                <YAxis stroke="#566368" tick={ax} />
                <Tooltip contentStyle={tip} />
                <Line type="monotone" dataKey="spread" name="weight spread (gate drive)" stroke="#2e7452" dot />
              </LineChart>
            </ResponsiveContainer>
            {checks(knobsVg)}
          </div>
        )}

        <div className="card">
          <h3>Calibration: paste a table and fit it</h3>
          <div className="status">
            Two columns, comma or space separated: Vg (V) and the measured value. Paste a C-V or an Id-Vg
            table. <strong>No measured data ships with AttoSpike</strong> - these buttons fit whatever you give
            them, and the recovery runs below fit synthetic data to show what the fitter can do before you
            trust it with yours.
          </div>
          <textarea aria-label="table" rows={5} style={{ width: "100%", fontFamily: "monospace", fontSize: 12 }}
                    value={csv} onChange={(e) => setCsv(e.target.value)}
                    placeholder={"vg,id\n0.2,1.2e-9\n0.4,8.0e-8\n..."} />
          <button onClick={() => runCal("fit")} disabled={calBusy || csv.trim().length < 10}>Fit I-V</button>
          <button onClick={() => runCal("budget")} disabled={calBusy}>How good must my table be?</button>
          <button onClick={() => runCal("identify")} disabled={calBusy || csv.trim().length < 10}>
            What limits this fit?
          </button>
          <button onClick={() => runCal("study")} disabled={calBusy}>I-V recovery study (5 cases)</button>
          <button onClick={() => runCal("recover")} disabled={calBusy}>C-V recovery, 1 % noise (job, ~50 s)</button>
          {identRes && (
            <div style={{ marginTop: 10 }}>
              <h3>What limits this fit?</h3>
              <div className="status">{identRes.verdict}</div>
              <div className="status">
                the table pins Na to {identRes.profile_half_width_dex} dex; your oxide uncertainty moves it by{" "}
                {identRes.tox_band.na_dex_at_thin_oxide} to {identRes.tox_band.na_dex_at_thick_oxide} dex
              </div>
              <div className="status">{identRes.not_detectable}</div>
            </div>
          )}
          {budgetRes && (
            <div style={{ marginTop: 10 }}>
              <h3>How good must my table be?</h3>
              <div className="status">{budgetRes.headline}</div>
              <table>
                <thead><tr><th>error introduced</th><th>Na (dex)</th><th>mobility</th><th>residual</th></tr></thead>
                <tbody>
                  {budgetRes.rows.map((r) => (
                    <tr key={r.case}>
                      <td>{r.case}</td><td>{r.na_dex.toFixed(3)}</td>
                      <td>{r.mu_pct.toFixed(1)}%</td><td>{r.rms_dex.toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {ivRes && (
            <div className="status">
              Na = {ivRes.params.na_cm3.toExponential(3)} cm⁻³, tox = {ivRes.params.tox_nm} nm,
              mobility = {ivRes.params.mu_cm2_vs.toFixed(1)} cm²/Vs, residual {ivRes.rms_dex.toExponential(2)} dex.
              {ivRes.warnings && ivRes.warnings.map((w) => <span key={w}> {w}</span>)}
            </div>
          )}
          {ivStudyRes && (
            <table>
              <thead><tr><th>case</th><th>Na error (dex)</th><th>mobility error</th><th>rms</th></tr></thead>
              <tbody>
                {ivStudyRes.rows.map((r) => (
                  <tr key={r.case}><td>{r.case}</td><td>{r.error.log10_na_dex.toFixed(4)}</td>
                    <td>{(r.error.mu_rel * 100).toFixed(2)} %</td><td>{r.rms_dex.toExponential(2)}</td></tr>
                ))}
              </tbody>
            </table>
          )}
          {recoverRes && (
            <div className="status">
              Recovered Na {recoverRes.fitted.na_cm3.toExponential(3)} against a truth of
              {" "}{recoverRes.truth.na_cm3.toExponential(3)}: {Math.abs(recoverRes.error.log10_na_dex).toFixed(4)} dex,
              mobility {Math.abs(recoverRes.error.mu_rel * 100).toFixed(2)} % off, at {recoverRes.noise_pct} % noise.
            </div>
          )}
        </div>

        {shortch && (
          <div className="card">
            <h3>Short-channel electrostatics</h3>
            <div className="status">
              λ = {shortch.lambda_nm.toFixed(2)} nm, so 2λ = {shortch.two_lambda_nm.toFixed(2)} nm: the scale
              at which a 0.1 µm device leaks and a 1 µm device does not. Natural-length analysis, not a 2D
              Poisson solve.
            </div>
            <table>
              <thead><tr><th>L (µm)</th><th>η derived</th><th>η fitted (MK11)</th></tr></thead>
              <tbody>
                {shortch.curve.map((r) => (
                  <tr key={r.l_um}><td>{r.l_um}</td><td>{r.eta_derived.toExponential(2)}</td>
                    <td>{r.eta_fitted_mk11.toExponential(2)}</td></tr>
                ))}
              </tbody>
            </table>
            {checks(shortch)}
          </div>
        )}
      </div>
    </main>
  );
}
