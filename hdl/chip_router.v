// chip_router.v
//
// MK4 layer: the routing decision a multi-chip system needs. Spec: docs/MULTICHIP_ROUTING.md.
//
// A packet is 16 bits {dest[3:0], line[11:0]}. This router sits on one chip and decides, for every
// packet it sees, whether the packet is for this chip (eject to the local tile), for a chip further
// along the chain (forward down the outgoing link), or for a chip behind it (drop: the chain is
// one-way).
//
// The datapath is COMBINATIONAL and the counters are registered. That is deliberate: a registered
// "pop the link FIFO" pulse lags the packet it refers to by a cycle, so the same packet gets seen (and
// ejected) twice - which is exactly the bug the first version of this file had. The link FIFO is
// popped in the same cycle the packet is consumed, and the local tile sees a one-cycle combinational
// pulse, which is what the tile's spike input expects.
//
// Arbitration is LOCAL FIRST: a local packet is a one-cycle pulse from the packetiser and cannot be
// held, while a link packet waits in the link's receive FIFO and can be. So the link is back-pressured
// instead of dropped, and a local packet that finds the outgoing link busy is dropped and counted.
// The chain is therefore not lossless under overload - the same honest limit the link has.
//
// Original implementation, no third-party code copied.

module chip_router #(
    parameter integer MY_ID   = 0,
    parameter integer N_CHIPS = 2,
    parameter integer LINE_W  = 12
) (
    input  wire              clk,
    input  wire              rst_n,

    // from this chip's packetiser (aer_router): a one-cycle pulse, cannot be held
    input  wire              loc_valid,
    input  wire [15:0]       loc_pkt,

    // from the previous chip's link: its receive FIFO head, popped only when taken
    input  wire              lnk_valid,
    input  wire [15:0]       lnk_pkt,
    output wire              lnk_pop,

    // to this chip's tile: a one-cycle pulse on one input line
    output wire              ej_valid,
    output wire [LINE_W-1:0] ej_line,

    // to the next chip's link
    output wire              out_valid,
    output wire [15:0]       out_pkt,
    input  wire              out_ready,

    output reg  [15:0]       ejected,
    output reg  [15:0]       forwarded,
    output reg  [15:0]       dropped
);

    wire        take_loc = loc_valid;
    wire        take_lnk = lnk_valid && !loc_valid;      // local has priority
    wire [15:0] pkt_sel  = take_loc ? loc_pkt : lnk_pkt;
    wire [3:0]  d_sel    = pkt_sel[15:12];

    wire mine    = (d_sel == MY_ID);
    wire fwd     = (d_sel > MY_ID) && (d_sel < N_CHIPS);
    wire can_fwd = fwd && out_ready;
    wire behind  = !mine && !fwd;

    // a local packet is consumed whatever happens (it cannot be held); a link packet only when it can
    // be delivered or forwarded, otherwise it stays in the FIFO
    wire consume = take_loc || (take_lnk && (mine || can_fwd || behind));

    assign ej_valid  = consume && mine;
    assign ej_line   = pkt_sel[LINE_W-1:0];
    assign out_valid = consume && can_fwd;
    assign out_pkt   = pkt_sel;
    assign lnk_pop   = take_lnk && (mine || can_fwd || behind);

    always @(posedge clk) begin
        if (!rst_n) begin
            ejected   <= 16'd0;
            forwarded <= 16'd0;
            dropped   <= 16'd0;
        end else begin
            if (consume && mine)     ejected   <= ejected + 16'd1;
            if (consume && can_fwd)  forwarded <= forwarded + 16'd1;
            if (consume && behind)   dropped   <= dropped + 16'd1;
            // a local packet that could not be forwarded is consumed and dropped (behind is false,
            // can_fwd is false, mine is false), so count it too
            if (take_loc && !mine && !can_fwd) dropped <= dropped + 16'd1;
        end
    end

endmodule
