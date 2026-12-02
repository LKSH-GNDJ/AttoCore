// snn_mesh_tb.v: replays backend/core/snn_golden.py mesh_vectors() against hdl/snn_mesh.v.
// Compares every node's post-spike vector every cycle, final weights, injector drop counts and NoC stall counts; overflow must be 0.
//   iverilog -o sim lif_neuron.v crossbar_core.v stdp_update.v snn_tile.v aer_router.v noc_router.v noc_mesh.v snn_mesh.v snn_mesh_tb.v
`timescale 1ns/1ps
module snn_mesh_tb;
    parameter integer ROWS = 2, COLS = 2, N = 4, WIDTH = 6, SHIFT_N = 2, LANES = 1, DEPTH = 4, CYCLES = 200;
    localparam integer NN = ROWS * COLS, WW = 4;
    reg clk = 0, rst_n;
    reg [NN*N-1:0] ext;
    reg init_we; reg [7:0] init_node, init_n, init_i; reg [WW-1:0] init_data;
    reg tbl_we; reg [7:0] tbl_node, tbl_addr; reg [15:0] tbl_data;
    wire [NN*N-1:0] post_all; wire [16*NN-1:0] drops_all, stalls_all, ovf_all;
    snn_mesh #(.ROWS(ROWS), .COLS(COLS), .N(N), .WIDTH(WIDTH), .SHIFT_N(SHIFT_N), .LANES(LANES), .DEPTH(DEPTH)) dut (
        .clk(clk), .rst_n(rst_n), .ext_spikes(ext), .init_we(init_we), .init_node(init_node), .init_n(init_n), .init_i(init_i),
        .init_data(init_data), .tbl_we(tbl_we), .tbl_node(tbl_node), .tbl_addr(tbl_addr), .tbl_data(tbl_data),
        .post_all(post_all), .drops_all(drops_all), .stalls_all(stalls_all), .ovf_all(ovf_all));
    reg [WW-1:0]  init_mem [0:NN*N*N-1];
    reg [15:0]    tbl_mem  [0:NN*N-1];
    reg [NN*N-1:0] ext_mem [0:CYCLES-1];
    reg [NN*N-1:0] post_mem [0:CYCLES-1];
    reg [WW-1:0]  fin_mem  [0:NN*N*N-1];
    reg [15:0]    drp_mem  [0:NN-1];
    reg [15:0]    stl_mem  [0:NN-1];
    always #5 clk = ~clk;
    integer i, k, n, j, spike_err = 0, drop_err = 0, stall_err = 0, ovf = 0, w_total = 0;
    integer werr [0:NN-1];
    reg done = 0;
    genvar g;
    generate for (g = 0; g < NN; g = g + 1) begin : CHK
        integer a, b;
        initial begin
            werr[g] = 0;
            wait (done);
            for (a = 0; a < N; a = a + 1)
                for (b = 0; b < N; b = b + 1)
                    if (dut.TL[g].tile.cb.weights[a][b] !== $signed(fin_mem[g*N*N + a*N + b])) begin
                        werr[g] = werr[g] + 1;
                        $display("WEIGHT MISMATCH node=%0d n=%0d i=%0d expected=%0d got=%0d", g, a, b,
                                 $signed(fin_mem[g*N*N + a*N + b]), dut.TL[g].tile.cb.weights[a][b]);
                    end
        end
    end endgenerate
    initial begin
        $readmemh("mesh_init.hex", init_mem); $readmemh("mesh_tbl.hex", tbl_mem); $readmemh("mesh_ext.hex", ext_mem);
        $readmemh("mesh_exp_post.hex", post_mem); $readmemh("mesh_exp_final.hex", fin_mem);
        $readmemh("mesh_exp_drops.hex", drp_mem); $readmemh("mesh_exp_stalls.hex", stl_mem);
        rst_n = 0; init_we = 0; tbl_we = 0; ext = 0;
        @(posedge clk); @(posedge clk); rst_n = 1;
        for (k = 0; k < NN; k = k + 1)
            for (n = 0; n < N; n = n + 1)
                for (j = 0; j < N; j = j + 1) begin
                    @(negedge clk);
                    init_we = 1; init_node = k; init_n = n; init_i = j; init_data = init_mem[k*N*N + n*N + j];
                end
        @(negedge clk); init_we = 0;
        for (k = 0; k < NN; k = k + 1)
            for (n = 0; n < N; n = n + 1) begin
                @(negedge clk);
                tbl_we = 1; tbl_node = k; tbl_addr = n; tbl_data = tbl_mem[k*N + n];
            end
        @(negedge clk); tbl_we = 0;
        repeat (4) @(posedge clk);
        for (i = 0; i < CYCLES; i = i + 1) begin
            @(negedge clk);
            ext = ext_mem[i];
            @(posedge clk); #1;
            if (post_all !== post_mem[i]) begin
                spike_err = spike_err + 1;
                if (spike_err < 10) $display("SPIKE MISMATCH cycle %0d: expected=%h got=%h", i, post_mem[i], post_all);
            end
        end
        for (k = 0; k < NN; k = k + 1) begin
            if (drops_all[16*k +: 16] !== drp_mem[k]) begin drop_err = drop_err + 1; $display("DROP MISMATCH node %0d expected=%0d got=%0d", k, drp_mem[k], drops_all[16*k +: 16]); end
            if (stalls_all[16*k +: 16] !== stl_mem[k]) begin stall_err = stall_err + 1; $display("STALL MISMATCH node %0d expected=%0d got=%0d", k, stl_mem[k], stalls_all[16*k +: 16]); end
            ovf = ovf + ovf_all[16*k +: 16];
        end
        done = 1; #2;
        for (k = 0; k < NN; k = k + 1) w_total = w_total + werr[k];
        if (spike_err == 0 && drop_err == 0 && stall_err == 0 && ovf == 0 && w_total == 0)
            $display("PASS: mesh spike rasters, final weights, drop and stall counters matched the golden model; no FIFO overflow.");
        else
            $display("FAIL: %0d spike, %0d drop, %0d stall, %0d weight mismatches, %0d overflows.", spike_err, drop_err, stall_err, w_total, ovf);
        $finish;
    end
endmodule
