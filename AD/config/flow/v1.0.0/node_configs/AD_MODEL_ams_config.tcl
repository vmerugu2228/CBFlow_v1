#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║  AD_MODEL — Cadence AMS Designer tool overlay — SCAFFOLD                     ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
#
# AMS Designer / Xcelium (xrun) checks of a Verilog-AMS / real-number model
# against the schematic. Ships as a scaffold — the owner team fills in the
# commands when adopting Cadence.

array set ad_model {
    tool,vendor          "cadence"
    tool,name            "ams"
    tool,version         "v1.0.0"
    tool,executable      "xrun"
    tool,args            "-ams -64bit"

    ams,amscf            ""
    ams,connect_rules    ""
}

array set ad_model {
    cmd_files,model_check1   "model_check_ams.tcl"
    cmd_files,model_sim1     "model_sim_ams.tcl"
    cmd_files,release_data1  "release_data_ams.tcl"
}

set ad_model(smartgrid,milestone) "MODEL_EXIT"
