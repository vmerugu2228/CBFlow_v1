#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║  AL_ABSTRACT — Cadence Abstract Generator tool overlay — SCAFFOLD            ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
# Abstract Generator (pins / extract / abstract steps) -> LEF; GDS / CDL /
# model release as in the open-source flow. Owner team: fill in the command
# files under AL/cmds/AL_ABSTRACT/cadence/abstract/.

array set al_abstract {
    tool,vendor          "cadence"
    tool,name            "abstract"
    tool,version         "v1.0.0"
    tool,executable      "abstract"
    tool,args            "-nogui -replay"

    abstract,lib             ""
    abstract,options_file    ""
}

array set al_abstract {
    cmd_files,abstract1      "abstract_abstract.tcl"
    cmd_files,check1         "check_abstract.tcl"
    cmd_files,release_data1  "release_data_abstract.tcl"
}

set al_abstract(smartgrid,milestone) "ABSTRACT_EXIT"
