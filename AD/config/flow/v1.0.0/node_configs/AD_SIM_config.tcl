#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║    AD_SIM Flow Configuration — pre-layout characterization (CACE)            ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
#
# CACE characterizes the schematic netlist against every spec of the CACE
# datasheet over the spec's PVT corners (+ Monte Carlo where a spec asks):
# per spec parameter the measured min / typ / max vs the limits, pass / fail.
# The flow fails when a spec fails (ad_sim(oss,signoff,fail_on_spec)).
#
# Inputs (one tag, ad_sim(input,release_tag) "SCHEMATIC_SIGNOFF" — the
# AD_SCHEMATIC release): spec/<d>.analog.yaml, cace/<d>.yaml (+ templates),
# netlist/<d>.spice (handshake AD_SIM,spec|cace|sch).
# Signs off SCHEMATIC_SIGNOFF (ad_sim(release,exit_from) — the exit of the
# schematic release it verifies); releases reports/ (cace_summary.rpt,
# <d>_cace_results.json, <d>_cace.csv, the CACE summary.md).
#
# Supported tools:
#   · ngspice (vendor opensource — CACE driving ngspice; AD/utils/oss/ad_tool.py)
#   · spectre (vendor cadence — SCAFFOLD: Spectre / ADE Assembler corners + MC)

array set ad_sim {
    stages {spec1 cace1 sch1 cace_setup1 cace_run1 cace_report1 release_data1}

    dependencies,spec1          {}
    dependencies,cace1          {}
    dependencies,sch1           {}
    dependencies,cace_setup1    {spec1 cace1 sch1}
    dependencies,cace_run1      {cace_setup1}
    dependencies,cace_report1   {cace_run1}
    dependencies,release_data1  {cace_report1}
}

set _ad_exec_stages {cace_setup1 cace_run1 cace_report1 release_data1}
foreach _s $_ad_exec_stages {
    set ad_sim(subnodes,$_s) {setup run validate finish}
    set ad_sim(subnode_dependencies,${_s},setup)    {}
    set ad_sim(subnode_dependencies,${_s},run)      {setup}
    set ad_sim(subnode_dependencies,${_s},validate) {run}
    set ad_sim(subnode_dependencies,${_s},finish)   {validate}
    foreach _sub {setup run validate finish} {
        set ad_sim(subnode_work_dirs,${_s},${_sub}) "work/${_s}/${_sub}"
    }
}

array set ad_sim {
    stage_types,spec1          "inputs"
    stage_types,cace1          "inputs"
    stage_types,sch1           "inputs"
    stage_types,cace_setup1    "execution"
    stage_types,cace_run1      "execution"
    stage_types,cace_report1   "execution"
    stage_types,release_data1  "release_data"

    node_types,spec1           "inputs"
    node_types,cace1           "inputs"
    node_types,sch1            "inputs"
    node_types,cace_setup1     "cace_setup"
    node_types,cace_run1       "cace_run"
    node_types,cace_report1    "cace_report"
    node_types,release_data1   "release_data"

    node_descriptions,spec1          "Analog spec (schematic release)"
    node_descriptions,cace1          "CACE datasheet + testbench templates (schematic release)"
    node_descriptions,sch1           "Schematic simulation netlist (schematic release)"
    node_descriptions,cace_setup1    "CACE project: datasheet, templates, DUT netlist; ports vs spec"
    node_descriptions,cace_run1      "CACE characterization (ngspice) over the PVT corners / Monte Carlo"
    node_descriptions,cace_report1   "Per-spec pass / fail: measured min / typ / max vs limits"
    node_descriptions,release_data1  "Release the characterization (SCHEMATIC_SIGNOFF)"

    mmmc,enabled            false

    runtime,timeout,spec1          10
    runtime,timeout,cace1          10
    runtime,timeout,sch1           10
    runtime,timeout,cace_setup1    10
    runtime,timeout,cace_run1      600
    runtime,timeout,cace_report1   10
    runtime,timeout,release_data1  10

    mandatory_input_groups {
        sim_inputs {ad_sim(input,spec) ad_sim(input,cace) ad_sim(input,sch)}
    }
    mandatory_user_inputs {
        ad_sim(input,spec)
        ad_sim(input,cace)
        ad_sim(input,sch)
    }

    output,report_dir   "reports/ad_sim"
    output,results_dir  "results/ad_sim"
    output,work_dir     "work/AD_SIM"

    supported_tools {ngspice spectre}
    default_tool    "ngspice"
}

set _node_config_dir [file dirname [info script]]
set _tool_name [expr {[info exists ad_sim(tool,name)] && $ad_sim(tool,name) ne ""
                      ? $ad_sim(tool,name) : $ad_sim(default_tool)}]
if {[info exists ::env(CBFLOW_TOOL_NAME)] && $::env(CBFLOW_TOOL_NAME) ne ""} { set _tool_name $::env(CBFLOW_TOOL_NAME) }
set _tool_config "$_node_config_dir/AD_SIM_${_tool_name}_config.tcl"
if {[file exists $_tool_config]} { source $_tool_config } else {
    puts "ERROR: Tool config not found: $_tool_config"
    puts "       Supported tools: $ad_sim(supported_tools)"
    exit 1
}
unset -nocomplain _ad_exec_stages _s _sub

set ad_sim(merge_handoff_stage)   release_data1
set ad_sim(merge_parallel_stages) {release_data1}
