/**
 * render_check.jsx — mount a screen, press its button, assert the numbers land (MK30).
 *
 * The GUI has never run in a browser here, so every claim about a screen rested on the API returning the right
 * JSON. That is a different question from whether the component can display it: a renamed field, a null, or an
 * array that arrives as an object all throw inside JSX, and none of them show up in an API test.
 *
 * This mounts the component in jsdom with the API stubbed to return payloads captured from the REAL endpoints,
 * clicks the button a user would click, and asserts that numbers from those payloads appear in the DOM. It is
 * not a browser — no layout, no CSS, no real network — but it is the difference between "the endpoint answers"
 * and "the screen shows the answer".
 *
 * Usage:  node render_check.cjs <fixtures.json>
 */
import React from "react";
import { createRoot } from "react-dom/client";
import { act } from "react-dom/test-utils";

import DeviceChain from "./src/components/DeviceChain.jsx";
import Benchmark from "./src/components/Benchmark.jsx";

const fixtures = JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"));

let failures = 0;
const log = (ok, name, detail) => {
  if (!ok) failures += 1;
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? `: ${detail}` : ""}`);
};

/** Mount `Comp`, click the button whose text matches, wait, and return the DOM text. */
async function mountAndClick(Comp, buttonText, extraProps = {}) {
  const el = document.createElement("div");
  document.body.appendChild(el);
  const root = createRoot(el);
  const props = { checkBackend: async () => true, setStatus: () => {}, ...extraProps };
  await act(async () => { root.render(React.createElement(Comp, props)); });

  const buttons = [...el.querySelectorAll("button")];
  const btn = buttons.find((b) => b.textContent.includes(buttonText));
  if (!btn) throw new Error(`no button containing ${JSON.stringify(buttonText)}; found ${buttons.map((b) => b.textContent).join(" | ")}`);

  await act(async () => { btn.dispatchEvent(new window.MouseEvent("click", { bubbles: true })); });
  // the component awaits several promises before setting state
  await act(async () => { await new Promise((r) => setTimeout(r, 50)); });
  return { text: el.textContent, root, el };
}

async function main() {
  // DeviceChain: one click fans out to five endpoints.
  try {
    const { text } = await mountAndClick(DeviceChain, "Run the device chain");
    const wants = [
      ["cross-model table", String(fixtures.consistency.overlap[0].vt_transistor.toFixed(4))],
      ["trap-density accuracy", `${(fixtures.traps.rows[0].accuracy_mean * 100).toFixed(1)}`],
      ["lambda", fixtures.shortchannel.lambda_nm.toFixed(2)],
      ["checks pass", "PASS"],
    ];
    for (const [label, needle] of wants) {
      log(text.includes(needle), `DeviceChain shows the ${label}`, needle);
    }
  } catch (e) {
    log(false, "DeviceChain mounts and runs", e.message);
  }

  // Benchmark: one click fans out to two endpoints.
  try {
    const { text } = await mountAndClick(Benchmark, "Run benchmark");
    const wants = [
      ["ideal accuracy", `${(fixtures.benchmark.ideal_accuracy * 100).toFixed(1)} %`],
      ["worst spread row", `${(fixtures.benchmark.rows[6].accuracy_mean * 100).toFixed(1)}`],
      ["device table", `${fixtures.device_chain.nominal_sigma_vt_mv.toFixed(1)} mV`],
    ];
    for (const [label, needle] of wants) {
      log(text.includes(needle), `Benchmark shows the ${label}`, needle);
    }
  } catch (e) {
    log(false, "Benchmark mounts and runs", e.message);
  }

  if (failures) {
    console.log(`\n${failures} assertion(s) failed`);
    process.exit(1);
  }
  console.log("\nall screens mounted and showed their numbers");
}

main();
