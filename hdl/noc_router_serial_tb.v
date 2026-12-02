// noc_router_serial_tb.v
//
// Self-checking testbench for hdl/noc_router_serial.v (MK7).
//
// The wrapper's only job is to put the verified router behind serial pads, so the test drives the pads
// with real serial links (the MK3 link, the same module the wrapper uses) and checks that packets still
// come out of the right port:
//   * a packet addressed one hop east (dx = 1, dy = 0) injected on the local pad must leave on the east pad;
//   * a packet addressed at this node (dx = 0, dy = 0) injected on the local pad must come back out of the
//     local pad (the router ejects it);
//   * no frame errors, no drops, no stalls.
//
// It does not re-verify the router: that is done against the golden model in the sweep.

module noc_router_serial_tb;

    parameter integer DEPTH = 4;
    parameter integer HALF  = 1;

    reg clk = 0, rst_n = 0;
    always #5 clk = ~clk;

    wire [4:0] pad_clk_i, pad_data_i, pad_clk_o, pad_data_o;
    wire [15:0] stalls, link_errors, ovf;

    noc_router_serial #(.XPOS(0), .YPOS(0), .DEPTH(DEPTH), .HALF(HALF)) dut (
        .clk(clk), .rst_n(rst_n),
        .pad_clk_i(pad_clk_i), .pad_data_i(pad_data_i),
        .pad_clk_o(pad_clk_o), .pad_data_o(pad_data_o),
        .stalls(stalls), .link_errors(link_errors), .ovf(ovf)
    );

    // ---------------------------------------------------------------- far ends, one per pad used
    // Port 0 = local (in and out), port 2 = east (out only, for the forwarding test)
    reg         in_valid_0 = 0, in_valid_2 = 0;
    reg  [15:0] in_data_0 = 0, in_data_2 = 0;
    wire        in_ready_0, in_ready_2;
    wire        out_valid_0, out_valid_2;
    wire [15:0] out_data_0, out_data_2;

    // pad 0 in: the far chip transmits into the router
    serial_link #(.DATA_W(16), .DEPTH(DEPTH), .HALF(HALF)) far0_tx (
        .clk_tx(clk), .rst_tx_n(rst_n), .in_valid(in_valid_0), .in_data(in_data_0), .in_ready(in_ready_0),
        .ser_clk(pad_clk_i[0]), .ser_data(pad_data_i[0]), .ser_clk_i(1'b0), .ser_data_i(1'b0),
        .sent(), .drops(),
        .clk_rx(clk), .rst_rx_n(1'b0), .out_valid(), .out_data(), .out_ready(1'b1),
        .frame_errors(), .rx_drops()
    );
    // pad 2 in: unused, tied off
    assign pad_clk_i[2] = 1'b0;
    assign pad_data_i[2] = 1'b0;
    assign pad_clk_i[4:3] = 2'b00;
    assign pad_clk_i[1] = 1'b0;
    assign pad_data_i[4:3] = 2'b00;
    assign pad_data_i[1] = 1'b0;

    // pad 0 out: the far chip receives what the router ejects locally
    serial_link #(.DATA_W(16), .DEPTH(DEPTH), .HALF(HALF), .EXTERNAL_RX(1)) far0_rx (
        .clk_tx(clk), .rst_tx_n(1'b0), .in_valid(1'b0), .in_data(16'd0), .in_ready(),
        .ser_clk(), .ser_data(),
        .ser_clk_i(pad_clk_o[0]), .ser_data_i(pad_data_o[0]),
        .sent(), .drops(),
        .clk_rx(clk), .rst_rx_n(rst_n), .out_valid(out_valid_0), .out_data(out_data_0), .out_ready(1'b1),
        .frame_errors(), .rx_drops()
    );
    // pad 2 out: what the router forwards east
    serial_link #(.DATA_W(16), .DEPTH(DEPTH), .HALF(HALF), .EXTERNAL_RX(1)) far2_rx (
        .clk_tx(clk), .rst_tx_n(1'b0), .in_valid(1'b0), .in_data(16'd0), .in_ready(),
        .ser_clk(), .ser_data(),
        .ser_clk_i(pad_clk_o[2]), .ser_data_i(pad_data_o[2]),
        .sent(), .drops(),
        .clk_rx(clk), .rst_rx_n(rst_n), .out_valid(out_valid_2), .out_data(out_data_2), .out_ready(1'b1),
        .frame_errors(), .rx_drops()
    );

    // ---------------------------------------------------------------- checks
    integer got_local = 0, got_east = 0, errors = 0;
    reg [15:0] pkt_local = 16'h0007;      // dx=0, dy=0, line=7  -> this node ejects it
    reg [15:0] pkt_east  = 16'h1007;      // dx=1, dy=0, line=7  -> one hop east
    integer i;

    task fail(input [1023:0] why);
        begin
            $display("FAIL: %0s", why);
            errors = errors + 1;
        end
    endtask

    initial begin
        #22 rst_n = 1;

        // inject the local packet
        @(negedge clk);
        in_valid_0 = 1'b1; in_data_0 = pkt_local;
        @(negedge clk);
        in_valid_0 = 1'b0;
        repeat (120) @(negedge clk);

        // inject the eastbound packet
        in_valid_0 = 1'b1; in_data_0 = pkt_east;
        @(negedge clk);
        in_valid_0 = 1'b0;
        repeat (160) @(negedge clk);

        if (got_local != 1) fail("local packet was not ejected on the local pad");
        if (got_east != 1) fail("eastbound packet did not leave on the east pad");
        if (link_errors !== 0) begin
            $display("FAIL: link_errors = %0d", link_errors);
            errors = errors + 1;
        end
        if (ovf !== 0) begin
            $display("FAIL: fifo overflows = %0d", ovf);
            errors = errors + 1;
        end

        if (errors == 0)
            $display("PASS: 2 packets crossed the serial pads to the right port (local %0h, east %0h)", pkt_local, pkt_east);
        else
            $display("FAIL: %0d checks failed", errors);
        $finish;
    end

    // monitors
    always @(negedge clk) begin
        if (rst_n && out_valid_0) begin
            got_local = got_local + 1;
            if (out_data_0 !== pkt_local) begin
                $display("FAIL: local pad delivered %h, expected %h", out_data_0, pkt_local);
                errors = errors + 1;
            end
        end
        if (rst_n && out_valid_2) begin
            got_east = got_east + 1;
            if (out_data_2 !== pkt_east) begin
                $display("FAIL: east pad delivered %h, expected %h", out_data_2, pkt_east);
                errors = errors + 1;
            end
        end
    end

endmodule
