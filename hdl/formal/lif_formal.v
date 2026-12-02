// lif_formal.v: exhaustive (all states, all inputs) equivalence of lif_neuron.v with a behavioural
// specification written with plain 32-bit integer arithmetic instead of the RTL's ACC_WIDTH wires.
// Proved by temporal induction in Yosys (formal/run: backend/core/formal.py). Small configuration only.
module lif_formal #(parameter W = 4, N = 2, IW = 6) (
    input clk, input rst_n, input in_valid, input signed [IW-1:0] weighted_in
);
    wire spike;
    wire [W-1:0] v_mem;
    lif_neuron #(.WIDTH(W), .SHIFT_N(N), .IN_WIDTH(IW)) dut (
        .clk(clk), .rst_n(rst_n), .in_valid(in_valid), .weighted_in(weighted_in), .spike(spike), .v_mem(v_mem));

    reg init = 1'b1;
    reg [W-1:0] sv = 0;
    reg ss = 0;
    integer win, raw;
    always @(posedge clk) begin
        init <= 1'b0;
        win = in_valid ? weighted_in : 0;      // integer is signed: sign-extends
        raw = sv - (sv >> N) + win;
        if (!rst_n) begin sv <= 0; ss <= 0; end
        else if (raw > (1 << W) - 1 || raw < 0) begin sv <= 0; ss <= 1; end
        else begin sv <= raw; ss <= 0; end
    end

    always @* begin
        if (init) assume (!rst_n);             // the design starts in reset
        if (!init) begin
            assert (v_mem == sv);              // same membrane value in every reachable state
            assert (spike == ss);              // same spike
            assert (!spike || v_mem == 0);     // a spike always comes with a reset membrane
        end
    end
endmodule
