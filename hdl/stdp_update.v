// stdp_update.v
//
// Hardware STDP engine, one shared update datapath that services one
// (neuron, input) synapse per clock cycle -- the "single time-multiplexed
// update block" idea from the PRD.
//
// v0.4 REDESIGN (pending-flag scanner). The earlier version buffered work in
// a 64-entry circular queue and enqueued up to N_NEURONS*N_INPUTS entries in
// one cycle. That unrolled into ~96 write ports on the queue memories, which
// Yosys could not synthesise (it timed out). This version keeps the work list
// as two small flag matrices held in flip-flops:
//
//   pend_ltp[n*N_INPUTS+j]  a post spike of neuron n is waiting to potentiate synapse (n,j)
//   pend_ltd[n*N_INPUTS+j]  a pre  spike of input  j is waiting to depress     synapse (n,j)
//
// Each cycle: a scan picks ONE pending flag (row-major within a class; LTP and
// LTD alternate when both have work), reads that
// synapse's weight, applies the LUT delta, and issues one registered write.
// New spikes set flags at the clock edge; a flag set in the same cycle as it is
// cleared stays set (the new event wins).
//
// Behavioural differences from the old queue, all deliberate:
//   * no drops: flags cannot overflow (the old queue silently dropped when full);
//   * repeated events on the same synapse that are still pending MERGE into one
//     update instead of producing duplicate entries;
//   * drain order is the fixed priority above, not arrival order.
// python/crossbar_stdp_golden.py models exactly this behaviour.
//
// v0.5 EXACT EVENT TIMING. dt is measured when the spike HAPPENS, not when the
// synapse is serviced. Each input keeps a small saturating "age" counter
// (cycles since it last spiked) and each neuron likewise; when a spike sets a
// pending flag, the age of the partner side at that moment is stored with the
// flag (one 4-bit dt per flag). Servicing later is just a LUT lookup with the
// stored dt, so a long backlog no longer pushes events out of the LUT window.
// An age equal to N_BUCKETS means "outside the window or never spiked", which
// also removes any need for timestamps, a time counter, or never-spiked flags.
// A newer event on a still-pending synapse overwrites the older one (merge).
//
// Original implementation, no third-party code copied.

