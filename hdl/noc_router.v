// noc_router.v: 5-port mesh router with flow control (docs/V10_PLAN.md, item 2).
//
// Ports 0..4 = Local, North, East, South, West ("input port p" = traffic arriving from direction p; "output port o" =
// traffic leaving toward direction o). Single-flit packets {dx[3:0], dy[3:0], line[7:0]}. Dimension-order (XY) routing:
// correct X first (dx > XPOS -> East), then Y (dy > YPOS -> South; row numbers grow southwards), then eject on Local.
// Every input has a FIFO of DEPTH. A packet moves only when the receiving FIFO has room (in_ready); otherwise it stays
// in its FIFO and the router counts a blocked cycle in `stalls`. Each output has a round-robin arbiter over the inputs
// whose head wants it. Outputs are combinational from registered state (no combinational path through two routers).
// The local input reserves one slot (ready = count < DEPTH-1) so a source with a registered output (aer_router) that
// decides one cycle ahead can never overflow it. DEPTH must be 2..15. `ovf` counts pushes into a full FIFO (count == DEPTH); it must stay 0.
module noc_router #(
    parameter integer XPOS  = 0,
    parameter integer YPOS  = 0,
    parameter integer DEPTH = 4
) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire [4:0]    in_valid,
    input  wire [79:0]   in_data,
    output wire [4:0]    in_ready,
    output reg  [4:0]    out_valid,
    output reg  [79:0]   out_data,
    input  wire [4:0]    out_ready,
    output reg  [15:0]   stalls,
    output reg  [15:0]   ovf
);
    reg [3:0]         cnt [0:4];
    reg [3:0]         rd  [0:4];
    reg [3:0]         wr  [0:4];
    reg [2:0]         rr  [0:4];

    // per-input FIFO storage: one small memory per port (one write port, one read port), so synthesis infers plain memories
    wire [79:0] hd_w;
    genvar gp;
    generate for (gp = 0; gp < 5; gp = gp + 1) begin : RDY
        assign in_ready[gp] = (cnt[gp] < ((gp == 0) ? DEPTH - 1 : DEPTH));
        reg [15:0] mem [0:DEPTH-1];
        assign hd_w[16*gp +: 16] = mem[rd[gp]];
        always @(posedge clk) if (in_valid[gp]) mem[wr[gp]] <= in_data[16*gp +: 16];
    end endgenerate

    // ---- combinational: heads, desired outputs, arbitration
    // Written with narrow constant-indexed logic (no % or * on variables) so Yosys finishes quickly.
    function [3:0] pick(input [4:0] req, input [2:0] ptr);     // round-robin: {found, index} of the first request at/after ptr
        reg [3:0] idx;           // 4 bits: ptr (0..4) + k (0..4) reaches 8
        reg       f;
        integer   kk;
        begin
            f = 1'b0; pick = 4'd0;
            for (kk = 0; kk < 5; kk = kk + 1) begin
                idx = {1'b0, ptr} + kk[3:0];
                if (idx >= 4'd5) idx = idx - 4'd5;
                if (!f && req[idx[2:0]]) begin f = 1'b1; pick = {1'b1, idx[2:0]}; end
            end
        end
    endfunction
    function [15:0] sel16(input [79:0] v, input [2:0] idx);
        case (idx)
            3'd0: sel16 = v[15:0];   3'd1: sel16 = v[31:16]; 3'd2: sel16 = v[47:32];
            3'd3: sel16 = v[63:48];  default: sel16 = v[79:64];
        endcase
    endfunction

    reg [4:0]  hv;
    reg [79:0] hd;
    reg [14:0] want;
    reg [4:0]  pop;
    reg [14:0] gnt;          // gnt[3*o +: 3] = input granted to output o
    reg        blk;
    reg [4:0]  req;
    reg [3:0]  g;
    integer    p, o;
    always @(*) begin
        hv = 5'b0; hd = 80'b0; want = 15'b0;
        for (p = 0; p < 5; p = p + 1) begin
            hv[p] = (cnt[p] != 0);
            hd[16*p +: 16] = hd_w[16*p +: 16];
            if      (hd_w[16*p + 12 +: 4] > XPOS) want[3*p +: 3] = 3'd2;
            else if (hd_w[16*p + 12 +: 4] < XPOS) want[3*p +: 3] = 3'd4;
            else if (hd_w[16*p + 8 +: 4]  > YPOS) want[3*p +: 3] = 3'd3;
            else if (hd_w[16*p + 8 +: 4]  < YPOS) want[3*p +: 3] = 3'd1;
            else                                  want[3*p +: 3] = 3'd0;
        end
        pop = 5'b0; gnt = 15'b0; out_valid = 5'b0; out_data = 80'b0; blk = 1'b0;
        for (o = 0; o < 5; o = o + 1) begin
            for (p = 0; p < 5; p = p + 1) req[p] = hv[p] && (want[3*p +: 3] == o);
            if (|req && !out_ready[o]) blk = 1'b1;
            g = pick(req, rr[o]);
            if (out_ready[o] && g[3]) begin
                out_valid[o] = 1'b1;
                out_data[16*o +: 16] = sel16(hd, g[2:0]);
                gnt[3*o +: 3] = g[2:0];
                for (p = 0; p < 5; p = p + 1) if (g[2:0] == p) pop[p] = 1'b1;
            end
        end
    end

    // ---- sequential
    integer q;
    always @(posedge clk) begin
        if (!rst_n) begin
            for (q = 0; q < 5; q = q + 1) begin cnt[q] <= 4'd0; rd[q] <= 4'd0; wr[q] <= 4'd0; rr[q] <= 3'd0; end
            stalls <= 16'd0; ovf <= 16'd0;
        end else begin
            for (q = 0; q < 5; q = q + 1) begin
                if (in_valid[q]) begin
                    wr[q] <= (wr[q] == DEPTH - 1) ? 4'd0 : wr[q] + 4'd1;
                    if (cnt[q] == DEPTH) ovf <= ovf + 16'd1;
                end
                if (pop[q]) rd[q] <= (rd[q] == DEPTH - 1) ? 4'd0 : rd[q] + 4'd1;
                cnt[q] <= cnt[q] + (in_valid[q] ? 4'd1 : 4'd0) - (pop[q] ? 4'd1 : 4'd0);
                if (out_valid[q]) rr[q] <= (gnt[3*q +: 3] == 3'd4) ? 3'd0 : gnt[3*q +: 3] + 3'd1;
            end
            if (blk) stalls <= stalls + 16'd1;
        end
    end
endmodule
