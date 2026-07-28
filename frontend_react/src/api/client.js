const API_BASE = import.meta.env.VITE_API_BASE || "/api";

async function post(path, body) {
  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${path} failed (${res.status}): ${text}`);
  }
  return res.json();
}

export async function health() {
  const res = await fetch(`${API_BASE}/health`);
  return res.ok;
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
