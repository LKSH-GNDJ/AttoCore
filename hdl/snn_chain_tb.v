// snn_chain_tb.v: replays backend/core/snn_golden.py chain_vectors() against hdl/snn_chain.v.
// Compares every tile's post-spike vector on every cycle, every tile's final weights, and every router's drop count.
//   iverilog -o sim lif_neuron.v crossbar_core.v stdp_update.v snn_tile.v aer_router.v snn_chain.v snn_chain_tb.v
`timescale 1ns/1ps
module snn_chain_tb;
    parameter integer N_TILES = 2;
    parameter integer N       = 4;
    parameter integer WIDTH   = 6;
    parameter integer SHIFT_N = 2;
    parameter integer LANES   = 1;
    parameter integer CYCLES  = 164;     // stimulus + drain, must equal the vector length
    localparam integer WW = 4;

    reg clk = 0, rst_n;
    reg [N-1:0] ext;
    reg init_we; reg [7:0] init_tile, init_n, init_i; reg [WW-1:0] init_data;
    reg tbl_we;  reg [7:0] tbl_router, tbl_addr; reg [N-1:0] tbl_data;
    wire [N_TILES*N-1:0] post_all;
    wire [16*N_TILES-1:0] drops_all;

    snn_chain #(.N_TILES(N_TILES), .N(N), .WIDTH(WIDTH), .SHIFT_N(SHIFT_N), .LANES(LANES)) dut (
        .clk(clk), .rst_n(rst_n), .ext_spikes(ext), .init_we(init_we), .init_tile(init_tile), .init_n(init_n),
        .init_i(init_i), .init_data(init_data), .tbl_we(tbl_we), .tbl_router(tbl_router), .tbl_addr(tbl_addr),
        .tbl_data(tbl_data), .post_all(post_all), .drops_all(drops_all));

    reg [WW-1:0]          init_mem [0:N_TILES*N*N-1];
    reg [N-1:0]           tbl_mem  [0:N_TILES*N-1];
    reg [N-1:0]           ext_mem  [0:CYCLES-1];
    reg [N_TILES*N-1:0]   post_mem [0:CYCLES-1];
    reg [WW-1:0]          fin_mem  [0:N_TILES*N*N-1];
    reg [15:0]            drp_mem  [0:N_TILES-1];

    always #5 clk = ~clk;
    integer i, k, n, j, spike_err = 0, drop_err = 0, w_total = 0;
    integer werr [0:N_TILES-1];
    reg done = 0;

    genvar g;
    generate for (g = 0; g < N_TILES; g = g + 1) begin : CHK
        integer a, b;
        initial begin
            werr[g] = 0;
            wait (done);
            for (a = 0; a < N; a = a + 1)
                for (b = 0; b < N; b = b + 1)
                    if (dut.T[g].tile.cb.weights[a][b] !== $signed(fin_mem[g*N*N + a*N + b])) begin
                        werr[g] = werr[g] + 1;
                        $display("WEIGHT MISMATCH tile=%0d n=%0d i=%0d expected=%0d got=%0d", g, a, b,
                                 $signed(fin_mem[g*N*N + a*N + b]), dut.T[g].tile.cb.weights[a][b]);
                    end
        end
    end endgenerate

    initial begin
        $readmemh("snn_init.hex", init_mem);
        $readmemh("snn_tbl.hex", tbl_mem);
        $readmemh("snn_ext.hex", ext_mem);
        $readmemh("snn_exp_post.hex", post_mem);
        $readmemh("snn_exp_final.hex", fin_mem);
        $readmemh("snn_exp_drops.hex", drp_mem);
        rst_n = 0; init_we = 0; tbl_we = 0; ext = 0;
        @(posedge clk); @(posedge clk); rst_n = 1;
        for (k = 0; k < N_TILES; k = k + 1)
            for (n = 0; n < N; n = n + 1)
                for (j = 0; j < N; j = j + 1) begin
                    @(negedge clk);
                    init_we = 1; init_tile = k; init_n = n; init_i = j; init_data = init_mem[k*N*N + n*N + j];
                end
        @(negedge clk); init_we = 0;
        for (k = 0; k < N_TILES-1; k = k + 1)
            for (n = 0; n < N; n = n + 1) begin
                @(negedge clk);
                tbl_we = 1; tbl_router = k; tbl_addr = n; tbl_data = tbl_mem[k*N + n];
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
        for (k = 0; k < N_TILES-1; k = k + 1)
            if (drops_all[16*k +: 16] !== drp_mem[k]) begin
                drop_err = drop_err + 1;
                $display("DROP MISMATCH router %0d expected=%0d got=%0d", k, drp_mem[k], drops_all[16*k +: 16]);
            end
        done = 1; #2;
        for (k = 0; k < N_TILES; k = k + 1) w_total = w_total + werr[k];
        if (spike_err == 0 && drop_err == 0 && w_total == 0)
            $display("PASS: chain spike rasters, final weights and router drop counts matched the golden model.");
        else
            $display("FAIL: %0d spike, %0d drop, %0d weight mismatches.", spike_err, drop_err, w_total);
        $finish;
    end
endmodule
