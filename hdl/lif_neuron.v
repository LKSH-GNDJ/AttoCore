// lif_neuron.v
//
// Phase 1 digital LIF neuron core.
// Original implementation written for this project -- architecturally
// inspired by published digital-SNN literature (see README for citations) but containing no third-party source code.
//
// Hardware-mapped math (matches python/lif_fixed_point_golden.py exactly):
//   decay = v >> SHIFT_N              // beta = 2^-SHIFT_N, no multiplier
//   raw   = v - decay + weighted_in   // signed accumulate
//   if (raw overflows WIDTH-bit unsigned range):
//       spike <= 1
//       v     <= 0                   // synchronous reset, same cycle
//   else:
//       spike <= 0
//       v     <= raw
//
// Threshold is implicit: theta = 2**WIDTH - 1 (the max value the
// accumulator can hold). There is no comparator and no separate
// subtract-on-spike step -- the adder's own overflow/underflow condition
// *is* the spike signal.

module lif_neuron #(
    parameter integer WIDTH   = 6,   // membrane accumulator bit-width (m)
    parameter integer SHIFT_N = 2,   // beta = 2^-SHIFT_N  (decay = v >> SHIFT_N)
                                     // MK2: was 3, which disagreed with every other default in the
                                     // project (schemas, crossbar_core, the GUI, the template).
    parameter integer IN_WIDTH = 8   // signed weighted-input bit-width
) (
    input  wire                    clk,
    input  wire                    rst_n,        // active-low synchronous reset
    input  wire                    in_valid,      // weighted_in is valid this cycle
    input  wire signed [IN_WIDTH-1:0] weighted_in, // sum of active synapse contributions
    output reg                     spike,         // 1-cycle pulse: overflow == spike
    output reg  [WIDTH-1:0]        v_mem          // membrane potential (debug/visualization)
);

    // Guard-bit headroom must cover BOTH the membrane range (WIDTH bits)
    // AND the per-cycle signed input range (IN_WIDTH bits) -- whichever is
    // larger -- plus margin for the add/subtract itself. Sizing this as
    // WIDTH+2 alone (ignoring IN_WIDTH) lets `raw` silently wrap around in
    // two's complement whenever IN_WIDTH > WIDTH, which corrupts the
    // overflow/spike decision instead of triggering it. Verified against
    // the Python golden model across the full width x shift x in_width
    // parameter space before landing this fix.
    localparam integer ACC_WIDTH = (WIDTH > IN_WIDTH ? WIDTH : IN_WIDTH) + 3;

    // Note on width extension: concatenation results are always UNSIGNED in
    // Verilog regardless of operand signedness, so assigning {2'b00, v_mem}
    // (width WIDTH+2) into the wider ACC_WIDTH-bit signed v_ext correctly
    // zero-extends it -- exactly right, since the membrane value is always
    // non-negative. weighted_in, by contrast, is wrapped in $signed(...)
    // before assignment, so it sign-extends into in_ext as it should for a
    // signed synaptic contribution. Verified bit-exactly against the golden
    // model across the full WIDTH x SHIFT_N x IN_WIDTH space -- see
    // tests/test_accumulator_width.py.
    wire signed [ACC_WIDTH-1:0] v_ext      = {2'b00, v_mem};
    wire signed [ACC_WIDTH-1:0] decay_ext  = v_ext >>> SHIFT_N;
    // Both ternary arms must be signed: a bare {N{1'b0}} replication is
    // UNSIGNED, which makes the whole ?: expression unsigned and
    // zero-extends a negative weighted_in into a huge positive number.
    // Found by the first real iverilog run (crossbar_tb), not by emulation.
    wire signed [ACC_WIDTH-1:0] zero_ext   = {ACC_WIDTH{1'b0}};
    wire signed [ACC_WIDTH-1:0] win_ext    = weighted_in;  // signed -> sign-extends
    wire signed [ACC_WIDTH-1:0] in_ext     = in_valid ? win_ext : zero_ext;
    wire signed [ACC_WIDTH-1:0] raw        = v_ext - decay_ext + in_ext;

    localparam signed [ACC_WIDTH-1:0] MAX_VAL = (1 <<< WIDTH) - 1;

    wire overflow = (raw > MAX_VAL) || (raw < 0);

    always @(posedge clk) begin
        if (!rst_n) begin
            v_mem <= {WIDTH{1'b0}};
            spike <= 1'b0;
        end else if (overflow) begin
            v_mem <= {WIDTH{1'b0}};   // reset-to-zero, same cycle as the spike
            spike <= 1'b1;
        end else begin
            v_mem <= raw[WIDTH-1:0];
            spike <= 1'b0;
        end
    end

endmodule
