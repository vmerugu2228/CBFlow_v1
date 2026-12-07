// opensky_riscv2_top — SR-E2 subsystem top (uarch.md; P1 = P0 + timing changes A-H, uarch
// section 13): Ibex (osr2_ibex, OBI cuts u_icut / u_dcut / u_mcut) + RISC-V debug (dmi_jtag,
// dm_top) on an OBI crossbar (pulp_obi obi_xbar, 3 masters x 7 slaves) to the TCMs (osr2_tcm), boot
// ROM (sr_bootrom), peripherals (osr2_periph: TL-UL OpenTitan SPI / I2C / GPIO / watchdog, APB
// UART / timers / sysctrl / PLIC, CLINT) and QSPI XIP (osr2_obi2ahb + EF_QSPI_XIP_CTRL_AHBL);
// clock / reset glue (osr2_clkgen, osr2_rstctrl) with the analog hard IPs (POR, RC osc, DLL);
// Wishbone management port (sr_wb2apb + sr_wbs). Port list = the spec's (scaffold).
// Clock domains: clk_core (clk pin or DLL / N), tck (JTAG TAP, CDC inside dmi_jtag),
// clk_aon (RC oscillator, aon_timer counters, CDC inside aon_timer).
`default_nettype none
module opensky_riscv2_top
    import osr2_pkg::*;
(
    input  wire         clk,  // core clock (harness wb_clk_i / user_clock2)
    input  wire         reset,  // sync active-high reset (harness wb_rst_i), ORed with the POR
    input  wire         boot_sel,  // strap: 0 = boot ROM jumps to QSPI XIP, 1 = to ITCM
    input  wire         dbg_disable,  // strap / fuse: 1 disables the JTAG DTM
    input  wire         ext_irq,  // spare external interrupt (PLIC source 16)
    input  wire         tck,  // JTAG clock
    input  wire         tms,
    input  wire         tdi,
    output wire         tdo,
    output wire         tdo_oe,  // TDO driven (Shift-DR / Shift-IR)
    output wire         uart_tx,
    input  wire         uart_rx,
    output wire         spi_sck,
    output wire         spi_mosi,
    input  wire         spi_miso,
    output wire [3:0]   spi_csn,  // chip selects, active low (OpenTitan spi_host NumCS = 4)
    input  wire         i2c_scl_i,
    output wire         i2c_scl_oe,
    input  wire         i2c_sda_i,
    output wire         i2c_sda_oe,
    input  wire [15:0]  gpio_i,
    output wire [15:0]  gpio_o,
    output wire [15:0]  gpio_oe,
    output wire [15:0]  gpio_pu,  // pull-up enable per pin
    output wire [15:0]  gpio_pd,  // pull-down enable per pin
    output wire         qspi_sck,
    output wire         qspi_csn,
    input  wire [3:0]   qspi_io_i,
    output wire [3:0]   qspi_io_o,
    output wire [3:0]   qspi_io_oe,
    input  wire         wbs_cyc_i,
    input  wire         wbs_stb_i,
    input  wire         wbs_we_i,
    input  wire [3:0]   wbs_sel_i,
    input  wire [31:0]  wbs_adr_i,
    input  wire [31:0]  wbs_dat_i,
    output wire         wbs_ack_o,
    output wire [31:0]  wbs_dat_o
);

    // =====================================================================
    // Clocks and resets (osr2_clkgen, osr2_rstctrl)
    // =====================================================================
    logic        clk_core, clk_aon, clk_ok;
    logic        por_n, por_rst_n, dm_rst_n, sys_rst_n, core_rst_n, aon_rst_n;
    logic        dm_rst, sys_rst;            // synchronous-use copies (active high)
    logic        ndmreset, ndmreset_ack, core_hold, wdt_rst_req, wdt_seen;
    logic        rc_por, rc_ext, rc_wdt, rc_ndm;
    logic        clk_sel, dll_en, dll_dco, rcosc_en;
    logic [4:0]  dll_div;
    logic [25:0] dll_trim;
    logic [3:0]  core_div;

    osr2_clkgen u_clkgen (
        .clk_i       (clk),
        .por_ni      (por_n),
        .rst_core_ni (por_rst_n),
        // external clk while in por / pin reset: the select register is synchronous and must
        // not pick a dead DLL
        .clk_sel_i   (clk_sel & ~dm_rst),
        .dll_en_i    (dll_en),
        .dll_dco_i   (dll_dco),
        .dll_div_i   (dll_div),
        .dll_trim_i  (dll_trim),
        .core_div_i  (core_div),
        .rcosc_en_i  (rcosc_en),
        .clk_core_o  (clk_core),
        .clk_aon_o   (clk_aon),
        .clk_ok_o    (clk_ok)
    );

    osr2_rstctrl u_rst (
        .clk_i          (clk_core),
        .clk_aon_i      (clk_aon),
        .reset_i        (reset),
        .wdt_rst_req_i  (wdt_rst_req),
        .ndmreset_i     (ndmreset),
        .core_hold_i    (core_hold),
        .por_n_o        (por_n),
        .por_rst_n_o    (por_rst_n),
        .dm_rst_n_o     (dm_rst_n),
        .dm_rst_o       (dm_rst),
        .sys_rst_n_o    (sys_rst_n),
        .sys_rst_o      (sys_rst),
        .core_rst_n_o   (core_rst_n),
        .aon_rst_n_o    (aon_rst_n),
        .ndmreset_ack_o (ndmreset_ack),
        .wdt_seen_o     (wdt_seen),
        .rc_por_o       (rc_por),
        .rc_ext_o       (rc_ext),
        .rc_wdt_o       (rc_wdt),
        .rc_ndm_o       (rc_ndm)
    );

    // spare external interrupt: 2-flop synchroniser (PLIC source 16)
    logic ext_irq_s;
    sync #(.STAGES(2), .ResetValue(1'b0)) u_ext_irq_sync (
        .clk_i(clk_core), .rst_ni(sys_rst_n), .serial_i(ext_irq), .serial_o(ext_irq_s)
    );

    // =====================================================================
    // Core (osr2_ibex)
    // =====================================================================
    osr2_obi_req_t instr_req, data_req;            // Ibex side of the OBI cuts
    osr2_obi_rsp_t instr_rsp, data_rsp;
    osr2_obi_req_t instr_req_c, data_req_c;        // fabric side (registered requests)
    osr2_obi_rsp_t instr_rsp_c, data_rsp_c;
    logic          irq_msi, irq_mti, irq_mei, irq_nmi, dm_debug_req, core_sleep;
    logic          alert_minor, alert_major;

    osr2_ibex u_core (
        .clk_i          (clk_core),
        .rst_ni         (core_rst_n),
        .test_en_i      (1'b0),
        .instr_req_o    (instr_req),
        .instr_rsp_i    (instr_rsp),
        .data_req_o     (data_req),
        .data_rsp_i     (data_rsp),
        .irq_software_i (irq_msi),
        .irq_timer_i    (irq_mti),
        .irq_external_i (irq_mei),
        .irq_nm_i       (irq_nmi),
        .debug_req_i    (dm_debug_req & ~dbg_disable),
        .core_sleep_o   (core_sleep),
        .alert_minor_o  (alert_minor),
        .alert_major_o  (alert_major)
    );

    // P1 change A (uarch section 13): an OBI register slice (pool pulp_obi obi_cut, as-is) on the
    // instruction and on the data port. Request side registered (spill register: req / addr /
    // wdata and gnt all start at a flop), response side bypassed (rvalid / rdata combinational):
    // +1 cycle per fetch and per load / store, full throughput (2 entries). Reset = system reset,
    // as the fetch demux and the crossbar behind it (a granted request is always completed).
    obi_cut #(
        .ObiCfg       (ObiCfg),
        .obi_a_chan_t (osr2_obi_a_chan_t),
        .obi_r_chan_t (osr2_obi_r_chan_t),
        .obi_req_t    (osr2_obi_req_t),
        .obi_rsp_t    (osr2_obi_rsp_t),
        .BypassReq    (1'b0),
        .BypassRsp    (1'b1)
    ) u_icut (
        .clk_i          (clk_core),
        .rst_ni         (sys_rst_n),
        .sbr_port_req_i (instr_req),
        .sbr_port_rsp_o (instr_rsp),
        .mgr_port_req_o (instr_req_c),
        .mgr_port_rsp_i (instr_rsp_c)
    );
    obi_cut #(
        .ObiCfg       (ObiCfg),
        .obi_a_chan_t (osr2_obi_a_chan_t),
        .obi_r_chan_t (osr2_obi_r_chan_t),
        .obi_req_t    (osr2_obi_req_t),
        .obi_rsp_t    (osr2_obi_rsp_t),
        .BypassReq    (1'b0),
        .BypassRsp    (1'b1)
    ) u_dcut (
        .clk_i          (clk_core),
        .rst_ni         (sys_rst_n),
        .sbr_port_req_i (data_req),
        .sbr_port_rsp_o (data_rsp),
        .mgr_port_req_o (data_req_c),
        .mgr_port_rsp_i (data_rsp_c)
    );

    // instruction fetches to the ITCM go straight to its fetch port (p1); the rest to the crossbar
    // (the crossbar has one address map for all masters: the ITCM fetch / data split happens here)
    osr2_obi_req_t [1:0] if_req;
    osr2_obi_rsp_t [1:0] if_rsp;
    logic                if_sel;
    assign if_sel = ((instr_req_c.a.addr & ItcmMask) == ItcmBase) ? 1'b0 : 1'b1;
    obi_demux #(
        .ObiCfg      (ObiCfg),
        .obi_req_t   (osr2_obi_req_t),
        .obi_rsp_t   (osr2_obi_rsp_t),
        .NumMgrPorts (2),
        .NumMaxTrans (2)
    ) u_ifdemux (
        .clk_i             (clk_core),
        .rst_ni            (sys_rst_n),
        .sbr_port_select_i (if_sel),
        .sbr_port_req_i    (instr_req_c),
        .sbr_port_rsp_o    (instr_rsp_c),
        .mgr_ports_req_o   (if_req),
        .mgr_ports_rsp_i   (if_rsp)
    );

    // =====================================================================
    // Debug: dmi_jtag (tck domain, DMI CDC inside) + dm_top
    // =====================================================================
    dm::dmi_req_t  dmi_req;
    dm::dmi_resp_t dmi_rsp;
    logic          dmi_rst_n, dmi_req_valid, dmi_req_ready, dmi_rsp_valid, dmi_rsp_ready;
    logic          dtm_tdo, dtm_tdo_oe;

    // TAP reset: asserted asynchronously (dm reset, or dbg_disable holding the TAP in reset),
    // released synchronously to tck (2 edges; a debugger clocks TMS=1 into Test-Logic-Reset)
    logic          trst_n, trst_init_n;
    rstgen u_trst_sync (
        .clk_i       (tck),
        .rst_ni      (dm_rst_n & ~dbg_disable),
        .test_mode_i (1'b0),
        .rst_no      (trst_n),
        .init_no     (trst_init_n)
    );

    dmi_jtag #(
        .IdcodeValue (JtagIdcode)
    ) u_dtm (
        .clk_i            (clk_core),
        .rst_ni           (dm_rst_n),
        .testmode_i       (1'b0),
        .dmi_rst_no       (dmi_rst_n),
        .dmi_req_o        (dmi_req),
        .dmi_req_valid_o  (dmi_req_valid),
        .dmi_req_ready_i  (dmi_req_ready),
        .dmi_resp_i       (dmi_rsp),
        .dmi_resp_ready_o (dmi_rsp_ready),
        .dmi_resp_valid_i (dmi_rsp_valid),
        .tck_i            (tck),
        .tms_i            (tms),
        .trst_ni          (trst_n),
        .td_i             (tdi),
        .td_o             (dtm_tdo),
        .tdo_oe_o         (dtm_tdo_oe)
    );
    assign tdo    = dtm_tdo & ~dbg_disable;
    assign tdo_oe = dtm_tdo_oe & ~dbg_disable;

    osr2_obi_req_t dm_sreq, sba_req;
    osr2_obi_rsp_t dm_srsp, sba_rsp;
    logic [31:0]   dm_slave_rdata;
    logic          dmactive;
    dm::hartinfo_t hartinfo;
    assign hartinfo = '{zero1: '0, nscratch: 4'd2, zero0: '0, dataaccess: 1'b1,
                        datasize: dm::DataCount, dataaddr: dm::DataAddr};

    dm_top #(
        .NrHarts        (1),
        .BusWidth       (32),
        .DmBaseAddress  (32'h0000_0000),
        .SelectableHarts(1'b1),
        .ReadByteEnable (1'b1)
    ) u_dm (
        .clk_i                (clk_core),
        .rst_ni               (dm_rst_n),
        .next_dm_addr_i       (32'd0),
        .testmode_i           (1'b0),
        .ndmreset_o           (ndmreset),
        .ndmreset_ack_i       (ndmreset_ack),
        .dmactive_o           (dmactive),
        .debug_req_o          (dm_debug_req),
        .unavailable_i        (~core_rst_n),       // held in reset (loader / system reset)
        .hartinfo_i           (hartinfo),
        .slave_req_i          (dm_sreq.req),
        .slave_we_i           (dm_sreq.a.we),
        .slave_addr_i         (dm_sreq.a.addr),
        .slave_be_i           (dm_sreq.a.be),
        .slave_wdata_i        (dm_sreq.a.wdata),
        .slave_rdata_o        (dm_slave_rdata),
        .master_req_o         (sba_req.req),
        .master_add_o         (sba_req.a.addr),
        .master_we_o          (sba_req.a.we),
        .master_wdata_o       (sba_req.a.wdata),
        .master_be_o          (sba_req.a.be),
        .master_gnt_i         (sba_rsp.gnt),
        .master_r_valid_i     (sba_rsp.rvalid),
        .master_r_err_i       (sba_rsp.r.err),
        .master_r_other_err_i (1'b0),
        .master_r_rdata_i     (sba_rsp.r.rdata),
        .dmi_rst_ni           (dmi_rst_n),
        .dmi_req_valid_i      (dmi_req_valid),
        .dmi_req_ready_o      (dmi_req_ready),
        .dmi_req_i            (dmi_req),
        .dmi_resp_valid_o     (dmi_rsp_valid),
        .dmi_resp_ready_i     (dmi_rsp_ready),
        .dmi_resp_o           (dmi_rsp)
    );
    assign sba_req.a.aid        = 1'b0;
    assign sba_req.a.a_optional = 1'b0;

    // dm_top slave (program buffer / debug ROM): always ready, read data in the next cycle.
    // Accesses from the core outside debug mode behave as dm_top does natively (no gating here):
    // reads return the DM memory (debug ROM / program buffer / data), writes update it.
    logic dm_rvalid_q, dm_rid_q;
    always_ff @(posedge clk_core or negedge sys_rst_n) begin
        if (!sys_rst_n) begin
            dm_rvalid_q <= 1'b0;
            dm_rid_q    <= 1'b0;
        end else begin
            dm_rvalid_q <= dm_sreq.req;
            if (dm_sreq.req) dm_rid_q <= dm_sreq.a.aid;
        end
    end
    always_comb begin
        dm_srsp          = '0;
        dm_srsp.gnt      = 1'b1;
        dm_srsp.rvalid   = dm_rvalid_q;
        dm_srsp.r.rdata  = dm_slave_rdata;
        dm_srsp.r.rid    = dm_rid_q;
    end

    // =====================================================================
    // OBI crossbar: 3 masters x 7 slaves (osr2_pkg address map), default = error slave
    // =====================================================================
    osr2_obi_req_t [XbarNumM-1:0] xm_req;
    osr2_obi_rsp_t [XbarNumM-1:0] xm_rsp;
    osr2_obi_req_t [XbarNumS-1:0] xs_req;
    osr2_obi_rsp_t [XbarNumS-1:0] xs_rsp;

    // P1 round 2, change H (uarch 13): third OBI register slice between the fetch demux (port 1:
    // non-ITCM fetches) and crossbar M0, request side registered as u_icut / u_dcut: cuts the
    // crossbar response -> u_ifdemux -> crossbar request path; +1 cycle per ROM / XIP / DM fetch
    osr2_obi_req_t if_req_c;
    osr2_obi_rsp_t if_rsp_c;
    obi_cut #(
        .ObiCfg       (ObiCfg),
        .obi_a_chan_t (osr2_obi_a_chan_t),
        .obi_r_chan_t (osr2_obi_r_chan_t),
        .obi_req_t    (osr2_obi_req_t),
        .obi_rsp_t    (osr2_obi_rsp_t),
        .BypassReq    (1'b0),
        .BypassRsp    (1'b1)
    ) u_mcut (
        .clk_i          (clk_core),
        .rst_ni         (sys_rst_n),
        .sbr_port_req_i (if_req[1]),
        .sbr_port_rsp_o (if_rsp[1]),
        .mgr_port_req_o (if_req_c),
        .mgr_port_rsp_i (if_rsp_c)
    );

    assign xm_req[XbarMInstr] = if_req_c;
    assign xm_req[XbarMData]  = data_req_c;
    assign xm_req[XbarMSba]   = sba_req;
    assign if_rsp_c           = xm_rsp[XbarMInstr];
    assign data_rsp_c         = xm_rsp[XbarMData];
    assign sba_rsp            = xm_rsp[XbarMSba];

    obi_xbar #(
        .SbrPortObiCfg      (ObiCfg),
        .MgrPortObiCfg      (ObiCfg),
        .sbr_port_obi_req_t (osr2_obi_req_t),
        .sbr_port_a_chan_t  (osr2_obi_a_chan_t),
        .sbr_port_obi_rsp_t (osr2_obi_rsp_t),
        .sbr_port_r_chan_t  (osr2_obi_r_chan_t),
        .mgr_port_obi_req_t (osr2_obi_req_t),
        .mgr_port_obi_rsp_t (osr2_obi_rsp_t),
        .NumSbrPorts        (XbarNumM),
        .NumMgrPorts        (XbarNumS),
        .NumMaxTrans        (2),
        .NumAddrRules       (XbarNumRules),
        .addr_map_rule_t    (xbar_rule_t),
        .UseIdForRouting    (1'b0)
    ) u_xbar (
        .clk_i            (clk_core),
        .rst_ni           (sys_rst_n),
        .testmode_i       (1'b0),
        .sbr_ports_req_i  (xm_req),
        .sbr_ports_rsp_o  (xm_rsp),
        .mgr_ports_req_o  (xs_req),
        .mgr_ports_rsp_i  (xs_rsp),
        .addr_map_i       (XbarAddrMap),
        .en_default_idx_i ({XbarNumM{1'b1}}),
        .default_idx_i    ({XbarNumM{3'(XbarSErr)}})
    );

    // default slave: unmapped address -> OBI error (Ibex access fault)
    obi_err_sbr #(
        .ObiCfg      (ObiCfg),
        .obi_req_t   (osr2_obi_req_t),
        .obi_rsp_t   (osr2_obi_rsp_t),
        .NumMaxTrans (2),
        .RspData     (32'hBADC_AB1E)
    ) u_xbar_err (
        .clk_i      (clk_core),
        .rst_ni     (sys_rst_n),
        .testmode_i (1'b0),
        .obi_req_i  (xs_req[XbarSErr]),
        .obi_rsp_o  (xs_rsp[XbarSErr])
    );

    assign dm_sreq           = xs_req[XbarSDm];
    assign xs_rsp[XbarSDm]   = dm_srsp;

    // =====================================================================
    // ITCM / DTCM (osr2_tcm) and the Wishbone loader
    // =====================================================================
    logic        ld_req, ld_we;
    logic [10:0] ld_addr;
    logic [31:0] ld_wdata, ld_rdata;

    osr2_tcm u_tcm (
        .clk_i       (clk_core),
        .rst_ni      (sys_rst_n),
        .fetch_req_i (if_req[0]),
        .fetch_rsp_o (if_rsp[0]),
        .itcm_req_i  (xs_req[XbarSItcm]),
        .itcm_rsp_o  (xs_rsp[XbarSItcm]),
        .dtcm_req_i  (xs_req[XbarSDtcm]),
        .dtcm_rsp_o  (xs_rsp[XbarSDtcm]),
        .ld_req_i    (ld_req),
        .ld_we_i     (ld_we),
        .ld_addr_i   (ld_addr),
        .ld_wdata_i  (ld_wdata),
        .ld_rdata_o  (ld_rdata)
    );

    // =====================================================================
    // Boot ROM (sr_bootrom, AHB-style read port: data one cycle after the address)
    // =====================================================================
    osr2_obi_req_t rom_req;
    logic [31:0]   rom_rdata;
    logic          rom_hreadyout, rom_hresp, rom_rvalid_q, rom_err_q, rom_rid_q;
    assign rom_req = xs_req[XbarSRom];
    sr_bootrom u_rom (
        .clk       (clk_core),
        .rst       (sys_rst),
        .boot_sel  (boot_sel),
        .hsel      (rom_req.req),
        .hready    (1'b1),
        .haddr     (rom_req.a.addr),
        .htrans    ({rom_req.req, 1'b0}),
        .hrdata    (rom_rdata),
        .hreadyout (rom_hreadyout),
        .hresp     (rom_hresp)
    );
    always_ff @(posedge clk_core or negedge sys_rst_n) begin
        if (!sys_rst_n) begin
            rom_rvalid_q <= 1'b0;
            rom_err_q    <= 1'b0;
            rom_rid_q    <= 1'b0;
        end else begin
            rom_rvalid_q <= rom_req.req;
            if (rom_req.req) begin
                rom_err_q <= rom_req.a.we;                  // read-only
                rom_rid_q <= rom_req.a.aid;
            end
        end
    end
    always_comb begin
        xs_rsp[XbarSRom]          = '0;
        xs_rsp[XbarSRom].gnt      = 1'b1;
        xs_rsp[XbarSRom].rvalid   = rom_rvalid_q;
        xs_rsp[XbarSRom].r.rdata  = rom_err_q ? 32'd0 : rom_rdata;
        xs_rsp[XbarSRom].r.err    = rom_err_q;
        xs_rsp[XbarSRom].r.rid    = rom_rid_q;
    end

    // =====================================================================
    // QSPI XIP: osr2_obi2ahb + EF_QSPI_XIP_CTRL_AHBL (4 x 16-byte lines, F11). Stores to the
    // XIP window return an OBI error (Ibex store access fault); qspi_io_oe = the controller's
    // douten (1 while it drives the line).
    // =====================================================================
    logic        xip_hsel, xip_hwrite, xip_hready, xip_hreadyout;
    logic [31:0] xip_haddr, xip_hrdata;
    logic [1:0]  xip_htrans;
    osr2_obi2ahb u_obi2ahb (
        .clk_i       (clk_core),
        .rst_ni      (sys_rst_n),
        .obi_req_i   (xs_req[XbarSXip]),
        .obi_rsp_o   (xs_rsp[XbarSXip]),
        .hsel_o      (xip_hsel),
        .haddr_o     (xip_haddr),
        .htrans_o    (xip_htrans),
        .hwrite_o    (xip_hwrite),
        .hready_o    (xip_hready),
        .hreadyout_i (xip_hreadyout),
        .hrdata_i    (xip_hrdata)
    );
    EF_QSPI_XIP_CTRL_AHBL #(
        .NUM_LINES (4),
        .LINE_SIZE (16)
    ) u_qspi (
        .HCLK      (clk_core),
        .HRESETn   (sys_rst_n),
        .HSEL      (xip_hsel),
        .HADDR     (xip_haddr),
        .HTRANS    (xip_htrans),
        .HWRITE    (xip_hwrite),
        .HREADY    (xip_hready),
        .HREADYOUT (xip_hreadyout),
        .HRDATA    (xip_hrdata),
        .sck       (qspi_sck),
        .ce_n      (qspi_csn),
        .din       (qspi_io_i),
        .dout      (qspi_io_o),
        .douten    (qspi_io_oe)
    );

    // =====================================================================
    // Peripherals (osr2_periph) and the PLIC source wiring
    // =====================================================================
    logic        irq_uart, irq_spi, irq_i2c, irq_wdt;
    logic [7:0]  irq_gpio;
    logic [1:0]  irq_timer, pwm;
    logic [16:1] plic_src;
    logic        pwm0_gpio14, pwm1_gpio15;
    logic [15:0] gpio_out, gpio_oen;

    // 1 UART, 2 SPI, 3 I2C, 4-11 GPIO[7:0], 12-13 timer 0 / 1, 14 watchdog bark, 15 reserved,
    // 16 ext_irq (uarch section 6)
    // (adv_timer event 0 -> source 12, event 1 -> source 13)
    assign plic_src = {ext_irq_s, 1'b0, irq_wdt, irq_timer, irq_gpio, irq_i2c, irq_spi, irq_uart};

    osr2_periph u_pbus (
        .clk_i          (clk_core),
        .rst_ni         (sys_rst_n),
        .dm_rst_i       (dm_rst),
        .sys_rst_i      (sys_rst),
        .clk_aon_i      (clk_aon),
        .rst_aon_ni     (aon_rst_n),
        .obi_req_i      (xs_req[XbarSPeriph]),
        .obi_rsp_o      (xs_rsp[XbarSPeriph]),
        .uart_rx_i      (uart_rx),
        .uart_tx_o      (uart_tx),
        .spi_sck_o      (spi_sck),
        .spi_mosi_o     (spi_mosi),
        .spi_miso_i     (spi_miso),
        .spi_csn_o      (spi_csn),
        .i2c_scl_i      (i2c_scl_i),
        .i2c_scl_oe_o   (i2c_scl_oe),
        .i2c_sda_i      (i2c_sda_i),
        .i2c_sda_oe_o   (i2c_sda_oe),
        .gpio_i         (gpio_i),
        .gpio_o         (gpio_out),
        .gpio_oe_o      (gpio_oen),
        .pwm_o          (pwm),
        .irq_uart_o     (irq_uart),
        .irq_spi_o      (irq_spi),
        .irq_i2c_o      (irq_i2c),
        .irq_gpio_o     (irq_gpio),
        .irq_timer_o    (irq_timer),
        .irq_wdt_o      (irq_wdt),
        .plic_src_i     (plic_src),
        .irq_mei_o      (irq_mei),
        .irq_msi_o      (irq_msi),
        .irq_mti_o      (irq_mti),
        .irq_nmi_o      (irq_nmi),
        .wdt_rst_req_o  (wdt_rst_req),
        .pwm0_gpio14_o  (pwm0_gpio14),
        .pwm1_gpio15_o  (pwm1_gpio15),
        .gpio_pu_o      (gpio_pu),
        .gpio_pd_o      (gpio_pd),
        .clk_sel_o      (clk_sel),
        .clk_ok_i       (clk_ok),
        .dll_en_o       (dll_en),
        .dll_dco_o      (dll_dco),
        .dll_div_o      (dll_div),
        .dll_trim_o     (dll_trim),
        .core_div_o     (core_div),
        .rcosc_en_o     (rcosc_en),
        .rc_por_i       (rc_por),
        .rc_ext_i       (rc_ext),
        .rc_wdt_i       (rc_wdt),
        .rc_ndm_i       (rc_ndm)
    );

    // pin mux (sysctrl PINMUX): timer PWM on gpio 14 / 15, output enable forced
    assign gpio_o[13:0]  = gpio_out[13:0];
    assign gpio_oe[13:0] = gpio_oen[13:0];
    assign gpio_o[14]    = pwm0_gpio14 ? pwm[0] : gpio_out[14];
    assign gpio_oe[14]   = pwm0_gpio14 | gpio_oen[14];
    assign gpio_o[15]    = pwm1_gpio15 ? pwm[1] : gpio_out[15];
    assign gpio_oe[15]   = pwm1_gpio15 | gpio_oen[15];

    // =====================================================================
    // Wishbone management port: sr_wb2apb + sr_wbs (core hold, status, ITCM loader), at
    // 0x3000_0000 on the management SoC's Wishbone (the harness decodes the window; the block
    // uses wbs_adr_i[11:2], as opensky_risc)
    // =====================================================================
    logic        w_psel, w_penable, w_pwrite, w_pready, w_pslverr;
    logic [11:0] w_paddr;
    logic [31:0] w_pwdata, w_prdata;
    logic [3:0]  w_pstrb;
    logic [2:0]  w_pprot;

    sr_wb2apb u_wb2apb (
        .clk(clk_core), .rst(dm_rst),
        .wbs_cyc_i(wbs_cyc_i), .wbs_stb_i(wbs_stb_i), .wbs_we_i(wbs_we_i), .wbs_sel_i(wbs_sel_i),
        .wbs_adr_i(wbs_adr_i), .wbs_dat_i(wbs_dat_i), .wbs_ack_o(wbs_ack_o), .wbs_dat_o(wbs_dat_o),
        .psel(w_psel), .penable(w_penable), .paddr(w_paddr), .pwrite(w_pwrite), .pwdata(w_pwdata),
        .pstrb(w_pstrb), .pprot(w_pprot), .prdata(w_prdata), .pready(w_pready)
    );

    sr_wbs u_wbs (
        .clk(clk_core), .rst(dm_rst),
        .s_apb_psel(w_psel), .s_apb_penable(w_penable), .s_apb_pwrite(w_pwrite),
        .s_apb_pprot(w_pprot), .s_apb_paddr(w_paddr), .s_apb_pwdata(w_pwdata),
        .s_apb_pstrb(w_pstrb), .s_apb_pready(w_pready), .s_apb_prdata(w_prdata),
        .s_apb_pslverr(w_pslverr),
        .core_hold(core_hold),
        .st_core_reset(~core_rst_n),
        .st_halted(1'b0),                 // Ibex exposes no debug-mode output (see report)
        .st_wdt(wdt_seen),
        .st_wfi(core_sleep),
        .ld_req(ld_req), .ld_we(ld_we), .ld_addr(ld_addr), .ld_wdata(ld_wdata),
        .ld_rdata(ld_rdata)
    );

    // not used: DM active flag, Ibex alerts (no alert handler), ROM ready / response (always
    // ready, never an error), Wishbone has no error, xbar ITCM-fetch path port of the demux
    logic unused_top;
    assign unused_top = ^{trst_init_n, dmactive, alert_minor, alert_major,
                          rom_hreadyout, rom_hresp, w_pslverr};
endmodule

`default_nettype wire
