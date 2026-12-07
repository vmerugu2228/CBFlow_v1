#!/usr/bin/env tclsh
# =============================================================================
# CBflow Project Configuration — ippool
# GLOBAL layer (cross-discipline identity)
#
# Open-source RTL-to-GDS proof project: SkyWater SKY130 (sky130A,
# sky130_fd_sc_hd) with the "opensource" vendor tool stack — Yosys,
# OpenROAD, OpenSTA, Magic, Netgen, KLayout — run through global/bin/cbflow-oss.
# =============================================================================

set project(name)            "ippool"
set project(phases)          {P0}
set project(current_phase)   "P0"

# ── Power grid — FP builds the PDN when enabled. false (per block / run in its
# user_config) keeps supplies as logical nets only, no grid shapes, power
# checks skipped — signal-routing bring-up.
set project(pdn,enable)              true

# ── DFT (scan) — SYNTH inserts scan chains when enabled (OpenROAD DFT in the
# open-source flow). A block / run turns it off with project(dft,enable) false
# in its user_config or override_config.tcl.
set project(dft,enable)              false
set project(dft,max_chain_length)    100       ;# scan flops per chain
set project(dft,clock_mixing)        no_mix    ;# no_mix | clock_mix
set project(dft,scan_enable_pattern) scan_enable_*   ;# ports DFT adds (SDC case analysis)
# Exits each phase delivers (order from MILESTONE_ORDER in PD release_config.tcl).
# Drives the schedule, the SmartGrid publish order and the default release tag
# (release tag = exit name unless project(release,tag) is set).
set project(phase_exits) {
    P0 {}
}
# Per-discipline exit plans: project(phase_exits,<DISC>) — exits of that
# discipline (milestone_info(discipline)) each phase delivers, in release order
# (the exit-order gate checks them within the discipline; the PD plan above is
# not affected). DV: TB setup + M1 / M2 close in P1, M3 / M4 + DV sign-off in
# P2; P3 (the spec-to-GDS pilot) runs the whole DV ladder.
set project(phase_exits,DV) {
    P0 {}
}

# Spec-to-GDS sign-off chain (workarea/run_spec2gds.sh <block> <phase>):
# project(signoff_chain,<phase>) — stages in order; a stage is a list of
# "<step> <release tag>" pairs that run in parallel. <step> names the block's
# user config workarea/<block>/uc_<step>_<phase>.tcl (or uc_<step>_<tool>_<phase>.tcl);
# the step passes when its run passes and releases <tag> (RELEASE_COMPLETE,
# newer than the step's start). The chain stops after a stage with a failure.
# project(signoff_chain,bypass) — "<step> {<nodes>}": stages the open-source
# flow does not support, bypassed after (re)creating the run.
set project(version)         "1.0"
set project(cbflow_release)  "v2.1.0"
set project(description)     "CBflow IP-pool qualification project: one block per qualified pool IP configuration (RTL_SPEC -> RTL_LINT -> SYNTH on sky130)"
set project(owner)           "vmerugu"
set project(contact)         "info@smartsocs.com"

set project(technology)      "skywater_130nm"
set project(vt_flavors)      "svt"
set project(top_module)      "ippool_top"

# SDC modes (file naming: <design_name>.<mode>.sdc)
set project(sdc_modes)        {func}
set project(default_sdc_mode) "func"

# Power & ground nets (sky130_fd_sc_hd pins: VPWR/VPB, VGND/VNB)
set project(power,vdd_net) "VPWR"
set project(power,vss_net) "VGND"
set project(power,vdd_pin) "VPWR"
set project(power,vss_pin) "VGND"

# Chip rail cycle for the hierarchical power grid: every block that exports
# horizontal-strap power pins (DL2) carries ALL of these nets in this order,
# so the DL1 straps abut the same net on every DL2 macro. Nets a block does
# not use are feedthrough rails (declared as supply ports in its UPF).
set project(power,rail_nets) {VPWR VGND VPWR_GCD VPWR_MAC}

set project(tapeout_date)  "2027-12-31"
set project(analog_blocks) ""

