#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# AL_PV — Open-source tool configuration (vendor opensource, tool magic)
# Sourced from AL_PV_config.tcl when al_pv(tool,name) = magic.
# Command files: AL/cmds/AL_PV/opensource/magic/v1.0.0/
#
# DRC  : KLayout sky130A_mr.drc (tech(klayout,drc)) with the PV options
#        (al_pv(oss,drc,klayout_options)) — drc1; Magic drc style
#        al_pv(oss,drc,style) (drc(full)) — drc_full1. Both counted per rule.
# LVS  : Magic extraction (ext2spice lvs) of the GDS vs the AD_SCHEMATIC LVS
#        netlist with Netgen (tech(netgen,setup)); PDK diodes written as SPICE
#        D elements normalised to subcircuit calls, sky130_fd_sc_* SPICE libs
#        read first into circuit 2 for std cells the netlist does not define.
# Gate : 0 open DRC after waivers (al_pv(oss,waivers) YAML: rule, reason,
#        owner, expires [, engine]) and al_pv(signoff,lvs_pass) on the Netgen
#        final result. Exit LAYOUT_EXIT.
# ═══════════════════════════════════════════════════════════════════════════════

array set al_pv {
    tool,vendor   "opensource"
    tool,name     "magic"
    tool,version  "v1.0.0"
    tool,args     ""
}

# ┌─ Tool binary per stage (oss_tclsh drivers exec klayout / magic / netgen) ──┐
array set al_pv {
    oss,tool,drc          "oss_tclsh"
    oss,tool,drc_full     "oss_tclsh"
    oss,tool,lvs          "oss_tclsh"
    oss,tool,waiver_apply "oss_tclsh"
    oss,tool,signoff      "oss_tclsh"
    oss,tool,release_data "oss_tclsh"
}

# ┌─ DRC / LVS options ─────────────────────────────────────────────────────────┐
# oss,top: layout top cell (default flow(design_name)).
# oss,drc,klayout_options: sky130A_mr.drc switches (-rd key=value) — the PV
# flow's / IP-pool qualification's set. oss,drc,style: Magic DRC style.
# oss,waivers: DRC waiver YAML ("" = none). oss,lvs,extra_netlists: further
# SPICE netlists read into the schematic side (sub-blocks the LVS netlist
# instantiates without defining).
array set al_pv {
    oss,top                      ""
    oss,drc,klayout_threads      4
    oss,drc,klayout_options      {feol true beol true offgrid true floating_met false seal false sram_exclude true}
    oss,drc,style                "drc(full)"
    oss,waivers                  ""
    oss,lvs,extra_netlists       {}
}

# ┌─ Sign-off ──────────────────────────────────────────────────────────────────┐
array set al_pv {
    signoff,max_drc      0
    signoff,lvs_pass     {Circuits match uniquely}
}

# ┌─ Mandatory outputs (relative to work/AL_PV/<node>/outputs/) ───────────────┐
set al_pv(mandatory_outputs,drc1)          {drc_klayout_why.rpt drc.status}
set al_pv(mandatory_outputs,drc_full1)     {drc_magic_why.rpt drc.status}
set al_pv(mandatory_outputs,lvs1)          {extracted.spice lvs.rpt}
set al_pv(mandatory_outputs,waiver_apply1) {violations_final.csv}
set al_pv(mandatory_outputs,signoff1)      {signoff.status}
set al_pv(mandatory_outputs,release_data1) {release.manifest}

# ┌─ Exit / checklist ──────────────────────────────────────────────────────────┐
set al_pv(smartgrid,milestone)                 "LAYOUT_EXIT"
set al_pv(checklist,exit_node,LAYOUT_EXIT)     signoff1
set al_pv(checklist,report)                    {work/AL_PV/signoff1/reports/al_pv_signoff.rpt}
set al_pv(checklist,metric,al_drc_open)        {Open DRC\s*:\s*(\d+)}
set al_pv(checklist,metric,al_drc_waived)      {Waived DRC\s*:\s*(\d+)}
set al_pv(checklist,metric,al_lvs_mismatch)    {LVS mismatch\s*:\s*(\d+)}
set al_pv(checklist,mandatory_files,LAYOUT_EXIT) {work/AL_PV/signoff1/reports/al_pv_signoff.rpt
    work/AL_PV/waiver_apply1/outputs/violations_final.csv
    work/AL_PV/lvs1/outputs/lvs.rpt}
