"""The Jinja2-generated lif_neuron must behave identically to the hand-written
hdl/lif_neuron.v under a real simulator, including NEGATIVE inputs.
(Regression: the template still carried the unsigned-ternary sign-extension
bug after the hand-written core was fixed; found by looking at the GUI output.)"""
import pathlib
import shutil
import subprocess
import pytest
from backend.core.hdl_generator import generate_verilog

HDL = pathlib.Path(__file__).resolve().parent.parent / "hdl"

TB = """`timescale 1ns/1ps
module t;
  reg clk=0, rst_n=0, in_valid=1; reg signed [{iw}-1:0] x = 0;
  wire s_ref, s_gen; wire [{w}-1:0] v_ref, v_gen;
  lif_neuron #(.WIDTH({w}), .SHIFT_N({n}), .IN_WIDTH({iw})) ref(.clk(clk),.rst_n(rst_n),.in_valid(in_valid),.weighted_in(x),.spike(s_ref),.v_mem(v_ref));
  lif_gen gen(.clk(clk),.rst_n(rst_n),.in_valid(in_valid),.weighted_in(x),.spike(s_gen),.v_mem(v_gen));
  always #5 clk=~clk;
  integer i, bad=0, seed=1;
  initial begin
    repeat(2) @(posedge clk); rst_n=1;
    for (i=0;i<400;i=i+1) begin
      @(negedge clk); x = $random(seed); in_valid = ($random(seed) & 7) != 0;
      @(posedge clk); #1;
      if (s_ref!==s_gen || v_ref!==v_gen) bad=bad+1;
    end
    if (bad==0) $display("PASS"); else $display("FAIL %0d", bad);
    $finish;
  end
endmodule
"""

@pytest.mark.skipif(shutil.which("iverilog") is None, reason="iverilog not installed")
@pytest.mark.parametrize("w,n,iw", [(6, 2, 8), (8, 3, 6), (5, 1, 12), (10, 4, 4)])
def test_generated_matches_handwritten(w, n, iw, tmp_path):
    gen = generate_verilog(width=w, shift_n=n, in_width=iw).replace("module lif_neuron", "module lif_gen")
    (tmp_path / "gen.v").write_text(gen)
    (tmp_path / "tb.v").write_text(TB.format(w=w, n=n, iw=iw))
    subprocess.run(["iverilog", "-o", str(tmp_path / "s"), str(HDL / "lif_neuron.v"),
                    str(tmp_path / "gen.v"), str(tmp_path / "tb.v")], check=True)
    out = subprocess.run(["vvp", str(tmp_path / "s")], capture_output=True, text=True).stdout
    assert "PASS" in out, out
