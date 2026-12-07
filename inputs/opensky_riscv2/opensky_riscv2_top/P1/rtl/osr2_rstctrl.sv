// osr2_rstctrl — opensky_riscv2 reset controller (uarch.md section 5). All resets are active low,
// asserted asynchronously by the power-on reset and released synchronously to their clock:
//   por_rst_n  = simple_por porb_l (u_por, hard IP) synchronised to clk_core (common_cells rstgen)
//   dm_rst_n   = por | reset pin                         -> debug module, DTM, Wishbone loader,
//                                                           sysctrl (survives wdt / ndm resets)
//   sys_rst_n  = por | reset pin | watchdog bite | ndmreset -> crossbar, peripherals, bridges
//   core_rst_n = sys reset | sr_wbs core hold             -> Ibex
//   aon_rst_n  = sys reset (por | pin | bite | ndmreset) synchronised to clk_aon -> aon_timer
//                always-on part (main-session decision): the bite request is sticky in the aon
//                domain and is cleared by the bite's own system reset, so the watchdog works
//                repeatedly. A bite gives a fixed WdtRstCycles clk_core reset pulse (rising edge
//                of the synchronised request).
// The reset pin is synchronous active high (spec); the watchdog bite request comes from the
// clk_aon domain and is synchronised (2 flops). Reset-cause pulses (one clk each, to sysctrl,
// which is reset by dm_rst): por / ext are pending from the reset until the first cycle sysctrl
// is out of reset; wdt / ndm pulse on the rising edge of their request.
// ndmreset_ack pulses when the system reset is released (dm_top havereset). wdt_seen is sticky
// until the next por / pin reset (sr_wbs STATUS.wdt).
// Each reset has an asynchronous active-low net (dm_rst_n, sys_rst_n: asynchronous reset of the
// pool IPs and glue flops) and a separate synchronous active-high copy from its own flop (same
// equation; dm_rst, sys_rst) for the synchronous-reset blocks (sr_*, sysctrl) and for logic that
// samples the reset as data, so no net is used both ways.
// The POR supply pins are connected to supply nets named after their UPF domains (PD_ANA 3.3 V
// VDDA / VSSA, PD_SRE2 1.8 V VPWR / VGND); the PDN connects the real supplies.
`default_nettype none

module osr2_rstctrl (
    input  wire   clk_i,            // clk_core
    input  wire   clk_aon_i,
    input  wire   reset_i,          // reset pin (synchronous, active high)
    input  wire   wdt_rst_req_i,    // aon_timer bite (clk_aon domain)
    input  wire   ndmreset_i,       // dm_top ndmreset (clk_core)
    input  wire   core_hold_i,      // sr_wbs CTRL.hold (clk_core)
    output logic  por_n_o,          // raw power-on reset (asynchronous, to the clock glue)
    output logic  por_rst_n_o,
    output logic  dm_rst_n_o,       // asynchronous use
    output logic  dm_rst_o,         // synchronous use (active high)
    output logic  sys_rst_n_o,      // asynchronous use
    output logic  sys_rst_o,        // synchronous use (active high)
    output logic  core_rst_n_o,
    output logic  aon_rst_n_o,
    output logic  ndmreset_ack_o,
    output logic  wdt_seen_o,
    output logic  rc_por_o,
    output logic  rc_ext_o,
    output logic  rc_wdt_o,
    output logic  rc_ndm_o
);
    // ── power-on reset ──
    // supply nets (named for the UPF domains, driven by the PDN, not by RTL; yosys-slang
    // does not accept supply0 / supply1 declarations)
    wire pd_ana_vdda;                 // PD_ANA 3.3 V
    wire pd_ana_vssa;
    wire pd_sre2_vpwr;                // PD_SRE2 1.8 V
    wire pd_sre2_vgnd;
    logic porb_l, porb_h, por_l;
    sky130_ef_ip__simple_por u_por (
        .vdd3v3 (pd_ana_vdda),
        .vdd1v8 (pd_sre2_vpwr),
        .porb_h (porb_h),
        .porb_l (porb_l),
        .por_l  (por_l),
        .vss3v3 (pd_ana_vssa),
        .vss1v8 (pd_sre2_vgnd)
    );
    assign por_n_o = porb_l;

    logic por_rst_n, por_init_n;
    rstgen u_por_sync (
        .clk_i       (clk_i),
        .rst_ni      (porb_l),
        .test_mode_i (1'b0),
        .rst_no      (por_rst_n),
        .init_no     (por_init_n)
    );
    assign por_rst_n_o = por_rst_n;

    // ── watchdog bite into clk_core ──
    logic wdt_s;
    sync #(.STAGES(2), .ResetValue(1'b0)) u_wdt_sync (
        .clk_i    (clk_i),
        .rst_ni   (por_rst_n),
        .serial_i (wdt_rst_req_i),
        .serial_o (wdt_s)
    );

    // ── watchdog reset pulse ──
    localparam int unsigned WdtRstCycles = 16;
    logic       wdt_q, wdt_rst;
    logic [4:0] wdt_cnt_q;
    always_ff @(posedge clk_i or negedge por_rst_n) begin
        if (!por_rst_n)          wdt_cnt_q <= 5'd0;
        else if (wdt_s & ~wdt_q) wdt_cnt_q <= 5'(WdtRstCycles);
        else if (wdt_cnt_q != 0) wdt_cnt_q <= wdt_cnt_q - 5'd1;
    end
    assign wdt_rst = (wdt_cnt_q != 5'd0);

    // ── reset flops (clk_core) ──
    logic dm_rst_n_q, sys_rst_n_q, core_rst_n_q;     // asynchronous-use nets
    logic dm_rst_q, sys_rst_q;                       // synchronous-use copies
    always_ff @(posedge clk_i or negedge por_rst_n) begin
        if (!por_rst_n) begin
            dm_rst_n_q   <= 1'b0;
            sys_rst_n_q  <= 1'b0;
            core_rst_n_q <= 1'b0;
            dm_rst_q     <= 1'b1;
            sys_rst_q    <= 1'b1;
        end else begin
            dm_rst_n_q   <= ~reset_i;
            sys_rst_n_q  <= ~(reset_i | wdt_rst | ndmreset_i);
            core_rst_n_q <= ~(reset_i | wdt_rst | ndmreset_i | core_hold_i);
            dm_rst_q     <= reset_i;
            sys_rst_q    <= reset_i | wdt_rst | ndmreset_i;
        end
    end
    assign dm_rst_n_o   = dm_rst_n_q;
    assign sys_rst_n_o  = sys_rst_n_q;
    assign core_rst_n_o = core_rst_n_q;
    assign dm_rst_o     = dm_rst_q;
    assign sys_rst_o    = sys_rst_q;

    // ── aon domain reset ──
    logic aon_init_n;
    rstgen u_aon_sync (
        .clk_i       (clk_aon_i),
        .rst_ni      (sys_rst_n_q),
        .test_mode_i (1'b0),
        .rst_no      (aon_rst_n_o),
        .init_no     (aon_init_n)
    );

    // ── status / reset cause ──
    logic sys_q, ndm_q, por_pend_q, ext_pend_q, wdt_seen_q;
    always_ff @(posedge clk_i or negedge por_rst_n) begin
        if (!por_rst_n) begin
            sys_q      <= 1'b0;
            wdt_q      <= 1'b0;
            ndm_q      <= 1'b0;
            por_pend_q <= 1'b1;
            ext_pend_q <= 1'b0;
            wdt_seen_q <= 1'b0;
        end else begin
            sys_q <= ~sys_rst_q;
            wdt_q <= wdt_s;
            ndm_q <= ndmreset_i;
            if (!dm_rst_q) por_pend_q <= 1'b0;
            if (reset_i)        ext_pend_q <= 1'b1;
            else if (!dm_rst_q) ext_pend_q <= 1'b0;
            if (reset_i)    wdt_seen_q <= 1'b0;
            else if (wdt_s) wdt_seen_q <= 1'b1;
        end
    end
    assign rc_por_o       = por_pend_q & ~dm_rst_q;
    assign rc_ext_o       = ext_pend_q & ~dm_rst_q;
    assign rc_wdt_o       = wdt_s & ~wdt_q;
    assign rc_ndm_o       = ndmreset_i & ~ndm_q;
    assign ndmreset_ack_o = ~sys_rst_q & ~sys_q;
    assign wdt_seen_o     = wdt_seen_q;

    logic unused_rstctrl;
    assign unused_rstctrl = ^{porb_h, por_l, por_init_n, aon_init_n};
endmodule

`default_nettype wire
