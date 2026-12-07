#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# AD_SCHEMATIC — Open-source tool configuration (vendor opensource, tool xschem)
# Sourced from AD_SCHEMATIC_config.tcl (ad_schematic(tool,name) = xschem).
# Command files: AD/cmds/AD_SCHEMATIC/opensource/xschem/v1.0.0/
#
# netlist: xschem -n -s -r -x -q --rcfile <rc> --tcl "set top_is_subckt 1"
#          (+ "; set lvs_netlist 1" for the LVS netlist) -o <dir> -N <file>
#          <d>.sch, run in the schematic directory; <rc> = the schematic
#          directory's xschemrc when it has one, else the PDK's
#          ($PDK_ROOT/$PDK/libs.tech/xschem/xschemrc).
# erc:     AD/utils/oss/ad_tool.py sch-check.
# ═══════════════════════════════════════════════════════════════════════════════

array set ad_schematic {
    tool,vendor   "opensource"
    tool,name     "xschem"
    tool,version  "v1.0.0"
    tool,args     ""
}

array set ad_schematic {
    oss,tool,netlist       "xschem"
    oss,tool,erc           "xschem"
    oss,tool,release_data  "oss_tclsh"
}

# oss,erc,fail_on_warning: single-connection nets fail the check too.
array set ad_schematic {
    oss,erc,fail_on_warning   false
}

set ad_schematic(required_inputs,netlist1)       "work/AD_SCHEMATIC/schematic1/schematic"
set ad_schematic(mandatory_outputs,netlist1)     {netlist.status}
set ad_schematic(mandatory_outputs,erc1)         {erc.status}
set ad_schematic(mandatory_outputs,release_data1) {release.manifest}

# SCHEMATIC_SIGNOFF is signed off by AD_SIM (CACE on this release); the
# schematic release carries the netlists it characterizes.
set ad_schematic(smartgrid,milestone) "SCHEMATIC_SIGNOFF"
set ad_schematic(checklist,report)                        {work/AD_SCHEMATIC/erc1/reports/erc.rpt}
set ad_schematic(checklist,metric,schematic_port_mismatches) {Mismatches\s*:\s*(\d+)}
set ad_schematic(checklist,metric,schematic_erc_errors)   {Errors\s*:\s*(\d+)}
