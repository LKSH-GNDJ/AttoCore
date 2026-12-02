// crossbar_stdp_tb.v
//
// Integration testbench for crossbar_core.v + stdp_update.v wired
// together, replaying python/crossbar_stdp_golden.py's vectors and
// checking BOTH the post-synaptic spike raster and the final learned
// weight matrix. Run under Icarus Verilog against the golden model over a
// seed sweep (backend/core/rtl_verify.py). Sizes, widths and the post-stimulus
// DRAIN wait are parameters (iverilog -P) so the sweep can cover more than 4x4.
//
// Run with Icarus Verilog:
//   iverilog -o sim lif_neuron.v crossbar_core.v stdp_update.v crossbar_stdp_tb.v
//   vvp sim
//
// Regenerate vectors first with:
//   python3 ../python/crossbar_stdp_golden.py

`timescale 1ns/1ps

module crossbar_stdp_tb;

    parameter integer N_INPUTS     = 4;
    parameter integer N_NEURONS    = 4;
    parameter integer WIDTH        = 6;
    parameter integer SHIFT_N      = 2;
    parameter integer WEIGHT_WIDTH = 4;
    parameter integer LANES        = 1;
    parameter integer N_CYCLES     = 100;
    parameter integer DRAIN        = 256;  // idle cycles after the stimulus; must equal the golden model drain
                                           // (MK9: 7x more pending work per synapse, so 7x the window)

    reg clk = 0;
    reg rst_n;
    reg [N_INPUTS-1:0] pre_spikes;

    // Software init write port (used once at the start to load initial weights)
    reg  init_we;
    reg  [7:0] init_waddr_neuron, init_waddr_input;
    reg  signed [WEIGHT_WIDTH-1:0] init_wdata;

    // stdp_update <-> crossbar_core wiring
    wire [LANES-1:0] stdp_we;
    wire [8*LANES-1:0] stdp_waddr_neuron, stdp_waddr_input;
    wire [WEIGHT_WIDTH*LANES-1:0] stdp_wdata;
    wire [8*LANES-1:0] stdp_raddr_neuron, stdp_raddr_input;
    wire [WEIGHT_WIDTH*LANES-1:0] stdp_rdata;

    wire [N_NEURONS-1:0] post_spikes;
    wire [N_NEURONS*WIDTH-1:0] v_mem_flat;

    // Mux the weight write ports between the one-time software init phase (lane 0's port, which may address
    // any synapse) and the STDP engine's ongoing updates.
    reg [LANES-1:0] weight_we;
    reg [8*LANES-1:0] weight_waddr_n, weight_waddr_i;
    reg [WEIGHT_WIDTH*LANES-1:0] weight_wd;
    always @(*) begin
        weight_we = stdp_we;
        weight_waddr_n = stdp_waddr_neuron;
        weight_waddr_i = stdp_waddr_input;
        weight_wd = stdp_wdata;
        if (init_we) begin
            weight_we[0] = 1'b1;
            weight_waddr_n[7:0] = init_waddr_neuron;
            weight_waddr_i[7:0] = init_waddr_input;
            weight_wd[WEIGHT_WIDTH-1:0] = init_wdata;
        end
    end

    crossbar_core #(
        .N_INPUTS(N_INPUTS), .N_NEURONS(N_NEURONS),
        .WIDTH(WIDTH), .SHIFT_N(SHIFT_N), .WEIGHT_WIDTH(WEIGHT_WIDTH), .LANES(LANES)
    ) cb (
        .clk(clk), .rst_n(rst_n),
        .pre_spikes(pre_spikes),
        .weight_we(weight_we),
        .weight_waddr_neuron(weight_waddr_n),
        .weight_waddr_input(weight_waddr_i),
        .weight_wdata(weight_wd),
        .weight_raddr_neuron(stdp_raddr_neuron),
        .weight_raddr_input(stdp_raddr_input),
        .weight_rdata(stdp_rdata),
        .post_spikes(post_spikes),
        .v_mem_flat(v_mem_flat)
    );

    stdp_update #(
        .N_INPUTS(N_INPUTS), .N_NEURONS(N_NEURONS), .WEIGHT_WIDTH(WEIGHT_WIDTH), .LANES(LANES)
    ) stdp (
        .clk(clk), .rst_n(rst_n),
        .pre_spikes(pre_spikes),
        .post_spikes(post_spikes),
        .weight_we(stdp_we),
        .weight_waddr_neuron(stdp_waddr_neuron),
        .weight_waddr_input(stdp_waddr_input),
        .weight_wdata(stdp_wdata),
        .weight_raddr_neuron(stdp_raddr_neuron),
        .weight_raddr_input(stdp_raddr_input),
        .weight_rdata(stdp_rdata)
    );

    reg [WEIGHT_WIDTH-1:0] init_weight_mem   [0:N_NEURONS*N_INPUTS-1];
    reg [N_INPUTS-1:0]     pre_mem           [0:N_CYCLES-1];
    reg [N_NEURONS-1:0]    expected_post_mem [0:N_CYCLES-1];
    reg [WEIGHT_WIDTH-1:0] expected_final_mem [0:N_NEURONS*N_INPUTS-1];

    integer i, n, k;
    integer spike_errors = 0;
    integer weight_errors = 0;

    always #5 clk = ~clk;

    initial begin
        $readmemh("crossbar_stdp_init_weights.hex", init_weight_mem);
        $readmemh("crossbar_stdp_pre_spikes.hex", pre_mem);
        $readmemh("crossbar_stdp_expected_post.hex", expected_post_mem);
        $readmemh("crossbar_stdp_expected_final_weights.hex", expected_final_mem);

        rst_n = 0;
        init_we = 0;
        pre_spikes = 0;
        @(posedge clk); @(posedge clk);
        rst_n = 1;

        // Load initial weights via the software init port, row-major
        // (neuron, input), matching python/crossbar_stdp_golden.py.
        for (n = 0; n < N_NEURONS; n = n + 1) begin
            for (k = 0; k < N_INPUTS; k = k + 1) begin
                @(negedge clk);
                init_we = 1'b1;
                init_waddr_neuron = n;
                init_waddr_input  = k;
                init_wdata = $signed(init_weight_mem[n * N_INPUTS + k]);
            end
        end
        @(negedge clk);
        init_we = 1'b0;

        // Let the STDP engine's queue settle (should already be empty --
        // no spikes have occurred yet) before starting the real stimulus.
        //
        // Note: this means stdp_update's internal free-running `t` counter
        // is already ~N_NEURONS*N_INPUTS+4 cycles ahead of where
        // python/crossbar_stdp_golden.py's model starts counting from t=0.
        // This is harmless: every dt used by the STDP engine is a
        // DIFFERENCE between two timestamps, both recorded during this
        // same post-settle phase, so a constant offset applied equally to
        // both cancels out exactly. Don't try to zero the counter here --
        // it isn't necessary and adds a reset path that would itself need
        // verifying.
        repeat (4) @(posedge clk);

        for (i = 0; i < N_CYCLES; i = i + 1) begin
            @(negedge clk);
            pre_spikes = pre_mem[i];
            @(posedge clk);
            #1;
            if (post_spikes !== expected_post_mem[i]) begin
                spike_errors = spike_errors + 1;
                $display("SPIKE MISMATCH cycle %0d: pre=%b expected=%b got=%b",
                          i, pre_mem[i], expected_post_mem[i], post_spikes);
            end
        end

        // Let the STDP queue fully drain before checking final weights --
        // there may still be pending updates from the last few spikes.
        // QUEUE_DEPTH cycles is always enough to drain completely.
        @(negedge clk);
        pre_spikes = 0;   // stop stimulus while the queue drains (golden model does the same)
        repeat (DRAIN) @(posedge clk);

        for (n = 0; n < N_NEURONS; n = n + 1) begin
            for (k = 0; k < N_INPUTS; k = k + 1) begin
                if (cb.weights[n][k] !== $signed(expected_final_mem[n * N_INPUTS + k])) begin
                    weight_errors = weight_errors + 1;
                    $display("WEIGHT MISMATCH neuron=%0d input=%0d expected=%0d got=%0d",
                              n, k, $signed(expected_final_mem[n * N_INPUTS + k]), cb.weights[n][k]);
                end
            end
        end

        if (spike_errors == 0 && weight_errors == 0)
            $display("PASS: spike raster and final weight matrix both matched the golden model.");
        else
            $display("FAIL: %0d spike mismatches, %0d weight mismatches.", spike_errors, weight_errors);

        $finish;
    end

endmodule
