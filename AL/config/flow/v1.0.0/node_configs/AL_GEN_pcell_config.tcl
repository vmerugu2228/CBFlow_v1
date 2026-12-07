#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║  AL_GEN — Cadence PCell / Modgen tool overlay — SCAFFOLD                     ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
# A SKILL generator (PCell / Modgen placement) run in Virtuoso batch, stream-out
# to GDS. Owner team: fill in the command files under
# AL/cmds/AL_GEN/cadence/pcell/.

array set al_gen {
    tool,vendor          "cadence"
    tool,name            "pcell"
    tool,version         "v1.0.0"
    tool,executable      "virtuoso"
    tool,args            "-nograph -replay"

    pcell,lib            ""
    pcell,layer_map      ""
}

array set al_gen {
    cmd_files,generate1      "generate_pcell.tcl"
    cmd_files,check1         "check_pcell.tcl"
    cmd_files,release_data1  "release_data_pcell.tcl"
}

set al_gen(smartgrid,milestone) "LAYOUT_GEN"
