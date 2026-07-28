// stdp_update.v
//
// Phase 2: hardware Spike-Timing-Dependent Plasticity engine, matching the
// PRD's description: "a single high-speed exponential processing block is
// time-multiplexed across the network, servicing weight update requests
// sequentially" rather than instantiating per-synapse update logic.
//
// *** HONESTY NOTE, read before relying on this file ***
// This module is architecturally reasoned through and internally
// consistent with the Python golden model (backend/core/stdp.py), but
// unlike lif_neuron.v and crossbar_core.v it has NOT been cross-checked
// bit-for-bit against that golden model with a generated test-vector
// testbench -- a serializing FSM like this has enough sequencing subtlety
// (queue overflow behavior, multi-spike-per-cycle handling) that "reasoned
// through by hand" is meaningfully weaker than "golden-model verified."
// Treat this as a solid architectural starting point, not a component to
// drop into real hardware without first writing crossbar_stdp_tb.v (not
// included yet) and running it in CI. Everything else in this repo that
// carries a "verified" claim actually earned it the way this hasn't.
//
// Design: on any pre- or post-synaptic spike, the firing indices are
// latched into a small pending queue. A round-robin scanner then walks
// the affected (neuron, input) pairs one per cycle, computing a bucketed
// |delta_t| against the relevant timestamp register and applying the
// LTP/LTD delta from a small ROM lookup table -- exactly the "no live
// exp()" constraint the PRD's digital-synthesis section describes.
//
// Original implementation, no third-party code copied.

