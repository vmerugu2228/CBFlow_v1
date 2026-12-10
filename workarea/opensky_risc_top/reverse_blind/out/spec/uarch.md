# opensky_risc_top — micro-architecture (recovered)

Every structural statement cites file:line of the original RTL.

## 1 Deviations from documents

## 2 Parameters

## 3 Module tree
- (facts) `opensky_risc_top` (opensky_risc_top, 18 flops)
- (facts) `u_ahb2apb` (sr_ahb2apb, 70 flops)
- (facts) `u_bootrom` (sr_bootrom, 10 flops)
- (facts) `u_bus` (sr_bus, 54 flops)
- (facts) `u_clint` (sr_clint, 17 flops)
- (facts) `u_clint.u_regs` (sr_clint_regs, 228 flops)
- (facts) `u_core` (sr_core, 1067 flops)
- (facts) `u_core.g_mul.u_mul` (sr_mul, 0 flops)
- (facts) `u_core.u_add_br` (sr_add, 0 flops)
- (facts) `u_core.u_add_bt` (sr_add, 0 flops)
- (facts) `u_core.u_add_idt` (sr_add, 0 flops)
- (facts) `u_core.u_add_mul` (sr_add, 0 flops)
- (facts) `u_core.u_alu` (sr_alu, 0 flops)
- (facts) `u_core.u_alu.u_add` (sr_add, 0 flops)
- (facts) `u_core.u_alu.u_sub` (sr_add, 0 flops)
- (facts) `u_core.u_csr` (sr_csr, 1081 flops)
- (facts) `u_core.u_decode` (sr_decode, 0 flops)
- (facts) `u_core.u_div` (sr_div, 174 flops)
- (facts) `u_core.u_div.u_neg_a` (sr_add, 0 flops)
- (facts) `u_core.u_div.u_neg_b` (sr_add, 0 flops)
- (facts) `u_core.u_div.u_neg_q` (sr_add, 0 flops)
- (facts) `u_core.u_div.u_neg_r` (sr_add, 0 flops)
- (facts) `u_core.u_div.u_sub` (sr_add, 0 flops)
- (facts) `u_core.u_fetch` (sr_fetch, 105 flops)
- (facts) `u_core.u_pmp_d` (sr_pmp, 0 flops)
- (facts) `u_core.u_pmp_if` (sr_pmp, 0 flops)
- (facts) `u_core.u_regfile` (sr_regfile, 0 flops)
- (facts) `u_core.u_rvc` (sr_rvc, 0 flops)
- (facts) `u_dm` (sr_dm, 264 flops)
- (facts) `u_dtcm_if` (sr_tcm_if, 70 flops)
- (facts) `u_dtm` (sr_dtm, 214 flops)
- (facts) `u_gpio` (sr_gpio, 48 flops)
- (facts) `u_gpio.u_regs` (sr_gpio_regs, 170 flops)
- (facts) `u_i2c` (sr_i2c, 54 flops)
- (facts) `u_i2c.u_regs` (sr_i2c_regs, 105 flops)
- (facts) `u_itcm_if` (sr_tcm_if, 70 flops)
- (facts) `u_plic` (sr_plic, 38 flops)
- (facts) `u_plic.u_regs` (sr_plic_regs, 179 flops)
- (facts) `u_qspi` (sr_qspi, 130 flops)
- (facts) `u_qspi.u_regs` (sr_qspi_regs, 116 flops)
- (facts) `u_spi` (sr_spi, 112 flops)
- (facts) `u_spi.u_regs` (sr_spi_regs, 135 flops)
- (facts) `u_spi.u_rx_fifo` (sr_spi_fifo, 10 flops)
- (facts) `u_spi.u_tx_fifo` (sr_spi_fifo, 10 flops)
- (facts) `u_timer` (sr_timer, 0 flops)
- (facts) `u_timer.u_regs` (sr_timer_regs, 309 flops)
- (facts) `u_uart` (sr_uart, 92 flops)
- (facts) `u_uart.u_regs` (sr_uart_regs, 92 flops)
- (facts) `u_uart.u_rx_fifo` (sr_uart_fifo, 10 flops)
- (facts) `u_uart.u_tx_fifo` (sr_uart_fifo, 10 flops)
- (facts) `u_wb2apb` (sr_wb2apb, 34 flops)
- (facts) `u_wbs` (sr_wbs, 2 flops)
- (facts) `u_wbs.u_regs` (sr_wbs_regs, 88 flops)
- (facts) `u_wdt` (sr_wdt, 39 flops)
- (facts) `u_wdt.u_regs` (sr_wdt_regs, 145 flops)

## 4 Clocks and resets
- (facts) clk (5233 flops)
- (facts) tck (135 flops)
- (facts) tck (2 flops)
- (facts) reset reset sync active-high
- (facts) reset sys_rst sync active-high
- (facts) reset rst_ahb2apb sync active-high
- (facts) reset rst_bootrom sync active-high
- (facts) reset rst_bus sync active-high
- (facts) reset rst_clint sync active-high
- (facts) reset rst_core sync active-high
- (facts) reset reset async active-high
- (facts) reset rst_gpio sync active-high
- (facts) reset rst_i2c sync active-high
- (facts) reset rst_plic sync active-high
- (facts) reset rst_qspi sync active-high
- (facts) reset rst_spi sync active-high
- (facts) reset rst_timer sync active-high
- (facts) reset rst_uart sync active-high
- (facts) reset rst_wdt sync active-high

## 5 Interfaces and cycle contracts

