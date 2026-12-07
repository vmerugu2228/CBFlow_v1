#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║    AL_GEN Flow Configuration — analog layout generation (optional)          ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
#
# Runs a layout generator — a designer-owned script that builds the analog
# cell programmatically (open-source: glayout / gdsfactory Python; Cadence:
# PCell / Modgen SKILL) — producing <d>.gds (+ a netlist when the generator
# emits one). The top cell is checked, its ports and size reported.
# Released as LAYOUT_GEN: gds/<d>.gds — the AL_LAYOUT input
# (al_layout(input,layout_release_tag) "LAYOUT_GEN"). Optional flow: a
# hand-drawn layout goes straight to AL_LAYOUT.
#
#   generator1 ─ generate1 ─ check1 ─ release_data1
#
# Supported tools:
#   · glayout (opensource: glayout / gdsfactory on sky130) — default
#   · pcell   (Cadence PCell / Modgen — scaffold)

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        STAGES & DEPENDENCIES                                ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_gen {
    stages {generator1 generate1 check1 release_data1}

    dependencies,generator1    {}
    dependencies,generate1     {generator1}
    dependencies,check1        {generate1}
    dependencies,release_data1 {check1}
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        SUBNODES & WORK DIRS                                 ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

set _al_exec_stages {generate1 check1 release_data1}
foreach _s $_al_exec_stages {
    set al_gen(subnodes,$_s) {setup run validate finish}
    set al_gen(subnode_dependencies,${_s},setup)    {}
    set al_gen(subnode_dependencies,${_s},run)      {setup}
    set al_gen(subnode_dependencies,${_s},validate) {run}
    set al_gen(subnode_dependencies,${_s},finish)   {validate}
    foreach _sub {setup run validate finish} {
        set al_gen(subnode_work_dirs,${_s},${_sub}) "work/${_s}/${_sub}"
    }
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        NODE TYPES                                           ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_gen {
    stage_types,generator1    "inputs"
    stage_types,generate1     "execution"
    stage_types,check1        "execution"
    stage_types,release_data1 "release_data"

    node_types,generator1    "inputs"
    node_types,generate1     "generate"
    node_types,check1        "check"
    node_types,release_data1 "release_data"

    node_descriptions,generator1    "Layout generator script (Python glayout / gdsfactory)"
    node_descriptions,generate1     "Run the generator -> <d>.gds (+ netlist)"
    node_descriptions,check1        "Top cell present; ports + size report"
    node_descriptions,release_data1 "Release gds/<d>.gds (LAYOUT_GEN)"
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        RUNTIME                                              ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_gen {
    mmmc,enabled            false

    runtime,timeout,generator1    10
    runtime,timeout,generate1     120
    runtime,timeout,check1        30
    runtime,timeout,release_data1 15
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        INPUTS                                               ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
# al_gen(input,generator): the generator script. Contract (open-source): run
# as `python3 <script> --design <d> --out <dir> --pdk <pdk> [al_gen(oss,args)]`
# with PYTHONPATH = CBFLOW_OSS_PYTHON_ANALOG (glayout, gdsfactory 7), PDK_ROOT /
# PDK set; it writes <dir>/<d>.gds (top cell <d>) and, optionally,
# <dir>/<d>.spice.

array set al_gen {
    critical_files,generate1 {al_gen(input,generator)}

    mandatory_input_groups {
        generator_inputs {al_gen(input,generator)}
    }

    mandatory_user_inputs {
        al_gen(input,generator)
    }
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        RELEASE / REPORTING                                  ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_gen {
    output,report_dir  "reports/al_gen"
    output,work_dir    "work/AL_GEN"

    reporting_stages {check1 release_data1}
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        TOOL BINDING                                         ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

set al_gen(supported_tools) {glayout pcell}
set al_gen(default_tool)    "glayout"

set _active_tool [expr {[info exists al_gen(tool,name)] && $al_gen(tool,name) ne ""
                         ? $al_gen(tool,name) : $al_gen(default_tool)}]
if {[info exists ::env(CBFLOW_TOOL_NAME)] && $::env(CBFLOW_TOOL_NAME) ne ""} {
    set _active_tool $::env(CBFLOW_TOOL_NAME)
}
set _tool_cfg [file join [file dirname [info script]] "AL_GEN_${_active_tool}_config.tcl"]
if {[file exists $_tool_cfg]} { source $_tool_cfg } else {
    puts "ERROR: Tool config not found: $_tool_cfg"
    puts "       Supported tools: $al_gen(supported_tools)"
    exit 1
}
unset -nocomplain _tool_cfg _active_tool _al_exec_stages _s _sub

# ── Merge metadata (multi-flow chaining) ─────────────────────────────────────
set al_gen(merge_handoff_stage)   release_data1
set al_gen(merge_parallel_stages) {release_data1}
