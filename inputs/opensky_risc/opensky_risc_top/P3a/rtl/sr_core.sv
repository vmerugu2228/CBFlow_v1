// SR-E1 CPU core: RV32IMAC + Zicsr + Zifencei (optional Zba / Zbb, Smepmp),
// M / U modes, 8-region PMP, 6-stage in-order pipeline (IF, ID, RR, EX, MEM, WB).
// P3 timing: ID decodes, RR reads the register file from registered indices.
// Interface contract: work/core_if.md. Micro-architecture: work/uarch.md.
`default_nettype none

module sr_core
    import sr_pkg::*;
#(
    parameter logic [31:0] RESET_PC  = 32'h0001_0000,
    parameter bit          USER_MODE = 1'b1,
    parameter bit          ZBA_ZBB   = 1'b0,
    parameter bit          SMEPMP    = 1'b0,
    parameter bit          FAST_MUL  = 1'b1,
    parameter logic [31:0] MVENDORID = 32'd0,
    parameter logic [31:0] MARCHID   = 32'd0,
    parameter logic [31:0] MIMPID    = 32'd1,
    parameter logic [31:0] DM_BASE   = 32'h0000_0000
) (
    input  wire logic        clk,
    input  wire logic        rst,

    // instruction fetch
    output logic             if_req,
    output logic [31:0]      if_addr,
    input  wire logic        if_gnt,
    input  wire logic        if_rvalid,
    input  wire logic [31:0] if_rdata,
    input  wire logic        if_err,

    // fast data read (from EX)
    output logic             dr_req,
    output logic [31:0]      dr_addr,
    input  wire logic        dr_tcm,
    input  wire logic [31:0] dr_rdata,

    // data port (from MEM)
    output logic             dm_req,
    output logic [31:0]      dm_addr,
    output logic             dm_we,
    output logic [3:0]       dm_be,
    output logic [31:0]      dm_wdata,
    input  wire logic        dm_tcm,
    input  wire logic        dm_gnt,
    input  wire logic        dm_rvalid,
    input  wire logic [31:0] dm_rdata,
    input  wire logic        dm_err,

    // interrupts and time
    input  wire logic        irq_msi,
    input  wire logic        irq_mti,
    input  wire logic        irq_mei,
    input  wire logic [63:0] mtime,

    // debug
    input  wire logic        dbg_haltreq,
    input  wire logic        dbg_resumereq,
    input  wire logic        dbg_reset_halt,
    output logic             dbg_halted,
    input  wire logic        dbg_reg_req,
    input  wire logic        dbg_reg_we,
    input  wire logic [15:0] dbg_reg_addr,
    input  wire logic [31:0] dbg_reg_wdata,
    output logic             dbg_reg_ack,
    output logic [31:0]      dbg_reg_rdata,
    output logic             dbg_reg_err,
    input  wire logic        dbg_exec_req,
    output logic             dbg_exec_done,
    output logic             dbg_exec_err,

    // status
    output logic             core_wfi,
    output logic             debug_mode,
    output logic [1:0]       priv

`ifdef RVFI
    ,
    output logic             rvfi_valid,
    output logic [63:0]      rvfi_order,
    output logic [31:0]      rvfi_insn,
    output logic             rvfi_trap,
    output logic             rvfi_halt,
    output logic             rvfi_intr,
    output logic [1:0]       rvfi_mode,
    output logic [1:0]       rvfi_ixl,
    output logic [4:0]       rvfi_rs1_addr,
    output logic [4:0]       rvfi_rs2_addr,
    output logic [31:0]      rvfi_rs1_rdata,
    output logic [31:0]      rvfi_rs2_rdata,
    output logic [4:0]       rvfi_rd_addr,
    output logic [31:0]      rvfi_rd_wdata,
    output logic [31:0]      rvfi_pc_rdata,
    output logic [31:0]      rvfi_pc_wdata,
    output logic [31:0]      rvfi_mem_addr,
    output logic [3:0]       rvfi_mem_rmask,
    output logic [3:0]       rvfi_mem_wmask,
    output logic [31:0]      rvfi_mem_rdata,
    output logic [31:0]      rvfi_mem_wdata