## 6 Datapath / pipeline

## 7 FSMs (state, transitions, outputs)
- (facts) sr_pkg.sv:18 ['alu_op'] ['ALU_ADD', 'ALU_SUB', 'ALU_SLL', 'ALU_SLT', 'ALU_SLTU', 'ALU_XOR', 'ALU_SRL', 'ALU_SRA', 'ALU_OR', 'ALU_AND', '// Zba\n        ALU_SH1ADD', 'ALU_SH2ADD', 'ALU_SH3ADD', '// Zbb\n        ALU_ANDN', 'ALU_ORN', 'ALU_XNOR', 'ALU_CLZ', 'ALU_CTZ', 'ALU_CPOP', 'ALU_MAX', 'ALU_MAXU', 'ALU_MIN', 'ALU_MINU', 'ALU_SEXTB', 'ALU_SEXTH', 'ALU_ZEXTH', 'ALU_ROL', 'ALU_ROR', 'ALU_ORCB', 'ALU_REV8']
- (facts) sr_uart.sv:170 ['tx_state'] ['T_IDLE', '// tx high', 'wait for a character\n        T_START', '// start bit (0)\n        T_DATA', '// data bits', 'LSB first\n        T_PAR', '// parity bit\n        T_STOP      // 1 or 2 stop bits (1)']
- (facts) sr_uart.sv:251 ['rx_state'] ['R_IDLE', '// wait for a falling edge on rx\n        R_START', '// confirm the start bit at mid-bit (tick 8)\n        R_DATA', '// sample each data bit at its middle\n        R_PAR', '// sample the parity bit\n        R_STOP      // sample the first stop bit', 'push the character']
- (facts) sr_spi.sv:112 ['state'] ['S_IDLE', '// chip selects high', 'sck\n        S_SHIFT', '// chip select low; an sck edge every half period\n        S_TRAIL', '// half a period after the last edge; wait for the last miso bit\n        S_HOLD', '// cs_hold: chip select kept low', 'waiting for the next frame\n        S_GAP       // chip select high for half a period']
- (facts) sr_i2c.sv:98 ['state', 'nstate'] ['S_IDLE', '// no command (SCL held low while the bus is owned)\n        S_RS_A', '// repeated start: SCL low', 'SDA released\n        S_ST_B', '// start: SCL released (wait high)', 'SDA released\n        S_ST_C', '// start: SCL high', 'SDA low\n        S_ST_D', '// start: SCL low', 'SDA low\n        S_B_LOW', '// bit:   SCL low', 'SDA\n        S_B_HI1', '// bit:   SCL released (wait high); SDA sampled at the end\n        S_B_HI2', '// bit:   SCL high\n        S_B_LOW2', '// bit:   SCL low\n        S_SP_A', '// stop:  SCL low', 'SDA low\n        S_SP_B', '// stop:  SCL released (wait high)', 'SDA low\n        S_SP_C      // stop:  SCL high', 'SDA released']
- (facts) sr_qspi.sv:108 ['state', 'n_state'] ['S_IDLE', '// no transfer (csn high', 'or low after a keep-CS manual byte)\n        S_CSH', '// line read: csn high for one half period (it was left low)\n        S_CMD', '// line read: command byte', 'io[0]\n        S_ADDR', '// line read: 24-bit address', 'io[0] or io[3:0]\n        S_DUMMY', '// line read: dummy cycles\n        S_DATA', '// line read: 16 data bytes in\n        S_MAN', '// manual byte: out on io[0]', 'in on io[1]\n        S_END', 'wait for the receive pipeline']
- (facts) sr_div.sv:29 ['state_q'] ['D_IDLE', 'D_ABS', 'D_PREP', 'D_RUN', 'D_DONE']
- (facts) sr_mulseq.sv:22 ['state_q'] ['M_IDLE', 'M_RUN', 'M_DONE']
- (facts) sr_core.sv:559 ['mstate_q', 'mstate_n'] ['S_FIRST', 'S_REQ', 'S_RSP', 'S_WR', 'S_WRSP', 'S_FAST']
- (facts) sr_bus.sv:144 ['owner_q'] ['O_DATA', 'O_SBA', 'O_FETCH']
- (facts) sr_ahb2apb.sv:36 ['state_q'] ['B_IDLE', 'B_SETUP', 'B_ACCESS', 'B_ERR', 'B_DATA']
- (facts) sr_dtm.sv:37 ['tap_q', 'tap_n'] ['T_RESET', 'T_IDLE', 'T_SEL_DR', 'T_CAP_DR', 'T_SHIFT_DR', 'T_EX1_DR', 'T_PAUSE_DR', 'T_EX2_DR', 'T_UPD_DR', 'T_SEL_IR', 'T_CAP_IR', 'T_SHIFT_IR', 'T_EX1_IR', 'T_PAUSE_IR', 'T_EX2_IR', 'T_UPD_IR']
- (facts) sr_dm.sv:72 ['cstate_q'] ['C_IDLE', 'C_REG', 'C_REGWAIT', 'C_EXEC', 'C_EXECWAIT']
- (facts) sr_dm.sv:78 ['sbstate_q'] ['SB_IDLE', 'SB_REQ', 'SB_WAIT']
- (facts) sr_wb2apb.sv:29 ['state_q'] ['W_IDLE', 'W_SETUP', 'W_ACCESS', 'W_ACK']

## 8 Memory system (port use per cycle)

## 9 Registers / CSRs

## 10 Interrupts

## 11 Reset values

## 12 Assertions

## 13 Verification plan
