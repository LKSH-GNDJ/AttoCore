// aer_router_tb.v: replays python/backend golden vectors (backend/core/aer.py generate_test_vectors) and compares
// out_valid, out_src, out_mask (when valid) every cycle and the final drop count.
//   iverilog -o sim aer_router.v aer_router_tb.v && vvp sim
`timescale 1ns/1ps
module aer_router_tb;
    parameter integer N_SRC    = 8;
    parameter integer N_DST    = 8;
    parameter integer N_CYCLES = 120 + 8 + 8 + 4;     // table load + stimulus + drain (set by the sweep)

    reg clk = 0;
    reg rst_n;
    reg [N_SRC-1:0] spikes;
    reg tbl_we;
    reg [7:0] tbl_addr;
    reg [N_DST-1:0] tbl_data;
    wire out_valid;
    wire [7:0] out_src;
    wire [N_DST-1:0] out_mask;
    wire [15:0] drops;

    reg [47:0] spk_mem [0:N_CYCLES-1];
    reg [47:0] tbl_mem [0:N_CYCLES-1];
    reg [47:0] exp_mem [0:N_CYCLES-1];
    reg [15:0] exp_drops_mem [0:0];
    reg [47:0] t, e;
    integer i, errors = 0;

    aer_router #(.N_SRC(N_SRC), .N_DST(N_DST)) dut (
        .clk(clk), .rst_n(rst_n), .spikes(spikes), .tbl_we(tbl_we), .tbl_addr(tbl_addr), .tbl_data(tbl_data), .out_ready(1'b1),
        .out_valid(out_valid), .out_src(out_src), .out_mask(out_mask), .drops(drops));

    always #5 clk = ~clk;

    initial begin
        $readmemh("aer_spikes.hex", spk_mem);
        $readmemh("aer_tbl.hex", tbl_mem);
        $readmemh("aer_expected.hex", exp_mem);
        $readmemh("aer_expected_drops.hex", exp_drops_mem);
        rst_n = 0; spikes = 0; tbl_we = 0; tbl_addr = 0; tbl_data = 0;
        @(posedge clk); @(posedge clk);
        rst_n = 1;
        for (i = 0; i < N_CYCLES; i = i + 1) begin
            @(negedge clk);
            spikes   = spk_mem[i][N_SRC-1:0];
            t        = tbl_mem[i];
            tbl_we   = t[40];
            tbl_addr = t[39:32];
            tbl_data = t[N_DST-1:0];
            @(posedge clk);
            #1;
            e = exp_mem[i];
            if (out_valid !== e[40] || (e[40] && (out_src !== e[39:32] || out_mask !== e[N_DST-1:0]))) begin
                errors = errors + 1;
                $display("MISMATCH cycle %0d: expected valid=%0d src=%0d mask=%0h got valid=%0d src=%0d mask=%0h",
                         i, e[40], e[39:32], e[N_DST-1:0], out_valid, out_src, out_mask);
            end
        end
        if (drops !== exp_drops_mem[0]) begin
            errors = errors + 1;
            $display("MISMATCH drops: expected %0d got %0d", exp_drops_mem[0], drops);
        end
        if (errors == 0) $display("PASS: all %0d cycles and the drop count matched the golden model.", N_CYCLES);
        else $display("FAIL: %0d mismatches.", errors);
        $finish;
    end
endmodule
