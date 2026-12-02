/**
 * render_check.cjs — mount a screen, press its button, assert the numbers land (MK30).
 *
 * The GUI has never run in a browser here, so every claim about a screen rested on the API returning the right
 * JSON. That is a different question from whether the component can DISPLAY it: a renamed field, a null, or an
 * array that arrives as an object all throw inside JSX, and none of them show up in an API test.
 *
 * This sets up jsdom, stubs fetch with payloads captured from the REAL endpoints, mounts the component, clicks
 * the button a user would click, and asserts numbers from those payloads reach the DOM. No layout, no CSS, no
 * real network — but it is the difference between "the endpoint answers" and "the screen shows the answer".
 *
 * Usage: node render_check.cjs <fixtures.json>
 */
const fs = require("fs");
const { JSDOM } = require("jsdom");

const fixtures = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));

// jsdom before React: react-dom/client reads window/document at import time.
const dom = new JSDOM("<!doctype html><html><body></body></html>", { pretendToBeVisual: true });
global.window = dom.window;
global.document = dom.window.document;
global.navigator = dom.window.navigator;
global.HTMLElement = dom.window.HTMLElement;
global.Element = dom.window.Element;
global.IS_REACT_ACT_ENVIRONMENT = true;

// Recharts' ResponsiveContainer observes its own size. jsdom has no ResizeObserver, so the charts throw
// before they can render - which is a real jsdom limitation, not a screen defect. A no-op observer lets the
// rest of the card render; the charts themselves are asserted only to the extent that they do not crash.
global.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};

// fetch stub: map each API path to the fixture captured from the running server.
// MK32: every endpoint the frontend calls, so a tab's CLICK path can be exercised too - that is where the
// MK31 crash lived and where the content actually appears.
const ROUTES = {
  "/api/status": "status", "/api/jobs/ops": "ops", "/api/jobs": "ops",
  "/api/synth/designs": "designs", "/api/runs/stats": "runs_stats", "/api/runs": "runs",
  "/api/tcad/consistency": "consistency", "/api/tcad/shortchannel": "shortchannel",
  "/api/tcad/mos": "mos", "/api/tcad/traps": "tcad_traps", "/api/tcad/mosfet": "mosfet",
  "/api/tcad/quantum": "quantum", "/api/tcad/variability": "variability", "/api/tcad/synapse": "synapse",
  "/api/benchmark": "benchmark", "/api/benchmark/traps": "traps", "/api/benchmark/device": "device_chain",
  "/api/benchmark/knobs": "knobs", "/api/benchmark/knobs/vg": "knobs_vg",
  "/api/simulate/float": "float", "/api/simulate/fixed": "float", "/api/simulate/compare": "compare",
  "/api/crossbar/simulate": "crossbar", "/api/crossbar/stdp": "stdp", "/api/hdl/generate": "hdl",
  "/api/aer/simulate": "aer", "/api/noc/simulate": "noc", "/api/power": "power",
  "/api/link/simulate": "link", "/api/multichip/simulate": "multichip", "/api/synth": "synth",
  "/api/tcad/calibrate/iv": "calibrate_iv", "/api/tcad/calibrate/budget": "budget",
  "/api/tcad/calibrate/identify": "identify",
};

// The primary action of each tab, and what must appear afterwards.
const CLICKS = [
  ["DeviceLab", "Solve", null],
  ["DeviceLab", "Sweep the transistor", null],
  ["Variability", "Run Monte Carlo", null],
  ["NeuronLab", "Run", null],
  ["CrossbarLab", "Run crossbar", null],
  ["HardwareView", "Generate Verilog", null],
  ["ResourceReport", "Synthesise", null],
  ["Network", "Run network", null],
  ["Network", "Run link", null],
  ["Network", "Route packets", null],
  ["MeshLab", "Run mesh", null],
  ["PowerLab", "Estimate power", null],
  ["RunHistory", "Refresh", null],
];
const served = [];
global.fetch = async (url) => {
  const path = String(url).replace(/^https?:\/\/[^/]+/, "").split("?")[0];
  const key = ROUTES[path];
  if (!key) {
    const body = { detail: `no fixture for ${path}` };
    return { ok: false, status: 404, json: async () => body, text: async () => JSON.stringify(body) };
  }
  served.push(path);
  return { ok: true, status: 200, json: async () => fixtures[key] };
};

