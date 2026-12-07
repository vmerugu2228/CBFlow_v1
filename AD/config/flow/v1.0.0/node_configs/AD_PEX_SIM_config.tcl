#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║    AD_PEX_SIM Flow Configuration — post-layout characterization (CACE)       ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
#
# CACE characterizes AL's extracted (R-C parasitic) netlist against every
# spec of the CACE datasheet over the PVT corners (+ Monte Carlo) — the same
# characterization as AD_SIM, on the layout. The extracted .subckt ports are
# put in the schematic order (testbenches instantiate the schematic symbol).
# Fails when a spec fails (ad_pex_sim(oss,signoff,fail_on_spec)).
#
# Inputs: ad_pex_sim(input,release_tag) "SCHEMATIC_SIGNOFF" (spec / cace /
# schematic netlist of the AD_SCHEMATIC release, handshake
# AD_PEX_SIM,spec|cace|sch) and ad_pex_sim(input,pex_release_tag) "PEX_EXIT"
# (AL_PEX release netlist/<d>.pex.spice, handshake AD_PEX_SIM,pex).
# Releases ANALOG_SIGNOFF: reports/ (cace_summary.rpt, <d>_cace_results.json,
# <d>_cace.csv, summary.md).
#
# Supported tools:
#   · ngspice (vendor opensource — CACE driving ngspice; AD/utils/oss/ad_tool.py)
#   · spectre (vendor cadence — SCAFFOLD: Spectre / ADE Assembler corners + MC)

array set ad_pex_sim {
    stages {spec1 cace1 sch1 pex1 cace_setup1 cace_run1 cace_report1 release_data1}

    dependencies,spec1          {}
    dependencies,cace1          {}
    dependencies,sch1           {}
    dependencies,pex1           {}
    dependencies,cace_setup1    {spec1 cace1 sch1 pex1}
    dependencies,cace_run1      {cace_setup1}
    dependencies,cace_report1   {cace_run1}
    dependencies,release_data1  {cace_report1}
}

set _ad_exec_stages {cace_setup1 cace_run1 cace_report1 release_data1}
foreach _s $_ad_exec_stages {
    set ad_pex_sim(subnodes,$_s) {setup run validate finish}
    set ad_pex_sim(subnode_dependencies,${_s},setup)    {}
    set ad_pex_sim(subnode_dependencies,${_s},run)      {setup}
    set ad_pex_sim(subnode_dependencies,${_s},validate) {run}
    set ad_pex_sim(subnode_dependencies,${_s},finish)   {validate}
    foreach _sub {setup run validate finish} {
        set ad_pex_sim(subnode_work_dirs,${_s},${_sub}) "work/${_s}/${_sub}"
    }
}

array set ad_pex_sim {
    stage_types,spec1          "inputs"
    stage_types,cace1          "inputs"
    stage_types,sch1           "inputs"
    stage_types,pex1           "inputs"
    stage_types,cace_setup1    "execution"
    stage_types,cace_run1      "execution"
    stage_types,cace_report1   "execution"
    stage_types,release_data1  "release_data"

    node_types,spec1           "inputs"
    node_types,cace1           "inputs"
    node_types,sch1            "inputs"
    node_types,pex1            "inputs"
    node_types,cace_setup1     "cace_setup"
    node_types,cace_run1       "cace_run"
    node_types,cace_report1    "cace_report"
    node_types,release_data1   "release_data"

    node_descriptions,spec1          "Analog spec (schematic release)"
    node_descriptions,cace1          "CACE datasheet + testbench templates (schematic release)"
    node_descriptions,sch1           "Schematic netlist (port order reference; schematic release)"
    node_descriptions,pex1           "Extracted (R-C) netlist (AL_PEX release)"
    node_descriptions,cace_setup1    "CACE project: datasheet, templates, extracted DUT netlist (schematic port order)"
    node_descriptions,cace_run1      "CACE characterization (ngspice) over the PVT corners / Monte Carlo"
    node_descriptions,cace_report1   "Per-spec pass / fail: measured min / typ / max vs limits"
    node_descriptions,release_data1  "Release the post-layout characterization (ANALOG_SIGNOFF)"

    mmmc,enabled            false

    runtime,timeout,spec1          10
    runtime,timeout,cace1          10
    runtime,timeout,sch1           10
    runtime,timeout,pex1           10
    runtime,timeout,cace_setup1    10
    runtime,timeout,cace_run1      1440
    runtime,timeout,cace_report1   10
    runtime,timeout,release_data1  10

    mandatory_input_groups {
        sim_inputs {ad_pex_sim(input,spec) ad_pex_sim(input,cace) ad_pex_sim(input,sch) ad_pex_sim(input,pex)}
    }
    mandatory_user_inputs {
        ad_pex_sim(input,spec)
        ad_pex_sim(input,cace)
        ad_pex_sim(input,sch)
        ad_pex_sim(input,pex)
    }

    output,report_dir   "reports/ad_pex_sim"
    output,results_dir  "results/ad_pex_sim"
    output,work_dir     "work/AD_PEX_SIM"

    supported_tools {ngspice spectre}
    default_tool    "ngspice"
}

set _node_config_dir [file dirname [info script]]
set _tool_name [expr {[info exists ad_pex_sim(tool,name)] && $ad_pex_sim(tool,name) ne ""
                      ? $ad_pex_sim(tool,name) : $ad_pex_sim(default_tool)}]
if {[info exists ::env(CBFLOW_TOOL_NAME)] && $::env(CBFLOW_TOOL_NAME) ne ""} { set _tool_name $::env(CBFLOW_TOOL_NAME) }
set _tool_config "$_node_config_dir/AD_PEX_SIM_${_tool_name}_config.tcl"
if {[file exists $_tool_config]} { source $_tool_config } else {
    puts "ERROR: Tool config not found: $_tool_config"
    puts "       Supported tools: $ad_pex_sim(supported_tools)"
    exit 1
}
unset -nocomplain _ad_exec_stages _s _sub

set ad_pex_sim(merge_handoff_stage)   release_data1
set ad_pex_sim(merge_parallel_stages) {release_data1}
