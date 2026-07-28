// lif_neuron_tb.v
//
// Self-checking testbench for lif_neuron.v. Replays the stimulus produced by
// python/lif_fixed_point_golden.py and compares the RTL's spike output
// against the golden model's expected spike, cycle by cycle.
//
// Run with Icarus Verilog:
//   iverilog -o sim lif_neuron.v lif_neuron_tb.v
//   vvp sim
//
// Regenerate test_vectors_in.hex / test_vectors_out.hex first with:
//   python3 ../python/lif_fixed_point_golden.py

`timescale 1ns/1ps

module lif_neuron_tb;

    localparam integer WIDTH    = 6;
    localparam integer SHIFT_N  = 2;
    localparam integer IN_WIDTH = 8;
    localparam integer N_CYCLES = 64;

    reg                      clk = 0;
    reg                      rst_n;
    reg                      in_valid;
    reg  signed [IN_WIDTH-1:0] weighted_in;
    wire                     spike;
    wire [WIDTH-1:0]         v_mem;

    reg  [IN_WIDTH-1:0] stim_mem      [0:N_CYCLES-1];
    reg                 expected_mem  [0:N_CYCLES-1];

    integer i;
    integer errors = 0;

    lif_neuron #(
        .WIDTH(WIDTH),
        .SHIFT_N(SHIFT_N),
        .IN_WIDTH(IN_WIDTH)
    ) dut (
        .clk(clk),
        .rst_n(rst_n),
        .in_valid(in_valid),
        .weighted_in(weighted_in),
        .spike(spike),
        .v_mem(v_mem)
    );

    // 100 MHz-equivalent clock (period irrelevant for functional sim)
    always #5 clk = ~clk;

    initial begin
        $readmemh("test_vectors_in.hex", stim_mem);
        $readmemb("test_vectors_out.hex", expected_mem);

        rst_n = 0;
        in_valid = 0;
        weighted_in = 0;
        @(posedge clk); @(posedge clk);
        rst_n = 1;

        for (i = 0; i < N_CYCLES; i = i + 1) begin
            @(negedge clk);
            in_valid    = 1'b1;
            weighted_in = stim_mem[i]; // already 2's complement in hex file
            @(posedge clk);
            #1; // let spike/v_mem settle after the clock edge
            if (spike !== expected_mem[i]) begin
                errors = errors + 1;
                $display("MISMATCH cycle %0d: in=%0d expected_spike=%0d got_spike=%0d v_mem=%0d",
                          i, $signed(weighted_in), expected_mem[i], spike, v_mem);
            end else begin
                $display("ok      cycle %0d: in=%0d spike=%0d v_mem=%0d",
                          i, $signed(weighted_in), spike, v_mem);
            end
        end

        if (errors == 0)
            $display("PASS: all %0d cycles matched the golden model.", N_CYCLES);
        else
            $display("FAIL: %0d/%0d cycles mismatched the golden model.", errors, N_CYCLES);

        $finish;
    end

endmodule
