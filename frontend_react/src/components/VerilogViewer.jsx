import React from "react";

export default function VerilogViewer({ verilog, estimate }) {
  return (
    <>
      <div className="card">
        <h2>Heuristic Resource / Power Estimate</h2>
        <div className="metrics">
          {estimate ? (
            <>
              <Metric n={estimate.estimated_flip_flops} l="Flip-flops" />
              <Metric n={estimate.estimated_luts} l="LUTs" />
              <Metric n={estimate.estimated_bram_kb} l="BRAM (kb)" />
              <Metric n={estimate.estimated_power_uw} l="Power (uW)" />
            </>
          ) : (
            <>
              <Metric n="--" l="Flip-flops" /><Metric n="--" l="LUTs" />
              <Metric n="--" l="BRAM (kb)" /><Metric n="--" l="Power (uW)" />
            </>
          )}
        </div>
      </div>

      <div className="card">
        <h2>Generated Verilog (lif_neuron.v)</h2>
        <pre>{verilog || '// click "Regenerate Verilog" once the backend is running'}</pre>
      </div>
    </>
  );
}

function Metric({ n, l }) {
  return (
    <div className="metric">
      <div className="n">{n}</div>
      <div className="l">{l}</div>
    </div>
  );
}
