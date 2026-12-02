// stdp_formal.v: properties of stdp_update.v that hold for ANY spike inputs and ANY weight read data:
//  P1 a write never carries a weight outside [WEIGHT_MIN, WEIGHT_MAX] (the clamp cannot be bypassed)
//  P2 a write address is always inside the array
//  P3 right after reset there is no write (no phantom update)
module stdp_formal #(parameter NI = 2, NN = 2) (
    input clk, input rst_n,
    input [NI-1:0] pre_spikes, input [NN-1:0] post_spikes,
    input signed [3:0] weight_rdata
);
    wire we;
    wire [7:0] wn, wi, rn, ri;
    wire signed [3:0] wd;
    stdp_update #(.N_INPUTS(NI), .N_NEURONS(NN), .WEIGHT_WIDTH(4)) dut (
        .clk(clk), .rst_n(rst_n), .pre_spikes(pre_spikes), .post_spikes(post_spikes),
        .weight_we(we), .weight_waddr_neuron(wn), .weight_waddr_input(wi), .weight_wdata(wd),
        .weight_raddr_neuron(rn), .weight_raddr_input(ri), .weight_rdata(weight_rdata));

    reg init = 1'b1;
    reg after_reset = 1'b0;
    always @(posedge clk) begin init <= 1'b0; after_reset <= !rst_n; end

    always @* begin
        if (init) assume (!rst_n);
        if (!init && we) begin
            assert (wd >= -7 && wd <= 7);                  // P1
            assert (wn < NN && wi < NI);                   // P2
        end
        if (!init && after_reset) assert (!we);            // P3
    end
endmodule
