// MK61: every tab against a backend that fails. The harness has only ever stubbed success.
const { JSDOM } = require("jsdom");
const dom = new JSDOM("<!doctype html><div id=r></div>", { url: "http://localhost/" });
global.window = dom.window; global.document = dom.window.document; global.navigator = dom.window.navigator;
global.HTMLElement = dom.window.HTMLElement;
global.ResizeObserver = class { observe(){} unobserve(){} disconnect(){} };
const React = require("react"); const { createRoot } = require("react-dom/client");
const { act } = require("react-dom/test-utils");
const TABS = require("./components.bundle.cjs");
const MODE = process.argv[2] || "500";
let calls = 0;
global.fetch = async () => {
  calls++;
  if (MODE === "throw") throw new Error("network down");
  if (MODE === "badjson") return { ok: true, status: 200, json: async () => { throw new SyntaxError("Unexpected token <"); } };
  return { ok: false, status: 500, json: async () => ({ detail: "internal error" }), text: async () => "internal error" };
};
// tab -> the button a user would press (from the MK32 click list), so the fetch actually happens
const ACTIONS = {
  DeviceLab: "Solve", DeviceChain: "Fit I-V", Variability: "Run Monte Carlo", NeuronLab: "Run",
  CrossbarLab: "Run crossbar", HardwareView: "Generate Verilog", ResourceReport: "Synthesise",
  Network: "Run network", MeshLab: "Run mesh", PowerLab: "Estimate power", RunHistory: "Refresh",
  Benchmark: "Run", FlowHome: null, Dashboard: null,
};
const ALL = Object.keys(ACTIONS);
(async () => {
  let crashed = [];
  for (const name of ALL) {
    const el = document.createElement("div"); document.body.appendChild(el);
    const root = createRoot(el);
    const errs = [];
    const status = {};
    const onErr = (e) => { errs.push(String(e.message || e)); e.preventDefault && e.preventDefault(); };
    process.on("uncaughtException", onErr);
    try {
      await act(async () => { root.render(React.createElement(TABS[name], {
        checkBackend: async () => true, setStatus: (x) => Object.assign(status, x), goTo: () => {},
        hw: { width: 6, shift_n: 2, in_width: 8 }, dev: { na_exp: 17, tox_nm: 2 } })); });
      await act(async () => { await new Promise((r) => setTimeout(r, 80)); });
      const btn = ACTIONS[name] && [...el.querySelectorAll("button")]
        .find((b) => b.textContent.includes(ACTIONS[name]) && !b.disabled);
      if (btn) {
        await act(async () => { btn.dispatchEvent(new dom.window.MouseEvent("click", { bubbles: true })); });
        await act(async () => { await new Promise((r) => setTimeout(r, 150)); });
      }
      const text = el.textContent || "";
      // A tab may report through the shared status bar (setStatus) OR its own on-screen error element. Looking
      // for English words in the text was wrong twice: "network down" carries no such word, and a raw exception
      // message is a perfectly good report. The channel matters, not the vocabulary.
      const errEl = el.querySelector(".err, .status.err, [data-testid$=\"error\"]");
      const says = !!errEl;
      if (errs.length) crashed.push(`${name}: threw ${errs[0].slice(0, 60)}`);
      else if (btn && !says) {
        const reported = status.message && status.error;
        if (!reported) crashed.push(`${name}: clicked ${ACTIONS[name]} and reported nothing on either channel ` +
          `(status=${JSON.stringify(status).slice(0, 60)})`);
        else if (process.env.VERBOSE) console.log(`  ok   ${name}: ${String(status.message).slice(0, 60)}`);
      }
    } catch (e) {
      crashed.push(`${name}: render threw ${String(e.message || e).slice(0, 60)}`);
    }
    process.removeListener("uncaughtException", onErr);
    await act(async () => { root.unmount(); });
  }
  console.log(`mode=${MODE} fetches=${calls} tabs=${ALL.length}`);
  if (crashed.length === 0) console.log(`  PASS all ${ALL.length} tabs survive a failing backend`);
  else crashed.forEach((c) => console.log("  FAIL " + c));
  process.exit(crashed.length === 0 ? 0 : 1);
})();
