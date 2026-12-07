#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║  AD_PEX_SIM — Cadence Spectre tool overlay — SCAFFOLD                        ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
#
# Spectre characterization of the extracted (Quantus) netlist over the PVT corners
# (+ Monte Carlo), ADE Assembler / OCEAN driven. Ships as a scaffold — the
# owner team fills in the corner / test setup when adopting Cadence.

array set ad_pex_sim {
    tool,vendor          "cadence"
    tool,name            "spectre"
    tool,version         "v1.0.0"
    tool,executable      "spectre"
    tool,args            "+aps -64"

    spectre,model_lib    ""
    spectre,ocean_script ""
    spectre,mc_points    0
}

array set ad_pex_sim {
    cmd_files,cace_setup1    "cace_setup_spectre.tcl"
    cmd_files,cace_run1      "cace_run_spectre.tcl"
    cmd_files,cace_report1   "cace_report_spectre.tcl"
    cmd_files,release_data1  "release_data_spectre.tcl"
}

set ad_pex_sim(smartgrid,milestone) "ANALOG_SIGNOFF"
