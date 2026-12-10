# facts — opensky_risc_top (top opensky_risc_top)

ports: 38 (221 bits)  modules: 55  flops: 5370

## clocks (flop clock nets)
- clk posedge, 5233 flops
- tck posedge, 135 flops
- tck negedge, 2 flops

## resets
- reset sync active-high, 472 flops
- sys_rst sync active-high, 2 flops  (internal)
- rst_ahb2apb sync active-high, 70 flops  (internal)
- rst_bootrom sync active-high, 10 flops  (internal)
- rst_bus sync active-high, 54 flops  (internal)
- rst_clint sync active-high, 245 flops  (internal)
- rst_core sync active-high, 1276 flops  (internal)
- reset async active-high, 137 flops
- rst_gpio sync active-high, 218 flops  (internal)
- rst_i2c sync active-high, 159 flops  (internal)
- rst_plic sync active-high, 212 flops  (internal)
- rst_qspi sync active-high, 246 flops  (internal)
- rst_spi sync active-high, 267 flops  (internal)
- rst_timer sync active-high, 309 flops  (internal)
- rst_uart sync active-high, 184 flops  (internal)
- rst_wdt sync active-high, 178 flops  (internal)
- 30 flops with a sync reset merged from logic (reset | clear) — read the RTL

## memories
- u_dtcm_0: sky130_sram_1kbyte_1rw1r_32x256_8
- u_dtcm_1: sky130_sram_1kbyte_1rw1r_32x256_8
- u_dtcm_2: sky130_sram_1kbyte_1rw1r_32x256_8
- u_dtcm_3: sky130_sram_1kbyte_1rw1r_32x256_8
- u_dtcm_4: sky130_sram_1kbyte_1rw1r_32x256_8
- u_dtcm_5: sky130_sram_1kbyte_1rw1r_32x256_8
- u_dtcm_6: sky130_sram_1kbyte_1rw1r_32x256_8
- u_dtcm_7: sky130_sram_1kbyte_1rw1r_32x256_8
- u_itcm_0: sky130_sram_1kbyte_1rw1r_32x256_8
- u_itcm_1: sky130_sram_1kbyte_1rw1r_32x256_8
- u_itcm_2: sky130_sram_1kbyte_1rw1r_32x256_8
- u_itcm_3: sky130_sram_1kbyte_1rw1r_32x256_8
- u_itcm_4: sky130_sram_1kbyte_1rw1r_32x256_8
- u_itcm_5: sky130_sram_1kbyte_1rw1r_32x256_8
- u_itcm_6: sky130_sram_1kbyte_1rw1r_32x256_8
- u_itcm_7: sky130_sram_1kbyte_1rw1r_32x256_8
- inferred u_core.u_fetch.aq_q: 3x30 (3R/8W)
- inferred u_core.u_fetch.buf_data_q: 4x32 (5R/8W)
- inferred u_core.u_fetch.buf_err_q: 4x1 (5R/8W)
- inferred u_core.u_regfile.regs: 31x32 (2R/31W)
- inferred u_qspi.line: 4x128 (5R/1W)
- inferred u_qspi.tag: 4x20 (8R/5W)
- inferred u_spi.u_rx_fifo.mem: 8x32 (1R/1W)
- inferred u_spi.u_tx_fifo.mem: 8x32 (1R/1W)
- inferred u_timer.psc: 2x16 (4R/6W)
- inferred u_uart.u_rx_fifo.mem: 8x8 (1R/1W)
- inferred u_uart.u_tx_fifo.mem: 8x8 (1R/1W)

## interface candidates

## FSM candidates
- sr_pkg.sv:18 ['alu_op'] alu_op_e 30 states
- sr_uart.sv:170 ['tx_state'] tx_state_t 7 states
- sr_uart.sv:251 ['rx_state'] rx_state_t 6 states
- sr_spi.sv:112 ['state'] state_t 7 states
- sr_i2c.sv:98 ['state', 'nstate'] state_t 20 states
- sr_qspi.sv:108 ['state', 'n_state'] state_e 13 states
- sr_div.sv:29 ['state_q'] state_e 5 states
- sr_mulseq.sv:22 ['state_q'] state_e 3 states
- sr_core.sv:559 ['mstate_q', 'mstate_n'] mstate_e 6 states
- sr_bus.sv:144 ['owner_q'] owner_e 3 states
- sr_ahb2apb.sv:36 ['state_q'] state_e 5 states
- sr_dtm.sv:37 ['tap_q', 'tap_n'] tap_e 16 states
- sr_dm.sv:72 ['cstate_q'] cstate_e 5 states
- sr_dm.sv:78 ['sbstate_q'] sbstate_e 3 states
- sr_wb2apb.sv:29 ['state_q'] state_e 4 states