# Physical hierarchy — built bottom-up: each DL3 block is hardened first
# (GDS + abstract LEF + timing lib), each DL2 integrates its DL3 children as
# hard macros, and the DL1 chip integrates the DL2 subsystems.
set project(design_hierarchy) {
    ippool_top {
        description "pool container (never built)"
        level       "DL1"
        parent      ""
        children    {ipq_common_cells_fifo_v3 sky130_ef_ip__rc_osc_500k
                     ipq_canakari_can2 ipq_cf_i2c_cf_i2c_apb ipq_cf_ip_util_cf_util_fifo ipq_cf_tmr32_cf_tmr32_apb ipq_cf_uart_cf_uart_apb ipq_common_cells_cdc_fifo_gray ipq_common_cells_rr_arb_tree ipq_cv32e40p_cv32e40p_core ipq_cv32e40x_cv32e40x_core ipq_cve2_cve2_core ipq_ef_psram_ctrl_ef_psram_ctrl_ahbl ipq_ef_qspi_xip_ctrl_ef_qspi_xip_ctrl_ahbl ipq_ibex_ibex_core ipq_ot_aes_ot_aes ipq_ot_aes_ot_aes_masked ipq_ot_aon_timer_ot_aon_timer ipq_ot_gpio_ot_gpio ipq_ot_hmac_ot_hmac ipq_ot_i2c_ot_i2c ipq_ot_prim_prim_fifo_sync ipq_ot_prim_prim_fifo_async ipq_ot_prim_prim_lfsr ipq_ot_prim_prim_crc32 ipq_ot_pwm_ot_pwm ipq_ot_rv_timer_ot_rv_timer ipq_ot_spi_host_ot_spi_host ipq_ot_tlul_tlul_adapter_reg ipq_ot_tlul_tlul_adapter_host ipq_ot_tlul_tlul_socket_1n ipq_ot_tlul_tlul_adapter_sram ipq_ot_uart_ot_uart ipq_ot_usbdev_ot_usbdev ipq_picorv32_picorv32 ipq_picorv32_picorv32_axi ipq_pulp_apb_apb_demux ipq_pulp_apb_apb_cdc ipq_pulp_apb_adv_timer_apb_adv_timer ipq_pulp_apb_gpio_apb_gpio ipq_pulp_apb_uart_apb_uart ipq_pulp_axi_axi_xbar ipq_pulp_axi_axi_lite_xbar ipq_pulp_axi_axi_cdc ipq_pulp_axi_axi_lite_to_apb ipq_pulp_axi_axi_to_axi_lite ipq_pulp_clic_clic_apb ipq_pulp_clint_clint ipq_pulp_hyperbus_hyperbus_synchronous ipq_pulp_idma_idma_backend_rw_axi ipq_pulp_obi_obi_xbar ipq_pulp_obi_peripherals_obi_uart ipq_pulp_opentitan_peripherals_pulp_ot_gpio ipq_pulp_opentitan_peripherals_pulp_ot_rv_plic ipq_pulp_opentitan_peripherals_pulp_ot_spi_host ipq_pulp_opentitan_peripherals_pulp_ot_i2c ipq_pulp_register_interface_apb_to_reg ipq_pulp_register_interface_reg_to_apb ipq_pulp_register_interface_axi_lite_to_reg ipq_pulp_register_interface_periph_to_reg ipq_pulp_register_interface_reg_to_mem ipq_pulp_register_interface_reg_demux ipq_pulp_register_interface_reg_cdc ipq_pulp_register_interface_reg_cut ipq_riscv_dbg_dm_top ipq_riscv_dbg_dmi_jtag ipq_secworks_aes_aes_core ipq_secworks_aes_aes ipq_secworks_chacha_chacha_core ipq_secworks_sha256_sha256_core ipq_secworks_sha256_sha256 ipq_secworks_sha512_sha512_core ipq_secworks_sha512_sha512 ipq_serv_serv_rf_top ipq_serv_serv_synth_wrapper ipq_tech_cells_generic_tc_clk_gating ipq_veer_ahb_bridges_ahb_to_axi4 ipq_veer_ahb_bridges_axi4_to_ahb ipq_verilog_axi_axi_crossbar ipq_verilog_axi_axil_interconnect ipq_verilog_axi_axi_fifo ipq_verilog_axi_axil_cdc ipq_verilog_axi_axi_ram ipq_verilog_axis_axis_fifo ipq_verilog_axis_axis_async_fifo ipq_verilog_axis_axis_arb_mux ipq_verilog_ethernet_eth_mac_1g ipq_verilog_i2c_i2c_master ipq_verilog_i2c_i2c_slave ipq_verilog_i2c_i2c_master_axil ipq_verilog_uart_uart ipq_verilog_wishbone_wb_mux_2 ipq_verilog_wishbone_wb_ram ipq_vexriscv_vexriscv_mindebug ipq_wb_intercon_wb_mux ipq_wb_intercon_wb_data_resize ipq_wb2axip_afifo ipq_wb2axip_skidbuffer ipq_wb2axip_axilxbar ipq_wb2axip_wbxbar ipq_wb2axip_axi2axilite}
    }
    ipq_common_cells_fifo_v3 {
        description "common_cells fifo_v3 32x8 qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    sky130_ef_ip__rc_osc_500k {
        description "AD / AL pilot: 500 kHz RC oscillator (pool analog IP ef_rc_osc_500k)"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_canakari_can2 {
        description "canakari 0.0.0-20231122-ga0305eb4ac7e can2 qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_cf_i2c_cf_i2c_apb {
        description "cf_i2c v2.0.0 cf_i2c_apb qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_cf_ip_util_cf_util_fifo {
        description "cf_ip_util v1.0.0 cf_util_fifo qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_cf_tmr32_cf_tmr32_apb {
        description "cf_tmr32 v2.1.0 cf_tmr32_apb qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_cf_uart_cf_uart_apb {
        description "cf_uart v2.0.2 cf_uart_apb qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_common_cells_cdc_fifo_gray {
        description "common_cells v1.40.0 cdc_fifo_gray qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_common_cells_rr_arb_tree {
        description "common_cells v1.40.0 rr_arb_tree qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_cv32e40p_cv32e40p_core {
        description "cv32e40p v1.8.3 cv32e40p_core qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_cv32e40x_cv32e40x_core {
        description "cv32e40x 0.10.0 cv32e40x_core qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_cve2_cve2_core {
        description "cve2 0.0.0-20261009-gd7f21568028a cve2_core qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ef_psram_ctrl_ef_psram_ctrl_ahbl {
        description "ef_psram_ctrl v1.0.8 ef_psram_ctrl_ahbl qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ef_qspi_xip_ctrl_ef_qspi_xip_ctrl_ahbl {
        description "ef_qspi_xip_ctrl v1.1.0 ef_qspi_xip_ctrl_ahbl qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ibex_ibex_core {
        description "ibex v2.1.0 ibex_core qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_aes_ot_aes {
        description "ot_aes 1.0.0 ot_aes qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_aes_ot_aes_masked {
        description "ot_aes 1.0.0 ot_aes_masked qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_aon_timer_ot_aon_timer {
        description "ot_aon_timer 1.0.0 ot_aon_timer qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_gpio_ot_gpio {
        description "ot_gpio 1.0.0 ot_gpio qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_hmac_ot_hmac {
        description "ot_hmac 1.0.0 ot_hmac qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_i2c_ot_i2c {
        description "ot_i2c 1.0.0 ot_i2c qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_prim_prim_fifo_sync {
        description "ot_prim 1.0.0 prim_fifo_sync qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_prim_prim_fifo_async {
        description "ot_prim 1.0.0 prim_fifo_async qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_prim_prim_lfsr {
        description "ot_prim 1.0.0 prim_lfsr qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_prim_prim_crc32 {
        description "ot_prim 1.0.0 prim_crc32 qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_pwm_ot_pwm {
        description "ot_pwm 1.0.0 ot_pwm qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_rv_timer_ot_rv_timer {
        description "ot_rv_timer 1.0.0 ot_rv_timer qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_spi_host_ot_spi_host {
        description "ot_spi_host 1.0.0 ot_spi_host qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_tlul_tlul_adapter_reg {
        description "ot_tlul 1.0.0 tlul_adapter_reg qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_tlul_tlul_adapter_host {
        description "ot_tlul 1.0.0 tlul_adapter_host qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_tlul_tlul_socket_1n {
        description "ot_tlul 1.0.0 tlul_socket_1n qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_tlul_tlul_adapter_sram {
        description "ot_tlul 1.0.0 tlul_adapter_sram qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_uart_ot_uart {
        description "ot_uart 1.0.0 ot_uart qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_ot_usbdev_ot_usbdev {
        description "ot_usbdev 1.0.0 ot_usbdev qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_picorv32_picorv32 {
        description "picorv32 0.0.0-20260907-gef203c2b0a3f picorv32 qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_picorv32_picorv32_axi {
        description "picorv32 0.0.0-20260907-gef203c2b0a3f picorv32_axi qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_apb_apb_demux {
        description "pulp_apb v0.2.4 apb_demux qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_apb_apb_cdc {
        description "pulp_apb v0.2.4 apb_cdc qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_apb_adv_timer_apb_adv_timer {
        description "pulp_apb_adv_timer v1.0.4 apb_adv_timer qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_apb_gpio_apb_gpio {
        description "pulp_apb_gpio 0.0.0-20210510-gf82caeb7f7d8 apb_gpio qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_apb_uart_apb_uart {
        description "pulp_apb_uart v0.2.3 apb_uart qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_axi_axi_xbar {
        description "pulp_axi v0.39.11 axi_xbar qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_axi_axi_lite_xbar {
        description "pulp_axi v0.39.11 axi_lite_xbar qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_axi_axi_cdc {
        description "pulp_axi v0.39.11 axi_cdc qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_axi_axi_lite_to_apb {
        description "pulp_axi v0.39.11 axi_lite_to_apb qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_axi_axi_to_axi_lite {
        description "pulp_axi v0.39.11 axi_to_axi_lite qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_clic_clic_apb {
        description "pulp_clic v3.1.0 clic_apb qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_clint_clint {
        description "pulp_clint v0.3.0 clint qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_hyperbus_hyperbus_synchronous {
        description "pulp_hyperbus v0.1.0 hyperbus_synchronous qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_idma_idma_backend_rw_axi {
        description "pulp_idma v0.6.5 idma_backend_rw_axi qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_obi_obi_xbar {
        description "pulp_obi v0.1.7 obi_xbar qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_obi_peripherals_obi_uart {
        description "pulp_obi_peripherals v0.1.1 obi_uart qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_opentitan_peripherals_pulp_ot_gpio {
        description "pulp_opentitan_peripherals v0.4.0 pulp_ot_gpio qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_opentitan_peripherals_pulp_ot_rv_plic {
        description "pulp_opentitan_peripherals v0.4.0 pulp_ot_rv_plic qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_opentitan_peripherals_pulp_ot_spi_host {
        description "pulp_opentitan_peripherals v0.4.0 pulp_ot_spi_host qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_opentitan_peripherals_pulp_ot_i2c {
        description "pulp_opentitan_peripherals v0.4.0 pulp_ot_i2c qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_register_interface_apb_to_reg {
        description "pulp_register_interface v0.4.7 apb_to_reg qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_register_interface_reg_to_apb {
        description "pulp_register_interface v0.4.7 reg_to_apb qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_register_interface_axi_lite_to_reg {
        description "pulp_register_interface v0.4.7 axi_lite_to_reg qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_register_interface_periph_to_reg {
        description "pulp_register_interface v0.4.7 periph_to_reg qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_register_interface_reg_to_mem {
        description "pulp_register_interface v0.4.7 reg_to_mem qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_register_interface_reg_demux {
        description "pulp_register_interface v0.4.7 reg_demux qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_register_interface_reg_cdc {
        description "pulp_register_interface v0.4.7 reg_cdc qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_pulp_register_interface_reg_cut {
        description "pulp_register_interface v0.4.7 reg_cut qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_riscv_dbg_dm_top {
        description "riscv_dbg v0.10.1 dm_top qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_riscv_dbg_dmi_jtag {
        description "riscv_dbg v0.10.1 dmi_jtag qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_secworks_aes_aes_core {
        description "secworks_aes 0.0.0-20261201-g422caf0c7099 aes_core qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_secworks_aes_aes {
        description "secworks_aes 0.0.0-20261201-g422caf0c7099 aes qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_secworks_chacha_chacha_core {
        description "secworks_chacha 0.0.0-20261201-gd4626d1b21a0 chacha_core qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_secworks_sha256_sha256_core {
        description "secworks_sha256 v1.0.0 sha256_core qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_secworks_sha256_sha256 {
        description "secworks_sha256 v1.0.0 sha256 qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_secworks_sha512_sha512_core {
        description "secworks_sha512 0.0.0-20261201-g24b048915205 sha512_core qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_secworks_sha512_sha512 {
        description "secworks_sha512 0.0.0-20261201-g24b048915205 sha512 qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_serv_serv_rf_top {
        description "serv 0.0.0-20260825-gf200eb2ed7b6 serv_rf_top qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_serv_serv_synth_wrapper {
        description "serv 0.0.0-20260825-gf200eb2ed7b6 serv_synth_wrapper qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_tech_cells_generic_tc_clk_gating {
        description "tech_cells_generic v0.2.14 tc_clk_gating qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_veer_ahb_bridges_ahb_to_axi4 {
        description "veer_ahb_bridges 0.0.0-20261201-g4f4887eef617 ahb_to_axi4 qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_veer_ahb_bridges_axi4_to_ahb {
        description "veer_ahb_bridges 0.0.0-20261201-g4f4887eef617 axi4_to_ahb qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_verilog_axi_axi_crossbar {
        description "verilog_axi 0.0.0-20250227-g516bd5dadc33 axi_crossbar qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_verilog_axi_axil_interconnect {
        description "verilog_axi 0.0.0-20250227-g516bd5dadc33 axil_interconnect qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_verilog_axi_axi_fifo {
        description "verilog_axi 0.0.0-20250227-g516bd5dadc33 axi_fifo qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_verilog_axi_axil_cdc {
        description "verilog_axi 0.0.0-20250227-g516bd5dadc33 axil_cdc qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_verilog_axi_axi_ram {
        description "verilog_axi 0.0.0-20250227-g516bd5dadc33 axi_ram qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_verilog_axis_axis_fifo {
        description "verilog_axis 0.0.0-20250227-g48ff7a7e2ef7 axis_fifo qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_verilog_axis_axis_async_fifo {
        description "verilog_axis 0.0.0-20250227-g48ff7a7e2ef7 axis_async_fifo qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_verilog_axis_axis_arb_mux {
        description "verilog_axis 0.0.0-20250227-g48ff7a7e2ef7 axis_arb_mux qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_verilog_ethernet_eth_mac_1g {
        description "verilog_ethernet 0.0.0-20250227-g77320a9471d1 eth_mac_1g qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_verilog_i2c_i2c_master {
        description "verilog_i2c 0.0.0-20250227-ga65be4045e89 i2c_master qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_verilog_i2c_i2c_slave {
        description "verilog_i2c 0.0.0-20250227-ga65be4045e89 i2c_slave qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_verilog_i2c_i2c_master_axil {
        description "verilog_i2c 0.0.0-20250227-ga65be4045e89 i2c_master_axil qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_verilog_uart_uart {
        description "verilog_uart 0.0.0-20250227-g1b867e53af73 uart qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_verilog_wishbone_wb_mux_2 {
        description "verilog_wishbone 0.0.0-20210603-gd1fa24a0e563 wb_mux_2 qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_verilog_wishbone_wb_ram {
        description "verilog_wishbone 0.0.0-20210603-gd1fa24a0e563 wb_ram qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_vexriscv_vexriscv_mindebug {
        description "vexriscv 2026.08 vexriscv_mindebug qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_wb_intercon_wb_mux {
        description "wb_intercon v1.4.2 wb_mux qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_wb_intercon_wb_data_resize {
        description "wb_intercon v1.4.2 wb_data_resize qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_wb2axip_afifo {
        description "wb2axip 0.0.0-20260602-g2e8d3bc2d26d afifo qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_wb2axip_skidbuffer {
        description "wb2axip 0.0.0-20260602-g2e8d3bc2d26d skidbuffer qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_wb2axip_axilxbar {
        description "wb2axip 0.0.0-20260602-g2e8d3bc2d26d axilxbar qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_wb2axip_wbxbar {
        description "wb2axip 0.0.0-20260602-g2e8d3bc2d26d wbxbar qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
    ipq_wb2axip_axi2axilite {
        description "wb2axip 0.0.0-20260602-g2e8d3bc2d26d axi2axilite qualification block"
        level       "DL2"
        parent      "ippool_top"
        children    {}
    }
}
set project(valid_design_names) [dict keys $project(design_hierarchy)]

# Derived: DL2 subsystems of design_hierarchy.
set _blk_list {}
dict for {_blk _spec} $project(design_hierarchy) {
    if {[dict exists $_spec level] && [dict get $_spec level] eq "DL2"} {
        lappend _blk_list $_blk
    }
}
set project(block_list) $_blk_list
unset _blk_list _blk _spec
set project(phase_exits,DFT) {
    P0 {}
}
set project(phase_exits,RTL) {
    P0 {SPEC_EXIT LINT_SIGNOFF}
}
set project(phase_exits,AD) {
    P0 {AD_SPEC_EXIT SCHEMATIC_SIGNOFF MODEL_EXIT ANALOG_SIGNOFF}
}
set project(phase_exits,AL) {
    P0 {LAYOUT_EXIT PEX_EXIT ABSTRACT_EXIT}
}
