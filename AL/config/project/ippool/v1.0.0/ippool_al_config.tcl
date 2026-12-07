#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# ippool — AL overlay (Analog Layout: AL_GEN, AL_LAYOUT, AL_PV, AL_PEX,
# AL_ABSTRACT on sky130A, vendor opensource — Magic / KLayout / Netgen, glayout)
# Sourced after the global project config (and before the PD overlay, which
# carries workarea_path / lib_root / release,* for every discipline). The AL
# exits each phase delivers are project(phase_exits,AL) in the global project
# config: LAYOUT_EXIT (AL_PV) -> PEX_EXIT (AL_PEX) -> ABSTRACT_EXIT (AL_ABSTRACT).
# ═══════════════════════════════════════════════════════════════════════════════

# Analog macros of the pool are qualified against the same rules as the IP-pool
# hard-IP qualification (RTL/utils/oss/ip_pool_hard.py): KLayout sky130A_mr.drc
# with these switches, Magic drc(full), Netgen sky130A_setup. The flow default
# al_pv(oss,drc,klayout_options) (AL_PV_magic_config.tcl) is the same set; a
# block's uc_AL_PV_P0.tcl pins it to the project's with
#   set al_pv(oss,drc,klayout_options) $project(al,drc,klayout_options)
set project(al,drc,klayout_options) {feol true beol true offgrid true floating_met false seal false sram_exclude true}

# Supply pins of the pool's analog macros (port-name globs) — LEF USE POWER /
# GROUND in AL_ABSTRACT: a block's uc_AL_ABSTRACT_P0.tcl sets
#   set al_abstract(oss,power_pins)  $project(al,power_pins)
#   set al_abstract(oss,ground_pins) $project(al,ground_pins)
set project(al,power_pins)  {avdd dvdd vdd* VDD* vccd* vdda* VPWR VPB}
set project(al,ground_pins) {avss dvss vss* VSS* vssd* vssa* VGND VNB}