`endif
);
    // =====================================================================
    // Shared signals
    // =====================================================================
    // CSR unit outputs
    logic        mstatus_mie, mstatus_tw, mprv_m;
    logic        irq_req, irq_wake;
    logic [4:0]  irq_cause;
    logic [31:0] trap_vec, mepc, dpc;
    logic        dcsr_step, dcsr_ebreakm, dcsr_ebreaku;
    logic [7:0][7:0]  pmp_cfg;
    logic [7:0][31:0] pmp_addr;
    logic        mml, mmwp;
    logic [1:0][31:0] tdata1, tdata2;
    logic [31:0] csr_rdata;
    logic        csr_illegal;

    // redirects / flushes
    logic        wb_flush, ex_redir, id_redir;
    logic [31:0] wb_redir_pc, ex_redir_pc, id_target;
    logic        resume_evt, exec_evt, park_set;
    // P1 timing: the redirect is registered; fetch applies it one cycle later
    logic        redir_valid, redir_q;
    logic [31:0] redir_pc, redir_pc_q;

    // debug / wfi state
    logic        parked_q, exec_run_q, step_done_q, reset_halt_q, wfi_q;

    // stage handshakes
    logic        ex_ready, ex_advance, mem_ready, mem_done;
    logic        rr_ready;                 // RR takes the ID instruction (P3)

    // =====================================================================
    // IF
    // =====================================================================
    logic        f_valid, f_is_c, f_err, f_err_hi, f_pmp_fault, f_pmp_raw;
    logic [31:0] f_instr, f_pc, f_pmp_addr;
    logic        fetch_halt;

    assign fetch_halt = parked_q || park_set || wfi_q;

    sr_pmp #(.SMEPMP(SMEPMP)) u_pmp_if (
        .cfg(pmp_cfg), .addr(pmp_addr), .mml(mml), .mmwp(mmwp),
        .acc_addr(f_pmp_addr), .acc_r(1'b0), .acc_w(1'b0), .acc_x(1'b1),
        .m_mode(priv == PrivM), .fault(f_pmp_raw)
    );
    assign f_pmp_fault = f_pmp_raw && !debug_mode;

    sr_fetch #(.RESET_PC(RESET_PC)) u_fetch (
        .clk(clk), .rst(rst),
        .halt(fetch_halt), .redir_valid(redir_q), .redir_pc(redir_pc_q),
        .if_req(if_req), .if_addr(if_addr), .if_gnt(if_gnt),
        .if_rvalid(if_rvalid), .if_rdata(if_rdata), .if_err(if_err),
        .pmp_addr(f_pmp_addr), .pmp_fault(f_pmp_fault),
        .id_valid(f_valid), .id_instr(f_instr), .id_pc(f_pc), .id_is_c(f_is_c),
        .id_err(f_err), .id_err_hi(f_err_hi), .id_ready(rr_ready)
    );

    // =====================================================================
    // ID
    // =====================================================================
    logic [31:0] c_exp, id_instr, id_imm;
    logic        c_ill, dec_ill, id_illegal;
    ctrl_t       dec_ctrl, id_ctrl;
    exc_t        id_exc;
    logic [31:0] rf_rdata1, rf_rdata2;
    logic [4:0]  rf_raddr1;
    logic        id_fire, id_pred;
    logic        id_dbg_tag, id_irq_tag;
    logic [1:0]  id_trig_x;

    sr_rvc u_rvc (.c(f_instr[15:0]), .instr(c_exp), .illegal(c_ill));

    assign id_instr = f_is_c ? c_exp : f_instr;

    sr_decode #(.ZBA_ZBB(ZBA_ZBB)) u_decode (
        .instr(id_instr), .priv(priv), .debug_mode(debug_mode), .tw(mstatus_tw),
        .ctrl(dec_ctrl), .imm(id_imm), .illegal(dec_ill)
    );
    assign id_illegal = dec_ill || (f_is_c && c_ill);

    assign id_dbg_tag = !debug_mode && (dbg_haltreq || reset_halt_q || (dcsr_step && step_done_q));
    assign id_irq_tag = irq_req && !dcsr_step;

    // execute-address triggers (not in debug mode; breakpoint exceptions not in M-mode with MIE =
    // 0)
    always_comb begin
        for (int i = 0; i < 2; i++) begin
            id_trig_x[i] = tdata1[i][2] && (tdata2[i] == f_pc) && !debug_mode
                         && ((priv == PrivM) ? tdata1[i][6] : tdata1[i][3])
                         && (tdata1[i][12] || !(priv == PrivM && !mstatus_mie));
        end
    end

    always_comb begin
        id_exc = '0;
        if (id_dbg_tag) begin
            id_exc.v     = 1'b1;
            id_exc.dbg   = 1'b1;
            id_exc.cause = reset_halt_q ? DbgReset : (dbg_haltreq ? DbgHaltreq : DbgStep);
        end else if (id_irq_tag) begin
            id_exc.v     = 1'b1;
            id_exc.irq   = 1'b1;
            id_exc.cause = irq_cause;
        end else if (|id_trig_x) begin
            id_exc.v     = 1'b1;
            id_exc.dbg   = id_trig_x[0] ? tdata1[0][12] : tdata1[1][12];
            id_exc.cause = id_exc.dbg ? DbgTrigger : ExcBreakpoint;
            id_exc.tval  = f_pc;
        end else if (f_err) begin
            id_exc.v     = 1'b1;
            id_exc.cause = ExcInstrFault;
            id_exc.tval  = f_err_hi ? (f_pc + 32'd2) : f_pc;
        end else if (id_illegal) begin
            id_exc.v     = 1'b1;
            id_exc.cause = ExcIllegal;
            id_exc.tval  = f_is_c ? {16'd0, f_instr[15:0]} : f_instr;
        end else if (dec_ctrl.ecall) begin
            id_exc.v     = 1'b1;
            id_exc.cause = (priv == PrivM) ? ExcEcallM : ExcEcallU;
        end else if (dec_ctrl.ebreak) begin
            id_exc.v     = 1'b1;
            id_exc.dbg   = debug_mode || ((priv == PrivM) ? dcsr_ebreakm : dcsr_ebreaku);
            id_exc.cause = id_exc.dbg ? DbgEbreak : ExcBreakpoint;
            id_exc.tval  = f_pc;
        end
    end

    // an instruction carrying an exception does nothing else
    always_comb begin
        id_ctrl = dec_ctrl;
        if (id_exc.v) id_ctrl = '0;
    end

    // static prediction: JAL and backward branches redirect from ID. P1 timing: the
    // target adder takes the J / B immediate straight from the instruction bits
    // (opcode bit 3: 1 = JAL, 0 = BRANCH) instead of the decoder's immediate.
    logic [31:0] id_imm_jb;
    assign id_imm_jb = id_instr[3]
        ? {{12{id_instr[31]}}, id_instr[19:12], id_instr[20], id_instr[30:21], 1'b0}
        : {{20{id_instr[31]}}, id_instr[7], id_instr[30:25], id_instr[11:8], 1'b0};
    assign id_pred   = id_ctrl.jal || (id_ctrl.branch && id_imm[31]);
    logic id_target_co;
    sr_add #(.W(32)) u_add_idt (.a(f_pc), .b(id_imm_jb), .ci(1'b0), .s(id_target),
        .co(id_target_co));
    // P1 timing: an EX redirect does not hold ID back (the branch compare stays out
    // of the stage enables); the instructions that move in that cycle are squashed in
    // the next one (rr_sq_q, ex_sq_q). A WB flush still stops ID.
    // P3: ID hands the decoded instruction to RR (register read).
    assign id_fire   = f_valid && rr_ready && !wb_flush;
    assign id_redir  = id_fire && id_pred;

    // =====================================================================
    // RR (P3): register read from the registered instruction
    // =====================================================================
    logic        rr_valid, rr_sq_q, rr_vld, rr_fire, rr_haz;
    logic [31:0] rr_pc, rr_instr, rr_imm;
    logic        rr_is_c, rr_pred;
    ctrl_t       rr_ctrl;
    exc_t        rr_exc;

    assign rr_vld = rr_valid && !rr_sq_q;

    // register file (the debug module reads / writes it while the core is parked)
    logic [31:1] rf_wsel;
    logic        rf_byp_v;
    logic [31:0] rf_wdata;
    logic        dbg_gpr_sel, dbg_csr_sel;

    assign dbg_gpr_sel = (dbg_reg_addr[15:5] == 11'h080);
    assign dbg_csr_sel = (dbg_reg_addr[15:12] == 4'h0);
    assign rf_raddr1   = parked_q ? dbg_reg_addr[4:0] : rr_instr[19:15];


    // =====================================================================
    // EX
    // =====================================================================
    logic        ex_valid, ex_sq_q, ex_vld;
    logic [31:0] ex_pc, ex_instr, ex_imm, ex_rs1v, ex_rs2v;
    logic        ex_is_c, ex_pred;
    ctrl_t       ex_ctrl;
    exc_t        ex_exc;

    // the EX instruction, unless it entered under an EX redirect (wrong path)
    assign ex_vld = ex_valid && !ex_sq_q;

    // MEM / WB stage registers referenced by forwarding
    logic        mem_valid;
    logic [31:0] mem_pc, mem_instr, mem_alu, mem_wdata;
    logic        mem_is_c, mem_fast;
    logic [3:0]  mem_be;
    ctrl_t       mem_ctrl;
    exc_t        mem_exc;
    logic [65:0] mem_mps, mem_mpc;          // multiplier carry-save vectors
    logic        mem_ev_branch, mem_ev_mispred;

    logic        wb_valid;
    logic [31:0] wb_pc, wb_instr, wb_result;
    logic        wb_is_c;
    logic        wb_csr_ill_q;          // CSR legality, checked in MEM (P1 timing)
    logic        mem_csr_ill;           // the MEM instruction's CSR legality (sr_csr chk port)
    ctrl_t       wb_ctrl;
    exc_t        wb_exc;
    logic        wb_ev_branch, wb_ev_mispred;
    logic [31:0] wb_wdata;

    logic [4:0]  ex_rs1, ex_rs2, mem_rd, wb_rd;
    assign ex_rs1 = ex_instr[19:15];
    assign ex_rs2 = ex_instr[24:20];
    assign mem_rd = mem_instr[11:7];
    assign wb_rd  = wb_instr[11:7];

    // register file (RR reads, WB writes; declared here, after the WB signals it uses)
    sr_regfile u_regfile (
        .clk(clk),
        .raddr1(rf_raddr1), .raddr2(rr_instr[24:20]),
        .rdata1(rf_rdata1), .rdata2(rf_rdata2),
        .wsel(rf_wsel), .wdata(rf_wdata),
        .byp_v(rf_byp_v), .byp_addr(wb_rd), .byp_data(wb_result)
    );

    // ---- forwarding
    logic        mem_fwd, mem_late, wb_fwd;
    logic        rs1_from_mem, rs1_from_wb, rs2_from_mem, rs2_from_wb;
    logic [31:0] rs1_fwd, rs2_fwd;
    logic        haz_stall;

    assign mem_fwd  = mem_valid && mem_ctrl.rd_we && (mem_rd != 5'd0);
    assign mem_late = mem_ctrl.load || mem_ctrl.lr || mem_ctrl.sc || mem_ctrl.amo || mem_ctrl.csr
                    || (mem_ctrl.mul && FAST_MUL);
    assign wb_fwd   = wb_valid && wb_ctrl.rd_we && (wb_rd != 5'd0);

    assign rs1_from_mem = ex_ctrl.rs1_use && mem_fwd && (mem_rd == ex_rs1);
    assign rs2_from_mem = ex_ctrl.rs2_use && mem_fwd && (mem_rd == ex_rs2);
    assign rs1_from_wb  = ex_ctrl.rs1_use && wb_fwd && (wb_rd == ex_rs1) && !rs1_from_mem;
    assign rs2_from_wb  = ex_ctrl.rs2_use && wb_fwd && (wb_rd == ex_rs2) && !rs2_from_mem;

    // P1 timing: no CSR read data in the forwarding mux (the CSR read stays off the
    // EX adder / multiplier / divider / fast-read address). A consumer of a CSR
    // result in WB waits one cycle and takes it into its held operand (below).
    logic haz_csr, haz_late;
    assign haz_csr   = ex_vld && wb_ctrl.csr && (rs1_from_wb || rs2_from_wb);
    assign haz_late  = ex_vld && mem_late && (rs1_from_mem || rs2_from_mem);
    assign rs1_fwd   = rs1_from_mem ? mem_alu : (rs1_from_wb ? wb_result : ex_rs1v);
    assign rs2_fwd   = rs2_from_mem ? mem_alu : (rs2_from_wb ? wb_result : ex_rs2v);
    assign haz_stall = haz_late || haz_csr;

    // ---- ALU, branch, jump
    logic [31:0] op_a, op_b, alu_add, alu_res, ex_link, ex_btarget;
    logic        br_eq, br_lt, br_ltu, ex_taken, ex_mispred;

    always_comb begin
        if (ex_ctrl.a_zero)                        op_a = 32'd0;
        else if (ex_ctrl.a_pc)                     op_a = ex_pc;
        else if (ex_ctrl.csr && ex_ctrl.csr_imm)   op_a = {27'd0, ex_rs1};
        else                                       op_a = rs1_fwd;
    end
    assign op_b = ex_ctrl.b_imm ? ex_imm : rs2_fwd;

    sr_alu #(.ZBA_ZBB(ZBA_ZBB)) u_alu (.op(ex_ctrl.alu_op), .a(op_a), .b(op_b), .add(alu_add),
        .result(alu_res));

    // P1 timing: branch target and branch compare on the Kogge-Stone adder (the
    // compare is rs1 - rs2: no carry out = borrow = rs1 < rs2 unsigned)
    logic [31:0] br_diff;
    logic        br_co, ex_btarget_co;
    assign ex_link    = ex_pc + (ex_is_c ? 32'd2 : 32'd4);
    sr_add #(.W(32)) u_add_bt (.a(ex_pc), .b(ex_imm), .ci(1'b0), .s(ex_btarget),
        .co(ex_btarget_co));
    sr_add #(.W(32)) u_add_br (.a(rs1_fwd), .b(~rs2_fwd), .ci(1'b1), .s(br_diff), .co(br_co));
    assign br_eq      = (rs1_fwd == rs2_fwd);
    assign br_ltu     = !br_co;
    assign br_lt      = (rs1_fwd[31] ^ rs2_fwd[31]) ? rs1_fwd[31] : br_ltu;

    always_comb begin
        unique case (ex_instr[14:12])
            3'b000:  ex_taken = br_eq;
            3'b001:  ex_taken = !br_eq;
            3'b100:  ex_taken = br_lt;
            3'b101:  ex_taken = !br_lt;
            3'b110:  ex_taken = br_ltu;
            default: ex_taken = !br_ltu;
        endcase
        if (!ex_ctrl.branch) ex_taken = 1'b0;
    end
    assign ex_mispred  = ex_ctrl.branch && (ex_taken != ex_pred);
    assign ex_redir    = ex_advance && (ex_mispred || ex_ctrl.jalr);
    assign ex_redir_pc = ex_ctrl.jalr ? {alu_add[31:1], 1'b0} : (ex_taken ? ex_btarget : ex_link);

    // ---- multiply (stage 1) and divide
    logic        mul_a_signed, mul_b_signed;
    logic [32:0] mul_a, mul_b;

    assign mul_a_signed = (ex_instr[13:12] != 2'b11);
    assign mul_b_signed = (ex_instr[13:12] == 2'b01);
    assign mul_a   = {mul_a_signed && rs1_fwd[31], rs1_fwd};
    assign mul_b   = {mul_b_signed && rs2_fwd[31], rs2_fwd};
    // 33 x 33 signed product (P1 timing): carry-save form in EX (sr_mul, no carry
    // chain), the two vectors added in MEM
    logic [65:0] mul_ps, mul_pc;
    if (FAST_MUL) begin : g_mul
        sr_mul u_mul (.a(mul_a), .b(mul_b), .ps(mul_ps), .pc(mul_pc));
    end else begin : g_nomul
        assign mul_ps = 66'd0;
        assign mul_pc = 66'd0;
    end

    // P3 timing: every divide goes through the divider (it answers divide by zero and
    // signed overflow itself), so no operand compare sits in the EX stall / advance logic
    logic        div_signed, div_rem;
    logic        div_start, div_busy, div_done, div_wait;
    logic [31:0] div_result, ex_div_res;

    assign div_signed  = !ex_instr[12];
    assign div_rem     = ex_instr[13];
    assign div_start  = ex_vld && ex_ctrl.div && !haz_stall && !div_busy && !wb_flush;
    assign div_wait   = ex_vld && ex_ctrl.div && !div_done;
    assign ex_div_res = div_result;

    sr_div u_div (
        .clk(clk), .rst(rst), .start(div_start), .kill(wb_flush), .ack(ex_advance),
        .a(rs1_fwd), .b(rs2_fwd), .is_signed(div_signed), .is_rem(div_rem),
        .busy(div_busy), .done(div_done), .result(div_result)
    );

    logic        mseq_wait;
    logic [31:0] mseq_result;
    if (!FAST_MUL) begin : g_mulseq
        logic mseq_start, mseq_busy, mseq_done;
        assign mseq_start = ex_vld && ex_ctrl.mul && !haz_stall && !mseq_busy && !wb_flush;
        assign mseq_wait  = ex_vld && ex_ctrl.mul && !mseq_done;
        sr_mulseq u_mulseq (
            .clk(clk), .rst(rst), .start(mseq_start), .kill(wb_flush), .ack(ex_advance),
            .a(rs1_fwd), .b(rs2_fwd), .a_signed(mul_a_signed), .b_signed(mul_b_signed),
            .high(ex_instr[13:12] != 2'b00),
            .busy(mseq_busy), .done(mseq_done), .result(mseq_result)
        );
    end else begin : g_mulfast
        assign mseq_wait   = 1'b0;
        assign mseq_result = 32'd0;
    end

    // ---- store data lanes
    logic [31:0] ex_wdata;
    logic [3:0]  ex_be;
    always_comb begin
        ex_wdata = rs2_fwd;
        ex_be    = 4'b1111;
        if (ex_ctrl.store) begin
            unique case (ex_instr[13:12])
                2'b00: begin ex_wdata = {4{rs2_fwd[7:0]}};  ex_be = 4'b0001 << alu_add[1:0]; end
                2'b01: begin ex_wdata = {2{rs2_fwd[15:0]}}; ex_be = alu_add[1] ? 4'b1100
                    : 4'b0011; end
                default: ;
            endcase
        end
    end

    // ---- fast read launch; a read never shares a cycle with a write from MEM
    logic ex_rd_like, ex_stall_wr, ex_stall;
    assign ex_rd_like  = ex_ctrl.load || ex_ctrl.lr || ex_ctrl.amo;
    assign ex_stall_wr = ex_vld && ex_rd_like && mem_valid && (mem_ctrl.store || mem_ctrl.sc
        || mem_ctrl.amo);
    assign ex_stall    = haz_stall || ex_stall_wr || div_wait || mseq_wait;
    assign ex_advance  = ex_vld && !ex_stall && mem_ready && !wb_flush;
    assign ex_ready    = !ex_vld || ex_advance;

    // P1 timing: the fast read does not wait for MEM to be ready (no bus / MEM
    // completion logic in front of the TCM address). A TCM read has no side
    // effect; while MEM holds the pipe the read repeats, and MEM takes the data of
    // the read issued in the cycle EX advances. Never with a store / AMO write in
    // MEM (ex_stall_wr), so the port is free.
    assign dr_req  = !rst && ex_vld && ex_rd_like && !haz_stall && !ex_stall_wr;
    assign dr_addr = alu_add;

    // P1 timing: the data PMP check runs in EX on the address adder (alu_add =
    // mem_alu of a load / store / AMO) and is registered into MEM, so no PMP
    // logic sits in front of the MEM request / completion. PMP and privilege
    // changes (CSR writes, mret, traps, debug entry / exit) flush the pipe, so the
    // EX-stage answer is still the right one in MEM.
    logic ex_pmp_fault, mem_pmp_fault;
    sr_pmp #(.SMEPMP(SMEPMP)) u_pmp_d (
        .cfg(pmp_cfg), .addr(pmp_addr), .mml(mml), .mmwp(mmwp),
        .acc_addr(alu_add), .acc_r(ex_rd_like),
        .acc_w(ex_ctrl.store || ex_ctrl.sc || ex_ctrl.amo), .acc_x(1'b0),
        .m_mode(mprv_m), .fault(ex_pmp_fault)
    );

    logic [31:0] ex_result;
    always_comb begin
        if (ex_ctrl.jal || ex_ctrl.jalr)       ex_result = ex_link;
        else if (ex_ctrl.div)                  ex_result = ex_div_res;
        else if (ex_ctrl.mul && !FAST_MUL)     ex_result = mseq_result;
        else                                   ex_result = alu_res;
    end

    always_ff @(posedge clk) begin
        if (rst) begin
            ex_sq_q <= 1'b0;
            rr_sq_q <= 1'b0;
        end else begin
            ex_sq_q <= ex_redir;
            rr_sq_q <= ex_redir;
        end
    end

    // RR: a CSR result leaving WB is not on the register file's bypass (P3): an RR
    // instruction reading it waits one cycle and reads the written register
    assign rr_haz   = rr_vld && wb_valid && wb_ctrl.csr && wb_ctrl.rd_we && (wb_rd != 5'd0)
                   && ((rr_ctrl.rs1_use && wb_rd == rr_instr[19:15])
                    || (rr_ctrl.rs2_use && wb_rd == rr_instr[24:20]));
    assign rr_fire  = rr_vld && ex_ready && !rr_haz && !wb_flush;
    assign rr_ready = !rr_vld || rr_fire;

    always_ff @(posedge clk) begin
        if (rst || wb_flush) begin
            rr_valid <= 1'b0;
        end else if (rr_ready) begin
            rr_valid <= id_fire;
            if (id_fire) begin
                rr_pc    <= f_pc;
                rr_instr <= id_instr;
                rr_is_c  <= f_is_c;
                rr_ctrl  <= id_ctrl;
                rr_imm   <= id_imm;
                rr_pred  <= id_pred;
                rr_exc   <= id_exc;
            end
        end
    end

    always_ff @(posedge clk) begin
        if (rst || wb_flush) begin
            ex_valid <= 1'b0;
        end else if (ex_ready) begin
            ex_valid <= rr_fire;
            if (rr_fire) begin
                ex_pc    <= rr_pc;
                ex_instr <= rr_instr;
                ex_is_c  <= rr_is_c;
                ex_ctrl  <= rr_ctrl;
                ex_imm   <= rr_imm;
                ex_rs1v  <= rf_rdata1;
                ex_rs2v  <= rf_rdata2;
                ex_pred  <= rr_pred;
                ex_exc   <= rr_exc;
            end
        end else begin
            // held: keep operands whose producer is leaving WB
            if (rs1_from_wb) ex_rs1v <= wb_wdata;
            if (rs2_from_wb) ex_rs2v <= wb_wdata;
        end
    end

    // =====================================================================
    // MEM
    // =====================================================================
    // S_FAST (P3): a fast read's data arrives in the cycle after MEM's first one
    typedef enum logic [2:0] {S_FIRST, S_REQ, S_RSP, S_WR, S_WRSP, S_FAST} mstate_e;
    mstate_e     mstate_q, mstate_n;
    logic [31:0] amo_old_q;
    logic        sc_ok_q;
    logic        resv_v_q;
    logic [26:0] resv_addr_q;

    logic        m_word, m_half, m_misalign, m_rd_acc, m_wr_acc, m_atomic, m_pmp_fault, m_has_acc;
    logic [1:0]  m_trig;
    exc_t        m_exc_new, m_exc_out;
    logic        m_exc_any, m_bus_err;
    logic        resv_hit, sc_ok;
    logic        m_need_bus, m_we;
    logic [31:0] ld_word, ld_data, amo_new, mem_result;
    logic [63:0] mul_prod;
    logic        mem_kill;

    assign mem_kill  = wb_flush;
    assign m_atomic  = mem_ctrl.lr || mem_ctrl.sc || mem_ctrl.amo;
    assign m_rd_acc  = mem_ctrl.load || mem_ctrl.lr || mem_ctrl.amo;
    assign m_wr_acc  = mem_ctrl.store || mem_ctrl.sc || mem_ctrl.amo;
    assign m_has_acc = m_rd_acc || m_wr_acc;
    assign m_word    = m_atomic || (mem_instr[13:12] == 2'b10);
    assign m_half    = !m_atomic && (mem_instr[13:12] == 2'b01);
    assign m_misalign = m_has_acc && ((m_word && mem_alu[1:0] != 2'b00) || (m_half && mem_alu[0]));

    // data PMP: checked in EX (u_pmp_d), registered with the instruction
    assign m_pmp_fault = mem_pmp_fault;

    always_comb begin
        for (int i = 0; i < 2; i++) begin
            m_trig[i] = ((tdata1[i][0] && m_rd_acc) || (tdata1[i][1] && m_wr_acc))
                && (tdata2[i] == mem_alu)
                      && !debug_mode
                      && ((priv == PrivM) ? tdata1[i][6] : tdata1[i][3])
                      && (tdata1[i][12] || !(priv == PrivM && !mstatus_mie));
        end
    end

    always_comb begin
        m_exc_new = '0;
        m_exc_new.tval = mem_alu;
        if (|m_trig) begin
            m_exc_new.v     = 1'b1;
            m_exc_new.dbg   = m_trig[0] ? tdata1[0][12] : tdata1[1][12];
            m_exc_new.cause = m_exc_new.dbg ? DbgTrigger : ExcBreakpoint;
        end else if (m_misalign) begin
            m_exc_new.v     = 1'b1;
            m_exc_new.cause = m_wr_acc ? ExcStoreMisalign : ExcLoadMisalign;
        end else if (m_has_acc && (m_pmp_fault || (m_atomic && !dm_tcm))) begin
            m_exc_new.v     = 1'b1;
            m_exc_new.cause = m_wr_acc ? ExcStoreFault : ExcLoadFault;
        end
    end
    assign m_exc_any = mem_exc.v || m_exc_new.v;

    assign resv_hit = resv_v_q && (resv_addr_q == mem_alu[31:5]);
    assign sc_ok    = (mstate_q == S_FIRST) ? resv_hit : sc_ok_q;

    // first-cycle bus need: slow read, store, or a successful SC
    assign m_need_bus = (m_rd_acc && !mem_fast) || mem_ctrl.store || (mem_ctrl.sc && resv_hit);
    assign m_we       = mem_ctrl.store || mem_ctrl.sc;

    assign dm_req   = !rst && mem_valid && (((mstate_q == S_FIRST) && !mem_kill && !m_exc_any
        && m_need_bus)
                                    || (mstate_q == S_REQ) || (mstate_q == S_WR));
    assign dm_addr  = mem_alu;
    assign dm_we    = (mstate_q == S_WR) || m_we;
    assign dm_be    = mem_be;
    assign dm_wdata = (mstate_q == S_WR) ? amo_new : mem_wdata;

    always_comb begin
        mstate_n  = mstate_q;
        mem_done  = 1'b0;
        m_bus_err = 1'b0;
        unique case (mstate_q)
            S_FIRST: begin
                if (m_exc_any || !m_has_acc) begin
                    mem_done = 1'b1;
                end else if (m_rd_acc && mem_fast) begin
                    mstate_n = S_FAST;
                end else if (m_need_bus) begin
                    if (dm_gnt) begin
                        if (m_we && dm_tcm) mem_done = 1'b1;
                        else                mstate_n = S_RSP;
                    end else begin
                        mstate_n = S_REQ;
                    end
                end else begin
                    mem_done = 1'b1;           // SC without a reservation
                end
            end
            S_REQ: begin
                if (dm_gnt) begin
                    if (m_we && dm_tcm) mem_done = 1'b1;
                    else                mstate_n = S_RSP;
                end
            end
            S_RSP: begin
                if (dm_rvalid) begin
                    if (dm_err) begin
                        m_bus_err = 1'b1;
                        mem_done  = 1'b1;
                    end else if (mem_ctrl.amo) begin
                        mstate_n = S_WR;
                    end else begin
                        mem_done = 1'b1;
                    end
                end
            end
            S_FAST: begin
                if (mem_ctrl.amo) mstate_n = S_WR;
                else              mem_done = 1'b1;
            end
            S_WR: begin
                if (dm_gnt) begin
                    if (dm_tcm) mem_done = 1'b1;
                    else        mstate_n = S_WRSP;
                end
            end
            default: begin   // S_WRSP
                if (dm_rvalid) begin
                    m_bus_err = dm_err;
                    mem_done  = 1'b1;
                end
            end
        endcase
        if (!mem_valid) mem_done = 1'b0;
    end
    assign mem_ready = !mem_valid || mem_done;

    // ---- load data
    assign ld_word = (mstate_q == S_FAST) ? dr_rdata : dm_rdata;
    always_comb begin
        logic [31:0] sh;
        sh = ld_word >> {mem_alu[1:0], 3'b000};
        unique case (mem_instr[14:12])
            3'b000:  ld_data = {{24{sh[7]}}, sh[7:0]};
            3'b001:  ld_data = {{16{sh[15]}}, sh[15:0]};
            3'b100:  ld_data = {24'd0, sh[7:0]};
            3'b101:  ld_data = {16'd0, sh[15:0]};
            default: ld_data = sh;
        endcase
    end

    // ---- AMO
    always_comb begin
        unique case (mem_instr[31:27])
            5'b00001: amo_new = mem_wdata;
            5'b00000: amo_new = amo_old_q + mem_wdata;
            5'b00100: amo_new = amo_old_q ^ mem_wdata;
            5'b01100: amo_new = amo_old_q & mem_wdata;
            5'b01000: amo_new = amo_old_q | mem_wdata;
            5'b10000: amo_new = ($signed(amo_old_q) < $signed(mem_wdata)) ? amo_old_q : mem_wdata;
            5'b10100: amo_new = ($signed(amo_old_q) < $signed(mem_wdata)) ? mem_wdata : amo_old_q;
            5'b11000: amo_new = (amo_old_q < mem_wdata) ? amo_old_q : mem_wdata;
            default:  amo_new = (amo_old_q < mem_wdata) ? mem_wdata : amo_old_q;
        endcase
    end

    // ---- multiply stage 2
    logic [65:0] mul_sum;
    logic        mul_sum_co;
    sr_add #(.W(66)) u_add_mul (.a(mem_mps), .b(mem_mpc), .ci(1'b0), .s(mul_sum),
        .co(mul_sum_co));
    assign mul_prod = mul_sum[63:0];

    always_comb begin
        if (mem_ctrl.load || mem_ctrl.lr)      mem_result = mem_ctrl.lr ? ld_word : ld_data;
        else if (mem_ctrl.sc)                  mem_result = {31'd0, !sc_ok};
        else if (mem_ctrl.amo)                 mem_result = amo_old_q;
        else if (mem_ctrl.mul && FAST_MUL)     mem_result = (mem_instr[13:12] == 2'b00)
            ? mul_prod[31:0] : mul_prod[63:32];
        else                                   mem_result = mem_alu;
    end

    always_comb begin
        m_exc_out = mem_exc;
        if (!mem_exc.v) begin
            if (m_exc_new.v) begin
                m_exc_out = m_exc_new;
            end else if (m_bus_err) begin
                m_exc_out.v     = 1'b1;
                m_exc_out.cause = m_wr_acc ? ExcStoreFault : ExcLoadFault;
                m_exc_out.tval  = mem_alu;
                if (mem_ctrl.amo && mstate_q == S_RSP) m_exc_out.cause = ExcStoreFault;
            end
        end
    end

    logic wb_trap, wb_mret;      // forward declarations of WB events used by the reservation
    logic m_commit;
    assign m_commit = mem_valid && mem_done && !mem_kill && !m_exc_out.v;

    always_ff @(posedge clk) begin
        if (rst) begin
            mem_valid <= 1'b0;
            mstate_q  <= S_FIRST;
            resv_v_q  <= 1'b0;
            sc_ok_q   <= 1'b0;
        end else begin
            // pipeline register
            if (wb_flush) begin
                mem_valid <= 1'b0;
                mstate_q  <= S_FIRST;
            end else if (mem_ready) begin
                mem_valid <= ex_advance;
                mstate_q  <= S_FIRST;
                if (ex_advance) begin
                    mem_pc         <= ex_pc;
                    mem_instr      <= ex_instr;
                    mem_is_c       <= ex_is_c;
                    mem_ctrl       <= ex_ctrl;
                    mem_alu        <= ex_result;
                    mem_wdata      <= ex_wdata;
                    mem_be         <= ex_be;
                    mem_exc        <= ex_exc;
                    mem_fast       <= dr_req && dr_tcm;
                    mem_pmp_fault  <= ex_pmp_fault;
                    mem_mps        <= mul_ps;
                    mem_mpc        <= mul_pc;
                    mem_ev_branch  <= ex_ctrl.branch;
                    mem_ev_mispred <= ex_mispred;
                end
            end else begin
                mstate_q <= mstate_n;
            end

            // AMO old value, SC decision
            if (mstate_q == S_FIRST) sc_ok_q <= resv_hit;
            if (mstate_q == S_FAST)  amo_old_q <= dr_rdata;
            if (mstate_q == S_RSP && dm_rvalid) amo_old_q <= dm_rdata;

            // reservation
            if (wb_trap || wb_mret) begin
                resv_v_q <= 1'b0;
            end else if (m_commit) begin
                if (mem_ctrl.lr) begin
                    resv_v_q    <= 1'b1;
                    resv_addr_q <= mem_alu[31:5];
                end else if (mem_ctrl.sc) begin
                    resv_v_q <= 1'b0;
                end else if ((mem_ctrl.store || mem_ctrl.amo) && resv_addr_q == mem_alu[31:5]) begin
                    resv_v_q <= 1'b0;
                end
            end
        end
    end

    // =====================================================================
    // WB
    // =====================================================================
    // P3 timing: the register-file write enable is decoded one-hot from the MEM
    // instruction and registered, so the WB rd field does not fan out to 31 decoders
    logic [31:1] mem_rd_oh, wb_rd_oh;
    always_comb begin
        mem_rd_oh = '0;
        for (int i = 1; i < 32; i++) mem_rd_oh[i] = (mem_rd == 5'(i));
    end
    always_ff @(posedge clk) begin
        if (rst) begin
            wb_valid <= 1'b0;
        end else begin
            wb_valid <= mem_valid && mem_done && !mem_kill;
            if (mem_valid && mem_done) begin
                wb_rd_oh      <= mem_rd_oh;
                wb_pc         <= mem_pc;
                wb_instr      <= mem_instr;
                wb_is_c       <= mem_is_c;
                wb_ctrl       <= mem_ctrl;
                wb_result     <= mem_result;
                wb_exc        <= m_exc_out;
                wb_ev_branch  <= mem_ev_branch;
                wb_ev_mispred <= mem_ev_mispred;
                wb_csr_ill_q  <= mem_csr_ill;
            end
        end
    end

    logic        wb_csr_acc, wb_csr_wen, wb_csr_ill, wb_retire, wb_dret, wb_csr_wr;
    logic        wb_dbg_enter, wb_dbg_exc;
    logic [31:0] wb_next;

    assign wb_csr_acc = wb_valid && !wb_exc.v && wb_ctrl.csr;
    assign wb_csr_wen = !(wb_instr[13] && wb_instr[19:15] == 5'd0);
    assign wb_csr_ill = wb_csr_acc && wb_csr_ill_q;
    assign wb_retire  = wb_valid && !wb_exc.v && !wb_csr_ill;

    assign wb_dbg_enter = wb_valid && wb_exc.v && wb_exc.dbg;
    assign wb_trap      = wb_valid && !debug_mode && ((wb_exc.v && !wb_exc.dbg) || wb_csr_ill);
    assign wb_dbg_exc   = wb_valid &&  debug_mode && ((wb_exc.v && !wb_exc.dbg) || wb_csr_ill);
    assign wb_mret      = wb_retire && wb_ctrl.mret;
    assign wb_dret      = wb_retire && wb_ctrl.dret;
    assign wb_csr_wr    = wb_retire && wb_ctrl.csr && wb_csr_wen;
    assign park_set     = wb_dbg_enter || wb_dbg_exc;

    assign wb_next  = wb_pc + (wb_is_c ? 32'd2 : 32'd4);
    assign wb_flush = wb_trap || park_set || wb_mret || wb_dret || wb_csr_wr
                    || (wb_retire && (wb_ctrl.fencei || wb_ctrl.wfi));
    always_comb begin
        if (wb_trap)      wb_redir_pc = trap_vec;
        else if (wb_mret) wb_redir_pc = mepc;
        else if (wb_dret) wb_redir_pc = dpc;
        else              wb_redir_pc = wb_next;
    end

    assign wb_wdata = wb_ctrl.csr ? csr_rdata : wb_result;

    // ---- debug register access (parked)
    logic dbg_acc, dbg_acc_gpr, dbg_acc_csr;
    assign dbg_acc     = parked_q && dbg_reg_req;
    assign dbg_acc_gpr = dbg_acc && dbg_gpr_sel;
    assign dbg_acc_csr = dbg_acc && dbg_csr_sel;

    logic [31:1] dbg_wsel;
    always_comb begin
        dbg_wsel = '0;
        for (int i = 1; i < 32; i++)
            dbg_wsel[i] = dbg_acc_gpr && dbg_reg_we && (dbg_reg_addr[4:0] == 5'(i));
    end
    assign rf_wsel  = parked_q ? dbg_wsel : (wb_rd_oh & {31{wb_retire && wb_ctrl.rd_we}});
    assign rf_wdata = parked_q ? dbg_reg_wdata : wb_wdata;
    // write-first bypass for RR reads: the WB result without the CSR read data
    assign rf_byp_v = !parked_q && wb_retire && wb_ctrl.rd_we && !wb_ctrl.csr;

    always_ff @(posedge clk) begin
        if (rst) begin
            dbg_reg_ack   <= 1'b0;
            dbg_reg_err   <= 1'b0;
            dbg_reg_rdata <= 32'd0;
        end else begin
            dbg_reg_ack   <= dbg_acc;
            dbg_reg_err   <= dbg_acc && (!(dbg_gpr_sel || dbg_csr_sel) || (dbg_csr_sel
                && csr_illegal));
            dbg_reg_rdata <= dbg_gpr_sel ? rf_rdata1 : csr_rdata;
        end
    end

    // ---- CSR unit
    logic [7:1] hpm_event;
    assign hpm_event[1] = wb_retire && wb_ev_branch;
    assign hpm_event[2] = wb_retire && wb_ev_mispred;
    // one event per load-use stall, however long the load takes
    logic haz_load_q;
    always_ff @(posedge clk) begin
        if (rst) haz_load_q <= 1'b0;
        else     haz_load_q <= haz_late && (mem_ctrl.load || mem_ctrl.lr);
    end
    assign hpm_event[3] = haz_late && (mem_ctrl.load || mem_ctrl.lr) && !haz_load_q;
    assign hpm_event[4] = wb_trap && !wb_exc.irq;
    assign hpm_event[5] = wb_trap && wb_exc.v && wb_exc.irq;
    assign hpm_event[6] = wb_retire && (wb_ctrl.mul || wb_ctrl.div);
    assign hpm_event[7] = mem_valid && !mem_done;
    // P1 timing: events are registered; the counters see them one cycle later
    logic [7:1] hpm_event_q;
    always_ff @(posedge clk) begin
        if (rst) hpm_event_q <= '0;
        else     hpm_event_q <= hpm_event;
    end


    sr_csr #(
        .USER_MODE(USER_MODE), .ZBA_ZBB(ZBA_ZBB), .SMEPMP(SMEPMP),
        .MVENDORID(MVENDORID), .MARCHID(MARCHID), .MIMPID(MIMPID)
    ) u_csr (
        .clk(clk), .rst(rst),
        .acc_valid  (wb_csr_acc || dbg_acc_csr),
        .acc_addr   (parked_q ? dbg_reg_addr[11:0] : wb_instr[31:20]),
        .acc_op     (parked_q ? 2'b01 : wb_instr[13:12]),
        .acc_wen    (parked_q ? dbg_reg_we : wb_csr_wen),
        .acc_wdata  (parked_q ? dbg_reg_wdata : wb_result),
        .acc_rdata  (csr_rdata),
        .acc_illegal(csr_illegal),
        .chk_addr   (mem_instr[31:20]),
        .chk_wen    (!(mem_instr[13] && mem_instr[19:15] == 5'd0)),
        .chk_illegal(mem_csr_ill),
        .trap_valid (wb_trap),
        .trap_irq   (wb_exc.v && wb_exc.irq),
        .trap_cause (wb_exc.v ? wb_exc.cause : ExcIllegal),
        .trap_pc    (wb_pc),
        .trap_tval  (wb_exc.v ? (wb_exc.irq ? 32'd0 : wb_exc.tval) : wb_instr),
        .mret       (wb_mret),
        .dbg_enter  (park_set),
        .dbg_cause  (wb_exc.cause[2:0]),
        .dbg_pc     (wb_pc),
        .dbg_leave  (resume_evt || wb_dret),
        .retire     (wb_retire && !debug_mode),
        .hpm_event  (hpm_event_q),
        .irq_msi(irq_msi), .irq_mti(irq_mti), .irq_mei(irq_mei), .mtime(mtime),
        .irq_req(irq_req), .irq_cause(irq_cause), .irq_wake(irq_wake),
        .priv(priv), .debug_mode(debug_mode),
        .mstatus_mie(mstatus_mie), .mstatus_tw(mstatus_tw), .mprv_m(mprv_m),
        .trap_vec(trap_vec), .mepc(mepc), .dpc(dpc),
        .dcsr_step(dcsr_step), .dcsr_ebreakm(dcsr_ebreakm), .dcsr_ebreaku(dcsr_ebreaku),
        .pmp_cfg(pmp_cfg), .pmp_addr(pmp_addr),
        .mseccfg_mml(mml), .mseccfg_mmwp(mmwp),
        .tdata1(tdata1), .tdata2(tdata2)
    );

    // =====================================================================
    // Debug park / resume, single step, WFI
    // =====================================================================
    assign resume_evt = parked_q && dbg_resumereq && !dbg_exec_req;
    assign exec_evt   = parked_q && dbg_exec_req;

    always_ff @(posedge clk) begin
        if (rst) begin
            parked_q      <= 1'b0;
            exec_run_q    <= 1'b0;
            step_done_q   <= 1'b0;
            reset_halt_q  <= dbg_reset_halt;
            wfi_q         <= 1'b0;
            dbg_exec_done <= 1'b0;
            dbg_exec_err  <= 1'b0;
        end else begin
            if (park_set)                        parked_q <= 1'b1;
            else if (resume_evt || exec_evt)     parked_q <= 1'b0;

            if (park_set)      exec_run_q <= 1'b0;
            else if (exec_evt) exec_run_q <= 1'b1;

            dbg_exec_done <= park_set && exec_run_q;
            dbg_exec_err  <= wb_dbg_exc && exec_run_q;

            if (park_set) reset_halt_q <= 1'b0;

            // single step: one instruction leaves ID after a resume, the next is tagged
            if (resume_evt)                    step_done_q <= 1'b0;
            else if (id_fire && !id_dbg_tag)   step_done_q <= 1'b1;

            if (wb_retire && wb_ctrl.wfi && !debug_mode && !dcsr_step) wfi_q <= 1'b1;
            else if (irq_wake || dbg_haltreq || park_set)              wfi_q <= 1'b0;
        end
    end

    assign dbg_halted = parked_q;
    assign core_wfi   = wfi_q;

    // =====================================================================
    // Redirect priority: debug resume / program buffer > WB > EX > ID
    // =====================================================================
    assign redir_valid = resume_evt || exec_evt || wb_flush || ex_redir || id_redir;
    always_comb begin
        if (resume_evt)    redir_pc = dpc;
        else if (exec_evt) redir_pc = DM_BASE;
        else if (wb_flush) redir_pc = wb_redir_pc;
        else if (ex_redir) redir_pc = ex_redir_pc;
        else               redir_pc = id_target;
    end

    // P1 timing: registered redirect (one more bubble per redirect); fetch drops
    // what it delivers in the cycle the redirect is applied
    always_ff @(posedge clk) begin
        if (rst) begin
            redir_q    <= 1'b0;
            redir_pc_q <= 32'd0;
        end else begin
            redir_q    <= redir_valid;
            if (redir_valid) redir_pc_q <= redir_pc;
        end
    end

    // =====================================================================
    // RVFI (simulation / formal only)
    // =====================================================================
`ifdef RVFI
    logic [31:0] ex_next_pc;
    logic [31:0] mem_rs1v_f, mem_rs2v_f, mem_next_f, wb_rs1v_f, wb_rs2v_f, wb_next_f;
    logic [31:0] wb_maddr_f, wb_mrdata_f, wb_mwdata_f;
    logic [3:0]  wb_rmask_f, wb_wmask_f;
    logic        intr_q;

    always_comb begin
        if (ex_ctrl.jalr)        ex_next_pc = {alu_add[31:1], 1'b0};
        else if (ex_ctrl.jal)    ex_next_pc = ex_btarget;
        else if (ex_taken)       ex_next_pc = ex_btarget;
        else                     ex_next_pc = ex_link;
    end

    always_ff @(posedge clk) begin
        if (ex_advance) begin
            mem_rs1v_f <= ex_ctrl.rs1_use ? rs1_fwd : 32'd0;
            mem_rs2v_f <= ex_ctrl.rs2_use ? rs2_fwd : 32'd0;
            mem_next_f <= ex_next_pc;
        end
        if (mem_valid && mem_done) begin
            wb_rs1v_f   <= mem_rs1v_f;
            wb_rs2v_f   <= mem_rs2v_f;
            wb_next_f   <= mem_next_f;
            wb_maddr_f  <= mem_alu;
            wb_rmask_f  <= (m_rd_acc && !m_exc_out.v) ? (mem_ctrl.load ? (m_word ? 4'hF : (m_half
                ? 4'h3 : 4'h1)) : 4'hF) : 4'h0;
            wb_wmask_f  <= (m_wr_acc && !m_exc_out.v && !(mem_ctrl.sc && !sc_ok)) ? (mem_ctrl.store
                ? (m_word ? 4'hF : (m_half ? 4'h3 : 4'h1)) : 4'hF) : 4'h0;
            wb_mrdata_f <= mem_ctrl.amo ? amo_old_q : (mem_ctrl.lr ? ld_word : ld_data);
            wb_mwdata_f <= mem_ctrl.amo ? amo_new : (mem_wdata >> {mem_alu[1:0], 3'b000});
        end
        if (rst) begin
            rvfi_valid <= 1'b0;
            rvfi_order <= 64'd0;
            intr_q     <= 1'b0;
        end else begin
            rvfi_valid <= (wb_retire || wb_trap) && !debug_mode && !(wb_trap && wb_exc.v
                && wb_exc.irq);
            if (rvfi_valid) rvfi_order <= rvfi_order + 64'd1;
            if (wb_trap && wb_exc.v && wb_exc.irq) intr_q <= 1'b1;
            else if (wb_retire || wb_trap)         intr_q <= 1'b0;
        end
        rvfi_insn      <= wb_is_c ? {16'd0, wb_instr[15:0]} : wb_instr;
        rvfi_trap      <= wb_trap;
        rvfi_halt      <= 1'b0;
        rvfi_intr      <= intr_q;
        rvfi_mode      <= priv;
        rvfi_ixl       <= 2'b01;
        rvfi_rs1_addr  <= wb_ctrl.rs1_use ? wb_instr[19:15] : 5'd0;
        rvfi_rs2_addr  <= wb_ctrl.rs2_use ? wb_instr[24:20] : 5'd0;
        rvfi_rs1_rdata <= wb_rs1v_f;
        rvfi_rs2_rdata <= wb_rs2v_f;
        rvfi_rd_addr   <= (wb_retire && wb_ctrl.rd_we) ? wb_rd : 5'd0;
        rvfi_rd_wdata  <= (wb_retire && wb_ctrl.rd_we && wb_rd != 5'd0) ? wb_wdata : 32'd0;
        rvfi_pc_rdata  <= wb_pc;
        rvfi_pc_wdata  <= wb_trap ? trap_vec : (wb_mret ? mepc : wb_next_f);
        rvfi_mem_addr  <= wb_maddr_f;
        rvfi_mem_rmask <= wb_trap ? 4'h0 : wb_rmask_f;
        rvfi_mem_wmask <= wb_trap ? 4'h0 : wb_wmask_f;
        rvfi_mem_rdata <= wb_mrdata_f;
        rvfi_mem_wdata <= wb_mwdata_f;
    end
`endif

    // WB uses a subset of the decoded control; the 66-bit product sum keeps 64 bits; the
    // compare uses only the subtractor's carry; target adders' carries out are not used
    logic unused_core;
    assign unused_core = ^{wb_ctrl, mul_sum[65:64], mul_sum_co, br_diff, id_target_co,
        ex_btarget_co};
endmodule

`default_nettype wire
