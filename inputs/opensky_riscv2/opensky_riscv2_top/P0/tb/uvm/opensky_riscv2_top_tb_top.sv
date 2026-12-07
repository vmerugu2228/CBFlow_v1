`timescale 1ns/1ps
// opensky_riscv2_top_tb_top — testbench top (USER-OWNED: replaces the uvmgen one of the same
// name). Identical to the generated top (clock clk_core 25 ns, active-high reset for 5 clocks,
// every DUT port on the misc interface), plus osr2_tb_ctl_if: the tests can pulse the reset
// pin again (sys_reset: a reset between programs flushes the QSPI XIP line cache, which has no
// registers, and gives every program the same peripheral state; dir_por checks it).
// The POR, RC oscillator and DLL are the pool's behavioural views (views/verilog of
// caravel_simple_por, ef_rc_osc_16m, caravel_dll) compiled with the RTL.

interface osr2_tb_ctl_if (input logic clk);
    logic ext_rst = 1'b0;               // ORed onto the reset pin
endinterface

module opensky_riscv2_top_tb_top;
    import uvm_pkg::*;
    import opensky_riscv2_top_tb_pkg::*;
    logic clk = 0;
    logic rst = 1;                        // active high inside the TB
    always #(12.5) clk = ~clk;            // clk_core: 25 ns
    initial begin repeat (5) @(posedge clk); #1 rst = 0; end
    opensky_riscv2_top_misc_if u_misc_if (clk, rst);
    osr2_tb_ctl_if u_ctl (clk);
    initial u_misc_if.boot_sel = '0;
    initial u_misc_if.dbg_disable = '0;
    initial u_misc_if.ext_irq = '0;
    initial u_misc_if.tck = '0;
    initial u_misc_if.tms = '1;
    initial u_misc_if.tdi = '0;
    initial u_misc_if.uart_rx = '1;
    initial u_misc_if.spi_miso = '0;
    initial u_misc_if.i2c_scl_i = '1;
    initial u_misc_if.i2c_sda_i = '1;
    initial u_misc_if.gpio_i = '1;
    initial u_misc_if.qspi_io_i = '1;
    initial u_misc_if.wbs_cyc_i = '0;
    initial u_misc_if.wbs_stb_i = '0;
    initial u_misc_if.wbs_we_i = '0;
    initial u_misc_if.wbs_sel_i = '0;
    initial u_misc_if.wbs_adr_i = '0;
    initial u_misc_if.wbs_dat_i = '0;
    // Power-up: the analog supply nets are not RTL ports (the PDN drives them), so the TB ramps
    // them inside the DUT: off at t=0, on after 10 ns. The POR model releases DELAY_NS after
    // its supply rises (2-state Verilator needs the 0 -> 1 edge); the RC oscillator runs while
    // powered.
    initial begin
        force dut.u_rst.pd_ana_vdda = 1'b0;    force dut.u_rst.pd_sre2_vpwr = 1'b0;
        force dut.u_rst.pd_ana_vssa = 1'b0;    force dut.u_rst.pd_sre2_vgnd = 1'b0;
        force dut.u_clkgen.pd_ana_vdda = 1'b0; force dut.u_clkgen.pd_sre2_vpwr = 1'b0;
        force dut.u_clkgen.pd_ana_vssa = 1'b0; force dut.u_clkgen.pd_sre2_vgnd = 1'b0;
        #10;
        force dut.u_rst.pd_ana_vdda = 1'b1;    force dut.u_rst.pd_sre2_vpwr = 1'b1;
        force dut.u_clkgen.pd_ana_vdda = 1'b1; force dut.u_clkgen.pd_sre2_vpwr = 1'b1;
    end
    opensky_riscv2_top dut (
        .clk(clk),
        .reset(rst | u_ctl.ext_rst),
        .boot_sel(u_misc_if.boot_sel),
        .dbg_disable(u_misc_if.dbg_disable),
        .ext_irq(u_misc_if.ext_irq),
        .tck(u_misc_if.tck),
        .tms(u_misc_if.tms),
        .tdi(u_misc_if.tdi),
        .tdo(u_misc_if.tdo),
        .tdo_oe(u_misc_if.tdo_oe),
        .uart_tx(u_misc_if.uart_tx),
        .uart_rx(u_misc_if.uart_rx),
        .spi_sck(u_misc_if.spi_sck),
        .spi_mosi(u_misc_if.spi_mosi),
        .spi_miso(u_misc_if.spi_miso),
        .spi_csn(u_misc_if.spi_csn),
        .i2c_scl_i(u_misc_if.i2c_scl_i),
        .i2c_scl_oe(u_misc_if.i2c_scl_oe),
        .i2c_sda_i(u_misc_if.i2c_sda_i),
        .i2c_sda_oe(u_misc_if.i2c_sda_oe),
        .gpio_i(u_misc_if.gpio_i),
        .gpio_o(u_misc_if.gpio_o),
        .gpio_oe(u_misc_if.gpio_oe),
        .gpio_pu(u_misc_if.gpio_pu),
        .gpio_pd(u_misc_if.gpio_pd),
        .qspi_sck(u_misc_if.qspi_sck),
        .qspi_csn(u_misc_if.qspi_csn),
        .qspi_io_i(u_misc_if.qspi_io_i),
        .qspi_io_o(u_misc_if.qspi_io_o),
        .qspi_io_oe(u_misc_if.qspi_io_oe),
        .wbs_cyc_i(u_misc_if.wbs_cyc_i),
        .wbs_stb_i(u_misc_if.wbs_stb_i),
        .wbs_we_i(u_misc_if.wbs_we_i),
        .wbs_sel_i(u_misc_if.wbs_sel_i),
        .wbs_adr_i(u_misc_if.wbs_adr_i),
        .wbs_dat_i(u_misc_if.wbs_dat_i),
        .wbs_ack_o(u_misc_if.wbs_ack_o),
        .wbs_dat_o(u_misc_if.wbs_dat_o)
    );
    initial begin
        uvm_config_db #(virtual opensky_riscv2_top_misc_if)::set(null, "*", "misc_vif", u_misc_if);
        uvm_config_db #(virtual osr2_tb_ctl_if)::set(null, "*", "ctl_vif", u_ctl);
        run_test();
    end
endmodule
