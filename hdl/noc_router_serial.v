// noc_router_serial.v
//
// MK7: a NoC router with serial pads, so it can actually be PLACED rather than only synthesised.
//
// docs/V10_PLAN.md recorded the reason this was needed: "noc_router/noc_mesh cannot be placed as top
// levels (80+ bit ports exceed the HX8K I/O pins); a wrapper with a narrow serial port would be needed
// and was not built." This is that wrapper. Each of the router's five ports becomes a pair of
// source-synchronous serial links (the MK3 link, already verified standalone): one direction carries
// packets in, the other carries packets out. The 200-bit port list becomes 20 pad pins.
//
// What it costs, stated rather than discovered: the pad is now a link, so a packet crossing it takes a
// frame (18 bit times) instead of a cycle, and the link's own flow control replaces the router's
// back-pressure at the boundary. A packet that arrives when the router's input FIFO is full waits in the
// link's receive FIFO; if that fills too, the link drops and counts it - exactly the behaviour
// docs/MULTICHIP.md already documents for the link.
//
// Original implementation, no third-party code copied.

module noc_router_serial #(
    parameter integer XPOS  = 0,
    parameter integer YPOS  = 0,
    parameter integer DEPTH = 4,
    parameter integer HALF  = 1
) (
    input  wire        clk,
    input  wire        rst_n,

    // one bidirectional serial pad per port (0 = local, 1 = north, 2 = east, 3 = south, 4 = west)
    input  wire [4:0]  pad_clk_i,
    input  wire [4:0]  pad_data_i,
    output wire [4:0]  pad_clk_o,
    output wire [4:0]  pad_data_o,

    output wire [15:0] stalls,
    output wire [15:0] link_errors,     // frame errors + receive drops on the inbound pads
    output wire [15:0] ovf
);

    wire [4:0]  r_in_valid, r_in_ready, r_out_valid, r_out_ready;
    wire [79:0] r_in_data, r_out_data;

    noc_router #(.XPOS(XPOS), .YPOS(YPOS), .DEPTH(DEPTH)) rtr (
        .clk(clk), .rst_n(rst_n),
        .in_valid(r_in_valid), .in_data(r_in_data), .in_ready(r_in_ready),
        .out_valid(r_out_valid), .out_data(r_out_data), .out_ready(r_out_ready),
        .stalls(stalls), .ovf(ovf)
    );

    wire [15:0] ferr [0:4];
    wire [15:0] rdrop [0:4];

    genvar p;
    generate
        for (p = 0; p < 5; p = p + 1) begin : PAD

            // ---- egress: the router's output for this port goes out on the pad
            serial_link #(.DATA_W(16), .DEPTH(DEPTH), .HALF(HALF), .EXTERNAL_RX(0)) tx (
                .clk_tx(clk), .rst_tx_n(rst_n),
                .in_valid(r_out_valid[p]), .in_data(r_out_data[16*p +: 16]), .in_ready(r_out_ready[p]),
                .ser_clk(pad_clk_o[p]), .ser_data(pad_data_o[p]),
                .ser_clk_i(1'b0), .ser_data_i(1'b0),
                .sent(), .drops(),
                .clk_rx(clk), .rst_rx_n(1'b0),          // receive half unused, held in reset
                .out_valid(), .out_data(), .out_ready(1'b1),
                .frame_errors(), .rx_drops()
            );

            // ---- ingress: the pad's forwarded clock and data become the router's input for this port
            serial_link #(.DATA_W(16), .DEPTH(DEPTH), .HALF(HALF), .EXTERNAL_RX(1)) rx (
                .clk_tx(clk), .rst_tx_n(1'b0),          // transmit half unused, held in reset
                .in_valid(1'b0), .in_data(16'd0), .in_ready(),
                .ser_clk(), .ser_data(),
                .ser_clk_i(pad_clk_i[p]), .ser_data_i(pad_data_i[p]),
                .sent(), .drops(),
                .clk_rx(clk), .rst_rx_n(rst_n),
                .out_valid(r_in_valid[p]), .out_data(r_in_data[16*p +: 16]), .out_ready(r_in_ready[p]),
                .frame_errors(ferr[p]), .rx_drops(rdrop[p])
            );
        end
    endgenerate

    assign link_errors = ferr[0] + ferr[1] + ferr[2] + ferr[3] + ferr[4]
                       + rdrop[0] + rdrop[1] + rdrop[2] + rdrop[3] + rdrop[4];

endmodule
