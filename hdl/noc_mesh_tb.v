// noc_mesh_tb.v: replays backend/core/noc.py noc_vectors() against hdl/noc_mesh.v.
// Per cycle: set the injections at the falling edge, sample ejects and inject-ready just before the rising edge, compare.
// At the end: per-node stall counters, overflow counters (must be 0).
//   iverilog -o sim noc_router.v noc_mesh.v noc_mesh_tb.v
`timescale 1ns/1ps
module noc_mesh_tb;
    parameter integer ROWS = 2, COLS = 2, DEPTH = 4, CYCLES = 200;
    localparam integer NN = ROWS * COLS;
    reg clk = 0, rst_n;
    reg  [NN-1:0] inj_valid; reg [16*NN-1:0] inj_data;
    wire [NN-1:0] inj_ready, ej_valid; wire [16*NN-1:0] ej_data, stalls_all, ovf_all;
    noc_mesh #(.ROWS(ROWS), .COLS(COLS), .DEPTH(DEPTH)) dut (.clk(clk), .rst_n(rst_n), .inj_valid(inj_valid), .inj_data(inj_data),
        .inj_ready(inj_ready), .ej_valid(ej_valid), .ej_data(ej_data), .stalls_all(stalls_all), .ovf_all(ovf_all));
    reg [20*NN-1:0] inj_mem [0:CYCLES-1];
    reg [20*NN-1:0] ej_mem  [0:CYCLES-1];
    reg [NN-1:0]    rdy_mem [0:CYCLES-1];
    reg [15:0]      st_mem  [0:NN-1];
    always #5 clk = ~clk;
    integer i, n, ej_err = 0, rdy_err = 0, st_err = 0, ovf = 0;
    reg [20*NN-1:0] got;
    initial begin
        $readmemh("noc_inj.hex", inj_mem); $readmemh("noc_ej.hex", ej_mem);
        $readmemh("noc_rdy.hex", rdy_mem); $readmemh("noc_stalls.hex", st_mem);
        rst_n = 0; inj_valid = 0; inj_data = 0;
        @(posedge clk); @(posedge clk); rst_n = 1;
        for (i = 0; i < CYCLES; i = i + 1) begin
            @(negedge clk);
            for (n = 0; n < NN; n = n + 1) begin
                inj_valid[n] = inj_mem[i][20*n + 16];
                inj_data[16*n +: 16] = inj_mem[i][20*n +: 16];
            end
            #4;
            for (n = 0; n < NN; n = n + 1) got[20*n +: 20] = {3'b0, ej_valid[n], ej_valid[n] ? ej_data[16*n +: 16] : 16'd0};
            if (got !== ej_mem[i]) begin
                ej_err = ej_err + 1;
                if (ej_err < 8) $display("EJECT MISMATCH cycle %0d expected=%h got=%h", i, ej_mem[i], got);
            end
            if (inj_ready !== rdy_mem[i]) begin
                rdy_err = rdy_err + 1;
                if (rdy_err < 8) $display("READY MISMATCH cycle %0d expected=%b got=%b", i, rdy_mem[i], inj_ready);
            end
        end
        @(negedge clk); inj_valid = 0; @(posedge clk); #1;
        for (n = 0; n < NN; n = n + 1) begin
            if (stalls_all[16*n +: 16] !== st_mem[n]) begin
                st_err = st_err + 1; $display("STALL MISMATCH node %0d expected=%0d got=%0d", n, st_mem[n], stalls_all[16*n +: 16]);
            end
            ovf = ovf + ovf_all[16*n +: 16];
        end
        if (ej_err == 0 && rdy_err == 0 && st_err == 0 && ovf == 0)
            $display("PASS: mesh ejects, inject-ready and stall counters matched the golden model; no FIFO overflow.");
        else
            $display("FAIL: %0d eject, %0d ready, %0d stall mismatches, %0d overflows.", ej_err, rdy_err, st_err, ovf);
        $finish;
    end
endmodule
