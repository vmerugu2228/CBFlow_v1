#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║  AD_SCHEMATIC — Cadence Virtuoso schematic tool overlay — SCAFFOLD           ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
#
# Virtuoso schematic netlisting (si / OCEAN, CDL out for LVS) of a library /
# cell / view. Ships as a scaffold — the owner team fills in the netlisting
# commands when adopting Cadence for a project.

array set ad_schematic {
    tool,vendor          "cadence"
    tool,name            "virtuoso"
    tool,version         "v1.0.0"
    tool,executable      "virtuoso"
    tool,args            "-nograph"

    virtuoso,lib         ""
    virtuoso,cell        ""
    virtuoso,view        "schematic"
    virtuoso,cds_lib     ""
    virtuoso,netlister   "spectre"
    virtuoso,cdl_out     "true"
}

array set ad_schematic {
    cmd_files,netlist1       "netlist_virtuoso.tcl"
    cmd_files,erc1           "erc_virtuoso.tcl"
    cmd_files,release_data1  "release_data_virtuoso.tcl"
}

set ad_schematic(smartgrid,milestone) "SCHEMATIC_SIGNOFF"
