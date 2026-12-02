// SR-E1 debug module (RISC-V External Debug 0.13.2), clk domain, one hart.
//   dmcontrol / dmstatus / hartinfo, abstract "access register" (GPR + CSR,
//   32-bit) with postexec, 2-word program buffer + implicit ebreak, system bus
//   access (32-bit), reset-halt request, ndmreset.
// The program buffer is read by the halted core through an AHB-Lite slave at
// the debug-module address (word 0, 1 = progbuf, every other word = ebreak).
`default_nettype none

module sr_dm (
    input  wire logic        clk,
    input  wire logic        rst,           // pin reset only (not ndmreset)

    // DMI
    input  wire logic        dmi_req,
    input  wire logic [6:0]  dmi_addr,
    input  wire logic [31:0] dmi_wdata,
    input  wire logic        dmi_write,
    output logic             dmi_rsp,
    output logic [31:0]      dmi_rdata,

    // core
    input  wire logic        core_in_reset, // the core is in reset this cycle
    output logic             ndmreset,
    output logic             dbg_haltreq,
    output logic             dbg_resumereq,
    output logic             dbg_reset_halt,
    input  wire logic        dbg_halted,
    output logic             dbg_reg_req,
    output logic             dbg_reg_we,
    output logic [15:0]      dbg_reg_addr,
    output logic [31:0]      dbg_reg_wdata,
    input  wire logic        dbg_reg_ack,
    input  wire logic [31:0] dbg_reg_rdata,
    input  wire logic        dbg_reg_err,
    output logic             dbg_exec_req,
    input  wire logic        dbg_exec_done,
    input  wire logic        dbg_exec_err,

    // system bus access
    output logic             sb_req,
    output logic [31:0]      sb_addr,
    output logic             sb_we,
    output logic [3:0]       sb_be,
    output logic [31:0]      sb_wdata,
    input  wire logic        sb_gnt,
    input  wire logic        sb_rvalid,
    input  wire logic [31:0] sb_rdata,
    input  wire logic        sb_err,

    // program buffer: AHB-Lite slave
    input  wire logic        hsel,
    input  wire logic        hready,
    input  wire logic [31:0] haddr,
    input  wire logic [1:0]  htrans,
    output logic [31:0]      hrdata,
    output logic             hreadyout,
    output logic             hresp
);
    localparam logic [31:0] EBREAK = 32'h0010_0073;

    // ---------------------------------------------------------------- registers
    logic        dmactive_q, ndmreset_q, haltreq_q, resethaltreq_q;
    logic        havereset_q, resumeack_q, resume_pend_q;
    logic [31:0] data0_q, progbuf0_q, progbuf1_q;
    logic [2:0]  cmderr_q;
    logic        sbbusyerror_q, sbreadonaddr_q, sbautoincr_q, sbreadondata_q;
    logic [2:0]  sbaccess_q, sberror_q;
    logic [31:0] sbaddress_q, sbdata_q;

    // abstract command sequencer
    typedef enum logic [2:0] {C_IDLE, C_REG, C_REGWAIT, C_EXEC, C_EXECWAIT} cstate_e;
    cstate_e     cstate_q;
    logic [31:0] cmd_q;
    logic        abs_busy;

    // system bus access sequencer
    typedef enum logic [1:0] {SB_IDLE, SB_REQ, SB_WAIT} sbstate_e;
    sbstate_e    sbstate_q;
    logic        sb_we_q;
    logic        sb_busy;

    assign abs_busy = (cstate_q != C_IDLE);
    assign sb_busy  = (sbstate_q != SB_IDLE);

    logic wr, rd;
    assign wr = dmi_req && dmi_write;
    assign rd = dmi_req && !dmi_write;

    logic [2:0]  cmd_err_new;
    logic        sb_start_rd, sb_start_wr;

    // command legality (cmdtype 0 = access register, 32-bit, no post-increment)
    always_comb begin
        cmd_err_new = 3'd0;
        if (dmi_wdata[31:24] != 8'd0)                               cmd_err_new = 3'd2;
        else if (dmi_wdata[17] && dmi_wdata[22:20] != 3'd2)         cmd_err_new = 3'd2;
        else if (dmi_wdata[19])                                     cmd_err_new = 3'd2;
        else if (!dbg_halted)                                       cmd_err_new = 3'd4;
    end

    assign sb_start_rd = !sb_busy && (sberror_q == 3'd0) && !sbbusyerror_q
                       && ((wr && dmi_addr == 7'h39 && sbreadonaddr_q) || (rd && dmi_addr == 7'h3C
                           && sbreadondata_q));
    assign sb_start_wr = !sb_busy && (sberror_q == 3'd0) && !sbbusyerror_q && wr
        && (dmi_addr == 7'h3C);

    always_ff @(posedge clk) begin
        if (rst) begin
            dmactive_q <= 1'b0; ndmreset_q <= 1'b0; haltreq_q <= 1'b0; resethaltreq_q <= 1'b0;
            havereset_q <= 1'b1; resumeack_q <= 1'b0; resume_pend_q <= 1'b0;
            data0_q <= 32'd0; progbuf0_q <= EBREAK; progbuf1_q <= EBREAK;
            cmderr_q <= 3'd0; cmd_q <= 32'd0; cstate_q <= C_IDLE;
            sbbusyerror_q <= 1'b0; sbreadonaddr_q <= 1'b0; sbautoincr_q <= 1'b0; sbreadondata_q <=
                1'b0;
            sbaccess_q <= 3'd2; sberror_q <= 3'd0; sbaddress_q <= 32'd0; sbdata_q <= 32'd0;
            sbstate_q <= SB_IDLE; sb_we_q <= 1'b0;
            dbg_resumereq <= 1'b0; dbg_reg_req <= 1'b0; dbg_exec_req <= 1'b0;
            dmi_rsp <= 1'b0; dmi_rdata <= 32'd0;
        end else begin
            dbg_resumereq <= 1'b0;
            dbg_reg_req   <= 1'b0;
            dbg_exec_req  <= 1'b0;
            dmi_rsp       <= dmi_req;

            if (core_in_reset) havereset_q <= 1'b1;
            // resume acknowledged once the hart has left the halted state after a resume request
            if (resume_pend_q && !dbg_halted) begin
                resumeack_q   <= 1'b1;
                resume_pend_q <= 1'b0;
            end

            // ------------------------------------------------ DMI writes
            if (wr) begin
                unique case (dmi_addr)
                    7'h10: begin   // dmcontrol
                        dmactive_q <= dmi_wdata[0];
                        ndmreset_q <= dmi_wdata[1];
                        haltreq_q  <= dmi_wdata[31];
                        if (dmi_wdata[3])      resethaltreq_q <= 1'b1;
                        else if (dmi_wdata[2]) resethaltreq_q <= 1'b0;
                        if (dmi_wdata[28]) havereset_q <= 1'b0;
                        if (dmi_wdata[30] && !dmi_wdata[31] && dbg_halted) begin
                            dbg_resumereq <= 1'b1;
                            resumeack_q   <= 1'b0;
                            resume_pend_q <= 1'b1;
                        end
                    end
                    7'h04: if (abs_busy) begin if (cmderr_q == 3'd0) cmderr_q <= 3'd1; end else
                        data0_q <= dmi_wdata;
                    7'h20: if (abs_busy) begin if (cmderr_q == 3'd0) cmderr_q <= 3'd1; end else
                        progbuf0_q <= dmi_wdata;
                    7'h21: if (abs_busy) begin if (cmderr_q == 3'd0) cmderr_q <= 3'd1; end else
                        progbuf1_q <= dmi_wdata;
                    7'h16: if (!abs_busy) cmderr_q <= cmderr_q & ~dmi_wdata[10:8];   // W1C
                    7'h17: begin   // command
                        if (abs_busy) begin
                            if (cmderr_q == 3'd0) cmderr_q <= 3'd1;
                        end else if (cmderr_q == 3'd0) begin
                            if (cmd_err_new != 3'd0) cmderr_q <= cmd_err_new;
                            else begin
                                cmd_q    <= dmi_wdata;
                                cstate_q <= dmi_wdata[17] ? C_REG : (dmi_wdata[18] ? C_EXEC
                                    : C_IDLE);
                            end
                        end
                    end
                    7'h38: begin   // sbcs
                        if (dmi_wdata[22]) sbbusyerror_q <= 1'b0;
                        sbreadonaddr_q <= dmi_wdata[20];
                        sbaccess_q     <= dmi_wdata[19:17];
                        sbautoincr_q   <= dmi_wdata[16];
                        sbreadondata_q <= dmi_wdata[15];
                        sberror_q      <= sberror_q & ~dmi_wdata[14:12];
                    end
                    7'h39: if (sb_busy) sbbusyerror_q <= 1'b1; else sbaddress_q <= dmi_wdata;
                    7'h3C: if (sb_busy) sbbusyerror_q <= 1'b1; else sbdata_q <= dmi_wdata;
                    default: ;
                endcase
            end
            if (rd && dmi_addr == 7'h3C && sb_busy) sbbusyerror_q <= 1'b1;

            // ------------------------------------------------ DMI read data (registered with the
            // response)
            unique case (dmi_addr)
                7'h04:   dmi_rdata <= data0_q;
                7'h10:   dmi_rdata <= {haltreq_q, 27'd0, 2'b00, ndmreset_q, dmactive_q};
                7'h11:   dmi_rdata <= {9'd0, 1'b1, 2'b00, {2{havereset_q}}, {2{resumeack_q}}, 2'b00,
                    2'b00,
                                       {2{!dbg_halted}}, {2{dbg_halted}}, 1'b1, 1'b0, 1'b1, 1'b0,
                                           4'd2};
                7'h12:   dmi_rdata <= 32'h0010_0000;                       // hartinfo: 1 dscratch
                7'h16:   dmi_rdata <= {3'd0, 5'd2, 11'd0, abs_busy, 1'b0, cmderr_q, 4'd0, 4'd1};
                7'h20:   dmi_rdata <= progbuf0_q;
                7'h21:   dmi_rdata <= progbuf1_q;
                7'h38:   dmi_rdata <= {3'd1, 6'd0, sbbusyerror_q, sb_busy, sbreadonaddr_q,
                    sbaccess_q, sbautoincr_q,
                                       sbreadondata_q, sberror_q, 7'd32, 5'b00100};
                7'h39:   dmi_rdata <= sbaddress_q;
                7'h3C:   dmi_rdata <= sbdata_q;
                7'h40:   dmi_rdata <= {31'd0, dbg_halted};                 // haltsum0
                default: dmi_rdata <= 32'd0;
            endcase

            // ------------------------------------------------ abstract command
            unique case (cstate_q)
                C_REG: begin
                    dbg_reg_req <= 1'b1;
                    cstate_q    <= C_REGWAIT;
                end
                C_REGWAIT: if (dbg_reg_ack) begin
                    if (dbg_reg_err) begin
                        cmderr_q <= 3'd2;
                        cstate_q <= C_IDLE;
                    end else begin
                        if (!cmd_q[16]) data0_q <= dbg_reg_rdata;
                        cstate_q <= cmd_q[18] ? C_EXEC : C_IDLE;
                    end
                end
                C_EXEC: begin
                    dbg_exec_req <= 1'b1;
                    cstate_q     <= C_EXECWAIT;
                end
                C_EXECWAIT: if (dbg_exec_done) begin
                    if (dbg_exec_err) cmderr_q <= 3'd3;
                    cstate_q <= C_IDLE;
                end
                default: ;
            endcase

            // ------------------------------------------------ system bus access
            unique case (sbstate_q)
                SB_IDLE: if (sb_start_rd || sb_start_wr) begin
                    if (sbaccess_q != 3'd2) begin
                        sberror_q <= 3'd4;
                    end else if (((wr && dmi_addr == 7'h39) ? dmi_wdata[1:0]
                        : sbaddress_q[1:0]) != 2'b00) begin
                        sberror_q <= 3'd3;
                    end else begin
                        sb_we_q   <= sb_start_wr;
                        sbstate_q <= SB_REQ;
                    end
                end
                SB_REQ: if (sb_gnt) sbstate_q <= SB_WAIT;
                SB_WAIT: if (sb_rvalid) begin
                    if (sb_err)        sberror_q <= 3'd2;
                    else if (!sb_we_q) sbdata_q  <= sb_rdata;
                    if (!sb_err && sbautoincr_q) sbaddress_q <= sbaddress_q + 32'd4;
                    sbstate_q <= SB_IDLE;
                end
                default: sbstate_q <= SB_IDLE;
            endcase

            // dmactive = 0 holds the module in its reset state
            if (!dmactive_q && !(wr && dmi_addr == 7'h10)) begin
                haltreq_q <= 1'b0; ndmreset_q <= 1'b0; resethaltreq_q <= 1'b0;
                cmderr_q <= 3'd0; cstate_q <= C_IDLE; sbstate_q <= SB_IDLE;
                sberror_q <= 3'd0; sbbusyerror_q <= 1'b0;
            end
        end
    end

    assign ndmreset       = ndmreset_q && dmactive_q;
    assign dbg_haltreq    = haltreq_q && dmactive_q;
    assign dbg_reset_halt = resethaltreq_q && dmactive_q;
    assign dbg_reg_we     = cmd_q[16];
    assign dbg_reg_addr   = cmd_q[15:0];
    assign dbg_reg_wdata  = data0_q;

    assign sb_req   = (sbstate_q == SB_REQ);
    assign sb_addr  = sbaddress_q;
    assign sb_we    = sb_we_q;
    assign sb_be    = 4'b1111;
    assign sb_wdata = sbdata_q;

    // ---------------------------------------------------------------- program buffer (AHB)
    logic [9:0] pb_addr_q;
    always_ff @(posedge clk) begin
        if (rst) pb_addr_q <= 10'd0;
        else if (hsel && hready && htrans[1]) pb_addr_q <= haddr[11:2];
    end
    always_comb begin
        unique case (pb_addr_q)
            10'd0:   hrdata = progbuf0_q;
            10'd1:   hrdata = progbuf1_q;
            default: hrdata = EBREAK;
        endcase
    end
    assign hreadyout = 1'b1;
    assign hresp     = 1'b0;

    // program buffer decodes word addresses in its 4 KB page; command fields checked on write, not
    // used after
    logic unused_dm;
    assign unused_dm = ^{haddr[31:12], haddr[1:0], htrans[0], cmd_q[31:19], cmd_q[17]};
endmodule

`default_nettype wire
