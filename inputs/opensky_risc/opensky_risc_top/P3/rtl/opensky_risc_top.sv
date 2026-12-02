// SR-E1 top: RV32IMAC core, TCMs, system bus, boot ROM, CLINT, PLIC, APB
// peripherals, QSPI XIP, debug module + JTAG DTM, Wishbone management port.
// Port list and memory instances generated from opensky_risc_top.spec.yaml (spec2rtl); keep them as
// the spec defines.
`default_nettype none
module opensky_risc_top
#(
    parameter bit          USER_MODE   = 1'b1,
    parameter bit          ZBA_ZBB     = 1'b0,
    parameter bit          SMEPMP      = 1'b0,
    parameter bit          FAST_MUL    = 1'b1,
    parameter bit          TCM_WAIT    = 1'b0,
    parameter logic [31:0] JTAG_IDCODE = 32'h1000_0001,
    parameter logic [31:0] MVENDORID   = 32'd0,
    parameter logic [31:0] MARCHID     = 32'd0,
    parameter logic [31:0] MIMPID      = 32'd1
)
(
    input  wire         clk,  // core clock (harness wb_clk_i / user_clock2)
    input  wire         reset,  // synchronous active-high reset (harness wb_rst_i)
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
    output wire [3:0]   spi_csn,  // chip selects, active low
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
    // Resets (all synchronous, active high)
    //   reset     pin reset: everything
    //   sys_rst   + watchdog expiry + debug ndmreset: bus and peripherals
    //   core_rst  + Wishbone core hold: the core
    // =====================================================================
    logic sys_rst, core_rst, wdt_rst, ndmreset, core_hold, wdt_seen_q;

    always_ff @(posedge clk) begin
        sys_rst  <= reset || wdt_rst || ndmreset;
        core_rst <= reset || wdt_rst || ndmreset || core_hold;
        if (reset)        wdt_seen_q <= 1'b0;
        else if (wdt_rst) wdt_seen_q <= 1'b1;
    end

    // P3: one registered copy of the system reset per block (same equation and timing as
    // sys_rst; kept as separate flops) so no single flop drives every reset in the chip
    logic rst_bus, rst_bootrom, rst_ahb2apb, rst_clint, rst_plic, rst_uart;
    logic rst_spi, rst_i2c, rst_gpio, rst_timer, rst_wdt, rst_qspi;
    // (* keep *) on each always_ff: yosys merges identical flops otherwise (keep on the
    // variable or the instance does not stop opt_merge)
    logic rst_core;                       // the core's own copy of core_rst
    (* keep *) always_ff @(posedge clk) rst_core <= reset || wdt_rst || ndmreset || core_hold;
    (* keep *) always_ff @(posedge clk) rst_bus <= reset || wdt_rst || ndmreset;
    (* keep *) always_ff @(posedge clk) rst_bootrom <= reset || wdt_rst || ndmreset;
    (* keep *) always_ff @(posedge clk) rst_ahb2apb <= reset || wdt_rst || ndmreset;
    (* keep *) always_ff @(posedge clk) rst_clint <= reset || wdt_rst || ndmreset;
    (* keep *) always_ff @(posedge clk) rst_plic <= reset || wdt_rst || ndmreset;
    (* keep *) always_ff @(posedge clk) rst_uart <= reset || wdt_rst || ndmreset;
    (* keep *) always_ff @(posedge clk) rst_spi <= reset || wdt_rst || ndmreset;
    (* keep *) always_ff @(posedge clk) rst_i2c <= reset || wdt_rst || ndmreset;
    (* keep *) always_ff @(posedge clk) rst_gpio <= reset || wdt_rst || ndmreset;
    (* keep *) always_ff @(posedge clk) rst_timer <= reset || wdt_rst || ndmreset;
    (* keep *) always_ff @(posedge clk) rst_wdt <= reset || wdt_rst || ndmreset;
    (* keep *) always_ff @(posedge clk) rst_qspi <= reset || wdt_rst || ndmreset;

    // pad input synchroniser for the spare interrupt (the peripherals synchronise their own pins)
    logic ext_irq_s1, ext_irq_s2;
    always_ff @(posedge clk) begin
        if (sys_rst) begin
            ext_irq_s1 <= 1'b0;
            ext_irq_s2 <= 1'b0;
        end else begin
            ext_irq_s1 <= ext_irq;
            ext_irq_s2 <= ext_irq_s1;
        end
    end

    // =====================================================================
    // Core
    // =====================================================================
    logic        if_req, if_gnt, if_rvalid, if_err;
    logic [31:0] if_addr, if_rdata;
    logic        dr_req, dr_tcm;
    logic [31:0] dr_addr, dr_rdata;
    logic        dm_req, dm_we, dm_tcm, dm_gnt, dm_rvalid, dm_err;
    logic [31:0] dm_addr, dm_wdata, dm_rdata;
    logic [3:0]  dm_be;
    logic        irq_msi, irq_mti, irq_mei;
    logic [63:0] mtime;
    logic        dbg_haltreq, dbg_resumereq, dbg_reset_halt, dbg_halted;
    logic        dbg_reg_req, dbg_reg_we, dbg_reg_ack, dbg_reg_err, dbg_exec_req, dbg_exec_done,
        dbg_exec_err;
    logic [15:0] dbg_reg_addr;
    logic [31:0] dbg_reg_wdata, dbg_reg_rdata;
    logic        core_wfi, debug_mode;
    logic [1:0]  core_priv;

    sr_core #(
        .RESET_PC(32'h0001_0000), .USER_MODE(USER_MODE), .ZBA_ZBB(ZBA_ZBB), .SMEPMP(SMEPMP),
        .FAST_MUL(FAST_MUL), .MVENDORID(MVENDORID), .MARCHID(MARCHID), .MIMPID(MIMPID),
        .DM_BASE(32'h0000_0000)
    ) u_core (
        .clk(clk), .rst(rst_core),
        .if_req(if_req), .if_addr(if_addr), .if_gnt(if_gnt),
        .if_rvalid(if_rvalid), .if_rdata(if_rdata), .if_err(if_err),
        .dr_req(dr_req), .dr_addr(dr_addr), .dr_tcm(dr_tcm), .dr_rdata(dr_rdata),
        .dm_req(dm_req), .dm_addr(dm_addr), .dm_we(dm_we), .dm_be(dm_be), .dm_wdata(dm_wdata),
        .dm_tcm(dm_tcm), .dm_gnt(dm_gnt), .dm_rvalid(dm_rvalid), .dm_rdata(dm_rdata),
            .dm_err(dm_err),
        .irq_msi(irq_msi), .irq_mti(irq_mti), .irq_mei(irq_mei), .mtime(mtime),
        .dbg_haltreq(dbg_haltreq), .dbg_resumereq(dbg_resumereq), .dbg_reset_halt(dbg_reset_halt),
        .dbg_halted(dbg_halted),
        .dbg_reg_req(dbg_reg_req), .dbg_reg_we(dbg_reg_we), .dbg_reg_addr(dbg_reg_addr),
        .dbg_reg_wdata(dbg_reg_wdata), .dbg_reg_ack(dbg_reg_ack), .dbg_reg_rdata(dbg_reg_rdata),
        .dbg_reg_err(dbg_reg_err),
        .dbg_exec_req(dbg_exec_req), .dbg_exec_done(dbg_exec_done), .dbg_exec_err(dbg_exec_err),
        .core_wfi(core_wfi), .debug_mode(debug_mode), .priv(core_priv)
    );

    // =====================================================================
    // System bus and TCMs
    // =====================================================================
    logic        sb_req, sb_we, sb_gnt, sb_rvalid, sb_err;
    logic [31:0] sb_addr, sb_wdata, sb_rdata;
    logic [3:0]  sb_be;
    logic        ld_req, ld_we;
    logic [10:0] ld_addr;
    logic [31:0] ld_wdata;

    logic        itcm_p0_en, itcm_p0_we, itcm_p1_en, dtcm_p0_en, dtcm_p0_we;
    logic [3:0]  itcm_p0_be, dtcm_p0_be;
    logic [10:0] itcm_p0_addr, itcm_p1_addr, dtcm_p0_addr;
    logic [31:0] itcm_p0_wdata, itcm_p0_rdata, itcm_p1_rdata, dtcm_p0_wdata, dtcm_p0_rdata,
        dtcm_p1_rdata;

    logic [31:0] haddr, hwdata;
    logic        hwrite, hready;
    logic [2:0]  hsize;
    logic [1:0]  htrans;
    logic [3:0]  hsel, hreadyout_s, hresp_s;
    logic [3:0][31:0] hrdata_s;

    sr_bus #(.TCM_WAIT(TCM_WAIT)) u_bus (
        .clk(clk), .rst(rst_bus), .debug_mode(debug_mode), .core_rst(core_rst),
        .if_req(if_req), .if_addr(if_addr), .if_gnt(if_gnt),
        .if_rvalid(if_rvalid), .if_rdata(if_rdata), .if_err(if_err),
        .dr_req(dr_req), .dr_addr(dr_addr), .dr_tcm(dr_tcm), .dr_rdata(dr_rdata),
        .dm_req(dm_req), .dm_addr(dm_addr), .dm_we(dm_we), .dm_be(dm_be), .dm_wdata(dm_wdata),
        .dm_tcm(dm_tcm), .dm_gnt(dm_gnt), .dm_rvalid(dm_rvalid), .dm_rdata(dm_rdata),
            .dm_err(dm_err),
        .sb_req(sb_req), .sb_addr(sb_addr), .sb_we(sb_we), .sb_be(sb_be), .sb_wdata(sb_wdata),
        .sb_gnt(sb_gnt), .sb_rvalid(sb_rvalid), .sb_rdata(sb_rdata), .sb_err(sb_err),
        .ld_req(ld_req), .ld_we(ld_we), .ld_addr(ld_addr), .ld_wdata(ld_wdata),
        .itcm_p0_en(itcm_p0_en), .itcm_p0_we(itcm_p0_we), .itcm_p0_be(itcm_p0_be),
        .itcm_p0_addr(itcm_p0_addr), .itcm_p0_wdata(itcm_p0_wdata), .itcm_p0_rdata(itcm_p0_rdata),
        .itcm_p1_en(itcm_p1_en), .itcm_p1_addr(itcm_p1_addr), .itcm_p1_rdata(itcm_p1_rdata),
        .dtcm_p0_en(dtcm_p0_en), .dtcm_p0_we(dtcm_p0_we), .dtcm_p0_be(dtcm_p0_be),
        .dtcm_p0_addr(dtcm_p0_addr), .dtcm_p0_wdata(dtcm_p0_wdata), .dtcm_p0_rdata(dtcm_p0_rdata),
        .haddr(haddr), .hwrite(hwrite), .hsize(hsize), .htrans(htrans), .hwdata(hwdata),
        .hready(hready), .hsel(hsel),
        .hrdata_s(hrdata_s), .hreadyout_s(hreadyout_s), .hresp_s(hresp_s)
    );

    logic [7:0]       itcm_csb0, itcm_csb1, dtcm_csb0, dtcm_csb1;
    logic             itcm_web0, dtcm_web0;
    logic [3:0]       itcm_wmask0, dtcm_wmask0;
    logic [7:0]       itcm_addr0, itcm_addr1, dtcm_addr0, dtcm_addr1;
    logic [31:0]      itcm_din0, dtcm_din0;
    logic [7:0][31:0] itcm_dout0, itcm_dout1, dtcm_dout0, dtcm_dout1;

    sr_tcm_if u_itcm_if (
        .clk(clk),
        .p0_en(itcm_p0_en), .p0_we(itcm_p0_we), .p0_be(itcm_p0_be), .p0_addr(itcm_p0_addr),
        .p0_wdata(itcm_p0_wdata), .p0_rdata(itcm_p0_rdata),
        .p1_en(itcm_p1_en), .p1_addr(itcm_p1_addr), .p1_rdata(itcm_p1_rdata),
        .m_csb0(itcm_csb0), .m_web0(itcm_web0), .m_wmask0(itcm_wmask0), .m_addr0(itcm_addr0),
        .m_din0(itcm_din0), .m_dout0(itcm_dout0),
        .m_csb1(itcm_csb1), .m_addr1(itcm_addr1), .m_dout1(itcm_dout1)
    );

    // DTCM: the read port (p1) is not used
    sr_tcm_if u_dtcm_if (
        .clk(clk),
        .p0_en(dtcm_p0_en), .p0_we(dtcm_p0_we), .p0_be(dtcm_p0_be), .p0_addr(dtcm_p0_addr),
        .p0_wdata(dtcm_p0_wdata), .p0_rdata(dtcm_p0_rdata),
        .p1_en(1'b0), .p1_addr(11'd0), .p1_rdata(dtcm_p1_rdata),
        .m_csb0(dtcm_csb0), .m_web0(dtcm_web0), .m_wmask0(dtcm_wmask0), .m_addr0(dtcm_addr0),
        .m_din0(dtcm_din0), .m_dout0(dtcm_dout0),
        .m_csb1(dtcm_csb1), .m_addr1(dtcm_addr1), .m_dout1(dtcm_dout1)
    );

    // ── ITCM: 8 x sky130_sram_1kbyte_1rw1r_32x256_8 (p0 = data side / loader / debug, p1 = fetch)
    sky130_sram_1kbyte_1rw1r_32x256_8 u_itcm_0 (
        .clk0(clk), .csb0(itcm_csb0[0]), .web0(itcm_web0), .wmask0(itcm_wmask0),
        .addr0(itcm_addr0), .din0(itcm_din0), .dout0(itcm_dout0[0]),
        .clk1(clk), .csb1(itcm_csb1[0]), .addr1(itcm_addr1), .dout1(itcm_dout1[0])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_itcm_1 (
        .clk0(clk), .csb0(itcm_csb0[1]), .web0(itcm_web0), .wmask0(itcm_wmask0),
        .addr0(itcm_addr0), .din0(itcm_din0), .dout0(itcm_dout0[1]),
        .clk1(clk), .csb1(itcm_csb1[1]), .addr1(itcm_addr1), .dout1(itcm_dout1[1])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_itcm_2 (
        .clk0(clk), .csb0(itcm_csb0[2]), .web0(itcm_web0), .wmask0(itcm_wmask0),
        .addr0(itcm_addr0), .din0(itcm_din0), .dout0(itcm_dout0[2]),
        .clk1(clk), .csb1(itcm_csb1[2]), .addr1(itcm_addr1), .dout1(itcm_dout1[2])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_itcm_3 (
        .clk0(clk), .csb0(itcm_csb0[3]), .web0(itcm_web0), .wmask0(itcm_wmask0),
        .addr0(itcm_addr0), .din0(itcm_din0), .dout0(itcm_dout0[3]),
        .clk1(clk), .csb1(itcm_csb1[3]), .addr1(itcm_addr1), .dout1(itcm_dout1[3])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_itcm_4 (
        .clk0(clk), .csb0(itcm_csb0[4]), .web0(itcm_web0), .wmask0(itcm_wmask0),
        .addr0(itcm_addr0), .din0(itcm_din0), .dout0(itcm_dout0[4]),
        .clk1(clk), .csb1(itcm_csb1[4]), .addr1(itcm_addr1), .dout1(itcm_dout1[4])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_itcm_5 (
        .clk0(clk), .csb0(itcm_csb0[5]), .web0(itcm_web0), .wmask0(itcm_wmask0),
        .addr0(itcm_addr0), .din0(itcm_din0), .dout0(itcm_dout0[5]),
        .clk1(clk), .csb1(itcm_csb1[5]), .addr1(itcm_addr1), .dout1(itcm_dout1[5])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_itcm_6 (
        .clk0(clk), .csb0(itcm_csb0[6]), .web0(itcm_web0), .wmask0(itcm_wmask0),
        .addr0(itcm_addr0), .din0(itcm_din0), .dout0(itcm_dout0[6]),
        .clk1(clk), .csb1(itcm_csb1[6]), .addr1(itcm_addr1), .dout1(itcm_dout1[6])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_itcm_7 (
        .clk0(clk), .csb0(itcm_csb0[7]), .web0(itcm_web0), .wmask0(itcm_wmask0),
        .addr0(itcm_addr0), .din0(itcm_din0), .dout0(itcm_dout0[7]),
        .clk1(clk), .csb1(itcm_csb1[7]), .addr1(itcm_addr1), .dout1(itcm_dout1[7])
    );

    // ── DTCM: 8 x sky130_sram_1kbyte_1rw1r_32x256_8 (p0 = core load / store / debug, p1 unused)
    sky130_sram_1kbyte_1rw1r_32x256_8 u_dtcm_0 (
        .clk0(clk), .csb0(dtcm_csb0[0]), .web0(dtcm_web0), .wmask0(dtcm_wmask0),
        .addr0(dtcm_addr0), .din0(dtcm_din0), .dout0(dtcm_dout0[0]),
        .clk1(clk), .csb1(dtcm_csb1[0]), .addr1(dtcm_addr1), .dout1(dtcm_dout1[0])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_dtcm_1 (
        .clk0(clk), .csb0(dtcm_csb0[1]), .web0(dtcm_web0), .wmask0(dtcm_wmask0),
        .addr0(dtcm_addr0), .din0(dtcm_din0), .dout0(dtcm_dout0[1]),
        .clk1(clk), .csb1(dtcm_csb1[1]), .addr1(dtcm_addr1), .dout1(dtcm_dout1[1])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_dtcm_2 (
        .clk0(clk), .csb0(dtcm_csb0[2]), .web0(dtcm_web0), .wmask0(dtcm_wmask0),
        .addr0(dtcm_addr0), .din0(dtcm_din0), .dout0(dtcm_dout0[2]),
        .clk1(clk), .csb1(dtcm_csb1[2]), .addr1(dtcm_addr1), .dout1(dtcm_dout1[2])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_dtcm_3 (
        .clk0(clk), .csb0(dtcm_csb0[3]), .web0(dtcm_web0), .wmask0(dtcm_wmask0),
        .addr0(dtcm_addr0), .din0(dtcm_din0), .dout0(dtcm_dout0[3]),
        .clk1(clk), .csb1(dtcm_csb1[3]), .addr1(dtcm_addr1), .dout1(dtcm_dout1[3])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_dtcm_4 (
        .clk0(clk), .csb0(dtcm_csb0[4]), .web0(dtcm_web0), .wmask0(dtcm_wmask0),
        .addr0(dtcm_addr0), .din0(dtcm_din0), .dout0(dtcm_dout0[4]),
        .clk1(clk), .csb1(dtcm_csb1[4]), .addr1(dtcm_addr1), .dout1(dtcm_dout1[4])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_dtcm_5 (
        .clk0(clk), .csb0(dtcm_csb0[5]), .web0(dtcm_web0), .wmask0(dtcm_wmask0),
        .addr0(dtcm_addr0), .din0(dtcm_din0), .dout0(dtcm_dout0[5]),
        .clk1(clk), .csb1(dtcm_csb1[5]), .addr1(dtcm_addr1), .dout1(dtcm_dout1[5])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_dtcm_6 (
        .clk0(clk), .csb0(dtcm_csb0[6]), .web0(dtcm_web0), .wmask0(dtcm_wmask0),
        .addr0(dtcm_addr0), .din0(dtcm_din0), .dout0(dtcm_dout0[6]),
        .clk1(clk), .csb1(dtcm_csb1[6]), .addr1(dtcm_addr1), .dout1(dtcm_dout1[6])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_dtcm_7 (
        .clk0(clk), .csb0(dtcm_csb0[7]), .web0(dtcm_web0), .wmask0(dtcm_wmask0),
        .addr0(dtcm_addr0), .din0(dtcm_din0), .dout0(dtcm_dout0[7]),
        .clk1(clk), .csb1(dtcm_csb1[7]), .addr1(dtcm_addr1), .dout1(dtcm_dout1[7])
    );

    // =====================================================================
    // AHB slaves: 0 debug module, 1 boot ROM, 2 APB bridge, 3 QSPI XIP
    // =====================================================================
    logic        dmi_req, dmi_write, dmi_rsp;
    logic [6:0]  dmi_addr;
    logic [31:0] dmi_wdata, dmi_rdata;

    sr_dtm #(.IDCODE(JTAG_IDCODE)) u_dtm (
        .tck(tck), .tms(tms), .tdi(tdi), .tdo(tdo), .tdo_oe(tdo_oe),
        .dbg_disable(dbg_disable), .rst_a(reset),
        .clk(clk), .rst(reset),
        .dmi_req(dmi_req), .dmi_addr(dmi_addr), .dmi_wdata(dmi_wdata), .dmi_write(dmi_write),
        .dmi_rsp(dmi_rsp), .dmi_rdata(dmi_rdata)
    );

    sr_dm u_dm (
        .clk(clk), .rst(reset),
        .dmi_req(dmi_req), .dmi_addr(dmi_addr), .dmi_wdata(dmi_wdata), .dmi_write(dmi_write),
        .dmi_rsp(dmi_rsp), .dmi_rdata(dmi_rdata),
        .core_in_reset(core_rst), .ndmreset(ndmreset),
        .dbg_haltreq(dbg_haltreq), .dbg_resumereq(dbg_resumereq), .dbg_reset_halt(dbg_reset_halt),
        .dbg_halted(dbg_halted),
        .dbg_reg_req(dbg_reg_req), .dbg_reg_we(dbg_reg_we), .dbg_reg_addr(dbg_reg_addr),
        .dbg_reg_wdata(dbg_reg_wdata), .dbg_reg_ack(dbg_reg_ack), .dbg_reg_rdata(dbg_reg_rdata),
        .dbg_reg_err(dbg_reg_err),
        .dbg_exec_req(dbg_exec_req), .dbg_exec_done(dbg_exec_done), .dbg_exec_err(dbg_exec_err),
        .sb_req(sb_req), .sb_addr(sb_addr), .sb_we(sb_we), .sb_be(sb_be), .sb_wdata(sb_wdata),
        .sb_gnt(sb_gnt), .sb_rvalid(sb_rvalid), .sb_rdata(sb_rdata), .sb_err(sb_err),
        .hsel(hsel[0]), .hready(hready), .haddr(haddr), .htrans(htrans),
        .hrdata(hrdata_s[0]), .hreadyout(hreadyout_s[0]), .hresp(hresp_s[0])
    );

    sr_bootrom u_bootrom (
        .clk(clk), .rst(rst_bootrom), .boot_sel(boot_sel),
        .hsel(hsel[1]), .hready(hready), .haddr(haddr), .htrans(htrans),
        .hrdata(hrdata_s[1]), .hreadyout(hreadyout_s[1]), .hresp(hresp_s[1])
    );

    logic        psel, penable, pwrite, pready, pslverr;
    logic [31:0] paddr, pwdata, prdata;
    logic [3:0]  pstrb;
    logic [2:0]  pprot;

    sr_ahb2apb u_ahb2apb (
        .clk(clk), .rst(rst_ahb2apb),
        .hsel(hsel[2]), .hready(hready), .haddr(haddr), .hwrite(hwrite), .hsize(hsize),
            .htrans(htrans),
        .hwdata(hwdata), .hrdata(hrdata_s[2]), .hreadyout(hreadyout_s[2]), .hresp(hresp_s[2]),
        .psel(psel), .penable(penable), .paddr(paddr), .pwrite(pwrite), .pwdata(pwdata),
        .pstrb(pstrb), .pprot(pprot), .prdata(prdata), .pready(pready), .pslverr(pslverr)
    );

    // =====================================================================
    // APB slaves: CLINT, PLIC, UART, SPI, I2C, GPIO, TIMER, WDT, QSPI registers
    // =====================================================================
    localparam int unsigned PClint = 0, PPlic = 1, PUart = 2, PSpi = 3, PI2c = 4,
                            PGpio = 5, PTimer = 6, PWdt = 7, PQspi = 8, PN = 9;
    logic [PN-1:0]       p_dec, p_sel, p_ready, p_slverr;
    logic [PN-1:0][31:0] p_rdata;

    always_comb begin
        p_dec = '0;
        if (paddr[31:16] == 16'h0200)      p_dec[PClint] = 1'b1;
        else if (paddr[31:22] == 10'h030)  p_dec[PPlic]  = 1'b1;
        else if (paddr[31:15] == 17'h08000) begin
            unique case (paddr[14:12])
                3'd0:    p_dec[PUart]  = 1'b1;
                3'd1:    p_dec[PSpi]   = 1'b1;
                3'd2:    p_dec[PI2c]   = 1'b1;
                3'd3:    p_dec[PGpio]  = 1'b1;
                3'd4:    p_dec[PTimer] = 1'b1;
                3'd5:    p_dec[PWdt]   = 1'b1;
                3'd6:    p_dec[PQspi]  = 1'b1;
                default: ;
            endcase
        end
    end
    assign p_sel = p_dec & {PN{psel}};

    always_comb begin
        prdata  = 32'd0;
        pready  = 1'b1;
        pslverr = 1'b0;
        for (int i = 0; i < PN; i++) begin
            if (p_dec[i]) begin
                prdata  = p_rdata[i];
                pready  = p_ready[i];
                pslverr = p_slverr[i];
            end
        end
    end

    logic        uart_irq, spi_irq, i2c_irq, wdt_irq, qspi_irq;
    logic [7:0]  gpio_irq;
    logic [1:0]  timer_irq, pwm;
    logic [16:1] plic_src;

    assign plic_src = {ext_irq_s2, qspi_irq, wdt_irq, timer_irq, gpio_irq, i2c_irq, spi_irq,
        uart_irq};

    sr_clint u_clint (
        .clk(clk), .rst(rst_clint),
        .s_apb_psel(p_sel[PClint]), .s_apb_penable(penable), .s_apb_pwrite(pwrite),
            .s_apb_pprot(pprot),
        .s_apb_paddr(paddr[15:0]), .s_apb_pwdata(pwdata), .s_apb_pstrb(pstrb),
        .s_apb_pready(p_ready[PClint]), .s_apb_prdata(p_rdata[PClint]),
            .s_apb_pslverr(p_slverr[PClint]),
        .irq_msi(irq_msi), .irq_mti(irq_mti), .mtime(mtime)
    );

    sr_plic u_plic (
        .clk(clk), .rst(rst_plic),
        .s_apb_psel(p_sel[PPlic]), .s_apb_penable(penable), .s_apb_pwrite(pwrite),
            .s_apb_pprot(pprot),
        .s_apb_paddr(paddr[21:0]), .s_apb_pwdata(pwdata), .s_apb_pstrb(pstrb),
        .s_apb_pready(p_ready[PPlic]), .s_apb_prdata(p_rdata[PPlic]),
            .s_apb_pslverr(p_slverr[PPlic]),
        .src(plic_src), .irq_mei(irq_mei)
    );

    sr_uart u_uart (
        .clk(clk), .rst(rst_uart),
        .s_apb_psel(p_sel[PUart]), .s_apb_penable(penable), .s_apb_pwrite(pwrite),
            .s_apb_pprot(pprot),
        .s_apb_paddr(paddr[11:0]), .s_apb_pwdata(pwdata), .s_apb_pstrb(pstrb),
        .s_apb_pready(p_ready[PUart]), .s_apb_prdata(p_rdata[PUart]),
            .s_apb_pslverr(p_slverr[PUart]),
        .irq(uart_irq), .tx(uart_tx), .rx(uart_rx)
    );

    sr_spi u_spi (
        .clk(clk), .rst(rst_spi),
        .s_apb_psel(p_sel[PSpi]), .s_apb_penable(penable), .s_apb_pwrite(pwrite),
            .s_apb_pprot(pprot),
        .s_apb_paddr(paddr[11:0]), .s_apb_pwdata(pwdata), .s_apb_pstrb(pstrb),
        .s_apb_pready(p_ready[PSpi]), .s_apb_prdata(p_rdata[PSpi]),
            .s_apb_pslverr(p_slverr[PSpi]),
        .irq(spi_irq), .sck(spi_sck), .mosi(spi_mosi), .miso(spi_miso), .csn(spi_csn)
    );

    sr_i2c u_i2c (
        .clk(clk), .rst(rst_i2c),
        .s_apb_psel(p_sel[PI2c]), .s_apb_penable(penable), .s_apb_pwrite(pwrite),
            .s_apb_pprot(pprot),
        .s_apb_paddr(paddr[11:0]), .s_apb_pwdata(pwdata), .s_apb_pstrb(pstrb),
        .s_apb_pready(p_ready[PI2c]), .s_apb_prdata(p_rdata[PI2c]),
            .s_apb_pslverr(p_slverr[PI2c]),
        .irq(i2c_irq), .scl_i(i2c_scl_i), .scl_oe(i2c_scl_oe), .sda_i(i2c_sda_i),
            .sda_oe(i2c_sda_oe)
    );

    sr_gpio u_gpio (
        .clk(clk), .rst(rst_gpio),
        .s_apb_psel(p_sel[PGpio]), .s_apb_penable(penable), .s_apb_pwrite(pwrite),
            .s_apb_pprot(pprot),
        .s_apb_paddr(paddr[11:0]), .s_apb_pwdata(pwdata), .s_apb_pstrb(pstrb),
        .s_apb_pready(p_ready[PGpio]), .s_apb_prdata(p_rdata[PGpio]),
            .s_apb_pslverr(p_slverr[PGpio]),
        .irq(gpio_irq), .gpio_i(gpio_i), .gpio_o(gpio_o), .gpio_oe(gpio_oe),
        .gpio_pu(gpio_pu), .gpio_pd(gpio_pd), .pwm_i(pwm)
    );

    sr_timer u_timer (
        .clk(clk), .rst(rst_timer),
        .s_apb_psel(p_sel[PTimer]), .s_apb_penable(penable), .s_apb_pwrite(pwrite),
            .s_apb_pprot(pprot),
        .s_apb_paddr(paddr[11:0]), .s_apb_pwdata(pwdata), .s_apb_pstrb(pstrb),
        .s_apb_pready(p_ready[PTimer]), .s_apb_prdata(p_rdata[PTimer]),
            .s_apb_pslverr(p_slverr[PTimer]),
        .irq(timer_irq), .pwm_o(pwm)
    );

    sr_wdt u_wdt (
        .clk(clk), .rst(rst_wdt),
        .s_apb_psel(p_sel[PWdt]), .s_apb_penable(penable), .s_apb_pwrite(pwrite),
            .s_apb_pprot(pprot),
        .s_apb_paddr(paddr[11:0]), .s_apb_pwdata(pwdata), .s_apb_pstrb(pstrb),
        .s_apb_pready(p_ready[PWdt]), .s_apb_prdata(p_rdata[PWdt]),
            .s_apb_pslverr(p_slverr[PWdt]),
        .irq(wdt_irq), .wdt_rst(wdt_rst), .por(reset)
    );

    sr_qspi u_qspi (
        .clk(clk), .rst(rst_qspi),
        .s_apb_psel(p_sel[PQspi]), .s_apb_penable(penable), .s_apb_pwrite(pwrite),
            .s_apb_pprot(pprot),
        .s_apb_paddr(paddr[11:0]), .s_apb_pwdata(pwdata), .s_apb_pstrb(pstrb),
        .s_apb_pready(p_ready[PQspi]), .s_apb_prdata(p_rdata[PQspi]),
            .s_apb_pslverr(p_slverr[PQspi]),
        .irq(qspi_irq),
        .sck(qspi_sck), .csn(qspi_csn), .io_i(qspi_io_i), .io_o(qspi_io_o), .io_oe(qspi_io_oe),
        .hsel(hsel[3]), .hready(hready), .haddr(haddr), .htrans(htrans), .hwrite(hwrite),
            .hsize(hsize),
        .hrdata(hrdata_s[3]), .hreadyout(hreadyout_s[3]), .hresp(hresp_s[3])
    );

    // =====================================================================
    // Wishbone management port: control / status + ITCM loader
    // =====================================================================
    logic        w_psel, w_penable, w_pwrite, w_pready, w_pslverr;
    logic [11:0] w_paddr;
    logic [31:0] w_pwdata, w_prdata;
    logic [3:0]  w_pstrb;
    logic [2:0]  w_pprot;

    sr_wb2apb u_wb2apb (
        .clk(clk), .rst(reset),
        .wbs_cyc_i(wbs_cyc_i), .wbs_stb_i(wbs_stb_i), .wbs_we_i(wbs_we_i), .wbs_sel_i(wbs_sel_i),
        .wbs_adr_i(wbs_adr_i), .wbs_dat_i(wbs_dat_i), .wbs_ack_o(wbs_ack_o), .wbs_dat_o(wbs_dat_o),
        .psel(w_psel), .penable(w_penable), .paddr(w_paddr), .pwrite(w_pwrite), .pwdata(w_pwdata),
        .pstrb(w_pstrb), .pprot(w_pprot), .prdata(w_prdata), .pready(w_pready)
    );

    sr_wbs u_wbs (
        .clk(clk), .rst(reset),
        .s_apb_psel(w_psel), .s_apb_penable(w_penable), .s_apb_pwrite(w_pwrite),
            .s_apb_pprot(w_pprot),
        .s_apb_paddr(w_paddr), .s_apb_pwdata(w_pwdata), .s_apb_pstrb(w_pstrb),
        .s_apb_pready(w_pready), .s_apb_prdata(w_prdata), .s_apb_pslverr(w_pslverr),
        .core_hold(core_hold),
        .st_core_reset(core_rst), .st_halted(dbg_halted), .st_wdt(wdt_seen_q), .st_wfi(core_wfi),
        .ld_req(ld_req), .ld_we(ld_we), .ld_addr(ld_addr), .ld_wdata(ld_wdata),
            .ld_rdata(itcm_p0_rdata)
    );

    // driven by blocks, not needed here: core privilege, DTCM read port 1, Wishbone has no error
    logic unused_top;
    assign unused_top = ^{core_priv, dtcm_p1_rdata, w_pslverr};
endmodule
`default_nettype wire
