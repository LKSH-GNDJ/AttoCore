// serial_link_tb.v
//
// Self-checking testbench for hdl/serial_link.v (MK3 layer 1, docs/MULTICHIP.md).
//
// The stimulus and the expected packet stream come from backend/core/link.py, which models the
// transmit side cycle by cycle. The two clocks are deliberately unrelated (10 ns transmit, 7 ns
// receive) and the two resets are released at different times, because the whole point of the link is
// that the two chips do not share a clock.
//
// Checked here:
//   1. the delivered packet stream, in order, against the model's expected stream;
//   2. the sent and drops counters against the model;
//   3. frame_errors == 0 and rx_drops == 0 for this stimulus (nothing corrupted, nothing lost in the
//      crossing);
//   4. the measured latency of the first packet is inside the analytic window from link.py.
//
// Nothing here is cycle-exact against a Python model of the clock-domain crossing: the crossing is
// measured, and the window it must fall in is stated. That limit is written down in docs/MULTICHIP.md.

module serial_link_tb;

    parameter integer DATA_W   = 16;
    parameter integer DEPTH    = 4;
    parameter integer HALF     = 1;
    parameter integer N_CYCLES = 100;     // stimulus length, from link.py
    parameter integer N_EXP    = 24;      // expected packets
    parameter real    TX_HALF  = 5.0;     // 10 ns transmit period
    parameter real    RX_HALF  = 3.5;     // 7 ns receive period (non-integer ratio on purpose)
    parameter real    MAX_LAT_NS = 600.0; // generous upper bound; the analytic window is tighter

    reg clk_tx = 0, clk_rx = 0;
    reg rst_tx_n = 0, rst_rx_n = 0;
    reg in_valid = 0, out_ready = 1;
    reg [DATA_W-1:0] in_data = 0;

    wire in_ready, ser_clk, ser_data, out_valid;
    wire [DATA_W-1:0] out_data;
    wire [15:0] sent, drops, frame_errors, rx_drops;

    serial_link #(.DATA_W(DATA_W), .DEPTH(DEPTH), .HALF(HALF)) dut (
        .clk_tx(clk_tx), .rst_tx_n(rst_tx_n), .in_valid(in_valid), .in_data(in_data),
        .in_ready(in_ready), .ser_clk(ser_clk), .ser_data(ser_data), .sent(sent), .drops(drops),
        .clk_rx(clk_rx), .rst_rx_n(rst_rx_n), .out_valid(out_valid), .out_data(out_data),
        .out_ready(out_ready), .frame_errors(frame_errors), .rx_drops(rx_drops)
    );

    always #(TX_HALF) clk_tx = ~clk_tx;
    always #(RX_HALF) clk_rx = ~clk_rx;

    // ---------------------------------------------------------------- vectors
    reg [DATA_W:0]   stim  [0:8191];      // {valid, data}, one per clk_tx cycle
    reg [DATA_W-1:0] exp_p  [0:1023];
    reg [15:0]       counts [0:1];        // sent, drops
    integer i, got = 0, errors = 0, mismatch = 0, first_seen = 0;
    real t_accept = -1.0, t_first = -1.0;
    real min_ns, max_ns;

    task fail(input [1023:0] why);
        begin
            $display("FAIL: %0s", why);
            errors = errors + 1;
        end
    endtask

    initial begin
        if ($test$plusargs("vcd")) begin
            $dumpfile("serial_link.vcd");
            $dumpvars(0, serial_link_tb);
        end
        $readmemh("link_in.hex", stim);
        $readmemh("link_exp.hex", exp_p);
        $readmemh("link_exp_counts.hex", counts);

        // analytic window from link.py: one frame plus its idle bit, then the crossing
        // 18 bit times of frame (start + payload + parity), then the crossing. The idle bit and the
        // wait for the next falling edge come before the frame starts, so they go in the upper bound.
        min_ns = (DATA_W + 2) * 2.0 * HALF * 2.0 * TX_HALF;
        max_ns = min_ns + 2.0 * HALF * 2.0 * TX_HALF + 20.0 * 2.0 * RX_HALF;

        // Power-up order: the receiver first, at an arbitrary time, then the transmitter aligned to a
        // falling edge. Aligning matters: the model counts its own cycles from the first posedge after
        // reset, so the testbench has to present stimulus cycle 0 at exactly that edge. Getting this
        // wrong shifted the whole stream by three cycles and made one accept/drop decision disagree.
        @(negedge clk_rx);
        #1 rst_rx_n = 1;
        @(negedge clk_tx);
        rst_tx_n = 1;

        for (i = 0; i < N_CYCLES; i = i + 1) begin
            in_valid = stim[i][DATA_W];
            in_data  = stim[i][DATA_W-1:0];
            @(posedge clk_tx);
            if (in_valid && in_ready && t_accept < 0.0) t_accept = $realtime;
            @(negedge clk_tx);
        end
        in_valid = 1'b0;          // the loop already ends on a falling edge

        // drain
        while ((got < N_EXP) && ($realtime < 200000.0)) @(posedge clk_rx);

        // ---------------------------------------------------------------- checks
        if (got != N_EXP)
            fail("wrong number of packets delivered");
        if (sent !== counts[0]) begin
            $display("FAIL: sent = %0d, model expected %0d", sent, counts[0]);
            errors = errors + 1;
        end
        if (drops !== counts[1]) begin
            $display("FAIL: drops = %0d, model expected %0d", drops, counts[1]);
            errors = errors + 1;
        end
        if (frame_errors !== 0) begin
            $display("FAIL: frame_errors = %0d, expected 0", frame_errors);
            errors = errors + 1;
        end
        if (rx_drops !== 0) begin
            $display("FAIL: rx_drops = %0d, expected 0 (out_ready is held high here)", rx_drops);
            errors = errors + 1;
        end
        if (mismatch != 0) begin
            $display("FAIL: %0d packets differed from the model", mismatch);
            errors = errors + 1;
        end
        if (t_accept < 0.0 || t_first < 0.0)
            fail("latency could not be measured");
        else begin
            $display("latency: %0.1f ns (window %.1f .. %.1f ns)", t_first - t_accept, min_ns, max_ns);
            if ((t_first - t_accept) < min_ns || (t_first - t_accept) > max_ns)
                fail("measured latency outside the analytic window");
        end

        $display("counters: sent=%0d drops=%0d frame_errors=%0d rx_drops=%0d delivered=%0d/%0d",
                 sent, drops, frame_errors, rx_drops, got, N_EXP);
        if (errors == 0)
            $display("PASS: %0d packets delivered in order, counters match the model, latency inside the window", got);
        else
            $display("FAIL: %0d checks failed", errors);
        $finish;
    end

    // ---------------------------------------------------------------- receiver monitor
    // Sampled on the falling edge: out_valid/out_data are combinational from the FIFO head, so reading
    // them at the same edge that consumes a packet races with the DUT's own always block. Sampling half
    // a cycle later reads a stable value.
    always @(negedge clk_rx) begin
        if (rst_rx_n && out_valid && out_ready) begin
            if (got >= N_EXP) begin
                $display("FAIL: extra packet %h after the expected stream", out_data);
                errors = errors + 1;
            end else if (out_data !== exp_p[got]) begin
                $display("MISMATCH at %0d: got %h expected %h", got, out_data, exp_p[got]);
                mismatch = mismatch + 1;
                errors = errors + 1;
            end else if (got == 0) begin
                t_first = $realtime;
            end
            got = got + 1;
        end
    end

endmodule
