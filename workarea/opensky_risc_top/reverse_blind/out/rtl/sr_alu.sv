// SR-E1 ALU. `add` is the plain adder output (also the load / store / JALR address).
// P1 timing: add and subtract use the Kogge-Stone adder (sr_add); SLT / SLTU come
// from the subtractor's carry.
`default_nettype none

module sr_alu
    import sr_pkg::*;
#(
    parameter bit ZBA_ZBB = 1'b0
) (
    input  wire alu_op_e     op,
    input  wire logic [31:0] a,
    input  wire logic [31:0] b,
    output logic [31:0]      add,
    output logic [31:0]      result
);
    logic [4:0]  sh;
    logic        lt, ltu;
    logic [31:0] sll, srl, sra;

    logic [31:0] diff;
    logic        add_co, sub_co;

    assign sh  = b[4:0];
    sr_add #(.W(32)) u_add (.a(a), .b(b),  .ci(1'b0), .s(add),  .co(add_co));
    sr_add #(.W(32)) u_sub (.a(a), .b(~b), .ci(1'b1), .s(diff), .co(sub_co));
    // a - b borrows (no carry out) exactly when a < b unsigned; signs differ: a's sign decides
    assign ltu = !sub_co;
    assign lt  = (a[31] ^ b[31]) ? a[31] : ltu;
    assign sll = a << sh;
    assign srl = a >> sh;
    assign sra = $unsigned($signed(a) >>> sh);

    // Zbb helpers
    logic [5:0]  clz, ctz, cpop;
    logic [31:0] rol, ror;

    always_comb begin
        clz  = 6'd32;
        ctz  = 6'd32;
        cpop = 6'd0;
        for (int i = 0; i < 32; i++) begin
            if (a[i])      clz = 6'(31 - i);      // highest set bit wins (last assignment)
            if (a[31 - i]) ctz = 6'(31 - i);      // lowest set bit wins
            cpop = cpop + {5'd0, a[i]};
        end
    end
    assign rol = (a << sh) | (a >> (5'd0 - sh));
    assign ror = (a >> sh) | (a << (5'd0 - sh));

    always_comb begin
        result = add;
        unique case (op)
            ALU_ADD:  result = add;
            ALU_SUB:  result = diff;
            ALU_SLL:  result = sll;
            ALU_SLT:  result = {31'd0, lt};
            ALU_SLTU: result = {31'd0, ltu};
            ALU_XOR:  result = a ^ b;
            ALU_SRL:  result = srl;
            ALU_SRA:  result = sra;
            ALU_OR:   result = a | b;
            ALU_AND:  result = a & b;
            default: begin
                if (ZBA_ZBB) begin
                    unique case (op)
                        ALU_SH1ADD: result = {a[30:0], 1'b0} + b;
                        ALU_SH2ADD: result = {a[29:0], 2'b0} + b;
                        ALU_SH3ADD: result = {a[28:0], 3'b0} + b;
                        ALU_ANDN:   result = a & ~b;
                        ALU_ORN:    result = a | ~b;
                        ALU_XNOR:   result = ~(a ^ b);
                        ALU_CLZ:    result = {26'd0, clz};
                        ALU_CTZ:    result = {26'd0, ctz};
                        ALU_CPOP:   result = {26'd0, cpop};
                        ALU_MAX:    result = lt  ? b : a;
                        ALU_MAXU:   result = ltu ? b : a;
                        ALU_MIN:    result = lt  ? a : b;
                        ALU_MINU:   result = ltu ? a : b;
                        ALU_SEXTB:  result = {{24{a[7]}}, a[7:0]};
                        ALU_SEXTH:  result = {{16{a[15]}}, a[15:0]};
                        ALU_ZEXTH:  result = {16'd0, a[15:0]};
                        ALU_ROL:    result = rol;
                        ALU_ROR:    result = ror;
                        ALU_ORCB:   result = {{8{|a[31:24]}}, {8{|a[23:16]}}, {8{|a[15:8]}},
                            {8{|a[7:0]}}};
                        ALU_REV8:   result = {a[7:0], a[15:8], a[23:16], a[31:24]};
                        default:    result = add;
                    endcase
                end
            end
        endcase
    end
    // the address adder's carry out is not used
    logic unused_alu;
    assign unused_alu = add_co;
endmodule

`default_nettype wire
