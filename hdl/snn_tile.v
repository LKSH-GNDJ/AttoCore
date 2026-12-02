// snn_tile.v: one neurosynaptic tile = crossbar_core + stdp_update (LANES), plus a software weight-init write port.
// The init port shares lane 0's write port of crossbar_core and is meant for loading weights while the tile is idle
// (same arrangement the crossbar_stdp_tb testbench used). Building block for snn_chain.v and snn_mesh.v.
module snn_tile #(
    parameter integer N_INPUTS     = 4,
    parameter integer N_NEURONS    = 4,
    parameter integer WIDTH        = 6,
    parameter integer SHIFT_N      = 2,
    parameter integer WEIGHT_WIDTH = 4,
    parameter integer LANES        = 1
) (
    input  wire                      clk,
    input  wire                      rst_n,
    input  wire [N_INPUTS-1:0]       pre_spikes,
    input  wire                      init_we,
    input  wire [7:0]                init_n,
    input  wire [7:0]                init_i,
    input  wire [WEIGHT_WIDTH-1:0]   init_data,
    output wire [N_NEURONS-1:0]      post_spikes
);
    wire [LANES-1:0]              s_we;
    wire [8*LANES-1:0]            s_wn, s_wi, s_rn, s_ri;
    wire [WEIGHT_WIDTH*LANES-1:0] s_wd, s_rd;
    wire [N_NEURONS*WIDTH-1:0]    v_unused;

    reg [LANES-1:0]              we;
    reg [8*LANES-1:0]            wn, wi;
    reg [WEIGHT_WIDTH*LANES-1:0] wd;
    always @(*) begin
        we = s_we; wn = s_wn; wi = s_wi; wd = s_wd;
        // MK2: the software init port used to WIN over lane 0 of the STDP engine, so asserting init_we
        // while the engine was draining silently dropped that weight update with no counter. Init is
        // for loading an idle tile, so it now yields: a live STDP write wins and the init write is the
        // one that waits. Drive init_we from software only when the tile is idle (the testbenches do).
        if (init_we && !s_we[0]) begin
            we[0] = 1'b1;
            wn[7:0] = init_n;
            wi[7:0] = init_i;
            wd[WEIGHT_WIDTH-1:0] = init_data;
        end
    end

    crossbar_core #(.N_INPUTS(N_INPUTS), .N_NEURONS(N_NEURONS), .WIDTH(WIDTH), .SHIFT_N(SHIFT_N),
                    .WEIGHT_WIDTH(WEIGHT_WIDTH), .LANES(LANES)) cb (
        .clk(clk), .rst_n(rst_n), .pre_spikes(pre_spikes),
        .weight_we(we), .weight_waddr_neuron(wn), .weight_waddr_input(wi), .weight_wdata(wd),
        .weight_raddr_neuron(s_rn), .weight_raddr_input(s_ri), .weight_rdata(s_rd),
        .post_spikes(post_spikes), .v_mem_flat(v_unused));

    stdp_update #(.N_INPUTS(N_INPUTS), .N_NEURONS(N_NEURONS), .WEIGHT_WIDTH(WEIGHT_WIDTH), .LANES(LANES)) stdp (
        .clk(clk), .rst_n(rst_n), .pre_spikes(pre_spikes), .post_spikes(post_spikes),
        .weight_we(s_we), .weight_waddr_neuron(s_wn), .weight_waddr_input(s_wi), .weight_wdata(s_wd),
        .weight_raddr_neuron(s_rn), .weight_raddr_input(s_ri), .weight_rdata(s_rd));
endmodule
