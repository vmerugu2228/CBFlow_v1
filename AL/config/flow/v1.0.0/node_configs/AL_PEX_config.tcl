#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║    AL_PEX Flow Configuration — analog layout parasitic extraction           ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
#
# RC extraction of the signed-off layout (AL_PV LAYOUT_EXIT gds/<d>.gds) to a
# SPICE netlist with the parasitic R and C: netlist/<d>.pex.spice — the top as
# a .subckt with the schematic's pins in the schematic's order, so it drops in
# for the schematic in the AD_PEX_SIM testbenches. Exit PEX_EXIT.
#
#   gds1 ─────────┬─ extract1 ─ check1 ─ release_data1
#   netlist_lvs1 ─┘──────────────┘
#
# Supported tools:
#   · magic   (opensource: Magic extract + extresist + ext2spice) — default
#   · quantus (Cadence Quantus QRC — scaffold)

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        STAGES & DEPENDENCIES                                ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_pex {
    stages {gds1 netlist_lvs1 extract1 check1 release_data1}

    dependencies,gds1          {}
    dependencies,netlist_lvs1  {}
    dependencies,extract1      {gds1}
    dependencies,check1        {extract1 netlist_lvs1}
    dependencies,release_data1 {check1}
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        SUBNODES & WORK DIRS                                 ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

set _al_exec_stages {extract1 check1 release_data1}
foreach _s $_al_exec_stages {
    set al_pex(subnodes,$_s) {setup run validate finish}
    set al_pex(subnode_dependencies,${_s},setup)    {}
    set al_pex(subnode_dependencies,${_s},run)      {setup}
    set al_pex(subnode_dependencies,${_s},validate) {run}
    set al_pex(subnode_dependencies,${_s},finish)   {validate}
    foreach _sub {setup run validate finish} {
        set al_pex(subnode_work_dirs,${_s},${_sub}) "work/${_s}/${_sub}"
    }
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        NODE TYPES                                           ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_pex {
    stage_types,gds1          "inputs"
    stage_types,netlist_lvs1  "inputs"
    stage_types,extract1      "execution"
    stage_types,check1        "execution"
    stage_types,release_data1 "release_data"

    node_types,gds1          "inputs"
    node_types,netlist_lvs1  "inputs"
    node_types,extract1      "extract"
    node_types,check1        "check"
    node_types,release_data1 "release_data"

    node_descriptions,gds1          "Signed-off layout GDS (AL_PV release gds/<d>.gds, LAYOUT_EXIT)"
    node_descriptions,netlist_lvs1  "Schematic LVS netlist (AD_SCHEMATIC release netlist/<d>.lvs.spice) — pin order"
    node_descriptions,extract1      "RC extraction of the layout to SPICE"
    node_descriptions,check1        "Top .subckt pins = schematic pins (schematic order); R / C / device counts"
    node_descriptions,release_data1 "Release netlist/<d>.pex.spice for AD_PEX_SIM"
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        RUNTIME                                              ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_pex {
    mmmc,enabled            false

    runtime,timeout,gds1          10
    runtime,timeout,netlist_lvs1  10
    runtime,timeout,extract1      120
    runtime,timeout,check1        15
    runtime,timeout,release_data1 15
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        INPUTS                                               ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
# al_pex(input,gds): al_pex(input,gds_release_tag) "LAYOUT_EXIT" (AL_PV
# release); al_pex(input,netlist_lvs): al_pex(input,netlist_lvs_release_tag)
# "SCHEMATIC_SIGNOFF" — flow_input_handshake(AL_PEX,gds|netlist_lvs).

array set al_pex {
    critical_files,extract1 {al_pex(input,gds)}
    critical_files,check1 {al_pex(input,netlist_lvs)}

    mandatory_input_groups {
        gds_inputs {al_pex(input,gds)}
        netlist_inputs {al_pex(input,netlist_lvs)}
    }

    mandatory_user_inputs {
        al_pex(input,gds)
        al_pex(input,netlist_lvs)
    }
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        RELEASE / REPORTING                                  ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_pex {
    output,report_dir  "reports/al_pex"
    output,work_dir    "work/AL_PEX"

    reporting_stages {check1 release_data1}
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        TOOL BINDING                                         ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

set al_pex(supported_tools) {magic quantus}
set al_pex(default_tool)    "magic"

set _active_tool [expr {[info exists al_pex(tool,name)] && $al_pex(tool,name) ne ""
                         ? $al_pex(tool,name) : $al_pex(default_tool)}]
if {[info exists ::env(CBFLOW_TOOL_NAME)] && $::env(CBFLOW_TOOL_NAME) ne ""} {
    set _active_tool $::env(CBFLOW_TOOL_NAME)
}
set _tool_cfg [file join [file dirname [info script]] "AL_PEX_${_active_tool}_config.tcl"]
if {[file exists $_tool_cfg]} { source $_tool_cfg } else {
    puts "ERROR: Tool config not found: $_tool_cfg"
    puts "       Supported tools: $al_pex(supported_tools)"
    exit 1
}
unset -nocomplain _tool_cfg _active_tool _al_exec_stages _s _sub

# ── Merge metadata (multi-flow chaining) ─────────────────────────────────────
set al_pex(merge_handoff_stage)   release_data1
set al_pex(merge_parallel_stages) {release_data1}
