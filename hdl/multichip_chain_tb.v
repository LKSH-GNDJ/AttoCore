// multichip_chain_tb.v
//
// Self-checking testbench for hdl/multichip_chain.v (MK4, docs/MULTICHIP_ROUTING.md).
//
// The table, the stimulus and the expected deliveries all come from backend/core/multichip.py. What is
// checked:
//   1. exactly-once delivery: every packet injected appears at exactly one chip, its destination;
//   2. the right line: the ejected line equals the source neuron the packet came from;
//   3. the per-chip counters (ejected, forwarded, dropped) match the model;
//   4. nothing was merged away by the packetiser (its drop counter is zero) and no link frame was
//      corrupted - either would make the expected stream wrong rather than the RTL.
//
// Timing is deliberately not compared cycle by cycle: routing is a function of the table, and the
// link's timing is checked cycle-accurately in serial_link_tb.v.

module multichip_chain_tb;

    parameter integer N_CHIPS = 3;
    parameter integer N       = 4;
    parameter integer DEPTH   = 4;
    parameter integer HALF    = 1;
    parameter integer CYCLES  = 1000;      // stimulus length, from the model

    reg clk = 0, rst_n = 0;
    always #5 clk = ~clk;

    reg  [N_CHIPS*N-1:0] ext_spikes = 0;
    reg                  tbl_we = 0;
    reg  [7:0]           tbl_chip = 0, tbl_addr = 0;
    reg  [15:0]          tbl_data = 0;

    wire [N_CHIPS-1:0]        ej_valid;
    wire [N_CHIPS*12-1:0]     ej_line;
    wire [16*N_CHIPS-1:0]     ejected, forwarded, dropped, link_drops, link_errors;

    multichip_chain #(.N_CHIPS(N_CHIPS), .N(N), .DEPTH(DEPTH), .HALF(HALF)) dut (
        .clk(clk), .rst_n(rst_n), .ext_spikes(ext_spikes),
        .tbl_we(tbl_we), .tbl_chip(tbl_chip), .tbl_addr(tbl_addr), .tbl_data(tbl_data),
        .ej_valid(ej_valid), .ej_line(ej_line),
        .ejected(ejected), .forwarded(forwarded), .dropped(dropped),
        .link_drops(link_drops), .link_errors(link_errors)
    );

    // ---------------------------------------------------------------- vectors
    reg [15:0] tbl [0:63];
    reg [N_CHIPS*N-1:0] stim [0:8191];      // one spike vector per cycle: must be wider than 16 bits when N_CHIPS*N > 16
    reg [7:0]  exp_line [0:N_CHIPS*N-1];        // expected deliveries per chip per line
    reg [15:0] exp_counts [0:3*N_CHIPS-1];      // ejected, forwarded, dropped per chip

    integer got [0:N_CHIPS*N-1];                // what the RTL actually delivered
    integer i, c, j, errors = 0, idx;
    // separate loop variables for the monitor: sharing i/c/j with the initial block lets the stimulus
    // loop clobber them mid-monitor, which showed up as one packet counted at several chips
    integer mc, midx;

    task fail(input [1023:0] why);
        begin
            $display("FAIL: %0s", why);
            errors = errors + 1;
        end
    endtask

    initial begin
        for (i = 0; i < N_CHIPS*N; i = i + 1) got[i] = 0;
        $readmemh("mc_tbl.hex", tbl);
        $readmemh("mc_ext.hex", stim);
        $readmemh("mc_exp.hex", exp_line);
        $readmemh("mc_exp_counts.hex", exp_counts);

        #22 rst_n = 1;                            // off a clock edge

        // ---- load the packetiser tables, one entry per cycle
        @(negedge clk);
        for (c = 0; c < N_CHIPS; c = c + 1) begin
            for (j = 0; j < N; j = j + 1) begin
                tbl_we = 1'b1;
                tbl_chip = c[7:0];
                tbl_addr = j[7:0];
                tbl_data = tbl[c*N + j];
                @(negedge clk);
            end
        end
        tbl_we = 1'b0;

        // ---- stimulus
        for (i = 0; i < CYCLES; i = i + 1) begin
            ext_spikes = stim[i];
            @(negedge clk);
        end
        ext_spikes = 0;

        // ---- drain: two link hops plus a frame each
        repeat (300) @(negedge clk);

        // ---- checks
        for (c = 0; c < N_CHIPS; c = c + 1)
            for (j = 0; j < N; j = j + 1) begin
                idx = c*N + j;
                if (got[idx] != exp_line[idx]) begin
                    $display("FAIL: chip %0d line %0d delivered %0d, model expected %0d", c, j, got[idx], exp_line[idx]);
                    errors = errors + 1;
                end
            end

        for (c = 0; c < N_CHIPS; c = c + 1) begin
            if (ejected[16*c +: 16] !== exp_counts[3*c]) begin
                $display("FAIL: chip %0d ejected %0d, model expected %0d", c, ejected[16*c +: 16], exp_counts[3*c]);
                errors = errors + 1;
            end
            if (forwarded[16*c +: 16] !== exp_counts[3*c+1]) begin
                $display("FAIL: chip %0d forwarded %0d, model expected %0d", c, forwarded[16*c +: 16], exp_counts[3*c+1]);
                errors = errors + 1;
            end
            if (dropped[16*c +: 16] !== exp_counts[3*c+2]) begin
                $display("FAIL: chip %0d dropped %0d, model expected %0d", c, dropped[16*c +: 16], exp_counts[3*c+2]);
                errors = errors + 1;
            end
            if (link_errors[16*c +: 16] !== 0) begin
                $display("FAIL: chip %0d link frame errors %0d", c, link_errors[16*c +: 16]);
                errors = errors + 1;
            end
        end

        // the packetiser must not have merged anything, or the expected stream would be wrong
        for (c = 0; c < N_CHIPS; c = c + 1)
            if (link_drops[16*c +: 16] !== 0) begin
                $display("FAIL: chip %0d packetiser/link dropped %0d packets (stimulus too dense)", c, link_drops[16*c +: 16]);
                errors = errors + 1;
            end

        if (errors == 0) begin
            $display("PASS: %0d packets routed to %0d chips, every line and counter matched the model",
                     N_CHIPS*N, N_CHIPS);
            for (c = 0; c < N_CHIPS; c = c + 1)
                $display("  chip %0d: ejected %0d forwarded %0d", c, ejected[16*c +: 16], forwarded[16*c +: 16]);
        end else
            $display("FAIL: %0d checks failed", errors);
        $finish;
    end

    // ---------------------------------------------------------------- delivery monitor
    always @(posedge clk) begin
        for (mc = 0; mc < N_CHIPS; mc = mc + 1)
            if (rst_n && ej_valid[mc]) begin
                midx = mc*N + ej_line[mc*12 +: 12];
                if (ej_line[mc*12 +: 12] >= N) begin
                    $display("FAIL: chip %0d ejected line %0d, outside the tile", mc, ej_line[mc*12 +: 12]);
                    errors = errors + 1;
                end else if (midx < N_CHIPS*N) begin
                    got[midx] = got[midx] + 1;
                end
            end
    end

endmodule