## module tree
- opensky_risc_top (opensky_risc_top) flops 18
- u_ahb2apb (sr_ahb2apb) flops 70
- u_bootrom (sr_bootrom) flops 10
- u_bus (sr_bus) flops 54
- u_clint (sr_clint) flops 17
- u_clint.u_regs (sr_clint_regs) flops 228
- u_core (sr_core) flops 1067
- u_core.g_mul.u_mul (sr_mul) flops 0
- u_core.u_add_br (sr_add) flops 0
- u_core.u_add_bt (sr_add) flops 0
- u_core.u_add_idt (sr_add) flops 0
- u_core.u_add_mul (sr_add) flops 0
- u_core.u_alu (sr_alu) flops 0
- u_core.u_alu.u_add (sr_add) flops 0
- u_core.u_alu.u_sub (sr_add) flops 0
- u_core.u_csr (sr_csr) flops 1081
- u_core.u_decode (sr_decode) flops 0
- u_core.u_div (sr_div) flops 174
- u_core.u_div.u_neg_a (sr_add) flops 0
- u_core.u_div.u_neg_b (sr_add) flops 0
- u_core.u_div.u_neg_q (sr_add) flops 0
- u_core.u_div.u_neg_r (sr_add) flops 0
- u_core.u_div.u_sub (sr_add) flops 0
- u_core.u_fetch (sr_fetch) flops 105
- u_core.u_pmp_d (sr_pmp) flops 0
- u_core.u_pmp_if (sr_pmp) flops 0
- u_core.u_regfile (sr_regfile) flops 0
- u_core.u_rvc (sr_rvc) flops 0
- u_dm (sr_dm) flops 264
- u_dtcm_if (sr_tcm_if) flops 70
- u_dtm (sr_dtm) flops 214
- u_gpio (sr_gpio) flops 48
- u_gpio.u_regs (sr_gpio_regs) flops 170
- u_i2c (sr_i2c) flops 54
- u_i2c.u_regs (sr_i2c_regs) flops 105
- u_itcm_if (sr_tcm_if) flops 70
- u_plic (sr_plic) flops 38
- u_plic.u_regs (sr_plic_regs) flops 179
- u_qspi (sr_qspi) flops 130
- u_qspi.u_regs (sr_qspi_regs) flops 116
- u_spi (sr_spi) flops 112
- u_spi.u_regs (sr_spi_regs) flops 135
- u_spi.u_rx_fifo (sr_spi_fifo) flops 10
- u_spi.u_tx_fifo (sr_spi_fifo) flops 10
- u_timer (sr_timer) flops 0
- u_timer.u_regs (sr_timer_regs) flops 309
- u_uart (sr_uart) flops 92
- u_uart.u_regs (sr_uart_regs) flops 92
- u_uart.u_rx_fifo (sr_uart_fifo) flops 10
- u_uart.u_tx_fifo (sr_uart_fifo) flops 10
- u_wb2apb (sr_wb2apb) flops 34
- u_wbs (sr_wbs) flops 2
- u_wbs.u_regs (sr_wbs_regs) flops 88
- u_wdt (sr_wdt) flops 39
- u_wdt.u_regs (sr_wdt_regs) flops 145

## SDC: 2 clock(s), 0 generated, 2 input / 2 output delays, 3 false paths
- clk_core 20.0 ns on clk
- clk_jtag 100.0 ns on tck

## UPF: 1 domain(s), 0 isolation, 0 level shifters, 0 switches
- PD_SRE1 ['.'] {'power': 'VPWR', 'ground': 'VGND'}

## documents
- core_if.md: copied
