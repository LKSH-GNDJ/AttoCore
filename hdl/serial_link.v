// serial_link.v
//
// MK3 layer 1: one unidirectional off-chip link carrying AER flits between two chips with independent
// clocks. Spec: docs/MULTICHIP.md. Everything below is written to that spec, including the parts it
// refuses to do (no DDR, no clock recovery, no credits - so overload loses packets and says so).
//
// Frame, one bit per forwarded-clock period:
//     start(=1) | payload MSB first | even parity over {start, payload}
// The line idles LOW and every frame is followed by exactly one idle bit, so the receiver finds the
// frame boundary by waiting for the first sampled 1 after idle. A parity or start-bit failure is
// counted in frame_errors and the packet is dropped: forwarding a wrong address silently is worse than
// losing the packet and saying so.
//
// Timing: ser_clk is a divided copy of clk_tx (period = 2*HALF clk_tx cycles) and is forwarded to the
// receiver, which shifts on its rising edge. ser_data changes on the falling edge, so it is stable
// through every rising edge - centre alignment by construction, no clock recovery needed.
//
// The assembled word crosses into the receiver's own clock with a toggle handshake (req/ack, two flops
// each way, data held stable for the whole round trip). That round trip is the link's latency floor.
//
// Original implementation, no third-party code copied.

