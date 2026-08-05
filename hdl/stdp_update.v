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
// testbench, and has never been run through an actual Verilog simulator.
//
// What HAS been verified (see tests/test_stdp_queue_mechanics.py): the
// pending-update queue's pointer arithmetic -- no collisions, no
// out-of-range access, correct enqueue/drop/drain conservation, including
// when multiple synapses spike in the same clock cycle. This queue went
// through two real, wrong "fixes" before landing correct (see the
// QUEUE_DEPTH comment below for the full story) -- a useful reminder that
// "I reasoned about it and it seems right" is not the same bar as
// "I checked it against an independent model," even for something as
// contained as pointer arithmetic.
//
// What has NOT been verified: the actual LTP/LTD weight-update math and
// its cycle-by-cycle timing against backend/core/stdp.py's StdpCrossbar
// (the two models don't even use the same update timing by design --
// Python applies updates immediately/combinationally, this hardware
// defers them through the queue -- so a real equivalence check needs a
// purpose-built testbench, not just "run both and diff," and that
// testbench doesn't exist yet).
//
// Treat this as a solid, partially-verified architectural design, not a
// component to drop into real hardware without first writing
// crossbar_stdp_tb.v and running it in CI.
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

    // Weight memory write port -- wire this to crossbar_core.v's
    // weight_we/weight_waddr_neuron/weight_waddr_input/weight_wdata.
    output reg                        weight_we,
    output reg  [7:0]                 weight_waddr_neuron,
    output reg  [7:0]                 weight_waddr_input,
    output reg  signed [WEIGHT_WIDTH-1:0] weight_wdata,

    // Weight memory read port -- wire to crossbar_core.v's combinational
    // weight_raddr_neuron/weight_raddr_input/weight_rdata. Deliberately a
    // SEPARATE address pair from the write port above, driven
    // combinationally from the current queue head (see the `assign`
    // statements below, placed after q_head/q_neuron/q_input are
    // declared): an earlier version of this file reused the registered
    // write-address output as the read address too, which meant
    // weight_rdata reflected the PREVIOUS cycle's queue entry while
    // weight_wdata got written to the NEW entry's address -- reading one
    // synapse's weight and writing it to a different synapse. Found by
    // tracing through the read/write timing before this was ever
    // synthesized. See README's Audit log.
    output wire [7:0]                 weight_raddr_neuron,
    output wire [7:0]                 weight_raddr_input,
    input  wire signed [WEIGHT_WIDTH-1:0] weight_rdata
);

    // LTP/LTD magnitude ROM, matching backend/core/stdp.py's
    // build_stdp_lut(n_buckets=8, tau=4.0, a_plus=3, a_minus=3). Actual
    // computed values (verified by running that function, not just
    // eyeballing the exp() formula -- the first version of this table had
    // bucket 7 wrong, off by one, caught the same way): round(3*exp(-b/4))
    // for b in 0..7 = [3, 2, 2, 1, 1, 1, 1, 1]. Bucket index 15 is used
    // internally as an "out of window" sentinel (see the drain-phase
    // `bucket = ... : 4'd15` assignment) and must keep resolving to 0 via
    // the default branch -- only literal bucket 7 needed correcting.
    function [3:0] ltp_lut(input [3:0] bucket);
        case (bucket)
            0: ltp_lut = 3; 1: ltp_lut = 2; 2: ltp_lut = 2; 3: ltp_lut = 1;
            4: ltp_lut = 1; 5: ltp_lut = 1; 6: ltp_lut = 1; 7: ltp_lut = 1;
            default: ltp_lut = 0;
        endcase
    endfunction

    function [3:0] ltd_lut(input [3:0] bucket);
        case (bucket)
            0: ltd_lut = 3; 1: ltd_lut = 2; 2: ltd_lut = 2; 3: ltd_lut = 1;
            4: ltd_lut = 1; 5: ltd_lut = 1; 6: ltd_lut = 1; 7: ltd_lut = 1;
            default: ltd_lut = 0;
        endcase
    endfunction

    reg [TIME_WIDTH-1:0] t;                          // free-running cycle counter
    reg [TIME_WIDTH-1:0] last_pre  [0:N_INPUTS-1];
    reg [TIME_WIDTH-1:0] last_post [0:N_NEURONS-1];

    // Pending-update queue: flattened (neuron, input, is_ltp) triples,
    // sized generously; a real design would size this from expected max
    // simultaneous spikes rather than the full N_NEURONS*N_INPUTS worst case.
    //
    // QUEUE_DEPTH must be a power of two. Uses the "waste one slot" circular
    // buffer pattern: pointers are exactly log2(QUEUE_DEPTH) bits (6, for
    // depth 64) and are used directly as array indices with no separate
    // masking -- full is (tail+1==head), giving QUEUE_DEPTH-1 = 63 usable
    // slots. An earlier version of this file used 7-bit pointers (the
    // "extra disambiguation bit" pattern) but kept this pattern's full-check
    // formula, mixing the two incompatible schemes: the full check never
    // tripped until the pointers were 127 apart, letting the queue silently
    // overrun its 64 physical slots and collide. Caught by writing a
    // pointer-arithmetic verification in Python before trusting this file
    // (see the audit log in README.md) -- not by simulating the RTL itself,
    // which still hasn't been done. Fixed by switching to the simpler
    // 6-bit-pointer pattern above, where the two schemes can't be mixed.
    localparam integer QUEUE_DEPTH = 64;
    reg [7:0]  q_neuron [0:QUEUE_DEPTH-1];
    reg [7:0]  q_input  [0:QUEUE_DEPTH-1];
    reg        q_is_ltp [0:QUEUE_DEPTH-1];
    reg [5:0]  q_head, q_tail;
    wire       q_empty = (q_head == q_tail);

    // Combinational read address: always the current queue head. This
    // value (and the resulting weight_rdata coming back from
    // crossbar_core.v) is what the drain phase below uses to compute
    // new_weight, guaranteeing the read and the eventual write refer to
    // the exact same (neuron, input) pair -- see the port-declaration
    // comment above for the bug this fixes.
    assign weight_raddr_neuron = q_neuron[q_head];
    assign weight_raddr_input  = q_input[q_head];

    integer i, n_i, in_i;
    reg [TIME_WIDTH-1:0] dt;
    reg [3:0] bucket;
    reg signed [WEIGHT_WIDTH:0] new_weight; // 1 extra bit for clamp headroom
    reg [5:0] next_tail; // blocking scratch: tracks queue position WITHIN this
                          // cycle, since multiple spikes can enqueue in the
                          // same cycle and q_tail itself (non-blocking) only
                          // updates at the next clock edge. Using q_tail
                          // directly here was a second bug found during
                          // audit: every simultaneous enqueue in one cycle
                          // would have collided on the same array slot.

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
            // Uses the blocking `next_tail` scratch pointer (see its
            // declaration) so multiple spikes enqueued within this same
            // cycle land in distinct slots instead of colliding.
            next_tail = q_tail;
            for (n_i = 0; n_i < N_NEURONS; n_i = n_i + 1) begin
                if (post_spikes[n_i]) begin
                    for (in_i = 0; in_i < N_INPUTS; in_i = in_i + 1) begin
                        if ((next_tail + 1'b1) != q_head) begin
                            q_neuron[next_tail] <= n_i;
                            q_input[next_tail]  <= in_i;
                            q_is_ltp[next_tail] <= 1'b1;
                            next_tail = next_tail + 1'b1;
                        end
                    end
                end
            end
            for (in_i = 0; in_i < N_INPUTS; in_i = in_i + 1) begin
                if (pre_spikes[in_i]) begin
                    for (n_i = 0; n_i < N_NEURONS; n_i = n_i + 1) begin
                        if ((next_tail + 1'b1) != q_head) begin
                            q_neuron[next_tail] <= n_i;
                            q_input[next_tail]  <= in_i;
                            q_is_ltp[next_tail] <= 1'b0;
                            next_tail = next_tail + 1'b1;
                        end
                    end
                end
            end
            q_tail <= next_tail;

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
