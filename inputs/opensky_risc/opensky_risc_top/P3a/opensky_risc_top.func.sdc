# opensky_risc_top functional constraints (design spec section 8 "Constraints"; uarch.md section 8)
# P3a: clk_core 40 MHz (25 ns, was 50 MHz / 20 ns in P3) — user, 2026-12-01: P3 RTL unchanged,
# 20 % lower frequency to close the routed timing (P3 routed WNS -3.06 ns at 20 ns)
# Hand-written: the spec tool does not generate IO delays / crossings for a two-clock block.

# ---- clocks
create_clock -name clk_core -period 25.000 [get_ports clk]        ;# 40 MHz signoff at ss (P3a)
create_clock -name clk_jtag -period 100.000 [get_ports tck]       ;# <= 10 MHz, asynchronous
set_clock_uncertainty 0.250 [get_clocks clk_core]                 ;# post-CTS (0.5 pre-CTS)
set_clock_uncertainty 0.500 [get_clocks clk_jtag]

# ---- the only clock crossing: JTAG DTM <-> debug module (toggle handshake + 2-flop
# synchronisers, data bundle held stable). Not cut: every crossing path is bounded by
# one clk_core period so the bundle settles before its toggle is synchronised.
set_max_delay 25.000 -from [get_clocks clk_jtag] -to [get_clocks clk_core]
set_max_delay 25.000 -from [get_clocks clk_core] -to [get_clocks clk_jtag]
# The two clocks are asynchronous: their phase is arbitrary, so a hold check between them
# means nothing (the synchronisers take care of it) — only the setup bound above is timed.
set_false_path -hold -from [get_clocks clk_jtag] -to [get_clocks clk_core]
set_false_path -hold -from [get_clocks clk_core] -to [get_clocks clk_jtag]

# ---- IO: 40 % of the period for external interfaces
set core_in  [get_ports {reset boot_sel dbg_disable ext_irq uart_rx spi_miso i2c_scl_i i2c_sda_i
                         gpio_i[*] qspi_io_i[*] wbs_cyc_i wbs_stb_i wbs_we_i wbs_sel_i[*] wbs_adr_i[*] wbs_dat_i[*]}]
set core_out [get_ports {uart_tx spi_sck spi_mosi spi_csn[*] i2c_scl_oe i2c_sda_oe gpio_o[*] gpio_oe[*]
                         gpio_pu[*] gpio_pd[*] qspi_sck qspi_csn qspi_io_o[*] qspi_io_oe[*] wbs_ack_o wbs_dat_o[*]}]
set_input_delay  10.000 -clock clk_core $core_in
set_output_delay 10.000 -clock clk_core $core_out
set_input_delay  40.000 -clock clk_jtag [get_ports {tms tdi}]
set_output_delay 40.000 -clock clk_jtag [get_ports {tdo tdo_oe}]

# ---- static straps (tied at board level, never toggle in operation)
set_false_path -from [get_ports {boot_sel dbg_disable}]

# ---- design rules
set_max_transition 1.500 [current_design]
set_max_fanout 16 [current_design]
set_load 0.033 [all_outputs]
