// osr2_ibex — opensky_riscv2 core wrapper: pool Ibex v2.1.0 ibex_core + ibex_register_file_ff,
// structured as upstream ibex_top (ibex_top itself is not readable by yosys-slang, see
// ip_pool/recipes/ibex/cbflow_qual_ibex.sv): core-busy flop + core clock gate (prim_clock_gating
// -> sky130 ICG, osr2_prim_bind), ibex_core, flip-flop register file. No ICache, no SecureIbex,
// no lockstep. Instruction / data ports are OBI-compatible (req / gnt / rvalid / err) and leave
// as the osr2_pkg OBI structs (name mapping only).
// Parameters: spec ips[u_core] (PMP 8 regions, 4 x 64-bit HPM counters, RV32MFast, 2 triggers,
// DM halt / exception 0x800 / 0x808; P1: BranchTargetALU = 1, uarch section 13 change B).
`default_nettype none

module osr2_ibex
    import osr2_pkg::*;
(
    input  wire              clk_i,
    input  wire              rst_ni,          // core reset (system reset | loader hold)
    input  wire              test_en_i,
    // instruction / data OBI managers
    output osr2_obi_req_t    instr_req_o,
    input  osr2_obi_rsp_t    instr_rsp_i,
    output osr2_obi_req_t    data_req_o,
    input  osr2_obi_rsp_t    data_rsp_i,
    // interrupts / debug
    input  wire              irq_software_i,
    input  wire              irq_timer_i,
    input  wire              irq_external_i,
    input  wire              irq_nm_i,
    input  wire              debug_req_i,
    // status
    output logic             core_sleep_o,    // core clock gated (WFI)
    output logic             alert_minor_o,
    output logic             alert_major_o
);
    import ibex_pkg::*;

    logic        clk, clock_en, irq_pending;
    ibex_mubi_t  core_busy_d;
    logic        core_busy_q;                 // core_busy_d[0] (IbexMuBiOn = 4'b0101)
    logic        dummy_instr_id, dummy_instr_wb, rf_we_wb, rf_err;
    logic [4:0]  rf_raddr_a, rf_raddr_b, rf_waddr_wb;
    logic [31:0] rf_wdata_wb, rf_rdata_a, rf_rdata_b;
    logic        alert_major_internal, alert_major_bus;

    // ── core clock gate (as ibex_top): runs while busy, or on debug / interrupts ──
    always_ff @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) core_busy_q <= IbexMuBiOff[0];
        else         core_busy_q <= core_busy_d[0];
    end
    assign clock_en     = core_busy_q | debug_req_i | irq_pending | irq_nm_i;
    assign core_sleep_o = ~clock_en;

    prim_clock_gating u_core_clock_gate (
        .clk_i(clk_i), .en_i(clock_en), .test_en_i(test_en_i), .clk_o(clk)
    );

    // ── ICache ports: no ICache (tie-offs) ──
    logic [IC_NUM_WAYS-1:0]  ic_tag_req, ic_data_req;
    logic                    ic_tag_write, ic_data_write, ic_scr_key_req;
    logic [IC_INDEX_W-1:0]   ic_tag_addr, ic_data_addr;
    logic [IC_TAG_SIZE-1:0]  ic_tag_wdata;
    logic [IC_TAG_SIZE-1:0]  ic_tag_rdata  [IC_NUM_WAYS];
    logic [IC_LINE_SIZE-1:0] ic_data_wdata;
    logic [IC_LINE_SIZE-1:0] ic_data_rdata [IC_NUM_WAYS];
    for (genvar w = 0; w < IC_NUM_WAYS; w++) begin : g_ic_tie
        assign ic_tag_rdata[w]  = '0;
        assign ic_data_rdata[w] = '0;
    end

    logic        instr_req, data_req, data_we;
    logic [31:0] instr_addr, data_addr, data_wdata;
    logic [3:0]  data_be;
    crash_dump_t crash_dump;
    logic        double_fault_seen;

    ibex_core #(
        .PMPEnable        (1'b1),
        .PMPGranularity   (0),
        .PMPNumRegions    (8),
        .MHPMCounterNum   (4),
        .MHPMCounterWidth (64),
        .RV32E            (1'b0),
        .RV32M            (RV32MFast),
        .RV32B            (RV32BNone),
        .BranchTargetALU  (1'b1),        // P1 change B (uarch 13): branch target off the main ALU
        .WritebackStage   (1'b0),
        .ICache           (1'b0),
        .ICacheECC        (1'b0),
        .BranchPredictor  (1'b0),
        .DbgTriggerEn     (1'b1),
        .DbgHwBreakNum    (2),
        .ResetAll         (1'b0),
        .SecureIbex       (1'b0),
        .DummyInstructions(1'b0),
        .RegFileECC       (1'b0),
        .RegFileDataWidth (32),
        .MemECC           (1'b0),
        .MemDataWidth     (32),
        .DmHaltAddr       (32'h0000_0800),
        .DmExceptionAddr  (32'h0000_0808)
    // instance name as in ibex_top: ibex_controller (ifndef SYNTHESIS) refers to u_ibex_core
    ) u_ibex_core (
        .clk_i              (clk),
        .rst_ni             (rst_ni),
        .hart_id_i          (32'd0),
        .boot_addr_i        (BootAddr),
        .instr_req_o        (instr_req),
        .instr_gnt_i        (instr_rsp_i.gnt),
        .instr_rvalid_i     (instr_rsp_i.rvalid),
        .instr_addr_o       (instr_addr),
        .instr_rdata_i      (instr_rsp_i.r.rdata),
        .instr_err_i        (instr_rsp_i.r.err),
        .data_req_o         (data_req),
        .data_gnt_i         (data_rsp_i.gnt),
        .data_rvalid_i      (data_rsp_i.rvalid),
        .data_we_o          (data_we),
        .data_be_o          (data_be),
        .data_addr_o        (data_addr),
        .data_wdata_o       (data_wdata),
        .data_rdata_i       (data_rsp_i.r.rdata),
        .data_err_i         (data_rsp_i.r.err),
        .dummy_instr_id_o   (dummy_instr_id),
        .dummy_instr_wb_o   (dummy_instr_wb),
        .rf_raddr_a_o       (rf_raddr_a),
        .rf_raddr_b_o       (rf_raddr_b),
        .rf_waddr_wb_o      (rf_waddr_wb),
        .rf_we_wb_o         (rf_we_wb),
        .rf_wdata_wb_ecc_o  (rf_wdata_wb),
        .rf_rdata_a_ecc_i   (rf_rdata_a),
        .rf_rdata_b_ecc_i   (rf_rdata_b),
        .ic_tag_req_o       (ic_tag_req),
        .ic_tag_write_o     (ic_tag_write),
        .ic_tag_addr_o      (ic_tag_addr),
        .ic_tag_wdata_o     (ic_tag_wdata),
        .ic_tag_rdata_i     (ic_tag_rdata),
        .ic_data_req_o      (ic_data_req),
        .ic_data_write_o    (ic_data_write),
        .ic_data_addr_o     (ic_data_addr),
        .ic_data_wdata_o    (ic_data_wdata),
        .ic_data_rdata_i    (ic_data_rdata),
        .ic_scr_key_valid_i (1'b1),
        .ic_scr_key_req_o   (ic_scr_key_req),
        .irq_software_i     (irq_software_i),
        .irq_timer_i        (irq_timer_i),
        .irq_external_i     (irq_external_i),
        .irq_fast_i         (15'd0),           // no fast interrupts (uarch section 6)
        .irq_nm_i           (irq_nm_i),
        .irq_pending_o      (irq_pending),
        .debug_req_i        (debug_req_i),
        .crash_dump_o       (crash_dump),
        .double_fault_seen_o(double_fault_seen),
        .fetch_enable_i     (IbexMuBiOn),      // the core is held through its reset instead
        .alert_minor_o      (alert_minor_o),
        .alert_major_internal_o(alert_major_internal),
        .alert_major_bus_o  (alert_major_bus),
        .core_busy_o        (core_busy_d)
    );

    ibex_register_file_ff #(
        .RV32E            (1'b0),
        .DataWidth        (32),
        .DummyInstructions(1'b0),
        .WrenCheck        (1'b0),
        .RdataMuxCheck    (1'b0),
        .WordZeroVal      (32'h0)
    ) u_rf (
        .clk_i            (clk),
        .rst_ni           (rst_ni),
        .test_en_i        (test_en_i),
        .dummy_instr_id_i (dummy_instr_id),
        .dummy_instr_wb_i (dummy_instr_wb),
        .raddr_a_i        (rf_raddr_a),
        .rdata_a_o        (rf_rdata_a),
        .raddr_b_i        (rf_raddr_b),
        .rdata_b_o        (rf_rdata_b),
        .waddr_a_i        (rf_waddr_wb),
        .wdata_a_i        (rf_wdata_wb),
        .we_a_i           (rf_we_wb),
        .err_o            (rf_err)
    );

    assign alert_major_o = alert_major_internal | alert_major_bus | rf_err;

    // ── OBI name mapping (no logic) ──
    always_comb begin
        instr_req_o              = '0;
        instr_req_o.req          = instr_req;
        instr_req_o.a.addr       = instr_addr;
        instr_req_o.a.we         = 1'b0;
        instr_req_o.a.be         = 4'hF;
        data_req_o               = '0;
        data_req_o.req           = data_req;
        data_req_o.a.addr        = data_addr;
        data_req_o.a.we          = data_we;
        data_req_o.a.be          = data_be;
        data_req_o.a.wdata       = data_wdata;
    end

    // ICache / crash-dump outputs not used (no ICache, no crash-dump capture in P0)
    logic unused_ibex;
    assign unused_ibex = ^{ic_tag_req, ic_tag_write, ic_tag_addr, ic_tag_wdata, ic_data_req,
                           ic_data_write, ic_data_addr, ic_data_wdata, ic_scr_key_req,
                           crash_dump, double_fault_seen, core_busy_d[3:1], instr_rsp_i.r.rid,
                           instr_rsp_i.r.r_optional, data_rsp_i.r.rid, data_rsp_i.r.r_optional};
endmodule

`default_nettype wire
