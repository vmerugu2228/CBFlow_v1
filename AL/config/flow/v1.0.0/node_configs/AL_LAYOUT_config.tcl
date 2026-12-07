#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║    AL_LAYOUT Flow Configuration — analog layout check-in                    ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
#
# Checks a hand-drawn (or generated) analog layout in: the layout database
# (Magic .mag directory / .mag file, GDS, or an OASIS / KLayout layout) is
# streamed to GDS, the top cell is checked to exist, its pins are compared
# with the schematic's (AD_SCHEMATIC LVS netlist .subckt pins) and its size /
# bounding box is reported. Releases gds/<d>.gds (+ mag/) for AL_PV, AL_PEX
# and AL_ABSTRACT. Designers edit the layout interactively (open-source:
# `cbflow-oss gui magic <d>.mag`); this flow itself is batch.
#
#   layout1 ──────┬─ stream1 ─ check1 ─ release_data1
#   netlist_lvs1 ─┘──────────────┘
#
# Supported tools:
#   · magic    (opensource: Magic stream-out, KLayout for OASIS) — default
#   · virtuoso (Cadence Virtuoso Layout XL stream-out — scaffold)

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        STAGES & DEPENDENCIES                                ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_layout {
    stages {layout1 netlist_lvs1 stream1 check1 release_data1}

    dependencies,layout1       {}
    dependencies,netlist_lvs1  {}
    dependencies,stream1       {layout1}
    dependencies,check1        {stream1 netlist_lvs1}
    dependencies,release_data1 {check1}
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        SUBNODES & WORK DIRS                                 ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

set _al_exec_stages {stream1 check1 release_data1}
foreach _s $_al_exec_stages {
    set al_layout(subnodes,$_s) {setup run validate finish}
    set al_layout(subnode_dependencies,${_s},setup)    {}
    set al_layout(subnode_dependencies,${_s},run)      {setup}
    set al_layout(subnode_dependencies,${_s},validate) {run}
    set al_layout(subnode_dependencies,${_s},finish)   {validate}
    foreach _sub {setup run validate finish} {
        set al_layout(subnode_work_dirs,${_s},${_sub}) "work/${_s}/${_sub}"
    }
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        NODE TYPES                                           ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_layout {
    stage_types,layout1       "inputs"
    stage_types,netlist_lvs1  "inputs"
    stage_types,stream1       "execution"
    stage_types,check1        "execution"
    stage_types,release_data1 "release_data"

    node_types,layout1       "inputs"
    node_types,netlist_lvs1  "inputs"
    node_types,stream1       "stream"
    node_types,check1        "check"
    node_types,release_data1 "release_data"

    node_descriptions,layout1       "Layout database (.mag dir / .mag / .gds / .oas)"
    node_descriptions,netlist_lvs1  "Schematic LVS netlist (AD_SCHEMATIC release netlist/<d>.lvs.spice)"
    node_descriptions,stream1       "Stream the layout to GDS; ports + bounding box"
    node_descriptions,check1        "Top cell present, pins vs schematic, size report"
    node_descriptions,release_data1 "Release gds/<d>.gds + mag/"
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        RUNTIME                                              ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_layout {
    mmmc,enabled            false

    runtime,timeout,layout1       10
    runtime,timeout,netlist_lvs1  10
    runtime,timeout,stream1       60
    runtime,timeout,check1        15
    runtime,timeout,release_data1 15
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        INPUTS                                               ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
# al_layout(input,layout): the layout — a Magic .mag directory (every cell of
# the layout, top = <d>.mag or al_layout(oss,top)), a .mag file (its directory
# is the search path), a .gds / .gds.gz, or an .oas. A generated layout:
# al_layout(input,layout_release_tag) "LAYOUT_GEN" (AL_GEN release gds/<d>.gds).
# al_layout(input,netlist_lvs): the schematic LVS netlist —
# al_layout(input,netlist_lvs_release_tag) "SCHEMATIC_SIGNOFF".

array set al_layout {
    critical_files,stream1 {al_layout(input,layout)}

    mandatory_input_groups {
        layout_inputs  {al_layout(input,layout)}
        netlist_inputs {al_layout(input,netlist_lvs)}
    }

    mandatory_user_inputs {
        al_layout(input,layout)
        al_layout(input,netlist_lvs)
    }
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        RELEASE / REPORTING                                  ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_layout {
    output,report_dir  "reports/al_layout"
    output,work_dir    "work/AL_LAYOUT"

    reporting_stages {check1 release_data1}
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        TOOL BINDING                                         ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

set al_layout(supported_tools) {magic virtuoso}
set al_layout(default_tool)    "magic"

set _active_tool [expr {[info exists al_layout(tool,name)] && $al_layout(tool,name) ne ""
                         ? $al_layout(tool,name) : $al_layout(default_tool)}]
if {[info exists ::env(CBFLOW_TOOL_NAME)] && $::env(CBFLOW_TOOL_NAME) ne ""} {
    set _active_tool $::env(CBFLOW_TOOL_NAME)
}
set _tool_cfg [file join [file dirname [info script]] "AL_LAYOUT_${_active_tool}_config.tcl"]
if {[file exists $_tool_cfg]} { source $_tool_cfg } else {
    puts "ERROR: Tool config not found: $_tool_cfg"
    puts "       Supported tools: $al_layout(supported_tools)"
    exit 1
}
unset -nocomplain _tool_cfg _active_tool _al_exec_stages _s _sub

# ── Merge metadata (multi-flow chaining) ─────────────────────────────────────
set al_layout(merge_handoff_stage)   release_data1
set al_layout(merge_parallel_stages) {release_data1}
