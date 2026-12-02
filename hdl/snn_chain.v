// snn_chain.v: N_TILES STDP tiles in a line with an aer_router between each pair (docs/V10_PLAN.md, item 1).
//   ext_spikes -> tile 0 -> router 0 -> tile 1 -> router 1 -> ... -> tile N_TILES-1
// Router k reads tile k's post spikes (registered in the neuron, so one edge after they were computed). Its registered
// packet (valid, mask) drives tile k+1's pre-spike inputs on the following cycle (mask when valid, else 0).
// Each tile has N inputs and N neurons. Router tables map source neuron -> destination input mask (multicast).
module snn_chain #(
    parameter integer N_TILES = 2,
    parameter integer N       = 4,
    parameter integer WIDTH   = 6,
    parameter integer SHIFT_N = 2,
    parameter integer LANES   = 1,
    parameter integer WEIGHT_WIDTH = 4
) (
    input  wire                      clk,
    input  wire                      rst_n,
    input  wire [N-1:0]              ext_spikes,
    input  wire                      init_we,
    input  wire [7:0]                init_tile,
    input  wire [7:0]                init_n,
    input  wire [7:0]                init_i,
    input  wire [WEIGHT_WIDTH-1:0]   init_data,
    input  wire                      tbl_we,
    input  wire [7:0]                tbl_router,
    input  wire [7:0]                tbl_addr,
    input  wire [N-1:0]              tbl_data,
    output wire [N_TILES*N-1:0]      post_all,
    output wire [16*N_TILES-1:0]     drops_all      // slot k = router k's drop counter (last slot unused, 0)
);
    wire [N_TILES*N-1:0] pre_all;
    assign pre_all[N-1:0] = ext_spikes;
    genvar k;
    generate
        for (k = 0; k < N_TILES; k = k + 1) begin : T
            snn_tile #(.N_INPUTS(N), .N_NEURONS(N), .WIDTH(WIDTH), .SHIFT_N(SHIFT_N), .WEIGHT_WIDTH(WEIGHT_WIDTH), .LANES(LANES)) tile (
                .clk(clk), .rst_n(rst_n), .pre_spikes(pre_all[k*N +: N]),
                .init_we(init_we && (init_tile == k)), .init_n(init_n), .init_i(init_i), .init_data(init_data),
                .post_spikes(post_all[k*N +: N]));
            if (k < N_TILES - 1) begin : R
                wire        ov;
                wire [7:0]  osrc;
                wire [N-1:0] omask;
                wire [15:0] dr;
                aer_router #(.N_SRC(N), .N_DST(N)) router (
                    .clk(clk), .rst_n(rst_n), .spikes(post_all[k*N +: N]),
                    .tbl_we(tbl_we && (tbl_router == k)), .tbl_addr(tbl_addr), .tbl_data(tbl_data), .out_ready(1'b1),
                    .out_valid(ov), .out_src(osrc), .out_mask(omask), .drops(dr));
                assign pre_all[(k+1)*N +: N] = ov ? omask : {N{1'b0}};
                assign drops_all[16*k +: 16] = dr;
            end else begin : NR
                assign drops_all[16*k +: 16] = 16'd0;
            end
        end
    endgenerate
endmodule
