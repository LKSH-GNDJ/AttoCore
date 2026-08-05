// crossbar_tb.v
//
// Self-checking testbench for crossbar_core.v (which instantiates
// lif_neuron.v internally). Loads the golden-model weight matrix through
// the weight write port, then replays the pre-synaptic spike vectors and
// compares post-synaptic spikes against python/crossbar_golden.py's output.
//
// Run with Icarus Verilog:
//   iverilog -o sim lif_neuron.v crossbar_core.v crossbar_tb.v
//   vvp sim
//
// Regenerate vectors first with:
//   python3 ../python/crossbar_golden.py

`timescale 1ns/1ps

module crossbar_tb;

    localparam integer N_INPUTS     = 4;
    localparam integer N_NEURONS    = 4;
    localparam integer WIDTH        = 6;
    localparam integer SHIFT_N      = 2;
    localparam integer WEIGHT_WIDTH = 4;
    localparam integer N_CYCLES     = 64;

    reg clk = 0;
    reg rst_n;
    reg [N_INPUTS-1:0] pre_spikes;
    reg weight_we;
    reg [7:0] weight_waddr_neuron, weight_waddr_input;
    reg signed [WEIGHT_WIDTH-1:0] weight_wdata;
    wire [N_NEURONS-1:0] post_spikes;
    wire [N_NEURONS*WIDTH-1:0] v_mem_flat;
    wire signed [WEIGHT_WIDTH-1:0] weight_rdata_unused;

    reg [WEIGHT_WIDTH-1:0] weight_mem [0:N_NEURONS*N_INPUTS-1];
    reg [N_INPUTS-1:0]     pre_mem    [0:N_CYCLES-1];
    reg [N_NEURONS-1:0]    expected_mem [0:N_CYCLES-1];

    integer i, n, k;
    integer errors = 0;

    crossbar_core #(
        .N_INPUTS(N_INPUTS), .N_NEURONS(N_NEURONS),
        .WIDTH(WIDTH), .SHIFT_N(SHIFT_N), .WEIGHT_WIDTH(WEIGHT_WIDTH)
    ) dut (
        .clk(clk), .rst_n(rst_n),
        .pre_spikes(pre_spikes),
        .weight_we(weight_we),
        .weight_waddr_neuron(weight_waddr_neuron),
        .weight_waddr_input(weight_waddr_input),
        .weight_wdata(weight_wdata),
        .weight_raddr_neuron(8'd0),
        .weight_raddr_input(8'd0),
        .weight_rdata(weight_rdata_unused),
        .post_spikes(post_spikes),
        .v_mem_flat(v_mem_flat)
    );

    always #5 clk = ~clk;

    initial begin
        $readmemh("crossbar_weights.hex", weight_mem);
        $readmemh("crossbar_pre_spikes.hex", pre_mem);
        $readmemh("crossbar_expected_post.hex", expected_mem);

        rst_n = 0;
        weight_we = 0;
        pre_spikes = 0;
        @(posedge clk); @(posedge clk);
        rst_n = 1;

        // Load the golden weight matrix, row-major (neuron, input), matching
        // python/crossbar_golden.py's write order.
        for (n = 0; n < N_NEURONS; n = n + 1) begin
            for (k = 0; k < N_INPUTS; k = k + 1) begin
                @(negedge clk);
                weight_we = 1'b1;
                weight_waddr_neuron = n;
                weight_waddr_input  = k;
                weight_wdata = $signed(weight_mem[n * N_INPUTS + k]);
            end
        end
        @(negedge clk);
        weight_we = 1'b0;

        for (i = 0; i < N_CYCLES; i = i + 1) begin
            @(negedge clk);
            pre_spikes = pre_mem[i];
            @(posedge clk);
            #1;
            if (post_spikes !== expected_mem[i]) begin
                errors = errors + 1;
                $display("MISMATCH cycle %0d: pre=%b expected_post=%b got_post=%b",
                          i, pre_mem[i], expected_mem[i], post_spikes);
            end else begin
                $display("ok      cycle %0d: pre=%b post=%b", i, pre_mem[i], post_spikes);
            end
        end

        if (errors == 0)
            $display("PASS: all %0d cycles matched the golden model.", N_CYCLES);
        else
            $display("FAIL: %0d/%0d cycles mismatched the golden model.", errors, N_CYCLES);

        $finish;
    end

endmodule
