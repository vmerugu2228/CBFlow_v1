#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║  AL_PEX — Cadence Quantus tool overlay — SCAFFOLD                           ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
# Quantus QRC transistor-level RC extraction (after Pegasus LVS) to a DSPF /
# SPICE netlist with the schematic's pins. Owner team: fill in the command
# files under AL/cmds/AL_PEX/cadence/quantus/.

array set al_pex {
    tool,vendor          "cadence"
    tool,name            "quantus"
    tool,version         "v1.0.0"
    tool,executable      "qrc"
    tool,args            "-cmd"

    quantus,extraction_type  "rc_coupled"
    quantus,tech_dir         ""
    quantus,output_format    "spice"
}

array set al_pex {
    cmd_files,extract1       "extract_quantus.tcl"
    cmd_files,check1         "check_quantus.tcl"
    cmd_files,release_data1  "release_data_quantus.tcl"
}

set al_pex(smartgrid,milestone) "PEX_EXIT"