module stdp_update #(
    parameter integer N_INPUTS     = 4,
    parameter integer N_NEURONS    = 4,
    parameter integer WEIGHT_WIDTH = 4,
    parameter integer N_BUCKETS    = 8,   // |delta_t| LUT depth (must be <= 15), see build_stdp_lut() in Python
    parameter integer WEIGHT_MIN   = -7,  // matches backend STDP clamp (-7..7)
    parameter integer WEIGHT_MAX   = 7,
    parameter integer LANES        = 1    // parallel scanners; neuron n is served by lane n % LANES (see docs/V09_PLAN.md)
) (
    input  wire clk,
    input  wire rst_n,

    input  wire [N_INPUTS-1:0]  pre_spikes,   // this cycle's pre-synaptic spikes
    input  wire [N_NEURONS-1:0] post_spikes,  // this cycle's post-synaptic spikes (from crossbar_core)

    // Weight memory write port (registered): wire to crossbar_core.v
    // LANES-wide vectors (lane l = bits [l*width +: width]); at LANES=1 the widths are the original ones.
    output reg  [LANES-1:0]           weight_we,
    output reg  [8*LANES-1:0]         weight_waddr_neuron,
    output reg  [8*LANES-1:0]         weight_waddr_input,
    output reg  [WEIGHT_WIDTH*LANES-1:0] weight_wdata,

    // Weight memory read port (combinational): the address is the synapse the
    // scanner has selected this cycle, so the read and the eventual write refer
    // to the same (neuron, input) pair.
    output wire [8*LANES-1:0]         weight_raddr_neuron,
    output wire [8*LANES-1:0]         weight_raddr_input,
    input  wire [WEIGHT_WIDTH*LANES-1:0] weight_rdata
);

    // LTP/LTD magnitude ROM = round(3*exp(-b/4)) for b in 0..7
    // (matches backend/core/stdp.py build_stdp_lut(); checked by tests).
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

    localparam integer N_FLAGS = N_NEURONS * N_INPUTS;

    // Age counters, 4 bits, saturating at N_BUCKETS ("outside window / never").
    //   ageP[j]  at edge t = t - (time of input j's last spike at times <= t-1)
    //   ageP_d[j] = ageP one edge ago: exactly the dt a post event (which is
    //             seen one edge late, because lif_neuron's spike is registered)
    //             needs against the last pre spike strictly before it
    //   ageQ[n]  at edge t = t - (time of neuron n's last post spike seen at
    //             edges <= t-1, i.e. spike times <= t-2); a post spike seen
    //             THIS edge (time t-1) is folded in combinationally below
    reg [3:0] ageP   [0:N_INPUTS-1];
    reg [3:0] ageP_d [0:N_INPUTS-1];
    reg [3:0] ageQ   [0:N_NEURONS-1];

    // MK10: pending work is kept as three 2-bit saturating counters per synapse and class - one per
    // DISTINCT LUT magnitude. The LUT only ever returns 3, 2 or 1 (buckets 0 / 1-2 / 3-7), so grouping by
    // magnitude captures each event's weight change exactly, which is the quantity that matters.
    //
    // History: a 1-bit flag merged repeated events (MK8 and earlier: 189 of the ideal model's 943 updates
    // applied at 16x16); a 3-bit counter (MK9) fixed the count but applied a burst with one stored dt,
    // which at 16x16 moved the final weights FURTHER from the ideal (935 -> 1022) because the magnitude
    // error compounded. Counters per magnitude have neither problem.
    reg [6*N_FLAGS-1:0] cnt_ltp, cnt_ltd;     // per synapse: {count of 3s, count of 2s, count of 1s}

    // ---- Combinational scan, one per lane ------------------------------------
    // Lane L serves neurons n with n % LANES == L. Within a lane, within each class (LTP, LTD) the first pending
    // flag in row-major order is chosen. When BOTH classes have work they alternate (turn_ltd[L]). A strict
    // "all LTP first" priority starves LTD under load (post spikes refill the LTP flags faster than they drain),
    // which showed up as a systematic potentiation bias against the ideal model.
    reg [LANES-1:0]   l_found, l_sel_ltp;
    reg [8*LANES-1:0] l_sel_n, l_sel_j;
    reg [LANES-1:0]   turn_ltd;
    reg        ltp_f, ltd_f;
    reg [7:0]  ltp_n, ltp_j, ltd_n, ltd_j;
    integer    ln, sn, sj;
    always @(*) begin
        for (ln = 0; ln < LANES; ln = ln + 1) begin
            ltp_f = 1'b0; ltp_n = 8'd0; ltp_j = 8'd0;
            ltd_f = 1'b0; ltd_n = 8'd0; ltd_j = 8'd0;
            for (sn = ln; sn < N_NEURONS; sn = sn + LANES)
                for (sj = 0; sj < N_INPUTS; sj = sj + 1) begin
                    if (!ltp_f && (cnt_ltp[(sn*N_INPUTS + sj)*6 +: 6] != 6'd0)) begin ltp_f = 1'b1; ltp_n = sn; ltp_j = sj; end
                    if (!ltd_f && (cnt_ltd[(sn*N_INPUTS + sj)*6 +: 6] != 6'd0)) begin ltd_f = 1'b1; ltd_n = sn; ltd_j = sj; end
                end
            l_found[ln]   = ltp_f | ltd_f;
            l_sel_ltp[ln] = ltp_f & ~(ltd_f & turn_ltd[ln]);
            l_sel_n[8*ln +: 8] = l_sel_ltp[ln] ? ltp_n : ltd_n;
            l_sel_j[8*ln +: 8] = l_sel_ltp[ln] ? ltp_j : ltd_j;
        end
    end

    // Read-after-write bypass (per lane; lanes own disjoint rows, so only the same lane can conflict). The write
    // issued on the previous edge is still in flight (registered weight_we/waddr/wdata here, then crossbar_core's
    // own registered memory write), so a read of the SAME synapse on this edge would return the stale weight and the
    // new update would overwrite the previous one (a lost update, e.g. an LTP then an LTD on one synapse in
    // consecutive cycles). Forward the in-flight value instead.
    assign weight_raddr_neuron = l_sel_n;
    assign weight_raddr_input  = l_sel_j;

    // ---- Sequential: drain one, then set flags for this cycle's spikes -----
    integer i, n_i, in_i, ln_i;
    reg [7:0] s_n, s_j;
    reg signed [WEIGHT_WIDTH-1:0] w_base;
    reg [3:0] ltp_mag, ltd_mag;   // MK10: magnitude of the pending update being applied
    reg [3:0] d;
    reg signed [WEIGHT_WIDTH:0] new_weight; // 1 extra bit for clamp headroom
    reg [6*N_FLAGS-1:0] next_ltp, next_ltd; // blocking scratch for this cycle's counter update

    always @(posedge clk) begin
        if (!rst_n) begin
            cnt_ltp <= {(6*N_FLAGS){1'b0}};
            cnt_ltd <= {(6*N_FLAGS){1'b0}};
            turn_ltd <= {LANES{1'b0}};
            weight_we <= {LANES{1'b0}};
            for (i = 0; i < N_INPUTS; i = i + 1)  begin ageP[i] <= N_BUCKETS; ageP_d[i] <= N_BUCKETS; end
            for (i = 0; i < N_NEURONS; i = i + 1) ageQ[i] <= N_BUCKETS;
        end else begin
            weight_we <= {LANES{1'b0}}; // default: no write unless a lane's drain step below fires

            next_ltp = cnt_ltp;
            next_ltd = cnt_ltd;

            // --- Drain: service the synapse chosen by the scan (OLD flags),
            // using the dt that was stored when the event happened.
            for (ln_i = 0; ln_i < LANES; ln_i = ln_i + 1) begin
                if (l_found[ln_i]) begin
                    s_n = l_sel_n[8*ln_i +: 8];
                    s_j = l_sel_j[8*ln_i +: 8];
                    turn_ltd[ln_i] <= l_sel_ltp[ln_i];   // next time prefer the other class
                    weight_waddr_neuron[8*ln_i +: 8] <= s_n;
                    weight_waddr_input[8*ln_i +: 8]  <= s_j;
                    // read-after-write bypass: forward this lane's in-flight write if it is the same synapse
                    if (weight_we[ln_i] && (weight_waddr_neuron[8*ln_i +: 8] == s_n) && (weight_waddr_input[8*ln_i +: 8] == s_j))
                        w_base = $signed(weight_wdata[WEIGHT_WIDTH*ln_i +: WEIGHT_WIDTH]);
                    else
                        w_base = $signed(weight_rdata[WEIGHT_WIDTH*ln_i +: WEIGHT_WIDTH]);
                    if (l_sel_ltp[ln_i]) begin
                        // largest pending magnitude first: 3s, then 2s, then 1s
                        if (next_ltp[(s_n*N_INPUTS + s_j)*6 +: 2] != 2'd0) begin
                            next_ltp[(s_n*N_INPUTS + s_j)*6 +: 2] = next_ltp[(s_n*N_INPUTS + s_j)*6 +: 2] - 2'd1;
                            ltp_mag = 4'd3;
                        end else if (next_ltp[(s_n*N_INPUTS + s_j)*6 + 2 +: 2] != 2'd0) begin
                            next_ltp[(s_n*N_INPUTS + s_j)*6 + 2 +: 2] = next_ltp[(s_n*N_INPUTS + s_j)*6 + 2 +: 2] - 2'd1;
                            ltp_mag = 4'd2;
                        end else begin
                            next_ltp[(s_n*N_INPUTS + s_j)*6 + 4 +: 2] = next_ltp[(s_n*N_INPUTS + s_j)*6 + 4 +: 2] - 2'd1;
                            ltp_mag = 4'd1;
                        end
                        new_weight = w_base + $signed({1'b0, ltp_mag});
                    end else begin
                        if (next_ltd[(s_n*N_INPUTS + s_j)*6 +: 2] != 2'd0) begin
                            next_ltd[(s_n*N_INPUTS + s_j)*6 +: 2] = next_ltd[(s_n*N_INPUTS + s_j)*6 +: 2] - 2'd1;
                            ltd_mag = 4'd3;
                        end else if (next_ltd[(s_n*N_INPUTS + s_j)*6 + 2 +: 2] != 2'd0) begin
                            next_ltd[(s_n*N_INPUTS + s_j)*6 + 2 +: 2] = next_ltd[(s_n*N_INPUTS + s_j)*6 + 2 +: 2] - 2'd1;
                            ltd_mag = 4'd2;
                        end else begin
                            next_ltd[(s_n*N_INPUTS + s_j)*6 + 4 +: 2] = next_ltd[(s_n*N_INPUTS + s_j)*6 + 4 +: 2] - 2'd1;
                            ltd_mag = 4'd1;
                        end
                        new_weight = w_base - $signed({1'b0, ltd_mag});
                    end
                    if (new_weight > WEIGHT_MAX) new_weight = WEIGHT_MAX;
                    if (new_weight < WEIGHT_MIN) new_weight = WEIGHT_MIN;
                    weight_wdata[WEIGHT_WIDTH*ln_i +: WEIGHT_WIDTH] <= new_weight[WEIGHT_WIDTH-1:0];
                    weight_we[ln_i] <= 1'b1;
                end
            end

            // --- Set flags for this cycle's spikes (applied AFTER the clear,
            // so a new event for the synapse just serviced stays pending).
            // Only events whose partner spiked inside the window set a flag.
            for (n_i = 0; n_i < N_NEURONS; n_i = n_i + 1)
                if (post_spikes[n_i])
                    for (in_i = 0; in_i < N_INPUTS; in_i = in_i + 1)
                        if (ageP_d[in_i] < N_BUCKETS) begin
                            case (ltp_lut(ageP_d[in_i]))
                                4'd3: if (next_ltp[(n_i*N_INPUTS + in_i)*6 +: 2] != 2'd3)
                                          next_ltp[(n_i*N_INPUTS + in_i)*6 +: 2] = next_ltp[(n_i*N_INPUTS + in_i)*6 +: 2] + 2'd1;
                                4'd2: if (next_ltp[(n_i*N_INPUTS + in_i)*6 + 2 +: 2] != 2'd3)
                                          next_ltp[(n_i*N_INPUTS + in_i)*6 + 2 +: 2] = next_ltp[(n_i*N_INPUTS + in_i)*6 + 2 +: 2] + 2'd1;
                                default: if (next_ltp[(n_i*N_INPUTS + in_i)*6 + 4 +: 2] != 2'd3)
                                          next_ltp[(n_i*N_INPUTS + in_i)*6 + 4 +: 2] = next_ltp[(n_i*N_INPUTS + in_i)*6 + 4 +: 2] + 2'd1;
                            endcase
                        end
            for (in_i = 0; in_i < N_INPUTS; in_i = in_i + 1)
                if (pre_spikes[in_i])
                    for (n_i = 0; n_i < N_NEURONS; n_i = n_i + 1) begin
                        d = post_spikes[n_i] ? 4'd1 : ageQ[n_i];
                        if (d < N_BUCKETS) begin
                            case (ltd_lut(d))
                                4'd3: if (next_ltd[(n_i*N_INPUTS + in_i)*6 +: 2] != 2'd3)
                                          next_ltd[(n_i*N_INPUTS + in_i)*6 +: 2] = next_ltd[(n_i*N_INPUTS + in_i)*6 +: 2] + 2'd1;
                                4'd2: if (next_ltd[(n_i*N_INPUTS + in_i)*6 + 2 +: 2] != 2'd3)
                                          next_ltd[(n_i*N_INPUTS + in_i)*6 + 2 +: 2] = next_ltd[(n_i*N_INPUTS + in_i)*6 + 2 +: 2] + 2'd1;
                                default: if (next_ltd[(n_i*N_INPUTS + in_i)*6 + 4 +: 2] != 2'd3)
                                          next_ltd[(n_i*N_INPUTS + in_i)*6 + 4 +: 2] = next_ltd[(n_i*N_INPUTS + in_i)*6 + 4 +: 2] + 2'd1;
                            endcase
                        end
                    end
            cnt_ltp <= next_ltp;
            cnt_ltd <= next_ltd;

            // --- Age counters (saturating at N_BUCKETS)
            for (in_i = 0; in_i < N_INPUTS; in_i = in_i + 1) begin
                ageP_d[in_i] <= ageP[in_i];
                if (pre_spikes[in_i])            ageP[in_i] <= 4'd1;
                else if (ageP[in_i] < N_BUCKETS) ageP[in_i] <= ageP[in_i] + 1'b1;
            end
            for (n_i = 0; n_i < N_NEURONS; n_i = n_i + 1) begin
                if (post_spikes[n_i])            ageQ[n_i] <= 4'd2;
                else if (ageQ[n_i] < N_BUCKETS)  ageQ[n_i] <= ageQ[n_i] + 1'b1;
            end
        end
    end

endmodule
