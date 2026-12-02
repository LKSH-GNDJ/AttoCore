// aer_router.v: address-event router with a multicast table. See docs/AER_DESIGN.md.
//
// One packet per cycle. Pending flags (one per source) hold unsent events; a round-robin arbiter picks the next
// pending source after the last one served. table[src] is the destination mask for that source. Outputs are
// registered. A spike that arrives while its source is still pending (and not being sent this cycle) merges with it
// and is counted in `drops`.
//
// Verified standalone against backend/core/aer.py (hdl/aer_router_tb.v). Since v0.10 it is also wired between STDP
// tiles (hdl/snn_chain.v, hdl/snn_mesh.v). out_ready=0 holds the arbiter (flow control); held events stay pending
// and merge/count as drops exactly as before.

module aer_router #(
    parameter integer N_SRC  = 8,     // up to 256 sources
    parameter integer N_DST  = 8,     // width of the destination mask
    parameter integer DROP_W = 16
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire [N_SRC-1:0]     spikes,
    input  wire                 tbl_we,
    input  wire [7:0]           tbl_addr,
    input  wire [N_DST-1:0]     tbl_data,
    input  wire                 out_ready,   // 0 = hold: no source is selected this cycle (back-pressure; tie to 1 for none)
    output reg                  out_valid,
    output reg  [7:0]           out_src,
    output reg  [N_DST-1:0]     out_mask,
    output reg  [DROP_W-1:0]    drops
);
    reg [N_DST-1:0] tbl [0:N_SRC-1];
    reg [N_SRC-1:0] pend;
    reg [7:0]       rr;

    // arbiter: first pending source at or after rr, wrapping
    reg         sel_v, sel_any;
    reg [7:0]   sel;
    integer     k, idx;
    always @(*) begin
        sel_any = 1'b0;
        sel     = 8'd0;
        for (k = 0; k < N_SRC; k = k + 1) begin
            idx = (rr + k) % N_SRC;
            if (!sel_any && pend[idx]) begin
                sel_any = 1'b1;
                sel     = idx;
            end
        end
        sel_v = sel_any & out_ready;
    end

    integer i, lost;
    always @(posedge clk) begin
        if (!rst_n) begin
            pend      <= {N_SRC{1'b0}};
            rr        <= 8'd0;
            out_valid <= 1'b0;
            out_src   <= 8'd0;
            out_mask  <= {N_DST{1'b0}};
            drops     <= {DROP_W{1'b0}};
            for (i = 0; i < N_SRC; i = i + 1) tbl[i] <= {N_DST{1'b0}};
        end else begin
            out_valid <= sel_v;
            if (sel_v) begin
                out_src  <= sel;
                out_mask <= tbl[sel];
                rr       <= (sel + 1) % N_SRC;
            end
            lost = 0;
            for (i = 0; i < N_SRC; i = i + 1) begin
                pend[i] <= spikes[i] | (pend[i] & ~(sel_v && (sel == i)));
                if (spikes[i] && pend[i] && !(sel_v && (sel == i))) lost = lost + 1;
            end
            drops <= drops + lost;
            if (tbl_we) tbl[tbl_addr] <= tbl_data;
        end
    end
endmodule
