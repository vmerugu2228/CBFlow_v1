#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║  AL_PV — Cadence Pegasus tool overlay — SCAFFOLD                            ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
# Pegasus DRC (drc1; drc_full1 = a second deck, e.g. DFM / recommended rules) and
# Pegasus LVS against the AD_SCHEMATIC netlist (CDL). Owner team: fill in the
# rule decks and the command files under AL/cmds/AL_PV/cadence/pegasus/.

array set al_pv {
    tool,vendor          "cadence"
    tool,name            "pegasus"
    tool,version         "v1.0.0"
    tool,executable      "pegasus"
    tool,args            "-drc -dp 4"

    pegasus,drc_rules        ""
    pegasus,drc_full_rules   ""
    pegasus,lvs_rules        ""
}

array set al_pv {
    cmd_files,drc1           "drc_pegasus.tcl"
    cmd_files,drc_full1      "drc_full_pegasus.tcl"
    cmd_files,lvs1           "lvs_pegasus.tcl"
    cmd_files,waiver_apply1  "waiver_apply_pegasus.tcl"
    cmd_files,signoff1       "signoff_pegasus.tcl"
    cmd_files,release_data1  "release_data_pegasus.tcl"
}

set al_pv(smartgrid,milestone) "LAYOUT_EXIT"
