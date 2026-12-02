// snn_mesh.v: ROWS x COLS STDP tiles on an XY mesh with flow control (docs/V10_PLAN.md, item 2).
// Node i = tile + aer_router (used as a unicast injector: table value = packet {dx,dy,line}) + a noc_mesh router.
// The mesh's local ready stalls the injector (out_ready). Packets ejected at a node drive input `line` of its tile for
// one cycle, OR-ed with that node's external spikes. Each tile has N inputs and N neurons.
module snn_mesh #(
    parameter integer ROWS = 2, parameter integer COLS = 2, parameter integer N = 4,
    parameter integer WIDTH = 6, parameter integer SHIFT_N = 2, parameter integer LANES = 1,
    parameter integer DEPTH = 4, parameter integer WEIGHT_WIDTH = 4
) (
    input  wire                      clk,
    input  wire                      rst_n,
    input  wire [ROWS*COLS*N-1:0]    ext_spikes,
    input  wire                      init_we,
    input  wire [7:0]                init_node, init_n, init_i,
    input  wire [WEIGHT_WIDTH-1:0]   init_data,
    input  wire                      tbl_we,
    input  wire [7:0]                tbl_node, tbl_addr,
    input  wire [15:0]               tbl_data,
    output wire [ROWS*COLS*N-1:0]    post_all,
    output wire [16*ROWS*COLS-1:0]   drops_all,     // injector drop counters (events merged because the source was still pending)
    output wire [16*ROWS*COLS-1:0]   stalls_all,    // per-router cycles with a packet blocked by back-pressure
    output wire [16*ROWS*COLS-1:0]   ovf_all        // pushes into a full FIFO; must stay 0
);
    localparam integer NN = ROWS * COLS;
    wire [NN-1:0] inj_valid, inj_ready, ej_valid;
    wire [16*NN-1:0] inj_data, ej_data;
    noc_mesh #(.ROWS(ROWS), .COLS(COLS), .DEPTH(DEPTH)) mesh (.clk(clk), .rst_n(rst_n), .inj_valid(inj_valid), .inj_data(inj_data),
        .inj_ready(inj_ready), .ej_valid(ej_valid), .ej_data(ej_data), .stalls_all(stalls_all), .ovf_all(ovf_all));
    genvar i;
    generate for (i = 0; i < NN; i = i + 1) begin : TL
        wire [N-1:0] pre = ext_spikes[i*N +: N] | (ej_valid[i] ? ({{(N-1){1'b0}}, 1'b1} << ej_data[16*i +: 8]) : {N{1'b0}});
        snn_tile #(.N_INPUTS(N), .N_NEURONS(N), .WIDTH(WIDTH), .SHIFT_N(SHIFT_N), .WEIGHT_WIDTH(WEIGHT_WIDTH), .LANES(LANES)) tile (
            .clk(clk), .rst_n(rst_n), .pre_spikes(pre),
            .init_we(init_we && (init_node == i)), .init_n(init_n), .init_i(init_i), .init_data(init_data),
            .post_spikes(post_all[i*N +: N]));
        wire [7:0] osrc;
        aer_router #(.N_SRC(N), .N_DST(16)) inj (
            .clk(clk), .rst_n(rst_n), .spikes(post_all[i*N +: N]),
            .tbl_we(tbl_we && (tbl_node == i)), .tbl_addr(tbl_addr), .tbl_data(tbl_data), .out_ready(inj_ready[i]),
            .out_valid(inj_valid[i]), .out_src(osrc), .out_mask(inj_data[16*i +: 16]), .drops(drops_all[16*i +: 16]));
    end endgenerate
endmodule
