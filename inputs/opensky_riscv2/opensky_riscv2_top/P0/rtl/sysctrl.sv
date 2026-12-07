// sysctrl — opensky_riscv2 system control (spec/periph/sysctrl): APB4 slave at 0x4000_7000 around
// the PeakRDL register block generated from sysctrl_regs.rdl (rtl/gen/sysctrl_regs*.sv).
// GPIO pulls + PWM pin mux, SPI chip selects 3..1 (SPI_CS), core clock source / DLL controls,
// RC oscillator enable, sticky W1C reset-cause bits (set by one-cycle pulses from osr2_rstctrl).
// The register block decodes paddr[4:0] (0x00..0x1C); the rest of the 4 KB page has no
// register: such an
// access completes at once, reads 0, writes nothing, no error (as sr_wbs).
`default_nettype none

module sysctrl
    import sysctrl_regs_pkg::*;
(
    input  wire         clk,            // core clock
    input  wire         rst,            // system reset, synchronous active high
    input  wire         s_apb_psel,
    input  wire         s_apb_penable,
    input  wire         s_apb_pwrite,
    input  wire [2:0]   s_apb_pprot,
    input  wire [11:0]  s_apb_paddr,
    input  wire [31:0]  s_apb_pwdata,
    input  wire [3:0]   s_apb_pstrb,
    output wire         s_apb_pready,
    output wire [31:0]  s_apb_prdata,
    output wire         s_apb_pslverr,
    output wire         pwm0_gpio14,    // PINMUX.pwm0_gpio14
    output wire         pwm1_gpio15,    // PINMUX.pwm1_gpio15
    output wire [15:0]  gpio_pu,
    output wire [15:0]  gpio_pd,
    output wire         clk_sel,        // core clock source request
    input  wire         clk_ok,         // clock switch done (synchronised)
    output wire         dll_en,
    output wire         dll_dco,
    output wire [4:0]   dll_div,
    output wire [25:0]  dll_trim,
    output wire [3:0]   core_div,
    output wire         rcosc_en,
    output wire [2:0]   spi_cs,         // SPI_CS.cs -> spi_csn[3:1] (active low, reset 3'b111)
    input  wire         rc_por,         // reset-cause set pulses (one clk each)
    input  wire         rc_ext,
    input  wire         rc_wdt,
    input  wire         rc_ndm
);
    sysctrl_regs__in_t  hwif_in;
    sysctrl_regs__out_t hwif_out;

    wire        apb_hit = (s_apb_paddr[11:5] == 7'd0);
    wire        reg_pready;
    wire [31:0] reg_prdata;
    wire        reg_pslverr;

    sysctrl_regs u_regs (
        .clk(clk), .rst(rst),
        .s_apb_psel(s_apb_psel & apb_hit),
        .s_apb_penable(s_apb_penable),
        .s_apb_pwrite(s_apb_pwrite),
        .s_apb_pprot(s_apb_pprot),
        .s_apb_paddr(s_apb_paddr[4:0]),
        .s_apb_pwdata(s_apb_pwdata),
        .s_apb_pstrb(s_apb_pstrb),
        .s_apb_pready(reg_pready),
        .s_apb_prdata(reg_prdata),
        .s_apb_pslverr(reg_pslverr),
        .hwif_in(hwif_in), .hwif_out(hwif_out)
    );

    assign s_apb_pready  = apb_hit ? reg_pready  : 1'b1;
    assign s_apb_prdata  = apb_hit ? reg_prdata  : 32'd0;
    assign s_apb_pslverr = apb_hit ? reg_pslverr : 1'b0;

    // ── register fields -> pins / clock glue ──
    assign pwm0_gpio14 = hwif_out.PINMUX.pwm0_gpio14.value;
    assign pwm1_gpio15 = hwif_out.PINMUX.pwm1_gpio15.value;
    assign gpio_pu     = hwif_out.GPIO_PU.pu.value;
    assign gpio_pd     = hwif_out.GPIO_PD.pd.value;
    assign clk_sel     = hwif_out.CLKCTRL.clk_sel.value;
    assign dll_en      = hwif_out.CLKCTRL.dll_en.value;
    assign dll_dco     = hwif_out.CLKCTRL.dll_dco.value;
    assign rcosc_en    = hwif_out.CLKCTRL.rcosc_en.value;
    assign core_div    = hwif_out.CLKCTRL.core_div.value;
    assign dll_div     = hwif_out.DLL_DIV.div.value;
    assign dll_trim    = hwif_out.DLL_TRIM.trim.value;
    assign spi_cs      = hwif_out.SPI_CS.cs.value;

    // ── status / reset cause ──
    assign hwif_in.CLKCTRL.clk_ok.next      = clk_ok;
    assign hwif_in.RESET_CAUSE.por.hwset    = rc_por;
    assign hwif_in.RESET_CAUSE.ext.hwset    = rc_ext;
    assign hwif_in.RESET_CAUSE.wdt.hwset    = rc_wdt;
    assign hwif_in.RESET_CAUSE.ndm.hwset    = rc_ndm;

    // reset-cause values are read by software only
    logic unused_sysctrl;
    assign unused_sysctrl = ^{hwif_out.RESET_CAUSE.por.value, hwif_out.RESET_CAUSE.ext.value,
                              hwif_out.RESET_CAUSE.wdt.value, hwif_out.RESET_CAUSE.ndm.value};
endmodule

`default_nettype wire
