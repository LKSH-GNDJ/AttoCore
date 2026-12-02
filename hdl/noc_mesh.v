// noc_mesh.v: ROWS x COLS mesh of noc_router with one inject and one eject port per node (docs/V10_PLAN.md).
// Node id = row*COLS + col. Packet {dx[3:0], dy[3:0], line[7:0]}. Ejection is always accepted (sink never stalls).
module noc_mesh #(
    parameter integer ROWS  = 2,
    parameter integer COLS  = 2,
    parameter integer DEPTH = 4
) (
    input  wire                  clk,
    input  wire                  rst_n,
    input  wire [ROWS*COLS-1:0]  inj_valid,
    input  wire [16*ROWS*COLS-1:0] inj_data,
    output wire [ROWS*COLS-1:0]  inj_ready,
    output wire [ROWS*COLS-1:0]  ej_valid,
    output wire [16*ROWS*COLS-1:0] ej_data,
    output wire [16*ROWS*COLS-1:0] stalls_all,
    output wire [16*ROWS*COLS-1:0] ovf_all
);
    localparam integer NN = ROWS * COLS;
    wire [5*NN-1:0]  ov, iv, ir, orr;       // out_valid, in_valid, in_ready, out_ready (5 bits per node)
    wire [80*NN-1:0] od, id;
    genvar r, c;
    generate
        for (r = 0; r < ROWS; r = r + 1) begin : R
            for (c = 0; c < COLS; c = c + 1) begin : C
                localparam integer I = r * COLS + c;
                // inputs: 0 local, 1 from north (north neighbour's S output), 2 from east (its W), 3 from south (its N), 4 from west (its E)
                assign iv[5*I+0] = inj_valid[I];
                assign id[80*I +: 16] = inj_data[16*I +: 16];
                if (r > 0) begin : N_
                    assign iv[5*I+1] = ov[5*(I-COLS)+3];  assign id[80*I+16 +: 16] = od[80*(I-COLS)+48 +: 16];
                    assign orr[5*I+1] = ir[5*(I-COLS)+3];
                end else begin : N0
                    assign iv[5*I+1] = 1'b0; assign id[80*I+16 +: 16] = 16'd0; assign orr[5*I+1] = 1'b0;
                end
                if (c < COLS - 1) begin : E_
                    assign iv[5*I+2] = ov[5*(I+1)+4];     assign id[80*I+32 +: 16] = od[80*(I+1)+64 +: 16];
                    assign orr[5*I+2] = ir[5*(I+1)+4];
                end else begin : E0
                    assign iv[5*I+2] = 1'b0; assign id[80*I+32 +: 16] = 16'd0; assign orr[5*I+2] = 1'b0;
                end
                if (r < ROWS - 1) begin : S_
                    assign iv[5*I+3] = ov[5*(I+COLS)+1];  assign id[80*I+48 +: 16] = od[80*(I+COLS)+16 +: 16];
                    assign orr[5*I+3] = ir[5*(I+COLS)+1];
                end else begin : S0
                    assign iv[5*I+3] = 1'b0; assign id[80*I+48 +: 16] = 16'd0; assign orr[5*I+3] = 1'b0;
                end
                if (c > 0) begin : W_
                    assign iv[5*I+4] = ov[5*(I-1)+2];     assign id[80*I+64 +: 16] = od[80*(I-1)+32 +: 16];
                    assign orr[5*I+4] = ir[5*(I-1)+2];
                end else begin : W0
                    assign iv[5*I+4] = 1'b0; assign id[80*I+64 +: 16] = 16'd0; assign orr[5*I+4] = 1'b0;
                end
                assign orr[5*I+0] = 1'b1;
                noc_router #(.XPOS(c), .YPOS(r), .DEPTH(DEPTH)) rt (
                    .clk(clk), .rst_n(rst_n),
                    .in_valid(iv[5*I +: 5]), .in_data(id[80*I +: 80]), .in_ready(ir[5*I +: 5]),
                    .out_valid(ov[5*I +: 5]), .out_data(od[80*I +: 80]), .out_ready(orr[5*I +: 5]),
                    .stalls(stalls_all[16*I +: 16]), .ovf(ovf_all[16*I +: 16]));
                assign inj_ready[I] = ir[5*I];
                assign ej_valid[I]  = ov[5*I];
                assign ej_data[16*I +: 16] = od[80*I +: 16];
            end
        end
    endgenerate
endmodule
