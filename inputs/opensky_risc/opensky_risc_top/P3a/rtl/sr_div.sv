// SR-E1 iterative divider: radix-2 shift-subtract, one quotient bit per cycle,
// leading zeros of the dividend skipped (early-out).
//   start (1 cycle) -> abs (1) -> prep (1) -> n iterations (n = significant bits of |a|)
//   -> done (held until ack)
// P1 timing: the leading-zero count and the normalising shift run in the prep
// cycle on the registered |a|.
// P3 timing: the start cycle only registers the raw operands (no logic behind the
// core's forwarding mux); |a| / |b| and the special cases (divide by zero, signed
// overflow: answered in the abs cycle, straight to done) come from registered
// values, so the core starts the divider for every divide and its stall does not
// depend on the operand values.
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
    typedef enum logic [2:0] {D_IDLE, D_ABS, D_PREP, D_RUN, D_DONE} state_e;
    state_e      state_q;
    logic [31:0] rem_q;                // remainder < divisor: 32 bits
    logic [31:0] quo_q, div_q;
    logic [5:0]  cnt_q;
    logic        neg_q_q, neg_r_q, rem_sel_q, sgn_q;
    logic        spec_q;               // special case: result in quo_q as is
    logic [31:0] a_q, b_q;             // raw operands (start)

    logic [31:0] a_abs, b_abs;
    logic [5:0]  a_clz;
    logic [32:0] r_shift, diff;
    logic        by_zero, ovf;

    // -x = ~x + 1; r_shift - div = r_shift + ~div + 1 (the iteration's critical path),
    // all on the Kogge-Stone adder (sr_add)
    logic [31:0] a_neg, b_neg, rem_neg, quo_neg;
    logic        a_co, b_co, rem_co, quo_co, diff_co;
    sr_add #(.W(32)) u_neg_a (.a(~a_q), .b(32'd0), .ci(1'b1), .s(a_neg), .co(a_co));
    sr_add #(.W(32)) u_neg_b (.a(~b_q), .b(32'd0), .ci(1'b1), .s(b_neg), .co(b_co));
    assign a_abs   = (sgn_q && a_q[31]) ? a_neg : a_q;
    assign b_abs   = (sgn_q && b_q[31]) ? b_neg : b_q;
    assign by_zero = (b_q == 32'd0);
    assign ovf     = sgn_q && (a_q == 32'h8000_0000) && (b_q == 32'hFFFF_FFFF);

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
                    a_q       <= a;
                    b_q       <= b;
                    sgn_q     <= is_signed;
                    rem_sel_q <= is_rem;
                    state_q   <= D_ABS;
                end
                D_ABS: begin
                    rem_q   <= 32'd0;
                    div_q   <= b_abs;
                    neg_q_q <= sgn_q && (a_q[31] ^ b_q[31]);
                    neg_r_q <= sgn_q && a_q[31];
                    spec_q  <= by_zero || ovf;
                    if (by_zero) begin
                        // x / 0 = all ones, x % 0 = x
                        quo_q   <= rem_sel_q ? a_q : 32'hFFFF_FFFF;
                        state_q <= D_DONE;
                    end else if (ovf) begin
                        // most negative / -1 = most negative, remainder 0
                        quo_q   <= rem_sel_q ? 32'd0 : 32'h8000_0000;
                        state_q <= D_DONE;
                    end else begin
                        quo_q   <= a_abs;
                        state_q <= D_PREP;
                    end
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
        if (spec_q)         result = quo_q;
        else if (rem_sel_q) result = neg_r_q ? rem_neg : rem_q;
        else                result = neg_q_q ? quo_neg : quo_q;
    end
    // carries out unused; diff[32] (the borrow) is the quotient-bit decision
    logic unused_div;
    assign unused_div = ^{a_co, b_co, rem_co, quo_co, diff_co};
endmodule

`default_nettype wire
