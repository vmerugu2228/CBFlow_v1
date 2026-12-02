// SR-E1 CSR unit: machine / user CSRs, trap and debug state, counters, PMP
// registers and the two mcontrol triggers. One access port (WB stage, or the
// debug module while the core is halted).
`default_nettype none

module sr_csr
    import sr_pkg::*;
#(
    parameter bit          USER_MODE = 1'b1,
    parameter bit          ZBA_ZBB   = 1'b0,
    parameter bit          SMEPMP    = 1'b0,
    parameter logic [31:0] MVENDORID = 32'd0,
    parameter logic [31:0] MARCHID   = 32'd0,
    parameter logic [31:0] MIMPID    = 32'd1
) (
    input  wire logic        clk,
    input  wire logic        rst,

    // CSR access
    input  wire logic        acc_valid,
    input  wire logic [11:0] acc_addr,
    input  wire logic [1:0]  acc_op,        // 01 write, 10 set, 11 clear
    input  wire logic        acc_wen,       // the instruction writes the CSR
    input  wire logic [31:0] acc_wdata,
    output logic [31:0]      acc_rdata,
    output logic             acc_illegal,
    // MEM-stage legality check of the next CSR instruction (registered into WB by the core)
    input  wire logic [11:0] chk_addr,
    input  wire logic        chk_wen,
    output logic             chk_illegal,

    // trap / return events (WB)
    input  wire logic        trap_valid,
    input  wire logic        trap_irq,
    input  wire logic [4:0]  trap_cause,
    input  wire logic [31:0] trap_pc,
    input  wire logic [31:0] trap_tval,
    input  wire logic        mret,
    input  wire logic        dbg_enter,
    input  wire logic [2:0]  dbg_cause,
    input  wire logic [31:0] dbg_pc,
    input  wire logic        dbg_leave,     // resume
    input  wire logic        retire,        // an instruction retired
    input  wire logic [7:1]  hpm_event,     // event pulses 1..7

    // interrupts
    input  wire logic        irq_msi,
    input  wire logic        irq_mti,
    input  wire logic        irq_mei,
    input  wire logic [63:0] mtime,
    output logic             irq_req,       // an enabled interrupt is pending
    output logic [4:0]       irq_cause,
    output logic             irq_wake,      // any pending & locally enabled interrupt (WFI wake-up)

    // state
    output logic [1:0]       priv,
    output logic             debug_mode,
    output logic             mstatus_mie,
    output logic             mstatus_tw,
    output logic             mprv_m,        // effective data privilege is M
    // target for the trap being taken (trap_irq / trap_cause)
    output logic [31:0]      trap_vec,
    output logic [31:0]      mepc,
    output logic [31:0]      dpc,
    output logic             dcsr_step,
    output logic             dcsr_ebreakm,
    output logic             dcsr_ebreaku,
    output logic [7:0][7:0]  pmp_cfg,
    output logic [7:0][31:0] pmp_addr,
    output logic             mseccfg_mml,
    output logic             mseccfg_mmwp,
    output logic [1:0][31:0] tdata1,
    output logic [1:0][31:0] tdata2
);
    // ------------------------------------------------------------------ state
    logic        mie_q, mpie_q, mprv_q, tw_q;
    logic [1:0]  mpp_q, priv_q;
    logic        debug_q;
    logic        msie_q, mtie_q, meie_q;
    logic [31:0] mtvec_q, mscratch_q, mepc_q, mcause_q, mtval_q, mcounteren_q;
    logic [6:0]  mcountinhibit_q;           // bits 0, 2, 3..6 used
    logic [63:0] mcycle_q, minstret_q;
    logic [3:0][63:0] hpm_q;
    logic [3:0][2:0]  hpmev_q;
    logic [7:0][7:0]  pmpcfg_q;
    logic [7:0][31:0] pmpaddr_q;
    logic        mml_q, mmwp_q, rlb_q;
    logic        tselect_q;
    logic [1:0]  t_dmode_q, t_action_q, t_m_q, t_u_q, t_x_q, t_s_q, t_l_q;
    logic [1:0][31:0] tdata2_q;
    logic        d_ebreakm_q, d_ebreaku_q, d_step_q;
    logic [2:0]  d_cause_q;
    logic [1:0]  d_prv_q;
    logic [31:0] dpc_q, dscratch_q;

    // ------------------------------------------------------------------ read
    logic [31:0] misa, mstatus, mip, mie, dcsr;
    logic [1:0]  cur_priv;
    logic [31:0] rdata;
    logic [4:0]  idx5;

    assign misa    = {2'b01, 4'd0, 5'd0, USER_MODE, 7'd0, 1'b1, 3'd0, 1'b1, 5'd0, 1'b1, 1'b0, 1'b1};
    assign mstatus = {10'd0, tw_q, 3'd0, mprv_q, 4'd0, mpp_q, 3'd0, mpie_q, 3'd0, mie_q, 3'd0};
    assign mip     = {20'd0, irq_mei, 3'd0, irq_mti, 3'd0, irq_msi, 3'd0};
    assign mie     = {20'd0, meie_q, 3'd0, mtie_q, 3'd0, msie_q, 3'd0};
    assign dcsr    = {4'd4, 12'd0, d_ebreakm_q, 2'd0, d_ebreaku_q, 3'd0, d_cause_q, 3'd0, d_step_q,
        d_prv_q};

    assign cur_priv = debug_q ? PrivM : priv_q;
    assign idx5     = acc_addr[4:0];

    function automatic logic [31:0] tdata1_val(input logic i);
        // type, dmode, maskmax, {hit, select, timing, sizelo}, action, chain, match, m, 0, s, u,
        // execute, store, load
        tdata1_val = {4'd2, t_dmode_q[i], 6'd0, 5'd0, 3'd0, t_action_q[i], 1'b0, 4'd0,
                      t_m_q[i], 1'b0, 1'b0, t_u_q[i], t_x_q[i], t_s_q[i], t_l_q[i]};
    endfunction

    // Legality of a CSR access (P1: one definition for the WB access port and the
    // MEM-stage check port). Every state it reads (privilege, debug mode,
    // mcounteren) only changes through an instruction that flushes the pipe, so
    // the MEM-stage answer still holds when the instruction reaches WB.
    function automatic logic csr_ill(input logic [11:0] a, input logic wen);
        logic       ex, dbo, cb;
        logic [4:0] i5;
        ex = 1'b1; dbo = 1'b0; cb = 1'b0; i5 = a[4:0];
        casez (a)
            12'hF11, 12'hF12, 12'hF13, 12'hF14, 12'hF15,
            12'h300, 12'h301, 12'h304, 12'h305, 12'h310, 12'h320,
            12'h340, 12'h341, 12'h342, 12'h343, 12'h344,
            12'h3A?, 12'h3B?, 12'h3C?, 12'h3D?, 12'h3E?,
            12'h7A0, 12'h7A1, 12'h7A2, 12'h7A4,
            12'hB00, 12'hB80, 12'hB02, 12'hB82:   ;
            12'h306, 12'h30A, 12'h31A:            ex  = USER_MODE;   // mcounteren, menvcfg(h)
            12'h747, 12'h757:                     ex  = SMEPMP;      // mseccfg(h)
            12'h7B0, 12'h7B1, 12'h7B2:            dbo = 1'b1;        // dcsr, dpc, dscratch
            12'hC00, 12'hC80:                     cb  = !mcounteren_q[0];
            12'hC01, 12'hC81:                     cb  = !mcounteren_q[1];
            12'hC02, 12'hC82:                     cb  = !mcounteren_q[2];
            default: begin
                // mhpmcounter3..31(h), mhpmevent3..31
                if ((a[11:5] == 7'b1011_000 || a[11:5] == 7'b1011_100 || a[11:5] == 7'b0011_001)
                    && i5 >= 5'd3) ;
                // hpmcounter3..31(h)
                else if ((a[11:5] == 7'b1100_000 || a[11:5] == 7'b1100_100) && i5 >= 5'd3)
                    cb = !mcounteren_q[i5];
                else
                    ex = 1'b0;
            end
        endcase
        csr_ill = !ex
                || (a[9:8] > cur_priv)
                || (wen && a[11:10] == 2'b11)        // read-only
                || (dbo && !debug_q)
                || (cb && cur_priv != PrivM);
    endfunction

    always_comb begin
        rdata = 32'd0;
        casez (acc_addr)
            12'hF11: rdata = MVENDORID;
            12'hF12: rdata = MARCHID;
            12'hF13: rdata = MIMPID;
            12'h300: rdata = mstatus;
            12'h301: rdata = misa;
            12'h304: rdata = mie;
            12'h305: rdata = mtvec_q;
            12'h306: rdata = mcounteren_q;
            12'h320: rdata = {25'd0, mcountinhibit_q};
            12'h340: rdata = mscratch_q;
            12'h341: rdata = mepc_q;
            12'h342: rdata = mcause_q;
            12'h343: rdata = mtval_q;
            12'h344: rdata = mip;
            12'h3A?: begin                          // pmpcfg2..15: not implemented, read zero
                if (acc_addr[3:0] == 4'd0)      rdata = pmpcfg_q[3:0];
                else if (acc_addr[3:0] == 4'd1) rdata = pmpcfg_q[7:4];
            end
            12'h3B?: rdata = (acc_addr[3] == 1'b0) ? pmpaddr_q[acc_addr[2:0]] : 32'd0;
            12'h747: rdata = {29'd0, rlb_q, mmwp_q, mml_q};
            12'h7A0: rdata = {31'd0, tselect_q};
            12'h7A1: rdata = tdata1_val(tselect_q);
            12'h7A2: rdata = tdata2_q[tselect_q];
            12'h7A4: rdata = 32'h0000_0004;         // tinfo: type 2 only
            12'h7B0: rdata = dcsr;
            12'h7B1: rdata = dpc_q;
            12'h7B2: rdata = dscratch_q;
            12'hB00: rdata = mcycle_q[31:0];
            12'hB80: rdata = mcycle_q[63:32];
            12'hB02: rdata = minstret_q[31:0];
            12'hB82: rdata = minstret_q[63:32];
            12'hC00: rdata = mcycle_q[31:0];
            12'hC80: rdata = mcycle_q[63:32];
            12'hC01: rdata = mtime[31:0];
            12'hC81: rdata = mtime[63:32];
            12'hC02: rdata = minstret_q[31:0];
            12'hC82: rdata = minstret_q[63:32];
            default: begin
                // mhpmcounter3..31(h), mhpmevent3..31, hpmcounter3..31(h); 3..6 implemented
                if (idx5 >= 5'd3 && idx5 <= 5'd6) begin
                    if (acc_addr[11:5] == 7'b1011_000 || acc_addr[11:5] == 7'b1100_000)
                        rdata = hpm_q[idx5[2:0] - 3'd3][31:0];
                    else if (acc_addr[11:5] == 7'b1011_100 || acc_addr[11:5] == 7'b1100_100)
                        rdata = hpm_q[idx5[2:0] - 3'd3][63:32];
                    else if (acc_addr[11:5] == 7'b0011_001)
                        rdata = {29'd0, hpmev_q[idx5[2:0] - 3'd3]};
                end
            end
        endcase
    end

    assign acc_rdata   = rdata;
    assign acc_illegal = csr_ill(acc_addr, acc_wen);
    assign chk_illegal = csr_ill(chk_addr, chk_wen);

    // ------------------------------------------------------------------ write
    logic        wr;
    logic [31:0] wval;

    assign wr = acc_valid && acc_wen && !acc_illegal;
    always_comb begin
        unique case (acc_op)
            2'b10:   wval = rdata | acc_wdata;
            2'b11:   wval = rdata & ~acc_wdata;
            default: wval = acc_wdata;
        endcase
    end

    function automatic logic [1:0] legal_priv(input logic [1:0] p);
        legal_priv = (USER_MODE && p == PrivU) ? PrivU : PrivM;
    endfunction

    // PMP entry lock: locked entry, or (for the address) the next entry locked and TOR.
    logic [7:0] pmp_cfg_locked, pmp_addr_locked;
    always_comb begin
        for (int i = 0; i < 8; i++) begin
            pmp_cfg_locked[i]  = pmpcfg_q[i][7] && !rlb_q;
            pmp_addr_locked[i] = pmp_cfg_locked[i];
            if (i < 7) begin
                if (pmpcfg_q[(i < 7) ? i + 1 : 7][7] && !rlb_q && pmpcfg_q[(i < 7) ? i + 1
                    : 7][4:3] == 2'b01)
                    pmp_addr_locked[i] = 1'b1;
            end
        end
    end

    function automatic logic [7:0] pmp_legal(input logic lock, input logic [4:0] v);
        logic [7:0] c;
        c = {lock, 2'b00, v};
        if (!mml_q && !c[0] && c[1]) c[1] = 1'b0;      // R = 0, W = 1 is reserved without MML
        pmp_legal = c;
    endfunction

    logic [7:0] hpm_inc;
    always_comb begin
        for (int i = 0; i < 4; i++)
            hpm_inc[i] = (hpmev_q[i] != 3'd0) && hpm_event[hpmev_q[i] == 3'd0 ? 3'd1 : hpmev_q[i]]
                && !mcountinhibit_q[i + 3];
        hpm_inc[7:4] = 4'd0;
    end

    always_ff @(posedge clk) begin
        if (rst) begin
            mie_q <= 1'b0; mpie_q <= 1'b0; mprv_q <= 1'b0; tw_q <= 1'b0;
            mpp_q <= PrivM; priv_q <= PrivM; debug_q <= 1'b0;
            msie_q <= 1'b0; mtie_q <= 1'b0; meie_q <= 1'b0;
            mtvec_q <= 32'd0; mscratch_q <= 32'd0; mepc_q <= 32'd0; mcause_q <= 32'd0; mtval_q <=
                32'd0;
            mcounteren_q <= 32'd0; mcountinhibit_q <= 7'd0;
            mcycle_q <= 64'd0; minstret_q <= 64'd0;
            for (int i = 0; i < 4; i++) begin hpm_q[i] <= 64'd0; hpmev_q[i] <= 3'd0; end
            pmpcfg_q <= '0; pmpaddr_q <= '0;
            mml_q <= 1'b0; mmwp_q <= 1'b0; rlb_q <= 1'b0;
            tselect_q <= 1'b0;
            t_dmode_q <= 2'd0; t_action_q <= 2'd0; t_m_q <= 2'd0; t_u_q <= 2'd0;
            t_x_q <= 2'd0; t_s_q <= 2'd0; t_l_q <= 2'd0;
            tdata2_q <= '0;
            d_ebreakm_q <= 1'b0; d_ebreaku_q <= 1'b0; d_step_q <= 1'b0; d_cause_q <= 3'd0; d_prv_q
                <= PrivM;
            dpc_q <= 32'd0; dscratch_q <= 32'd0;
        end else begin
            // ---- counters (a CSR write below overrides the increment)
            if (!mcountinhibit_q[0]) mcycle_q <= mcycle_q + 64'd1;
            if (retire && !mcountinhibit_q[2]) minstret_q <= minstret_q + 64'd1;
            for (int i = 0; i < 4; i++) if (hpm_inc[i]) hpm_q[i] <= hpm_q[i] + 64'd1;

            // ---- CSR writes
            if (wr) begin
                casez (acc_addr)
                    12'h300: begin
                        mie_q  <= wval[3];
                        mpie_q <= wval[7];
                        mpp_q  <= legal_priv(wval[12:11]);
                        if (USER_MODE) begin
                            mprv_q <= wval[17];
                            tw_q   <= wval[21];
                        end
                    end
                    12'h304: begin msie_q <= wval[3]; mtie_q <= wval[7]; meie_q <= wval[11]; end
                    12'h305: mtvec_q <= {wval[31:2], 1'b0, wval[0]};
                    12'h306: mcounteren_q <= wval;
                    12'h320: mcountinhibit_q <= {wval[6:2], 1'b0, wval[0]};
                    12'h340: mscratch_q <= wval;
                    12'h341: mepc_q <= {wval[31:1], 1'b0};
                    12'h342: mcause_q <= wval;
                    12'h343: mtval_q <= wval;
                    12'h3A0: for (int i = 0; i < 4; i++)
                                 if (!pmp_cfg_locked[i]) pmpcfg_q[i] <= pmp_legal(wval[8*i+7],
                                     wval[8*i +: 5]);
                    12'h3A1: for (int i = 0; i < 4; i++)
                                 if (!pmp_cfg_locked[i + 4]) pmpcfg_q[i
                                     + 4] <= pmp_legal(wval[8*i+7], wval[8*i +: 5]);
                    12'h3B?: if (!acc_addr[3]
                        && !pmp_addr_locked[acc_addr[2:0]]) pmpaddr_q[acc_addr[2:0]] <= wval;
                    12'h747: begin
                        // MML and MMWP are sticky; RLB cannot be set once any entry is locked
                        if (wval[0]) mml_q  <= 1'b1;
                        if (wval[1]) mmwp_q <= 1'b1;
                        if (!wval[2]) rlb_q <= 1'b0;
                        else if (rlb_q || !(|{pmpcfg_q[7][7], pmpcfg_q[6][7], pmpcfg_q[5][7],
                            pmpcfg_q[4][7],
                                              pmpcfg_q[3][7], pmpcfg_q[2][7], pmpcfg_q[1][7],
                                                  pmpcfg_q[0][7]}))
                            rlb_q <= 1'b1;
                    end
                    12'h7A0: tselect_q <= wval[0] && (wval[31:1] == 31'd0);
                    12'h7A1: if (debug_q || !t_dmode_q[tselect_q]) begin
                        t_dmode_q[tselect_q]  <= debug_q && wval[27];
                        t_action_q[tselect_q] <= debug_q && wval[27] && (wval[15:12] == 4'd1);
                        t_m_q[tselect_q]      <= wval[6];
                        t_u_q[tselect_q]      <= USER_MODE && wval[3];
                        t_x_q[tselect_q]      <= wval[2];
                        t_s_q[tselect_q]      <= wval[1];
                        t_l_q[tselect_q]      <= wval[0];
                    end
                    12'h7A2: if (debug_q || !t_dmode_q[tselect_q]) tdata2_q[tselect_q] <= wval;
                    12'h7B0: begin
                        d_ebreakm_q <= wval[15];
                        d_ebreaku_q <= USER_MODE && wval[12];
                        d_step_q    <= wval[2];
                        d_prv_q     <= legal_priv(wval[1:0]);
                    end
                    12'h7B1: dpc_q <= {wval[31:1], 1'b0};
                    12'h7B2: dscratch_q <= wval;
                    12'hB00: mcycle_q[31:0]    <= wval;
                    12'hB80: mcycle_q[63:32]   <= wval;
                    12'hB02: minstret_q[31:0]  <= wval;
                    12'hB82: minstret_q[63:32] <= wval;
                    default: begin
                        if (idx5 >= 5'd3 && idx5 <= 5'd6) begin
                            if (acc_addr[11:5] == 7'b1011_000) hpm_q[idx5[2:0]
                                - 3'd3][31:0]  <= wval;
                            if (acc_addr[11:5] == 7'b1011_100) hpm_q[idx5[2:0]
                                - 3'd3][63:32] <= wval;
                            if (acc_addr[11:5] == 7'b0011_001) hpmev_q[idx5[2:0]
                                - 3'd3]      <= wval[2:0];
                        end
                    end
                endcase
            end

            // ---- trap entry / return (never in the same cycle as a CSR write)
            if (trap_valid) begin
                mepc_q   <= {trap_pc[31:1], 1'b0};
                mcause_q <= {trap_irq, 26'd0, trap_cause};
                mtval_q  <= trap_tval;
                mpie_q   <= mie_q;
                mie_q    <= 1'b0;
                mpp_q    <= priv_q;
                priv_q   <= PrivM;
            end else if (mret) begin
                mie_q  <= mpie_q;
                mpie_q <= 1'b1;
                priv_q <= mpp_q;
                mpp_q  <= USER_MODE ? PrivU : PrivM;
                if (mpp_q != PrivM) mprv_q <= 1'b0;
            end

            // ---- debug entry / leave
            if (dbg_enter) begin
                if (!debug_q) begin
                    dpc_q     <= {dbg_pc[31:1], 1'b0};
                    d_cause_q <= dbg_cause;
                    d_prv_q   <= priv_q;
                end
                debug_q <= 1'b1;
            end else if (dbg_leave) begin
                debug_q <= 1'b0;
                priv_q  <= d_prv_q;
                if (d_prv_q != PrivM) mprv_q <= 1'b0;
            end
        end
    end

    // ------------------------------------------------------------------ outputs
    logic [31:0] pend;
    assign pend      = mip & mie;
    assign irq_wake  = |pend;
    assign irq_req   = irq_wake && !debug_q && ((priv_q != PrivM) || mie_q);
    assign irq_cause = pend[11] ? 5'd11 : (pend[3] ? 5'd3 : 5'd7);

    assign priv         = priv_q;
    assign debug_mode   = debug_q;
    assign mstatus_mie  = mie_q;
    assign mstatus_tw   = tw_q;
    assign mprv_m       = (mprv_q && !debug_q) ? (mpp_q == PrivM) : (cur_priv == PrivM);
    assign trap_vec     = (mtvec_q[0] && trap_irq) ? ({mtvec_q[31:2], 2'b00} + {25'd0, trap_cause,
        2'b00})
                                                   : {mtvec_q[31:2], 2'b00};
    assign mepc         = mepc_q;
    assign dpc          = dpc_q;
    assign dcsr_step    = d_step_q;
    assign dcsr_ebreakm = d_ebreakm_q;
    assign dcsr_ebreaku = d_ebreaku_q;
    assign pmp_cfg      = pmpcfg_q;
    assign pmp_addr     = pmpaddr_q;
    assign mseccfg_mml  = mml_q;
    assign mseccfg_mmwp = mmwp_q;
    assign tdata1       = {tdata1_val(1'b1), tdata1_val(1'b0)};
    assign tdata2       = tdata2_q;

    // unused parameter in this module (decoder / ALU use it)
    logic unused_ok;
    assign unused_ok = ^{ZBA_ZBB, trap_pc[0], dbg_pc[0]};
endmodule

`default_nettype wire
