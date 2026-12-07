#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# AL_PEX — Open-source tool configuration (vendor opensource, tool magic)
# Sourced from AL_PEX_config.tcl when al_pex(tool,name) = magic.
# Command files: AL/cmds/AL_PEX/opensource/magic/v1.0.0/
#
# extract : Magic reads the GDS, flattens the top (al_pex(oss,pex,flatten)),
#           extracts with resistance / capacitance / coupling
#           (`extract all`), adds the wire resistance with `extresist`
#           (al_pex(oss,pex,mode) rc; c = capacitance only) and writes SPICE
#           with `ext2spice cthresh 0 rthresh 0` (extresist on, top as .subckt).
# check   : the top .subckt carries exactly the schematic's pins — rewritten in
#           the schematic's order (the AD_PEX_SIM testbenches instantiate the
#           cell positionally); R / C / device counts in reports/pex.rpt.
# Release PEX_EXIT: netlist/<d>.pex.spice (handshake AD_PEX_SIM,pex).
# ═══════════════════════════════════════════════════════════════════════════════

array set al_pex {
    tool,vendor   "opensource"
    tool,name     "magic"
    tool,version  "v1.0.0"
    tool,args     ""
}

array set al_pex {
    oss,tool,extract      "oss_tclsh"
    oss,tool,check        "oss_tclsh"
    oss,tool,release_data "oss_tclsh"
}

# oss,top: top cell (default flow(design_name)). oss,pex,mode: rc | c.
# oss,pex,flatten: extract a flattened copy (true: one netlist, the parasitics
# across sub-cell boundaries included). oss,pex,extresist_tolerance: Magic
# extresist tolerance. oss,pex,cthresh / rthresh: ext2spice thresholds (fF /
# ohm; 0 = keep every element).
array set al_pex {
    oss,top                       ""
    oss,pex,mode                  rc
    oss,pex,flatten               true
    oss,pex,extresist_tolerance   10
    oss,pex,cthresh               0
    oss,pex,rthresh               0
}

set al_pex(mandatory_outputs,extract1)      {pex_raw.spice}
set al_pex(mandatory_outputs,check1)        {pex_check.status}
set al_pex(mandatory_outputs,release_data1) {release.manifest}

set al_pex(smartgrid,milestone)              "PEX_EXIT"
set al_pex(checklist,exit_node,PEX_EXIT)     check1
set al_pex(checklist,report)                 {work/AL_PEX/check1/reports/pex.rpt}
set al_pex(checklist,metric,al_pex_pin_mismatch) {Pin mismatches\s*:\s*(\d+)}
set al_pex(checklist,metric,al_pex_resistors)    {Resistors\s*:\s*(\d+)}
set al_pex(checklist,metric,al_pex_capacitors)   {Capacitors\s*:\s*(\d+)}
set al_pex(checklist,mandatory_files,PEX_EXIT) {work/AL_PEX/check1/reports/pex.rpt
    work/AL_PEX/check1/outputs/pex_check.status}
