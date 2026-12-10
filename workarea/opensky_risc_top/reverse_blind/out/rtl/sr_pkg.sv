// SR-E1 common types.
`default_nettype none

package sr_pkg;

    typedef enum logic [4:0] {
        ALU_ADD, ALU_SUB, ALU_SLL, ALU_SLT, ALU_SLTU, ALU_XOR, ALU_SRL, ALU_SRA, ALU_OR, ALU_AND,
        // Zba
        ALU_SH1ADD, ALU_SH2ADD, ALU_SH3ADD,
        // Zbb
        ALU_ANDN, ALU_ORN, ALU_XNOR, ALU_CLZ, ALU_CTZ, ALU_CPOP, ALU_MAX, ALU_MAXU, ALU_MIN,
            ALU_MINU,
        ALU_SEXTB, ALU_SEXTH, ALU_ZEXTH, ALU_ROL, ALU_ROR, ALU_ORCB, ALU_REV8
    } alu_op_e;

    // Decoded control of one instruction (funct3 / funct5 are read from the instruction word).
    typedef struct packed {
        alu_op_e alu_op;
        logic    a_pc;       // operand a = pc
        logic    a_zero;     // operand a = 0
        logic    b_imm;      // operand b = immediate
        logic    rd_we;
        logic    rs1_use;
        logic    rs2_use;
        logic    branch;
        logic    jal;
        logic    jalr;
        logic    load;
        logic    store;
        logic    lr;
        logic    sc;
        logic    amo;
        logic    mul;
        logic    div;
        logic    csr;
        logic    csr_imm;
        logic    ecall;
        logic    ebreak;
        logic    mret;
        logic    dret;
        logic    wfi;
        logic    fencei;
    } ctrl_t;

    // Exception / interrupt / debug-entry record carried down the pipe.
    typedef struct packed {
        logic        v;
        logic        irq;    // interrupt (cause = interrupt number)
        logic        dbg;    // debug-mode entry (cause = dcsr.cause)
        logic [4:0]  cause;
        logic [31:0] tval;
    } exc_t;

    // Exception causes
    localparam logic [4:0] ExcInstrFault   = 5'd1;
    localparam logic [4:0] ExcIllegal       = 5'd2;
    localparam logic [4:0] ExcBreakpoint    = 5'd3;
    localparam logic [4:0] ExcLoadMisalign = 5'd4;
    localparam logic [4:0] ExcLoadFault    = 5'd5;
    localparam logic [4:0] ExcStoreMisalign = 5'd6;
    localparam logic [4:0] ExcStoreFault   = 5'd7;
    localparam logic [4:0] ExcEcallU       = 5'd8;
    localparam logic [4:0] ExcEcallM       = 5'd11;

    // dcsr.cause
    localparam logic [4:0] DbgEbreak  = 5'd1;
    localparam logic [4:0] DbgTrigger = 5'd2;
    localparam logic [4:0] DbgHaltreq = 5'd3;
    localparam logic [4:0] DbgStep    = 5'd4;
    localparam logic [4:0] DbgReset   = 5'd5;

    localparam logic [1:0] PrivM = 2'd3;
    localparam logic [1:0] PrivU = 2'd0;

endpackage

`default_nettype wire