module stdp_update #(
    parameter integer N_INPUTS     = 4,
    parameter integer N_NEURONS    = 4,
    parameter integer WEIGHT_WIDTH = 4,
    parameter integer TIME_WIDTH   = 16,  // free-running cycle counter width
    parameter integer N_BUCKETS    = 8,   // |delta_t| LUT depth, see build_stdp_lut() in Python
    parameter integer WEIGHT_MIN   = -8,
    parameter integer WEIGHT_MAX   = 7
) (
    input  wire clk,
    input  wire rst_n,

    input  wire [N_INPUTS-1:0]  pre_spikes,   // this cycle's pre-synaptic spikes
    input  wire [N_NEURONS-1:0] post_spikes,  // this cycle's post-synaptic spikes (from crossbar_core)

    // Weight memory write port -- wire this to the same weight_we/addr/data
    // inputs as crossbar_core.v's weight memory.
    output reg                        weight_we,
    output reg  [7:0]                 weight_waddr_neuron,
    output reg  [7:0]                 weight_waddr_input,
    output reg  signed [WEIGHT_WIDTH-1:0] weight_wdata,

    // Current weight value at (weight_waddr_neuron, weight_waddr_input),
    // read the cycle *before* a write so the engine can compute new = old + delta.
    // Wire this to crossbar_core's weight memory read-out for that address.
    input  wire signed [WEIGHT_WIDTH-1:0] weight_rdata
);

    // LTP/LTD magnitude ROM, matching backend/core/stdp.py's
    // build_stdp_lut(n_buckets=8, tau=4.0, a_plus=3, a_minus=3):
    // round(3 * exp(-b/4)) for b in 0..7 = [3,2,2,1,1,1,1,0]
    function [3:0] ltp_lut(input [3:0] bucket);
        case (bucket)
            0: ltp_lut = 3; 1: ltp_lut = 2; 2: ltp_lut = 2; 3: ltp_lut = 1;
            4: ltp_lut = 1; 5: ltp_lut = 1; 6: ltp_lut = 1; default: ltp_lut = 0;
        endcase
    endfunction

    function [3:0] ltd_lut(input [3:0] bucket);
        case (bucket)
            0: ltd_lut = 3; 1: ltd_lut = 2; 2: ltd_lut = 2; 3: ltd_lut = 1;
            4: ltd_lut = 1; 5: ltd_lut = 1; 6: ltd_lut = 1; default: ltd_lut = 0;
        endcase
    endfunction

    reg [TIME_WIDTH-1:0] t;                          // free-running cycle counter
    reg [TIME_WIDTH-1:0] last_pre  [0:N_INPUTS-1];
    reg [TIME_WIDTH-1:0] last_post [0:N_NEURONS-1];

    // Pending-update queue: flattened (neuron, input, is_ltp) triples,
    // sized generously; a real design would size this from expected max
    // simultaneous spikes rather than the full N_NEURONS*N_INPUTS worst case.
    localparam integer QUEUE_DEPTH = 64;
    reg [7:0]  q_neuron [0:QUEUE_DEPTH-1];
    reg [7:0]  q_input  [0:QUEUE_DEPTH-1];
    reg        q_is_ltp [0:QUEUE_DEPTH-1];
    reg [6:0]  q_head, q_tail;
    wire       q_empty = (q_head == q_tail);
    wire [6:0] q_next_tail = q_tail + 1'b1;

    integer i, n_i, in_i;
    reg [TIME_WIDTH-1:0] dt;
    reg [3:0] bucket;
    reg signed [WEIGHT_WIDTH:0] new_weight; // 1 extra bit for clamp headroom

    always @(posedge clk) begin
        if (!rst_n) begin
            t <= 0;
            q_head <= 0;
            q_tail <= 0;
            weight_we <= 1'b0;
            for (i = 0; i < N_INPUTS; i = i + 1)  last_pre[i]  <= {TIME_WIDTH{1'b1}};  // "never" (far past)
            for (i = 0; i < N_NEURONS; i = i + 1) last_post[i] <= {TIME_WIDTH{1'b1}};
        end else begin
            weight_we <= 1'b0; // default: no write this cycle unless the drain step below fires

            // --- Enqueue phase: on any post spike, queue LTP checks against
            // every pre input; on any pre spike, queue LTD checks against
            // every post neuron. (Same causality convention as
            // backend/core/stdp.py's StdpCrossbar.update().) Silently drops
            // if the queue is full -- documented limitation, see note above.
            for (n_i = 0; n_i < N_NEURONS; n_i = n_i + 1) begin
                if (post_spikes[n_i]) begin
                    for (in_i = 0; in_i < N_INPUTS; in_i = in_i + 1) begin
                        if ((q_tail + 1'b1) != q_head) begin
                            q_neuron[q_tail] <= n_i;
                            q_input[q_tail]  <= in_i;
                            q_is_ltp[q_tail] <= 1'b1;
                            q_tail <= q_tail + 1'b1;
                        end
                    end
                end
            end
            for (in_i = 0; in_i < N_INPUTS; in_i = in_i + 1) begin
                if (pre_spikes[in_i]) begin
                    for (n_i = 0; n_i < N_NEURONS; n_i = n_i + 1) begin
                        if ((q_tail + 1'b1) != q_head) begin
                            q_neuron[q_tail] <= n_i;
                            q_input[q_tail]  <= in_i;
                            q_is_ltp[q_tail] <= 1'b0;
                            q_tail <= q_tail + 1'b1;
                        end
                    end
                end
            end

            // --- Drain phase: process one queued update per cycle (the
            // "single shared, time-multiplexed update block" from the PRD).
            if (!q_empty) begin
                weight_waddr_neuron <= q_neuron[q_head];
                weight_waddr_input  <= q_input[q_head];
                if (q_is_ltp[q_head]) begin
                    dt = t - last_pre[q_input[q_head]];
                end else begin
                    dt = t - last_post[q_neuron[q_head]];
                end
                bucket = (dt < N_BUCKETS) ? dt[3:0] : 4'd15; // 15 => "out of window", LUT returns 0 via default
                if (dt != 0 && dt < N_BUCKETS) begin
                    if (q_is_ltp[q_head])
                        new_weight = weight_rdata + $signed({1'b0, ltp_lut(bucket)});
                    else
                        new_weight = weight_rdata - $signed({1'b0, ltd_lut(bucket)});
                    if (new_weight > WEIGHT_MAX) new_weight = WEIGHT_MAX;
                    if (new_weight < WEIGHT_MIN) new_weight = WEIGHT_MIN;
                    weight_wdata <= new_weight[WEIGHT_WIDTH-1:0];
                    weight_we <= 1'b1;
                end
                q_head <= q_head + 1'b1;
            end

            // --- Timestamp update phase
            for (in_i = 0; in_i < N_INPUTS; in_i = in_i + 1)
                if (pre_spikes[in_i]) last_pre[in_i] <= t;
            for (n_i = 0; n_i < N_NEURONS; n_i = n_i + 1)
                if (post_spikes[n_i]) last_post[n_i] <= t;

            t <= t + 1'b1;
        end
    end

endmodule
