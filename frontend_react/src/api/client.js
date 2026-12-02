const API_BASE = import.meta.env.VITE_API_BASE || "/api";

// Optional API token (server side: ATTOSPIKE_TOKEN). Kept for this browser session only.
const TOKEN_KEY = "attospike_token";
const getToken = () => { try { return sessionStorage.getItem(TOKEN_KEY) || ""; } catch { return ""; } };
export const setToken = (t) => { try { sessionStorage.setItem(TOKEN_KEY, t); } catch { /* storage unavailable */ } };

let tokenPrompt = null;   // one prompt at a time, even when several screens fetch at once
function askToken() {
  if (!tokenPrompt) {
    tokenPrompt = Promise.resolve().then(() => {
      const t = window.prompt("This server requires an API token (ATTOSPIKE_TOKEN):");
      if (t) setToken(t);
      return !!t;
    }).finally(() => { tokenPrompt = null; });
  }
  return tokenPrompt;
}

async function apiFetch(path, opts = {}, retried = false) {
  const t = getToken();
  const headers = { ...(opts.headers || {}), ...(t ? { Authorization: `Bearer ${t}` } : {}) };
  const res = await fetch(`${API_BASE}${path}`, { ...opts, headers });
  if (res.status === 401) {
    setToken("");
    if (!retried && (await askToken())) return apiFetch(path, opts, true);
    throw new Error("API token missing or wrong. Reload the page and enter the token.");
  }
  return res;
}

async function post(path, body) {
  const res = await apiFetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  // MK39 (audit G4): a long-running endpoint hands off to a job and answers 202 with a job id. Follow it here
  // so no screen has to know the difference - the caller still gets the result, it just is not hung meanwhile.
  if (res.status === 202) {
    const handoff = await res.json();
    if (handoff && handoff.job_id) {
      for (;;) {
        await new Promise((r) => setTimeout(r, 700));
        const j = await jobGet(handoff.job_id);
        if (j.status === "done") return j.result;
        if (j.status === "error") throw new Error(j.error || `${path} job failed`);
      }
    }
    // A 202 without a job_id is not a hand-off: POST /api/jobs itself answers 202 with the job record (`id`, not
    // `job_id`). Return that body. Falling through to res.json() below read the stream a second time and threw
    // "body stream already read", which broke every screen that submits a job (audit F9).
    return handoff;
  }
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${path} failed (${res.status}): ${text}`);
  }
  return res.json();
}

export async function health() {
  const res = await fetch(`${API_BASE}/health`);
  if (!res.ok) return false;
  const j = await res.json();
  if (j.auth_required && !getToken()) return askToken();
  return true;
}

export function simulateFixed({ weighted_inputs, width, shift_n }) {
  return post("/simulate/fixed", { weighted_inputs, width, shift_n });
}

export function simulateFloat({ u, beta, theta }) {
  return post("/simulate/float", { u, beta, theta });
}

export function generateHdl({ width, shift_n, in_width, n_neurons }) {
  return post("/hdl/generate", { width, shift_n, in_width, n_neurons });
}

export function crossbarStdp({ n_inputs, n_neurons, width, shift_n, steps, p_spike, seed, record_every }) {
  return post("/crossbar/stdp", { n_inputs, n_neurons, width, shift_n, steps, p_spike, seed, record_every });
}

export function simulateCompare({ weighted_inputs, width, shift_n, in_width }) {
  return post("/simulate/compare", { weighted_inputs, width, shift_n, in_width });
}

export async function stdpLut() {
  const res = await apiFetch("/stdp/lut");
  if (!res.ok) throw new Error(`/stdp/lut failed (${res.status})`);
  return res.json();
}

export function verify(seeds) {
  return post("/verify", { seeds });
}

export const verifySweep = (seeds) => post("/verify/sweep", { seeds });
export const verifyFormal = () => post("/verify/formal", {});
export const tcadCalibrate = (body) => post("/tcad/calibrate", body);

async function get(path) {
  const res = await apiFetch(path);
  if (!res.ok) throw new Error(`${path} failed (${res.status}): ${await res.text()}`);
  return res.json();
}
export const getStatus = () => get("/status");
export const listRuns = () => get("/runs?limit=100");
export const getRun = (id) => get(`/runs/${id}`);
export const aerSimulate = (body) => post("/aer/simulate", body);
export const synthDesigns = () => get("/synth/designs");
export const synth = ({ design, target, params, pnr = false, freq_mhz = 50 }) => post("/synth", { design, target, params, pnr, freq_mhz });

export const nocSimulate = (body) => post("/noc/simulate", body);
export const linkSimulate = (body) => post("/link/simulate", body);
export const inputsCorrelated = (body) => post("/inputs/correlated", body);
export const multichipSimulate = (body) => post("/multichip/simulate", body);
export const powerEstimate = (body) => post("/power", body);
export const runStats = () => get("/runs/stats");

async function del(path) {
  const res = await apiFetch(path, { method: "DELETE" });
  if (!res.ok) throw new Error(`${path} failed (${res.status}): ${await res.text()}`);
  return res.json();
}
export const clearRuns = () => del("/runs");

// --- long operations (MK2): submit, poll, return the same payload the sync endpoint gives ---
export const jobSubmit = (op, payload = {}) => post("/jobs", { op, payload });
export const jobGet = (id) => get(`/jobs/${id}`);
export const jobOps = () => get("/jobs/ops");

export async function runJob(op, payload = {}, { intervalMs = 700, onTick, maxMs = 15 * 60 * 1000 } = {}) {
  const job = await jobSubmit(op, payload);
  const t0 = Date.now();
  for (;;) {
    if (Date.now() - t0 > maxMs) throw new Error(`${op} did not finish within ${Math.round(maxMs / 60000)} min`);
    await new Promise((r) => setTimeout(r, intervalMs));
    const j = await jobGet(job.id);
    if (onTick) onTick(j);
    if (j.status === "done") return j.result;
    if (j.status === "error") throw new Error(j.error || `${op} failed`);
  }
}

export const tcadMos = (body) => post("/tcad/mos", body);
export const tcadTraps = (body) => post("/tcad/traps", body);
export const tcadMosfet = (body) => post("/tcad/mosfet", body);
export const tcadSynapse = (body) => post("/tcad/synapse", body);
export const tcadQuantum = (body) => post("/tcad/quantum", body);
export const tcadVariability = (body) => post("/tcad/variability", body);
export const runBenchmark = (body) => post("/benchmark", body);
export const runBenchmarkDevice = () => post("/benchmark/device", {});
// MK26: the device-chain endpoints that had no screen until now.
export const tcadConsistency = () => get("/tcad/consistency");
export const tcadShortChannel = (body) => post("/tcad/shortchannel", body);
export const runBenchmarkTraps = (body) => post("/benchmark/traps", body);
export const runBenchmarkKnobs = (body) => post("/benchmark/knobs", body);
export const runBenchmarkKnobsVg = (body) => post("/benchmark/knobs/vg", body);
export const fitIv = (body) => post("/tcad/calibrate/iv", body);
export const errorBudget = () => post("/tcad/calibrate/budget", {});
export const identifyFit = (body) => post("/tcad/calibrate/identify", body);
export const ivStudy = () => post("/tcad/calibrate/iv/study", {});
export const calibrateRecover = (body) => post("/tcad/calibrate/recover", body);