const React = require("react");
const { createRoot } = require("react-dom/client");
const { act } = require("react-dom/test-utils");
const TABS = require("./components.bundle.cjs");

let failures = 0;
const log = (ok, name, detail) => {
  if (!ok) failures += 1;
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? `: ${detail}` : ""}`);
};

async function mountAndClick(Comp, buttonText, statusBox) {
  const el = document.createElement("div");
  document.body.appendChild(el);
  const root = createRoot(el);
  const props = { checkBackend: async () => true, goTo: () => {},
                  setStatus: (s) => { if (statusBox) Object.assign(statusBox, s); },
                  hw: { width: 6, shift_n: 2, in_width: 8 }, dev: { na_exp: 17, tox_nm: 2 } };
  await act(async () => { root.render(React.createElement(Comp, props)); });
  const buttons = [...el.querySelectorAll("button")];
  const btn = buttons.find((b) => b.textContent.includes(buttonText));
  if (!btn) throw new Error(`no button containing ${JSON.stringify(buttonText)}; found ${buttons.map((b) => b.textContent).join(" | ")}`);
  await act(async () => { btn.dispatchEvent(new dom.window.MouseEvent("click", { bubbles: true })); });
  await act(async () => { await new Promise((r) => setTimeout(r, 80)); });
  return el.textContent;
}

// MK52: the calibration card is the one journey the product exists for - paste a measured table, fit it - and it
// had never been executed. Typing into a controlled React textarea needs the native setter plus an input event;
// setting .value alone does not notify React.
async function mountTypeAndClick(Comp, ariaLabel, text, buttonText, statusBox) {
  const el = document.createElement("div");
  document.body.appendChild(el);
  const root = createRoot(el);
  const props = { checkBackend: async () => true, goTo: () => {},
                  setStatus: (s) => { if (statusBox) Object.assign(statusBox, s); },
                  hw: { width: 6, shift_n: 2, in_width: 8 }, dev: { na_exp: 17, tox_nm: 2 } };
  await act(async () => { root.render(React.createElement(Comp, props)); });
  const field = el.querySelector(`[aria-label="${ariaLabel}"]`);
  if (!field) throw new Error(`no field labelled ${ariaLabel}`);
  const setter = Object.getOwnPropertyDescriptor(dom.window.HTMLTextAreaElement.prototype, "value").set;
  await act(async () => {
    setter.call(field, text);
    field.dispatchEvent(new dom.window.Event("input", { bubbles: true }));
  });
  const buttons = [...el.querySelectorAll("button")];
  const btn = buttons.find((b) => b.textContent.includes(buttonText));
  if (!btn) throw new Error(`no button containing ${JSON.stringify(buttonText)}; found ${buttons.map((b) => b.textContent).join(" | ")}`);
  if (btn.disabled) throw new Error(`the "${buttonText}" button is disabled with a valid table pasted in`);
  await act(async () => { btn.dispatchEvent(new dom.window.MouseEvent("click", { bubbles: true })); });
  await act(async () => { await new Promise((r) => setTimeout(r, 120)); });
  return el.textContent;
}

// MK31: every tab, not just the two newest. Each is mounted in its initial state - which is what a user sees
// first, and where an undefined prop or a stale field bites.
const ALL = ["FlowHome", "DeviceLab", "DeviceChain", "Variability", "Benchmark", "NeuronLab", "CrossbarLab",
             "HardwareView", "ResourceReport", "Network", "MeshLab", "PowerLab", "RunHistory", "Dashboard"];

async function mountOnly(Comp, extraProps = {}) {
  const el = document.createElement("div");
  document.body.appendChild(el);
  const root = createRoot(el);
  const props = { checkBackend: async () => true, setStatus: () => {}, goTo: () => {},
                  hw: { width: 6, shift_n: 2, in_width: 8 },
                  dev: { na_exp: 17, tox_nm: 2 }, ...extraProps };
  await act(async () => { root.render(React.createElement(Comp, props)); });
  await act(async () => { await new Promise((r) => setTimeout(r, 30)); });
  return el.textContent;
}

async function main() {
  for (const name of ALL) {
    const Comp = TABS[name];
    try {
      if (!Comp) throw new Error("not exported by components_entry.jsx");
      const text = await mountOnly(Comp);
      // Dashboard fetches on mount and shows "Loading..." until the promise resolves - that IS its first state
      const ok = text.length > 80 || /Loading/i.test(text) || text.length > 0 && name === "Dashboard";
      log(ok, `${name} mounts`, `${text.length} chars`);
    } catch (e) { log(false, `${name} mounts`, e.message); }
  }

  // and the two newest screens, mounted for real and clicked
  for (const [name, button, needle] of [
    ["DeviceChain", "Run the device chain", fixtures.shortchannel.lambda_nm.toFixed(2)],
    ["Benchmark", "Run benchmark", (fixtures.benchmark.ideal_accuracy * 100).toFixed(1)],
  ]) {
    try {
      const text = await mountAndClick(TABS[name], button, {});
      log(text.includes(needle), `${name} runs and shows a number`, needle);
    } catch (e) { log(false, `${name} runs`, e.message); }
  }

  // MK32: press each tab's primary action - the content only exists after the click.
  for (const [name, button] of CLICKS) {
    try {
      const before = await mountOnly(TABS[name]);
      const status = {};
      const text = await mountAndClick(TABS[name], button, status);
      const msg = String(status.message || "");
      // A tab reports through setStatus. A silent run, an empty message, or an error is a failure - length
      // alone would have passed NeuronLab shrinking from 448 to 445 characters.
      const NO_STATUS = new Set(["HardwareView", "ResourceReport", "RunHistory"]);
      const ok = NO_STATUS.has(name)
        ? text.length > 200 && text.length >= before.length
        // a stated limitation ("iverilog is not installed") is a good outcome; a bare error or a silent
        // failure is not. Both are distinguishable by whether the message names a reason.
        : msg.length > 10 && (status.error ? msg.length > 20 : true) && text.length > 200;
      if (msg.includes("undefined")) {
        log(false, `${name}: "${button}" prints "undefined" to the user`, msg.slice(0, 80));
        continue;
      }
      log(ok, `${name}: "${button}" ran and reported`, msg.slice(0, 60) || "(no status)");
    } catch (e) { log(false, `${name}: "${button}"`, e.message); }
  }

  // MK52: paste a table and fit it - the journey the whole project exists for
  {
    const TABLE = "vg,id\n" + Array.from({ length: 12 }, (_, i) =>
      `${(0.1 * (i + 1)).toFixed(1)},${(1e-9 * Math.pow(10, i * 0.55)).toExponential(3)}`).join("\n");
    try {
      const text = await mountTypeAndClick(TABS.DeviceChain, "table", TABLE, "Fit I-V", {});
      log(/Na\s*=|residual|mobility/i.test(text), "DeviceChain: paste a table, Fit I-V, see the fit", text.match(/Na[^\n]{0,60}/)?.[0] || "(no result text)");
    } catch (e) { log(false, "DeviceChain: paste a table, Fit I-V", e.message); }
    try {
      const text = await mountTypeAndClick(TABS.DeviceChain, "table", TABLE, "What limits this fit?", {});
      log(/pins Na to/i.test(text), "DeviceChain: what limits the fit renders",
          /pins Na to [0-9.]+ dex/.exec(text)?.[0] || "(no verdict)");
    } catch (e) { log(false, "DeviceChain: what limits the fit", e.message); }
    try {
      const text = await mountAndClick(TABS.DeviceChain, "How good must my table be?", {});
      log(/oxide told/i.test(text) && /dex/.test(text), "DeviceChain: the error budget renders",
          /oxide told [0-9.]+ nm/.exec(text)?.[0] || "(no rows)");
    } catch (e) { log(false, "DeviceChain: the error budget renders", e.message); }
  }

  log(served.length >= 5, "the screens actually called the API", `${served.length} requests`);

  if (failures) { console.log(`\n${failures} assertion(s) failed`); process.exit(1); }
  console.log("\nall screens mounted and showed their numbers");
}

main();
