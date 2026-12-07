#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║    AL_PV Flow Configuration — analog layout physical verification           ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
#
# DRC + LVS sign-off of an analog / custom layout (the AL_LAYOUT release
# gds/<d>.gds) against the schematic LVS netlist of the AD_SCHEMATIC release
# (netlist/<d>.lvs.spice). Exit LAYOUT_EXIT: 0 open DRC (two engines, waivers
# with reason / owner / expiry) and "Circuits match uniquely".
#
#   gds1 ─┬─ drc1 (KLayout manufacturing deck) ─┬─ waiver_apply1 ─┐
#         ├─ drc_full1 (Magic drc(full)) ───────┘                 ├─ signoff1 ─ release_data1
#   netlist_lvs1 ─┴─ lvs1 (Magic extract + Netgen) ───────────────┘
#
# Supported tools:
#   · magic   (opensource: KLayout + Magic DRC, Magic + Netgen LVS) — default
#   · pegasus (Cadence Pegasus DRC / LVS — scaffold)

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        STAGES & DEPENDENCIES                                ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_pv {
    stages {gds1 netlist_lvs1 drc1 drc_full1 lvs1 waiver_apply1 signoff1 release_data1}

    dependencies,gds1          {}
    dependencies,netlist_lvs1  {}
    dependencies,drc1          {gds1}
    dependencies,drc_full1     {gds1}
    dependencies,lvs1          {gds1 netlist_lvs1}
    dependencies,waiver_apply1 {drc1 drc_full1}
    dependencies,signoff1      {waiver_apply1 lvs1}
    dependencies,release_data1 {signoff1}
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        SUBNODES & WORK DIRS                                 ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

set _al_exec_stages {drc1 drc_full1 lvs1 waiver_apply1 signoff1 release_data1}
foreach _s $_al_exec_stages {
    set al_pv(subnodes,$_s) {setup run validate finish}
    set al_pv(subnode_dependencies,${_s},setup)    {}
    set al_pv(subnode_dependencies,${_s},run)      {setup}
    set al_pv(subnode_dependencies,${_s},validate) {run}
    set al_pv(subnode_dependencies,${_s},finish)   {validate}
    foreach _sub {setup run validate finish} {
        set al_pv(subnode_work_dirs,${_s},${_sub}) "work/${_s}/${_sub}"
    }
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        NODE TYPES                                           ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_pv {
    stage_types,gds1          "inputs"
    stage_types,netlist_lvs1  "inputs"
    stage_types,drc1          "execution"
    stage_types,drc_full1     "execution"
    stage_types,lvs1          "execution"
    stage_types,waiver_apply1 "execution"
    stage_types,signoff1      "execution"
    stage_types,release_data1 "release_data"

    node_types,gds1          "inputs"
    node_types,netlist_lvs1  "inputs"
    node_types,drc1          "drc"
    node_types,drc_full1     "drc_full"
    node_types,lvs1          "lvs"
    node_types,waiver_apply1 "waiver_apply"
    node_types,signoff1      "signoff"
    node_types,release_data1 "release_data"

    node_descriptions,gds1          "Layout GDS (AL_LAYOUT release gds/<d>.gds)"
    node_descriptions,netlist_lvs1  "Schematic LVS netlist (AD_SCHEMATIC release netlist/<d>.lvs.spice)"
    node_descriptions,drc1          "DRC — foundry manufacturing deck, per-rule counts"
    node_descriptions,drc_full1     "DRC — second engine (full rule set), per-rule counts"
    node_descriptions,lvs1          "LVS — layout extraction vs the schematic netlist"
    node_descriptions,waiver_apply1 "Apply DRC waivers (rule / reason / owner / expires)"
    node_descriptions,signoff1      "LAYOUT_EXIT sign-off: 0 open DRC + LVS match"
    node_descriptions,release_data1 "Release the checked GDS + DRC / LVS reports"
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        RUNTIME                                              ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_pv {
    mmmc,enabled            false

    runtime,timeout,gds1          10
    runtime,timeout,netlist_lvs1  10
    runtime,timeout,drc1          120
    runtime,timeout,drc_full1     120
    runtime,timeout,lvs1          120
    runtime,timeout,waiver_apply1 15
    runtime,timeout,signoff1      15
    runtime,timeout,release_data1 15
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        INPUTS                                               ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
# al_pv(input,gds) / al_pv(input,netlist_lvs): explicit paths, or per-input
# release tags (al_pv(input,gds_release_tag) "LAYOUT_CHECKIN",
# al_pv(input,netlist_lvs_release_tag) "SCHEMATIC_SIGNOFF") through
# flow_input_handshake(AL_PV,gds|netlist_lvs).

array set al_pv {
    critical_files,drc1 {al_pv(input,gds)}
    critical_files,lvs1 {al_pv(input,gds) al_pv(input,netlist_lvs)}

    mandatory_input_groups {
        gds_inputs     {al_pv(input,gds)}
        netlist_inputs {al_pv(input,netlist_lvs)}
    }

    mandatory_user_inputs {
        al_pv(input,gds)
        al_pv(input,netlist_lvs)
    }
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        RELEASE / REPORTING                                  ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_pv {
    output,report_dir  "reports/al_pv"
    output,work_dir    "work/AL_PV"

    reporting_stages {signoff1 release_data1}
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        TOOL BINDING                                         ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

set al_pv(supported_tools) {magic pegasus}
set al_pv(default_tool)    "magic"

set _active_tool [expr {[info exists al_pv(tool,name)] && $al_pv(tool,name) ne ""
                         ? $al_pv(tool,name) : $al_pv(default_tool)}]
if {[info exists ::env(CBFLOW_TOOL_NAME)] && $::env(CBFLOW_TOOL_NAME) ne ""} {
    set _active_tool $::env(CBFLOW_TOOL_NAME)
}
set _tool_cfg [file join [file dirname [info script]] "AL_PV_${_active_tool}_config.tcl"]
if {[file exists $_tool_cfg]} { source $_tool_cfg } else {
    puts "ERROR: Tool config not found: $_tool_cfg"
    puts "       Supported tools: $al_pv(supported_tools)"
    exit 1
}
unset -nocomplain _tool_cfg _active_tool _al_exec_stages _s _sub

# ── Merge metadata (multi-flow chaining) ─────────────────────────────────────
set al_pv(merge_handoff_stage)   release_data1
set al_pv(merge_parallel_stages) {release_data1}
