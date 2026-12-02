// multichip_chain.v
//
// MK4 layer: N chips in a line, each packetising its own spikes (aer_router), routing them
// (chip_router) and handing remote ones to the next chip over a verified serial_link. Spec:
// docs/MULTICHIP_ROUTING.md.
//
// One clock for the whole chain in this top: the inter-chip clock-domain crossing is the link's job and
// is verified standalone with independent clocks (docs/MULTICHIP.md). A real multi-die board would give
// each chip its own clock; nothing in the link prevents that.

module multichip_chain #(
    parameter integer N_CHIPS = 3,
    parameter integer N       = 4,     // neurons per chip
    parameter integer DEPTH   = 4,     // link packet FIFO depth
    parameter integer HALF    = 1      // forwarded clock half-period, in clk cycles
) (
    input  wire                       clk,
    input  wire                       rst_n,
    input  wire [N_CHIPS*N-1:0]       ext_spikes,     // per chip, per neuron

    // packetiser tables: table[chip][source neuron] = {dest[3:0], line[11:0]}
    input  wire                       tbl_we,
    input  wire [7:0]                 tbl_chip,
    input  wire [7:0]                 tbl_addr,
    input  wire [15:0]                tbl_data,

    output wire [N_CHIPS-1:0]         ej_valid,
    output wire [N_CHIPS*12-1:0]      ej_line,
    output wire [16*N_CHIPS-1:0]      ejected,
    output wire [16*N_CHIPS-1:0]      forwarded,
    output wire [16*N_CHIPS-1:0]      dropped,
    output wire [16*N_CHIPS-1:0]      link_drops,     // packetiser merge drops + link tx drops
    output wire [16*N_CHIPS-1:0]      link_errors     // link frame errors
);

    wire [N_CHIPS-1:0]      pkt_valid;   // packetiser output valid
    wire [N_CHIPS*16-1:0]   pkt;         // packetiser output packet
    wire [N_CHIPS-1:0]      pkt_drops;   // packetiser merge drops (aer_router)

    wire [N_CHIPS-1:0]      lnk_rx_valid;
    wire [N_CHIPS*16-1:0]   lnk_rx_data;
    wire [N_CHIPS-1:0]      lnk_rx_pop;
    wire [N_CHIPS-1:0]      lnk_tx_valid;
    wire [N_CHIPS*16-1:0]   lnk_tx_data;
    wire [N_CHIPS-1:0]      lnk_tx_ready;
    wire [N_CHIPS*16-1:0]   lnk_tx_drops, lnk_frame_err;

    genvar k;
    generate
        for (k = 0; k < N_CHIPS; k = k + 1) begin : CHIP

            // ---- packetiser: local spikes -> {dest, line} packets
            wire [15:0] adrops;
            aer_router #(.N_SRC(N), .N_DST(16)) pktz (
                .clk(clk), .rst_n(rst_n), .spikes(ext_spikes[k*N +: N]),
                .tbl_we(tbl_we && (tbl_chip == k)), .tbl_addr(tbl_addr), .tbl_data(tbl_data),
                .out_ready(1'b1),                       // the chip router always takes a local packet
                .out_valid(pkt_valid[k]), .out_src(), .out_mask(pkt[k*16 +: 16]), .drops(adrops)
            );
            assign pkt_drops[k] = |adrops[15:0];

            // ---- routing
            chip_router #(.MY_ID(k), .N_CHIPS(N_CHIPS)) rtr (
                .clk(clk), .rst_n(rst_n),
                .loc_valid(pkt_valid[k]), .loc_pkt(pkt[k*16 +: 16]),
                .lnk_valid(lnk_rx_valid[k]), .lnk_pkt(lnk_rx_data[k*16 +: 16]), .lnk_pop(lnk_rx_pop[k]),
                .ej_valid(ej_valid[k]), .ej_line(ej_line[k*12 +: 12]),
                .out_valid(lnk_tx_valid[k]), .out_pkt(lnk_tx_data[k*16 +: 16]), .out_ready(lnk_tx_ready[k]),
                .ejected(ejected[16*k +: 16]), .forwarded(forwarded[16*k +: 16]), .dropped(dropped[16*k +: 16])
            );

            // ---- link to the next chip (chip k -> chip k+1), none after the last one
            if (k < N_CHIPS - 1) begin : LINK
                wire [15:0] sent, tdrop, ferr, rdrop;
                serial_link #(.DATA_W(16), .DEPTH(DEPTH), .HALF(HALF)) lnk (
                    .clk_tx(clk), .rst_tx_n(rst_n),
                    .in_valid(lnk_tx_valid[k]), .in_data(lnk_tx_data[k*16 +: 16]), .in_ready(lnk_tx_ready[k]),
                    .ser_clk(), .ser_data(), .sent(), .drops(tdrop),
                    .clk_rx(clk), .rst_rx_n(rst_n),
                    .out_valid(lnk_rx_valid[k + 1]), .out_data(lnk_rx_data[(k+1)*16 +: 16]),
                    .out_ready(lnk_rx_pop[k + 1]),
                    .frame_errors(ferr), .rx_drops(rdrop)
                );
                assign lnk_tx_drops[k*16 +: 16] = tdrop;
                assign lnk_frame_err[k*16 +: 16] = ferr + rdrop;
            end else begin : NOLINK
                assign lnk_tx_ready[k] = 1'b0;              // last chip: nowhere to forward
                assign lnk_tx_drops[k*16 +: 16] = 16'd0;
                assign lnk_frame_err[k*16 +: 16] = 16'd0;
            end

            // first chip has no incoming link
            if (k == 0) begin : NOLINKIN
                assign lnk_rx_valid[0] = 1'b0;
                assign lnk_rx_data[15:0] = 16'd0;
            end
        end
    endgenerate

    // per chip: packets the packetiser merged away + packets the link transmitter had to drop
    genvar kd;
    generate
        for (kd = 0; kd < N_CHIPS; kd = kd + 1) begin : DROPS
            assign link_drops[16*kd +: 16] = lnk_tx_drops[16*kd +: 16] + {{15{1'b0}}, pkt_drops[kd]};
        end
    endgenerate
    assign link_errors = lnk_frame_err;

endmodule
