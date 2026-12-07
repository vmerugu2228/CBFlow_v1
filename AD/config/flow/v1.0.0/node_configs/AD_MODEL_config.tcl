#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║    AD_MODEL Flow Configuration — behavioural model vs spec / SPICE          ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
#
# The block's behavioural model (Verilog, wire / reg ports, optional
# Verilog-A compiled with openvaf) is checked before RTL / DV / PD use it:
#   model_check  model ports vs the spec pins (name, direction) and the
#                schematic .subckt ports; the model compiles (iverilog, openvaf)
#   model_sim    directed checks from the spec (model.checks: input settings,
#                expected output levels, output toggling / frequency) in
#                iverilog, compared against the AD_SIM CACE results where the
#                check names a spec (tolerance project(ad,model,tolerance_pct))
#                — no mixed-signal co-simulation
# Inputs: ad_model(input,model) (user); ad_model(input,release_tag)
# "SCHEMATIC_SIGNOFF" — spec + schematic netlist (AD_SCHEMATIC) and the CACE
# results (AD_SIM) of that exit (handshake AD_MODEL,spec|sch|simres).
# Released as MODEL_EXIT: model/<d>.v (+ model/<d>.va / .osdi), reports/ —
# RTL / DV / PD and AL_ABSTRACT read model/<d>.v.
#
# Supported tools:
#   · iverilog (vendor opensource — iverilog / vvp, openvaf; AD/utils/oss/ad_tool.py)
#   · ams      (vendor cadence — SCAFFOLD: AMS Designer / Xcelium real-number model checks)

array set ad_model {
    stages {model1 spec1 sch1 simres1 model_check1 model_sim1 release_data1}

    dependencies,model1         {}
    dependencies,spec1          {}
    dependencies,sch1           {}
    dependencies,simres1        {}
    dependencies,model_check1   {model1 spec1 sch1}
    dependencies,model_sim1     {model_check1 simres1}
    dependencies,release_data1  {model_sim1}
}

set _ad_exec_stages {model_check1 model_sim1 release_data1}
foreach _s $_ad_exec_stages {
    set ad_model(subnodes,$_s) {setup run validate finish}
    set ad_model(subnode_dependencies,${_s},setup)    {}
    set ad_model(subnode_dependencies,${_s},run)      {setup}
    set ad_model(subnode_dependencies,${_s},validate) {run}
    set ad_model(subnode_dependencies,${_s},finish)   {validate}
    foreach _sub {setup run validate finish} {
        set ad_model(subnode_work_dirs,${_s},${_sub}) "work/${_s}/${_sub}"
    }
}

array set ad_model {
    stage_types,model1         "inputs"
    stage_types,spec1          "inputs"
    stage_types,sch1           "inputs"
    stage_types,simres1        "inputs"
    stage_types,model_check1   "execution"
    stage_types,model_sim1     "execution"
    stage_types,release_data1  "release_data"

    node_types,model1          "inputs"
    node_types,spec1           "inputs"
    node_types,sch1            "inputs"
    node_types,simres1         "inputs"
    node_types,model_check1    "model_check"
    node_types,model_sim1      "model_sim"
    node_types,release_data1   "release_data"

    node_descriptions,model1         "Behavioural model (Verilog)"
    node_descriptions,spec1          "Analog spec (schematic release)"
    node_descriptions,sch1           "Schematic netlist (.subckt ports; schematic release)"
    node_descriptions,simres1        "CACE results (AD_SIM release; optional)"
    node_descriptions,model_check1   "Model ports vs spec pins / .subckt; compile (iverilog, openvaf)"
    node_descriptions,model_sim1     "Directed checks from the spec vs the CACE results"
    node_descriptions,release_data1  "Release the model (MODEL_EXIT)"

    mmmc,enabled            false

    runtime,timeout,model1         10
    runtime,timeout,spec1          10
    runtime,timeout,sch1           10
    runtime,timeout,simres1        10
    runtime,timeout,model_check1   10
    runtime,timeout,model_sim1     20
    runtime,timeout,release_data1  10

    mandatory_input_groups {
        model_inputs {ad_model(input,model)}
        spec_inputs  {ad_model(input,spec) ad_model(input,sch)}
    }
    mandatory_user_inputs {
        ad_model(input,model)
        ad_model(input,spec)
        ad_model(input,sch)
    }

    output,report_dir   "reports/ad_model"
    output,results_dir  "results/ad_model"
    output,work_dir     "work/AD_MODEL"

    supported_tools {iverilog ams}
    default_tool    "iverilog"
}

set _node_config_dir [file dirname [info script]]
set _tool_name [expr {[info exists ad_model(tool,name)] && $ad_model(tool,name) ne ""
                      ? $ad_model(tool,name) : $ad_model(default_tool)}]
if {[info exists ::env(CBFLOW_TOOL_NAME)] && $::env(CBFLOW_TOOL_NAME) ne ""} { set _tool_name $::env(CBFLOW_TOOL_NAME) }
set _tool_config "$_node_config_dir/AD_MODEL_${_tool_name}_config.tcl"
if {[file exists $_tool_config]} { source $_tool_config } else {
    puts "ERROR: Tool config not found: $_tool_config"
    puts "       Supported tools: $ad_model(supported_tools)"
    exit 1
}
unset -nocomplain _ad_exec_stages _s _sub

set ad_model(merge_handoff_stage)   release_data1
set ad_model(merge_parallel_stages) {release_data1}
