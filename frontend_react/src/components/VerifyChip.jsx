import React from "react";

// Every result on screen carries one of these. Never show an unlabelled number.
const LABELS = {
  "golden-model": { text: "golden-model", title: "Computed by the Python golden model. Not checked against RTL by this run." },
  "heuristic": { text: "heuristic estimate", title: "Rule-of-thumb formula, NOT a synthesis result." },
  "rtl-simulated": { text: "RTL simulated", title: "Verified against Verilog under a real simulator." },
  "device-model": { text: "device model", title: "TCAD-lite: 1D Poisson / analytic model checked against closed-form theory. Not calibrated to measurement." },
  "place-and-route": { text: "place-and-route", title: "nextpnr post-route timing estimate: one device, one seed, no pin constraints. Not measured on hardware." },
  "formal": { text: "formal (induction)", title: "Yosys temporal induction on the stated properties, small configuration, mutants caught. Not full functional correctness." },
  "synthesised": { text: "synthesised", title: "Result from a synthesis tool run." },
};

export default function VerifyChip({ kind, detail }) {
  const l = LABELS[kind] || LABELS["golden-model"];
  return (
    <span className={`chip chip-${kind}`} title={l.title} data-testid="verify-chip">
      {l.text}{detail ? ` · ${detail}` : ""}
    </span>
  );
}
