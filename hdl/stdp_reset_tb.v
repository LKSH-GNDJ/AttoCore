// stdp_reset_tb.v
//
// Directed test for stdp_update.v right after reset. The main integration
// testbench idles ~25 cycles after reset before any spike, so it can never
// notice a wrong "this input/neuron has never spiked" rule: with a naive
// zero timestamp, dt = t - 0 falls inside the 8-cycle LTP/LTD window for the
// first few cycles after reset and produces a bogus weight update.
//
// Here a pre-synaptic spike arrives 2 cycles after reset while NO post spike
// has ever happened. The LTD scan must find "post never seen" and write nothing.
// Then a post spike follows: the LTP for that input's synapses (pre HAS been
// seen) must write exactly where expected.
`timescale 1ns/1ps

module stdp_reset_tb;
    reg clk = 0, rst_n = 0;
    reg [1:0] pre_spikes = 0;
    reg [1:0] post_spikes = 0;
    wire we; wire [7:0] wn, wi; wire signed [3:0] wd;
    wire [7:0] rn, ri;
    wire signed [3:0] rdata = 4'sd2;   // every synapse reads as 2

    stdp_update #(.N_INPUTS(2), .N_NEURONS(2), .WEIGHT_WIDTH(4)) dut (
        .clk(clk), .rst_n(rst_n), .pre_spikes(pre_spikes), .post_spikes(post_spikes),
        .weight_we(we), .weight_waddr_neuron(wn), .weight_waddr_input(wi), .weight_wdata(wd),
        .weight_raddr_neuron(rn), .weight_raddr_input(ri), .weight_rdata(rdata));

    always #5 clk = ~clk;

    integer cyc = 0, writes_phase1 = 0, writes_phase2 = 0, bad = 0;
    reg phase2 = 0;
    always @(posedge clk) if (rst_n) begin
        cyc <= cyc + 1;
        if (we) begin
            if (phase2) begin
                writes_phase2 = writes_phase2 + 1;
                // LTP after a pre spike on input 0 and a post spike on neuron 1:
                // only synapse (neuron 1, input 0) may be potentiated, 2 -> 2+delta (> 2)
                if (!(wn == 1 && wi == 0 && wd > 2)) begin
                    bad = bad + 1; $display("UNEXPECTED write n=%0d j=%0d w=%0d", wn, wi, wd);
                end
            end else begin
                writes_phase1 = writes_phase1 + 1;
                $display("UNEXPECTED write before any post spike: n=%0d j=%0d w=%0d", wn, wi, wd);
            end
        end
    end

    initial begin
        repeat (2) @(posedge clk); #1 rst_n = 1;
        repeat (2) @(posedge clk); #1 pre_spikes = 2'b01;   // pre spike on input 0, 2 cycles after reset
        @(posedge clk); #1 pre_spikes = 2'b00;
        repeat (2) @(posedge clk);                          // LTD flags drain here: nothing may be written
        #1 phase2 = 1; post_spikes = 2'b10;                 // post spike on neuron 1 (pre was seen on input 0 only)
        @(posedge clk); #1 post_spikes = 2'b00;
        repeat (12) @(posedge clk);
        if (writes_phase1 == 0 && bad == 0 && writes_phase2 == 1)
            $display("PASS: no bogus update after reset; later LTP hit exactly the expected synapse (%0d write).", writes_phase2);
        else
            $display("FAIL: %0d writes before any post spike, %0d unexpected, %0d LTP writes (expected 1).", writes_phase1, bad, writes_phase2);
        $finish;
    end
endmodule
