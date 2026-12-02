// SR-E1 iterative divider: radix-2 shift-subtract, one quotient bit per cycle,
// leading zeros of the dividend skipped (early-out). Divide by zero and signed
// overflow are answered combinationally by the core and never start the divider.
//   start (1 cycle) -> prep (1 cycle) -> n iterations (n = significant bits of |a|)
//   -> done (held until ack)
// P1 timing: the start cycle only takes |a| / |b| (negation from the forwarded
// operands); the leading-zero count and the normalising shift run in the prep
// cycle on the registered |a| (one more cycle per divide).
`default_nettype none

module sr_div (
    input  wire logic        clk,
    input  wire logic        rst,
    input  wire logic        start,       // pulse: operands valid
    input  wire logic        kill,        // abandon the operation
    input  wire logic        ack,         // result taken
    input  wire logic [31:0] a,
    input  wire logic [31:0] b,
    input  wire logic        is_signed,
    input  wire logic        is_rem,
    output logic             busy,
    output logic             done,
    output logic [31:0]      result
);
    typedef enum logic [1:0] {D_IDLE, D_PREP, D_RUN, D_DONE} state_e;
    state_e      state_q;
    logic [31:0] rem_q;                // remainder < divisor: 32 bits
    logic [31:0] quo_q, div_q;
    logic [5:0]  cnt_q;
    logic        neg_q_q, neg_r_q, rem_sel_q;

    logic [31:0] a_abs, b_abs;
    logic [5:0]  a_clz;
    logic [32:0] r_shift, diff;

    // P1 timing: the subtract and the negations on the Kogge-Stone adder (sr_add):
    // -x = ~x + 1; r_shift - div = r_shift + ~div + 1 (the iteration's critical path)
    logic [31:0] a_neg, b_neg, rem_neg, quo_neg;
    logic        a_co, b_co, rem_co, quo_co, diff_co;
    sr_add #(.W(32)) u_neg_a (.a(~a), .b(32'd0), .ci(1'b1), .s(a_neg), .co(a_co));
    sr_add #(.W(32)) u_neg_b (.a(~b), .b(32'd0), .ci(1'b1), .s(b_neg), .co(b_co));
    assign a_abs = (is_signed && a[31]) ? a_neg : a;
    assign b_abs = (is_signed && b[31]) ? b_neg : b;

    // leading zeros of the registered |a| (quo_q holds |a| in D_PREP)
    always_comb begin
        a_clz = 6'd32;
        for (int i = 0; i < 32; i++) if (quo_q[i]) a_clz = 6'(31 - i);
    end

    assign r_shift = {rem_q, quo_q[31]};
    sr_add #(.W(33)) u_sub (.a(r_shift), .b(~{1'b0, div_q}), .ci(1'b1), .s(diff), .co(diff_co));

    always_ff @(posedge clk) begin
        if (rst || kill) begin
            state_q <= D_IDLE;
        end else begin
            unique case (state_q)
                D_IDLE: if (start) begin
                    rem_q     <= 32'd0;
                    quo_q     <= a_abs;
                    div_q     <= b_abs;
                    neg_q_q   <= is_signed && (a[31] ^ b[31]);
                    neg_r_q   <= is_signed && a[31];
                    rem_sel_q <= is_rem;
                    state_q   <= D_PREP;
                end
                D_PREP: begin
                    // a_clz = 32 only for a = 0: no iterations (quo_q stays 0)
                    quo_q   <= quo_q << a_clz[4:0];
                    cnt_q   <= 6'd32 - a_clz;
                    state_q <= (a_clz == 6'd32) ? D_DONE : D_RUN;
                end
                D_RUN: begin
                    if (!diff[32]) begin
                        rem_q <= diff[31:0];
                        quo_q <= {quo_q[30:0], 1'b1};
                    end else begin
                        rem_q <= r_shift[31:0];
                        quo_q <= {quo_q[30:0], 1'b0};
                    end
                    cnt_q <= cnt_q - 6'd1;
                    if (cnt_q == 6'd1) state_q <= D_DONE;
                end
                D_DONE: if (ack) state_q <= D_IDLE;
                default: state_q <= D_IDLE;
            endcase
        end
    end

    assign busy = (state_q != D_IDLE);
    assign done = (state_q == D_DONE);
    sr_add #(.W(32)) u_neg_r (.a(~rem_q), .b(32'd0), .ci(1'b1), .s(rem_neg), .co(rem_co));
    sr_add #(.W(32)) u_neg_q (.a(~quo_q), .b(32'd0), .ci(1'b1), .s(quo_neg), .co(quo_co));
    always_comb begin
        if (rem_sel_q) result = neg_r_q ? rem_neg : rem_q;
        else           result = neg_q_q ? quo_neg : quo_q;
    end
    // carries out unused; diff[32] (the borrow) is the quotient-bit decision
    logic unused_div;
    assign unused_div = ^{a_co, b_co, rem_co, quo_co, diff_co};
endmodule

`default_nettype wire
