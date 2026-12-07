#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║    AD_SPEC Flow Configuration — analog block spec to CACE datasheet          ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
#
# The front of the analog chain. One analog block spec (YAML, CBflow analog
# spec v1: block, pins {name, dir, type analog|digital|supply|ground, domain,
# voltage}, supplies {name, nominal, min, max}, PVT corners {process,
# temperature, supply, monte_carlo}, specs [{name, description, testbench |
# method, min, typ, max, unit, conditions, monte_carlo}], model checks) and
# optionally an upstream CACE datasheet + testbench templates (spec key
# cace: {datasheet, templates}) is checked and turned into the CACE
# datasheet every characterization run reads.
#
# Released as AD_SPEC_EXIT: spec/<d>.analog.yaml, cace/<d>.yaml (+ templates/,
# DUT symbols, scripts), reports/ — AD_SCHEMATIC reads it by tag.
#
# Supported tools:
#   · cace (vendor opensource — AD/utils/oss/ad_tool.py + CACE's datasheet reader)

array set ad_spec {
    stages {spec1 spec_check1 gen_datasheet1 release_data1}

    dependencies,spec1           {}
    dependencies,spec_check1     {spec1}
    dependencies,gen_datasheet1  {spec_check1}
    dependencies,release_data1   {gen_datasheet1}
}

set _ad_exec_stages {spec_check1 gen_datasheet1 release_data1}
foreach _s $_ad_exec_stages {
    set ad_spec(subnodes,$_s) {setup run validate finish}
    set ad_spec(subnode_dependencies,${_s},setup)    {}
    set ad_spec(subnode_dependencies,${_s},run)      {setup}
    set ad_spec(subnode_dependencies,${_s},validate) {run}
    set ad_spec(subnode_dependencies,${_s},finish)   {validate}
    foreach _sub {setup run validate finish} {
        set ad_spec(subnode_work_dirs,${_s},${_sub}) "work/${_s}/${_sub}"
    }
}

array set ad_spec {
    stage_types,spec1            "inputs"
    stage_types,spec_check1      "execution"
    stage_types,gen_datasheet1   "execution"
    stage_types,release_data1    "release_data"

    node_types,spec1             "inputs"
    node_types,spec_check1       "spec_check"
    node_types,gen_datasheet1    "gen_datasheet"
    node_types,release_data1     "release_data"

    node_descriptions,spec1           "Analog block spec (YAML)"
    node_descriptions,spec_check1     "Spec schema: pins vs supplies, PVT corners, every spec has a limit + measurement"
    node_descriptions,gen_datasheet1  "CACE datasheet (cace_format 5.2) + testbench templates, validated by CACE"
    node_descriptions,release_data1   "Release the spec + datasheet (AD_SPEC_EXIT)"

    mmmc,enabled            false

    runtime,timeout,spec1            10
    runtime,timeout,spec_check1      10
    runtime,timeout,gen_datasheet1   10
    runtime,timeout,release_data1    10

    mandatory_input_groups {
        spec_inputs {ad_spec(input,spec)}
    }
    mandatory_user_inputs {
        ad_spec(input,spec)
    }

    output,report_dir   "reports/ad_spec"
    output,results_dir  "results/ad_spec"
    output,work_dir     "work/AD_SPEC"

    supported_tools {cace}
    default_tool    "cace"
}

set _node_config_dir [file dirname [info script]]
set _tool_name [expr {[info exists ad_spec(tool,name)] ? $ad_spec(tool,name) : $ad_spec(default_tool)}]
set _tool_config "$_node_config_dir/AD_SPEC_${_tool_name}_config.tcl"
if {[file exists $_tool_config]} { source $_tool_config } else {
    puts "ERROR: Tool config not found: $_tool_config"
    puts "       Supported tools: $ad_spec(supported_tools)"
    exit 1
}
unset -nocomplain _ad_exec_stages _s _sub

set ad_spec(merge_handoff_stage)   release_data1
set ad_spec(merge_parallel_stages) {release_data1}
