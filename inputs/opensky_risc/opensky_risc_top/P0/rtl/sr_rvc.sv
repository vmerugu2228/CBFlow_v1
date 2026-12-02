// SR-E1 compressed-instruction expander (RV32C, no F / D).
`default_nettype none

module sr_rvc (
    input  wire logic [15:0] c,
    output logic [31:0]      instr,
    output logic             illegal
);
    logic [4:0] rs1p, rs2p, rd, rs2;
    logic [11:0] imm6;       // sign-extended 6-bit immediate
    logic [4:0]  shamt;
    logic [20:1] joff;
    logic [12:1] boff;

    assign rs1p  = {2'b01, c[9:7]};
    assign rs2p  = {2'b01, c[4:2]};
    assign rd    = c[11:7];
    assign rs2   = c[6:2];
    assign imm6  = {{7{c[12]}}, c[6:2]};
    assign shamt = c[6:2];                    // c[12] (shamt[5]) is checked: RV32 only
    assign joff  = {{10{c[12]}}, c[8], c[10:9], c[6], c[7], c[2], c[11], c[5:3]};
    assign boff  = {{5{c[12]}}, c[6:5], c[2], c[11:10], c[4:3]};

    always_comb begin
        instr   = 32'h0000_0013;     // nop
        illegal = 1'b0;
        unique case ({c[1:0], c[15:13]})
            // ---------------- quadrant 0 ----------------
            5'b00_000: begin         // c.addi4spn
                instr   = {2'b00, c[10:7], c[12:11], c[5], c[6], 2'b00, 5'd2, 3'b000, rs2p,
                    7'b0010011};
                illegal = (c[12:5] == 8'd0);
            end
            5'b00_010:               // c.lw
                instr = {5'b0, c[5], c[12:10], c[6], 2'b00, rs1p, 3'b010, rs2p, 7'b0000011};
            5'b00_110:               // c.sw
                instr = {5'b0, c[5], c[12], rs2p, rs1p, 3'b010, c[11:10], c[6], 2'b00, 7'b0100011};
            // ---------------- quadrant 1 ----------------
            5'b01_000:               // c.addi / c.nop
                instr = {imm6, rd, 3'b000, rd, 7'b0010011};
            5'b01_001:               // c.jal
                instr = {joff[20], joff[10:1], joff[11], joff[19:12], 5'd1, 7'b1101111};
            5'b01_010:               // c.li
                instr = {imm6, 5'd0, 3'b000, rd, 7'b0010011};
            5'b01_011: begin
                if (rd == 5'd2) begin   // c.addi16sp
                    instr = {{3{c[12]}}, c[4:3], c[5], c[2], c[6], 4'b0000, 5'd2, 3'b000, 5'd2,
                        7'b0010011};
                end else begin          // c.lui
                    instr = {{15{c[12]}}, c[6:2], rd, 7'b0110111};
                end
                illegal = ({c[12], c[6:2]} == 6'd0);
            end
            5'b01_100: begin
                unique case (c[11:10])
                    2'b00: begin     // c.srli
                        instr   = {7'b0000000, shamt, rs1p, 3'b101, rs1p, 7'b0010011};
                        illegal = c[12];
                    end
                    2'b01: begin     // c.srai
                        instr   = {7'b0100000, shamt, rs1p, 3'b101, rs1p, 7'b0010011};
                        illegal = c[12];
                    end
                    2'b10:           // c.andi
                        instr = {imm6, rs1p, 3'b111, rs1p, 7'b0010011};
                    default: begin
                        unique case (c[6:5])
                            // c.sub
                            2'b00: instr = {7'b0100000, rs2p, rs1p, 3'b000, rs1p, 7'b0110011};
                            // c.xor
                            2'b01: instr = {7'b0000000, rs2p, rs1p, 3'b100, rs1p, 7'b0110011};
                            // c.or
                            2'b10: instr = {7'b0000000, rs2p, rs1p, 3'b110, rs1p, 7'b0110011};
                            // c.and
                            default: instr = {7'b0000000, rs2p, rs1p, 3'b111, rs1p, 7'b0110011};
                        endcase
                        illegal = c[12];
                    end
                endcase
            end
            5'b01_101:               // c.j
                instr = {joff[20], joff[10:1], joff[11], joff[19:12], 5'd0, 7'b1101111};
            5'b01_110:               // c.beqz
                instr = {boff[12], boff[10:5], 5'd0, rs1p, 3'b000, boff[4:1], boff[11], 7'b1100011};
            5'b01_111:               // c.bnez
                instr = {boff[12], boff[10:5], 5'd0, rs1p, 3'b001, boff[4:1], boff[11], 7'b1100011};
            // ---------------- quadrant 2 ----------------
            5'b10_000: begin         // c.slli
                instr   = {7'b0000000, shamt, rd, 3'b001, rd, 7'b0010011};
                illegal = c[12];
            end
            5'b10_010: begin         // c.lwsp
                instr   = {4'b0, c[3:2], c[12], c[6:4], 2'b00, 5'd2, 3'b010, rd, 7'b0000011};
                illegal = (rd == 5'd0);
            end
            5'b10_100: begin
                if (!c[12]) begin
                    if (rs2 == 5'd0) begin   // c.jr
                        instr   = {12'b0, rd, 3'b000, 5'd0, 7'b1100111};
                        illegal = (rd == 5'd0);
                    end else begin           // c.mv
                        instr = {7'b0, rs2, 5'd0, 3'b000, rd, 7'b0110011};
                    end
                end else begin
                    if (rs2 == 5'd0) begin
                        // c.ebreak
                        if (rd == 5'd0) instr = 32'h0010_0073;
                        // c.jalr
                        else            instr = {12'b0, rd, 3'b000, 5'd1, 7'b1100111};
                    end else begin           // c.add
                        instr = {7'b0, rs2, rd, 3'b000, rd, 7'b0110011};
                    end
                end
            end
            5'b10_110:               // c.swsp
                instr = {4'b0, c[8:7], c[12], rs2, 5'd2, 3'b010, c[11:9], 2'b00, 7'b0100011};
            default:
                illegal = 1'b1;      // F / D encodings, reserved
        endcase
    end
endmodule

`default_nettype wire
