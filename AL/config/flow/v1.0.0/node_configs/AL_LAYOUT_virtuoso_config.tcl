#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║  AL_LAYOUT — Cadence Virtuoso Layout tool overlay — SCAFFOLD                 ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
# Stream-out (strmout) of the OpenAccess layout view, pin / size check against
# the schematic. Owner team: fill in the command files under
# AL/cmds/AL_LAYOUT/cadence/virtuoso/.

array set al_layout {
    tool,vendor          "cadence"
    tool,name            "virtuoso"
    tool,version         "v1.0.0"
    tool,executable      "virtuoso"
    tool,args            "-nograph -replay"

    virtuoso,lib             ""
    virtuoso,cell            ""
    virtuoso,view            "layout"
    virtuoso,layer_map       ""
}

array set al_layout {
    cmd_files,stream1        "stream_virtuoso.tcl"
    cmd_files,check1         "check_virtuoso.tcl"
    cmd_files,release_data1  "release_data_virtuoso.tcl"
}

set al_layout(smartgrid,milestone) "LAYOUT_CHECKIN"
