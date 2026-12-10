// SR-E1 instruction decoder (RV32IMAC + Zicsr + Zifencei, optional Zba / Zbb).
`default_nettype none

module sr_decode
    import sr_pkg::*;
#(
    parameter bit ZBA_ZBB = 1'b0
) (
    input  wire logic [31:0] instr,
    input  wire logic [1:0]  priv,
    input  wire logic        debug_mode,
    input  wire logic        tw,          // mstatus.TW
    output ctrl_t            ctrl,
    output logic [31:0]      imm,
    output logic             illegal
);
    logic [6:0] opcode, funct7;
    logic [2:0] funct3;
    logic [4:0] rs2f, funct5;
    logic [31:0] imm_i, imm_s, imm_b, imm_u, imm_j;

    assign opcode = instr[6:0];
    assign funct3 = instr[14:12];
    assign funct7 = instr[31:25];
    assign rs2f   = instr[24:20];
    assign funct5 = instr[31:27];

    assign imm_i = {{20{instr[31]}}, instr[31:20]};
    assign imm_s = {{20{instr[31]}}, instr[31:25], instr[11:7]};
    assign imm_b = {{19{instr[31]}}, instr[31], instr[7], instr[30:25], instr[11:8], 1'b0};
    assign imm_u = {instr[31:12], 12'b0};
    assign imm_j = {{11{instr[31]}}, instr[31], instr[19:12], instr[20], instr[30:21], 1'b0};

    always_comb begin
        ctrl        = '0;
        ctrl.alu_op = ALU_ADD;
        imm         = imm_i;
        illegal     = 1'b0;

        unique case (opcode)
            7'b0110111: begin   // LUI
                ctrl.a_zero = 1'b1; ctrl.b_imm = 1'b1; ctrl.rd_we = 1'b1; imm = imm_u;
            end
            7'b0010111: begin   // AUIPC
                ctrl.a_pc = 1'b1; ctrl.b_imm = 1'b1; ctrl.rd_we = 1'b1; imm = imm_u;
            end
            7'b1101111: begin   // JAL
                ctrl.jal = 1'b1; ctrl.rd_we = 1'b1; imm = imm_j;
            end
            7'b1100111: begin   // JALR
                ctrl.jalr = 1'b1; ctrl.rd_we = 1'b1; ctrl.rs1_use = 1'b1; ctrl.b_imm = 1'b1;
                illegal = (funct3 != 3'b000);
            end
            7'b1100011: begin   // BRANCH
                ctrl.branch = 1'b1; ctrl.rs1_use = 1'b1; ctrl.rs2_use = 1'b1; imm = imm_b;
                illegal = (funct3 == 3'b010) || (funct3 == 3'b011);
            end
            7'b0000011: begin   // LOAD
                ctrl.load = 1'b1; ctrl.rd_we = 1'b1; ctrl.rs1_use = 1'b1; ctrl.b_imm = 1'b1;
                illegal = (funct3 == 3'b011) || (funct3 == 3'b110) || (funct3 == 3'b111);
            end
            7'b0100011: begin   // STORE
                ctrl.store = 1'b1; ctrl.rs1_use = 1'b1; ctrl.rs2_use = 1'b1; ctrl.b_imm = 1'b1; imm
                    = imm_s;
                illegal = (funct3[2] || funct3 == 3'b011);
            end
            7'b0010011: begin   // OP-IMM
                ctrl.rd_we = 1'b1; ctrl.rs1_use = 1'b1; ctrl.b_imm = 1'b1;
                unique case (funct3)
                    3'b000: ctrl.alu_op = ALU_ADD;
                    3'b010: ctrl.alu_op = ALU_SLT;
                    3'b011: ctrl.alu_op = ALU_SLTU;
                    3'b100: ctrl.alu_op = ALU_XOR;
                    3'b110: ctrl.alu_op = ALU_OR;
                    3'b111: ctrl.alu_op = ALU_AND;
                    3'b001: begin
                        if (funct7 == 7'b0000000) ctrl.alu_op = ALU_SLL;
                        else if (ZBA_ZBB && funct7 == 7'b0110000) begin
                            unique case (rs2f)
                                5'd0:    ctrl.alu_op = ALU_CLZ;
                                5'd1:    ctrl.alu_op = ALU_CTZ;
                                5'd2:    ctrl.alu_op = ALU_CPOP;
                                5'd4:    ctrl.alu_op = ALU_SEXTB;
                                5'd5:    ctrl.alu_op = ALU_SEXTH;
                                default: illegal = 1'b1;
                            endcase
                        end else illegal = 1'b1;
                    end
                    default: begin   // 3'b101
                        if (funct7 == 7'b0000000)      ctrl.alu_op = ALU_SRL;
                        else if (funct7 == 7'b0100000) ctrl.alu_op = ALU_SRA;
                        else if (ZBA_ZBB && funct7 == 7'b0110000) ctrl.alu_op = ALU_ROR;
                        else if (ZBA_ZBB && instr[31:20] == 12'h287) ctrl.alu_op = ALU_ORCB;
                        else if (ZBA_ZBB && instr[31:20] == 12'h698) ctrl.alu_op = ALU_REV8;
                        else illegal = 1'b1;
                    end
                endcase
            end
            7'b0110011: begin   // OP
                ctrl.rd_we = 1'b1; ctrl.rs1_use = 1'b1; ctrl.rs2_use = 1'b1;
                unique case (funct7)
                    7'b0000000: begin
                        unique case (funct3)
                            3'b000: ctrl.alu_op = ALU_ADD;
                            3'b001: ctrl.alu_op = ALU_SLL;
                            3'b010: ctrl.alu_op = ALU_SLT;
                            3'b011: ctrl.alu_op = ALU_SLTU;
                            3'b100: ctrl.alu_op = ALU_XOR;
                            3'b101: ctrl.alu_op = ALU_SRL;
                            3'b110: ctrl.alu_op = ALU_OR;
                            default: ctrl.alu_op = ALU_AND;
                        endcase
                    end
                    7'b0100000: begin
                        unique case (funct3)
                            3'b000: ctrl.alu_op = ALU_SUB;
                            3'b101: ctrl.alu_op = ALU_SRA;
                            3'b111: begin ctrl.alu_op = ALU_ANDN; illegal = !ZBA_ZBB; end
                            3'b110: begin ctrl.alu_op = ALU_ORN;  illegal = !ZBA_ZBB; end
                            3'b100: begin ctrl.alu_op = ALU_XNOR; illegal = !ZBA_ZBB; end
                            default: illegal = 1'b1;
                        endcase
                    end
                    7'b0000001: begin   // M
                        ctrl.mul = !funct3[2];
                        ctrl.div = funct3[2];
                    end
                    7'b0010000: begin   // Zba
                        illegal = !ZBA_ZBB;
                        unique case (funct3)
                            3'b010: ctrl.alu_op = ALU_SH1ADD;
                            3'b100: ctrl.alu_op = ALU_SH2ADD;
                            3'b110: ctrl.alu_op = ALU_SH3ADD;
                            default: illegal = 1'b1;
                        endcase
                    end
                    7'b0000101: begin   // Zbb min / max
                        illegal = !ZBA_ZBB;
                        unique case (funct3)
                            3'b100: ctrl.alu_op = ALU_MIN;
                            3'b101: ctrl.alu_op = ALU_MINU;
                            3'b110: ctrl.alu_op = ALU_MAX;
                            3'b111: ctrl.alu_op = ALU_MAXU;
                            default: illegal = 1'b1;
                        endcase
                    end
                    7'b0110000: begin   // Zbb rotate
                        illegal = !ZBA_ZBB;
                        unique case (funct3)
                            3'b001: ctrl.alu_op = ALU_ROL;
                            3'b101: ctrl.alu_op = ALU_ROR;
                            default: illegal = 1'b1;
                        endcase
                    end
                    7'b0000100: begin   // Zbb zext.h
                        ctrl.alu_op  = ALU_ZEXTH;
                        ctrl.rs2_use = 1'b0;
                        illegal = !ZBA_ZBB || (funct3 != 3'b100) || (rs2f != 5'd0);
                    end
                    default: illegal = 1'b1;
                endcase
            end
            7'b0001111: begin   // MISC-MEM
                unique case (funct3)
                    3'b000: ;                       // fence: nop
                    3'b001: ctrl.fencei = 1'b1;
                    default: illegal = 1'b1;
                endcase
            end
            7'b0101111: begin   // AMO
                ctrl.rs1_use = 1'b1; ctrl.rd_we = 1'b1; ctrl.b_imm = 1'b1;
                imm = 32'd0;
                illegal = (funct3 != 3'b010);
                unique case (funct5)
                    5'b00010: begin ctrl.lr = 1'b1; if (rs2f != 5'd0) illegal = 1'b1; end
                    5'b00011: begin ctrl.sc = 1'b1; ctrl.rs2_use = 1'b1; end
                    5'b00001, 5'b00000, 5'b00100, 5'b01100, 5'b01000,
                    5'b10000, 5'b10100, 5'b11000,
                        5'b11100: begin ctrl.amo = 1'b1; ctrl.rs2_use = 1'b1; end
                    default: illegal = 1'b1;
                endcase
            end
            7'b1110011: begin   // SYSTEM
                if (funct3 == 3'b000) begin
                    if (instr[19:7] != 13'd0) illegal = 1'b1;
                    else begin
                        unique case (instr[31:20])
                            12'h000: ctrl.ecall  = 1'b1;
                            12'h001: ctrl.ebreak = 1'b1;
                            12'h302: begin ctrl.mret = 1'b1; illegal = (priv != PrivM); end
                            12'h7B2: begin ctrl.dret = 1'b1; illegal = !debug_mode; end
                            12'h105: begin ctrl.wfi  = 1'b1; illegal = (priv != PrivM) && tw; end
                            default: illegal = 1'b1;
                        endcase
                    end
                end else if (funct3 == 3'b100) begin
                    illegal = 1'b1;
                end else begin   // CSR: operand a = rs1 or zimm, result of the ALU = a + 0
                    ctrl.csr     = 1'b1;
                    ctrl.csr_imm = funct3[2];
                    ctrl.rs1_use = !funct3[2];
                    ctrl.rd_we   = 1'b1;
                    ctrl.b_imm   = 1'b1;
                    imm          = 32'd0;
                end
            end
            default: illegal = 1'b1;
        endcase

        if (instr[1:0] != 2'b11) illegal = 1'b1;
        if (illegal) ctrl = '0;
    end
endmodule

`default_nettype wire
