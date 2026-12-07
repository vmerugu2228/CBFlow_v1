#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║    AL_ABSTRACT Flow Configuration — analog macro abstract + views release    ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
#
# Turns the signed-off analog layout into a hard macro the digital flows and
# the library tags consume: LEF abstract (pins + obstructions), GDS, CDL (the
# schematic LVS netlist) and the AD_MODEL behavioural Verilog model when one
# is released. Released as ABSTRACT_EXIT under lef/ gds/ cdl/ model/ — the
# layout `library-manager add --category analog --path <release>` scans.
# (Liberty timing models: not generated.)
#
#   gds1 ─────────┬─ abstract1 ─ check1 ─ release_data1
#   netlist_lvs1 ─┤                │
#   model1 ───────┴────────────────┘
#
# Supported tools:
#   · magic    (opensource: Magic `lef write -hide`) — default
#   · abstract (Cadence Abstract Generator — scaffold)

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        STAGES & DEPENDENCIES                                ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_abstract {
    stages {gds1 netlist_lvs1 model1 abstract1 check1 release_data1}

    dependencies,gds1          {}
    dependencies,netlist_lvs1  {}
    dependencies,model1        {}
    dependencies,abstract1     {gds1 netlist_lvs1 model1}
    dependencies,check1        {abstract1}
    dependencies,release_data1 {check1}
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        SUBNODES & WORK DIRS                                 ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

set _al_exec_stages {abstract1 check1 release_data1}
foreach _s $_al_exec_stages {
    set al_abstract(subnodes,$_s) {setup run validate finish}
    set al_abstract(subnode_dependencies,${_s},setup)    {}
    set al_abstract(subnode_dependencies,${_s},run)      {setup}
    set al_abstract(subnode_dependencies,${_s},validate) {run}
    set al_abstract(subnode_dependencies,${_s},finish)   {validate}
    foreach _sub {setup run validate finish} {
        set al_abstract(subnode_work_dirs,${_s},${_sub}) "work/${_s}/${_sub}"
    }
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        NODE TYPES                                           ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_abstract {
    stage_types,gds1          "inputs"
    stage_types,netlist_lvs1  "inputs"
    stage_types,model1        "inputs"
    stage_types,abstract1     "execution"
    stage_types,check1        "execution"
    stage_types,release_data1 "release_data"

    node_types,gds1          "inputs"
    node_types,netlist_lvs1  "inputs"
    node_types,model1        "inputs"
    node_types,abstract1     "abstract"
    node_types,check1        "check"
    node_types,release_data1 "release_data"

    node_descriptions,gds1          "Signed-off layout GDS (AL_PV release gds/<d>.gds, LAYOUT_EXIT)"
    node_descriptions,netlist_lvs1  "Schematic LVS netlist (AD_SCHEMATIC release) — released as the CDL"
    node_descriptions,model1        "Behavioural model (AD_MODEL release model/<d>.v) — optional"
    node_descriptions,abstract1     "LEF abstract: pins (direction / use) + obstructions"
    node_descriptions,check1        "LEF macro / pins vs schematic, model module / ports, size"
    node_descriptions,release_data1 "Release lef/ gds/ cdl/ model/ (library-manager analog)"
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        RUNTIME                                              ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_abstract {
    mmmc,enabled            false

    runtime,timeout,gds1          10
    runtime,timeout,netlist_lvs1  10
    runtime,timeout,model1        10
    runtime,timeout,abstract1     60
    runtime,timeout,check1        15
    runtime,timeout,release_data1 15
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        INPUTS                                               ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
# al_abstract(input,gds): al_abstract(input,gds_release_tag) "LAYOUT_EXIT";
# al_abstract(input,netlist_lvs): ..._release_tag "SCHEMATIC_SIGNOFF";
# al_abstract(input,model): ..._release_tag "MODEL_EXIT" (optional — model1
# stages nothing when AD_MODEL has not released a model).

array set al_abstract {
    critical_files,abstract1 {al_abstract(input,gds)}
    critical_files,check1 {al_abstract(input,netlist_lvs)}

    mandatory_input_groups {
        gds_inputs {al_abstract(input,gds)}
        netlist_inputs {al_abstract(input,netlist_lvs)}
    }

    mandatory_user_inputs {
        al_abstract(input,gds)
        al_abstract(input,netlist_lvs)
    }
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        RELEASE / REPORTING                                  ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

array set al_abstract {
    output,report_dir  "reports/al_abstract"
    output,work_dir    "work/AL_ABSTRACT"

    reporting_stages {check1 release_data1}
}

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        TOOL BINDING                                         ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

set al_abstract(supported_tools) {magic abstract}
set al_abstract(default_tool)    "magic"

set _active_tool [expr {[info exists al_abstract(tool,name)] && $al_abstract(tool,name) ne ""
                         ? $al_abstract(tool,name) : $al_abstract(default_tool)}]
if {[info exists ::env(CBFLOW_TOOL_NAME)] && $::env(CBFLOW_TOOL_NAME) ne ""} {
    set _active_tool $::env(CBFLOW_TOOL_NAME)
}
set _tool_cfg [file join [file dirname [info script]] "AL_ABSTRACT_${_active_tool}_config.tcl"]
if {[file exists $_tool_cfg]} { source $_tool_cfg } else {
    puts "ERROR: Tool config not found: $_tool_cfg"
    puts "       Supported tools: $al_abstract(supported_tools)"
    exit 1
}
unset -nocomplain _tool_cfg _active_tool _al_exec_stages _s _sub

# ── Merge metadata (multi-flow chaining) ─────────────────────────────────────
set al_abstract(merge_handoff_stage)   release_data1
set al_abstract(merge_parallel_stages) {release_data1}
