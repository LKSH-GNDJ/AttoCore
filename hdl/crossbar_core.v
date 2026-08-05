// crossbar_core.v
//
// Phase 2: all-to-all synaptic crossbar connecting N_INPUTS pre-synaptic
// sources to N_NEURONS post-synaptic LIF neurons, per the PRD's
// "neurosynaptic crossbar topology". Each neuron reuses the exact,
// already-audited lif_neuron datapath from Phase 1 (hdl/lif_neuron.v) --
// this module only adds the weighted-sum front-end and weight memory.
//
// Weight precision: WEIGHT_WIDTH signed bits (default 4: magnitude 0-7 +
// sign, matching the PRD's stated 3-bit + 1-bit target).
//
// Weight memory has a single synchronous write port, addressed by
// (neuron, input) pair -- intended to be driven by an STDP update engine
// (see stdp_update.v) or by software during initial weight loading.
//
// Original implementation, no third-party code copied. Golden-model
// cross-checked at the datapath level -- see python/crossbar_golden.py
// and hdl/crossbar_tb.v. NOT simulator-verified in the environment this
// was written in (no iverilog available); the repo's CI pipeline
// (.github/workflows/ci.yml) runs it on every push once this is on GitHub.

module crossbar_core #(
    parameter integer N_INPUTS    = 4,
    parameter integer N_NEURONS   = 4,
    parameter integer WIDTH       = 6,   // membrane accumulator bits (matches lif_neuron.v)
    parameter integer SHIFT_N     = 2,   // beta = 2^-SHIFT_N
    parameter integer WEIGHT_WIDTH = 4,  // signed synaptic weight bits (-8..7, PRD targets -7..7)
    // Headroom for the weighted sum: worst case is all N_INPUTS synapses
    // active simultaneously with maximum-magnitude weight.
    parameter integer SUM_WIDTH   = WEIGHT_WIDTH + 8  // generous fixed margin, see note below
) (
    input  wire                      clk,
    input  wire                      rst_n,
    input  wire [N_INPUTS-1:0]       pre_spikes,      // this cycle's pre-synaptic spike vector

    // Weight memory write port (software init or STDP engine)
    input  wire                      weight_we,
    input  wire [7:0]                weight_waddr_neuron,
    input  wire [7:0]                weight_waddr_input,
    input  wire signed [WEIGHT_WIDTH-1:0] weight_wdata,

    // Weight memory read port -- purely combinational, zero latency,
    // address-independent of the write port above. Added so an external
    // STDP engine (see stdp_update.v) can read the current weight at a
    // given (neuron, input) pair and issue the updated value as a write
    // in the SAME cycle, using the SAME address, without a one-cycle
    // address/data mismatch. (An earlier design routed the "read" through
    // the registered write-address port, which would have read one
    // queue-entry's weight while writing another's -- caught by tracing
    // through the timing before it was ever synthesized, not by a
    // testbench. See README's Audit log.)
    input  wire [7:0]                weight_raddr_neuron,
    input  wire [7:0]                weight_raddr_input,
    output wire signed [WEIGHT_WIDTH-1:0] weight_rdata,

    output wire [N_NEURONS-1:0]      post_spikes,
    output wire [N_NEURONS*WIDTH-1:0] v_mem_flat       // debug/visualization, packed per neuron
);

    // NOTE on SUM_WIDTH: sized as WEIGHT_WIDTH + 8 as a simple, generous
    // fixed margin rather than a tight function of N_INPUTS, deliberately
    // erring safe after the Phase 1 audit found a headroom bug from an
    // under-sized accumulator. WEIGHT_WIDTH=4 (+-8 max) with up to 256
    // simultaneously active inputs (8 extra bits) covers N_INPUTS up to 64
    // (the GUI's max) with room to spare: 64 * 8 = 512 fits in 10 bits:
    // WEIGHT_WIDTH(4) + 8 = 12 bits >> needed. Widen this parameter if you
    // raise N_INPUTS or WEIGHT_WIDTH beyond the GUI's current ranges.

    reg signed [WEIGHT_WIDTH-1:0] weights [0:N_NEURONS-1][0:N_INPUTS-1];

    assign weight_rdata = weights[weight_raddr_neuron][weight_raddr_input];

    always @(posedge clk) begin
        if (weight_we) begin
            weights[weight_waddr_neuron][weight_waddr_input] <= weight_wdata;
        end
    end

    genvar n;
    generate
        for (n = 0; n < N_NEURONS; n = n + 1) begin : NEURONS
            reg signed [SUM_WIDTH-1:0] wsum;
            integer k;
            always @(*) begin
                wsum = {SUM_WIDTH{1'b0}};
                for (k = 0; k < N_INPUTS; k = k + 1) begin
                    if (pre_spikes[k]) wsum = wsum + weights[n][k];
                end
            end

            lif_neuron #(
                .WIDTH(WIDTH),
                .SHIFT_N(SHIFT_N),
                .IN_WIDTH(SUM_WIDTH)
            ) neuron_inst (
                .clk(clk),
                .rst_n(rst_n),
                .in_valid(1'b1),
                .weighted_in(wsum),
                .spike(post_spikes[n]),
                .v_mem(v_mem_flat[(n+1)*WIDTH-1 -: WIDTH])
            );
        end
    endgenerate

endmodule