module serial_link #(
    parameter integer DATA_W = 16,   // flit width
    parameter integer DEPTH  = 4,    // packet FIFO depth at each end (>= 2)
    parameter integer HALF   = 1,    // half-period of ser_clk, in clk_tx cycles
    // MK7: when 1, the receiver clocks on an EXTERNAL forwarded clock and data (ser_clk_i/ser_data_i)
    // instead of the pair this module generates itself. That is what a pad-facing receiver needs: the
    // clock and data arrive from the other chip, not from the local transmitter. With 0 the behaviour is
    // exactly as before, which is what every existing testbench and the link sweep use.
    parameter integer EXTERNAL_RX = 0
) (
    // ---- transmit side (chip A)
    input  wire              clk_tx,
    input  wire              rst_tx_n,
    input  wire              in_valid,
    input  wire [DATA_W-1:0] in_data,
    output wire              in_ready,
    output wire              ser_clk,       // forwarded clock, to the pad
    output wire              ser_data,      // serial data, to the pad
    input  wire              ser_clk_i,     // forwarded clock from the pad (EXTERNAL_RX only)
    input  wire              ser_data_i,    // serial data from the pad    (EXTERNAL_RX only)
    output wire [15:0]       sent,
    output wire [15:0]       drops,         // source presented a packet while the FIFO was full

    // ---- receive side (chip B)
    input  wire              clk_rx,
    input  wire              rst_rx_n,
    output wire              out_valid,
    output wire [DATA_W-1:0] out_data,
    input  wire              out_ready,
    output wire [15:0]       frame_errors,  // parity or start-bit failure
    output wire [15:0]       rx_drops       // output FIFO full, or the previous word was still crossing
);

    localparam integer FRAME_BITS = DATA_W + 2;
    localparam integer PW = (DEPTH > 2) ? $clog2(DEPTH) : 1;   // FIFO pointers
    localparam integer CW = $clog2(DEPTH + 1);                 // occupancy

    // ================================================================ shared declarations
    // ack_t is written in the clk_rx domain and read (through two flops) in the forwarded-clock domain,
    // so it is declared up here rather than next to its driver.
    reg ack_t;

    function [DATA_W-1:0] rev(input [DATA_W-1:0] v);
        integer k;
        begin
            for (k = 0; k < DATA_W; k = k + 1) rev[k] = v[DATA_W-1-k];
        end
    endfunction

    // ================================================================ transmit side (clk_tx)
    reg [DATA_W-1:0] tx_fifo [0:DEPTH-1];
    reg [PW-1:0]     tx_wr, tx_rd;
    reg [CW-1:0]     tx_cnt;
    reg [15:0]       r_sent, r_drops;

    assign in_ready = (tx_cnt < DEPTH);
    // An accept and a load can happen on the same cycle. They are counted in ONE assignment below,
    // because two separate non-blocking updates to tx_cnt would silently drop one of them - which is
    // exactly the off-by-one this testbench caught on the first run.
    wire acc = in_valid && (tx_cnt < DEPTH);

    reg [15:0] div;
    reg        ser_clk_r;
    wire       bit_tick  = (div == HALF - 1);
    wire       fall_edge = bit_tick && ser_clk_r;      // ser_clk is about to go low

    always @(posedge clk_tx) begin
        if (!rst_tx_n) begin
            div <= 16'd0;
            ser_clk_r <= 1'b0;
        end else if (bit_tick) begin
            div <= 16'd0;
            ser_clk_r <= ~ser_clk_r;
        end else begin
            div <= div + 16'd1;
        end
    end
    assign ser_clk = ser_clk_r;

    reg [FRAME_BITS-1:0] frame;
    reg                  busy;
    reg                  gap;              // one idle bit after every frame
    reg [7:0]            bit_idx;

    assign ser_data = busy ? frame[bit_idx] : 1'b0;

    wire [DATA_W-1:0]     head = tx_fifo[tx_rd];
    wire                  par  = ^{1'b1, head};                  // even parity over start + payload
    wire [FRAME_BITS-1:0] next_frame = {par, rev(head), 1'b1};   // bit 0 sent first: start, MSB..LSB, parity

    always @(posedge clk_tx) begin
        if (!rst_tx_n) begin
            tx_wr <= {PW{1'b0}};
            tx_rd <= {PW{1'b0}};
            tx_cnt <= {CW{1'b0}};
            busy <= 1'b0;
            gap <= 1'b0;
            bit_idx <= 8'd0;
            r_sent <= 16'd0;
            r_drops <= 16'd0;
        end else begin
            // source handshake, independent of the bit timing so the FIFO absorbs bursts
            if (acc) begin
                tx_fifo[tx_wr] <= in_data;
                tx_wr <= (tx_wr == DEPTH - 1) ? {PW{1'b0}} : tx_wr + 1'b1;
            end else if (in_valid) begin
                r_drops <= r_drops + 16'd1;            // counted, never silently overwritten
            end

            // the serializer only moves on the falling edge, so data is stable at every rising edge
            // occupancy: +1 if a packet was accepted, -1 if one was loaded, in one statement
            tx_cnt <= tx_cnt + (acc ? 1'b1 : 1'b0)
                              - ((fall_edge && !busy && (tx_cnt != 0)) ? 1'b1 : 1'b0);

            if (fall_edge) begin
                if (busy) begin
                    if (bit_idx == FRAME_BITS - 1) begin
                        busy <= 1'b0;
                        gap <= 1'b1;                    // one idle bit between frames
                        bit_idx <= 8'd0;
                    end else begin
                        bit_idx <= bit_idx + 8'd1;
                    end
                end else begin
                    gap <= 1'b0;
                    if (tx_cnt != 0) begin              // start bit is presented through the low phase
                        frame <= next_frame;
                        busy <= 1'b1;
                        bit_idx <= 8'd0;
                        tx_rd <= (tx_rd == DEPTH - 1) ? {PW{1'b0}} : tx_rd + 1'b1;
                        r_sent <= r_sent + 16'd1;
                    end
                end
            end
        end
    end

    assign sent  = r_sent;
    assign drops = r_drops;

    // ================================================================ deserialiser (forwarded clock)
    // The forwarded clock reaches the receiver through a pad and a board trace, so it is not the same
    // node. A #1 transport delay models that - and it also stops a zero-delay simulator from racing
    // when a ser_clk edge and a clk_rx edge land at the same instant, which is a metastability the
    // real chip resolves in the synchroniser and the simulator cannot. Without this the testbench
    // caught a wrong packet about once per 400 ns at HALF=3. Synthesis ignores the delay.
    wire ser_clk_rx;
    wire ser_clk_src  = EXTERNAL_RX ? ser_clk_i  : ser_clk;
    wire ser_data_src = EXTERNAL_RX ? ser_data_i : ser_data;
    assign #1 ser_clk_rx = ser_clk_src;
    reg [FRAME_BITS-1:0] shreg;
    reg [7:0]            rx_bits;
    reg                  in_frame;
    reg [DATA_W-1:0]     word;
    reg                  req_t;                 // toggles in the forwarded-clock domain
    reg                  ack_s1, ack_s2;        // ack synchronised into this domain
    reg [15:0]           r_frame_err, r_rx_drops_s;

    wire [FRAME_BITS-1:0] sh_next = {shreg[FRAME_BITS-2:0], ser_data_src};
    wire                  frame_ok = sh_next[FRAME_BITS-1] && (sh_next[0] == ^{sh_next[FRAME_BITS-1:1]});
    wire                  xfer_idle = (req_t == ack_s2);

    always @(posedge ser_clk_rx or negedge rst_rx_n) begin
        if (!rst_rx_n) begin
            shreg <= {FRAME_BITS{1'b0}};
            rx_bits <= 8'd0;
            in_frame <= 1'b0;
            word <= {DATA_W{1'b0}};
            req_t <= 1'b0;
            ack_s1 <= 1'b0;
            ack_s2 <= 1'b0;
            r_frame_err <= 16'd0;
            r_rx_drops_s <= 16'd0;
        end else begin
            ack_s1 <= ack_t;                        // two-flop synchroniser
            ack_s2 <= ack_s1;

            if (!in_frame) begin
                if (ser_data_src) begin             // a 1 on an idle-low line is a start bit
                    in_frame <= 1'b1;
                    rx_bits <= 8'd1;
                    shreg <= {{(FRAME_BITS-1){1'b0}}, 1'b1};
                end
            end else begin
                shreg <= sh_next;
                rx_bits <= rx_bits + 8'd1;
                if (rx_bits == FRAME_BITS - 1) begin
                    in_frame <= 1'b0;
                    if (frame_ok) begin
                        if (xfer_idle) begin
                            word <= sh_next[DATA_W:1];
                            req_t <= ~req_t;
                        end else begin
                            r_rx_drops_s <= r_rx_drops_s + 16'd1;   // previous word still crossing
                        end
                    end else begin
                        r_frame_err <= r_frame_err + 16'd1;
                    end
                end
            end
        end
    end

    assign frame_errors = r_frame_err;

    // ================================================================ receive side (clk_rx)
    reg [DATA_W-1:0] rx_fifo [0:DEPTH-1];
    reg [PW-1:0]     rx_wr, rx_rd;
    reg [CW-1:0]     rx_cnt;
    reg              req_s1, req_s2;
    reg [15:0]       r_rx_drops;

    assign out_valid = (rx_cnt != 0);
    assign out_data  = rx_fifo[rx_rd];
    assign rx_drops  = r_rx_drops + r_rx_drops_s;   // both sides of the crossing, one number to the caller

    always @(posedge clk_rx) begin
        if (!rst_rx_n) begin
            rx_wr <= {PW{1'b0}};
            rx_rd <= {PW{1'b0}};
            rx_cnt <= {CW{1'b0}};
            req_s1 <= 1'b0;
            req_s2 <= 1'b0;
            ack_t <= 1'b0;
            r_rx_drops <= 16'd0;
        end else begin
            req_s1 <= req_t;
            req_s2 <= req_s1;

            if (req_s2 != ack_t) begin          // a word arrived (data has been stable the whole time)
                ack_t <= req_s2;
                if (rx_cnt < DEPTH) begin
                    rx_fifo[rx_wr] <= word;
                    rx_wr <= (rx_wr == DEPTH - 1) ? {PW{1'b0}} : rx_wr + 1'b1;
                    rx_cnt <= rx_cnt + 1'b1;
                end else begin
                    r_rx_drops <= r_rx_drops + 16'd1;   // the far chip cannot be stalled by a one-way link
                end
            end

            if (out_valid && out_ready) begin
                rx_rd <= (rx_rd == DEPTH - 1) ? {PW{1'b0}} : rx_rd + 1'b1;
                rx_cnt <= rx_cnt - 1'b1;
            end
        end
    end

endmodule
