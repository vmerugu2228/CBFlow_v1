#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║  AD_SIM — Cadence Spectre tool overlay — SCAFFOLD                            ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
#
# Spectre characterization of the schematic netlist over the PVT corners
# (+ Monte Carlo), ADE Assembler / OCEAN driven. Ships as a scaffold — the
# owner team fills in the corner / test setup when adopting Cadence.

array set ad_sim {
    tool,vendor          "cadence"
    tool,name            "spectre"
    tool,version         "v1.0.0"
    tool,executable      "spectre"
    tool,args            "+aps -64"

    spectre,model_lib    ""
    spectre,ocean_script ""
    spectre,mc_points    0
}

array set ad_sim {
    cmd_files,cace_setup1    "cace_setup_spectre.tcl"
    cmd_files,cace_run1      "cace_run_spectre.tcl"
    cmd_files,cace_report1   "cace_report_spectre.tcl"
    cmd_files,release_data1  "release_data_spectre.tcl"
}

set ad_sim(smartgrid,milestone) "SCHEMATIC_SIGNOFF"
set ad_sim(release,exit_from) "input,release_tag"
