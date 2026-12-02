// SR-E1 iterative multiplier (FAST_MUL = 0): 32 x 32 unsigned shift-add on the
// magnitudes, one bit per cycle, sign fixed at the end.
//   start (1 cycle) -> 32 iterations -> done (held until ack)
`default_nettype none

module sr_mulseq (
    input  wire logic        clk,
    input  wire logic        rst,
    input  wire logic        start,
    input  wire logic        kill,
    input  wire logic        ack,
    input  wire logic [31:0] a,
    input  wire logic [31:0] b,
    input  wire logic        a_signed,
    input  wire logic        b_signed,
    input  wire logic        high,        // result = upper 32 bits
    output logic             busy,
    output logic             done,
    output logic [31:0]      result
);
    typedef enum logic [1:0] {M_IDLE, M_RUN, M_DONE} state_e;
    state_e      state_q;
    logic [63:0] acc_q;          // {partial product, multiplier}
    logic [31:0] mcand_q;
    logic [5:0]  cnt_q;
    logic        neg_q, high_q;
    logic [32:0] sum;
    logic [63:0] prod;

    assign sum = {1'b0, acc_q[63:32]} + (acc_q[0] ? {1'b0, mcand_q} : 33'd0);

    always_ff @(posedge clk) begin
        if (rst || kill) begin
            state_q <= M_IDLE;
        end else begin
            unique case (state_q)
                M_IDLE: if (start) begin
                    mcand_q <= (a_signed && a[31]) ? (32'd0 - a) : a;
                    acc_q   <= {32'd0, (b_signed && b[31]) ? (32'd0 - b) : b};
                    neg_q   <= (a_signed && a[31]) ^ (b_signed && b[31]);
                    high_q  <= high;
                    cnt_q   <= 6'd32;
                    state_q <= M_RUN;
                end
                M_RUN: begin
                    acc_q <= {sum, acc_q[31:1]};
                    cnt_q <= cnt_q - 6'd1;
                    if (cnt_q == 6'd1) state_q <= M_DONE;
                end
                M_DONE: if (ack) state_q <= M_IDLE;
                default: state_q <= M_IDLE;
            endcase
        end
    end

    assign prod   = neg_q ? (64'd0 - acc_q) : acc_q;
    assign busy   = (state_q != M_IDLE);
    assign done   = (state_q == M_DONE);
    assign result = high_q ? prod[63:32] : prod[31:0];
endmodule

`default_nettype wire
