#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║    AD_SCHEMATIC Flow Configuration — schematic to simulation / LVS netlists  ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
#
# The designer's schematic (a directory: <d>.sch + <d>.sym + the sub-cell
# schematics / symbols, optional project xschemrc) is netlisted headless into
#   netlist/<d>.spice       simulation netlist (top as .subckt) — AD_SIM
#   netlist/<d>.lvs.spice   LVS netlist (lvs_netlist mode)       — AL_PV
# and checked: top .subckt ports and symbol pins vs the AD_SPEC pins (name,
# direction), ERC-like checks (port not connected inside the subcircuit,
# single-connection nets, sub-circuits IS MISSING).
#
# Inputs: ad_schematic(input,schematic) — the schematic directory (user); the
# AD_SPEC release (ad_schematic(input,release_tag) "AD_SPEC_EXIT": spec/
# <d>.analog.yaml + cace/<d>.yaml, handshake AD_SCHEMATIC,spec|cace).
# Released as SCHEMATIC_SIGNOFF (signed off by AD_SIM on this release):
# netlist/, schematic/ (sch + sym), spec/ + cace/ (carried for AD_SIM /
# AD_PEX_SIM / AD_MODEL), reports/.
#
# Supported tools:
#   · xschem   (vendor opensource — xschem + AD/utils/oss/ad_tool.py)
#   · virtuoso (vendor cadence — SCAFFOLD: Virtuoso schematic + si netlisting)

array set ad_schematic {
    stages {schematic1 spec1 cace1 netlist1 erc1 release_data1}

    dependencies,schematic1     {}
    dependencies,spec1          {}
    dependencies,cace1          {}
    dependencies,netlist1       {schematic1}
    dependencies,erc1           {netlist1 spec1}
    dependencies,release_data1  {erc1 cace1}
}

set _ad_exec_stages {netlist1 erc1 release_data1}
foreach _s $_ad_exec_stages {
    set ad_schematic(subnodes,$_s) {setup run validate finish}
    set ad_schematic(subnode_dependencies,${_s},setup)    {}
    set ad_schematic(subnode_dependencies,${_s},run)      {setup}
    set ad_schematic(subnode_dependencies,${_s},validate) {run}
    set ad_schematic(subnode_dependencies,${_s},finish)   {validate}
    foreach _sub {setup run validate finish} {
        set ad_schematic(subnode_work_dirs,${_s},${_sub}) "work/${_s}/${_sub}"
    }
}

array set ad_schematic {
    stage_types,schematic1     "inputs"
    stage_types,spec1          "inputs"
    stage_types,cace1          "inputs"
    stage_types,netlist1       "execution"
    stage_types,erc1           "execution"
    stage_types,release_data1  "release_data"

    node_types,schematic1      "inputs"
    node_types,spec1           "inputs"
    node_types,cace1           "inputs"
    node_types,netlist1        "netlist"
    node_types,erc1            "erc"
    node_types,release_data1   "release_data"

    node_descriptions,schematic1     "Schematic directory (<d>.sch + <d>.sym + sub-cells)"
    node_descriptions,spec1          "Analog spec (AD_SPEC release)"
    node_descriptions,cace1          "CACE datasheet (AD_SPEC release)"
    node_descriptions,netlist1       "Simulation + LVS netlists (top as .subckt)"
    node_descriptions,erc1           "Ports / symbol pins vs spec; ERC-like netlist checks"
    node_descriptions,release_data1  "Release netlists + schematic (SCHEMATIC_SIGNOFF)"

    mmmc,enabled            false

    runtime,timeout,schematic1     10
    runtime,timeout,spec1          10
    runtime,timeout,cace1          10
    runtime,timeout,netlist1       20
    runtime,timeout,erc1           10
    runtime,timeout,release_data1  10

    mandatory_input_groups {
        schematic_inputs {ad_schematic(input,schematic)}
        spec_inputs      {ad_schematic(input,spec) ad_schematic(input,cace)}
    }
    mandatory_user_inputs {
        ad_schematic(input,schematic)
        ad_schematic(input,spec)
        ad_schematic(input,cace)
    }

    output,report_dir   "reports/ad_schematic"
    output,results_dir  "results/ad_schematic"
    output,work_dir     "work/AD_SCHEMATIC"

    supported_tools {xschem virtuoso}
    default_tool    "xschem"
}

set _node_config_dir [file dirname [info script]]
set _tool_name [expr {[info exists ad_schematic(tool,name)] && $ad_schematic(tool,name) ne ""
                      ? $ad_schematic(tool,name) : $ad_schematic(default_tool)}]
if {[info exists ::env(CBFLOW_TOOL_NAME)] && $::env(CBFLOW_TOOL_NAME) ne ""} { set _tool_name $::env(CBFLOW_TOOL_NAME) }
set _tool_config "$_node_config_dir/AD_SCHEMATIC_${_tool_name}_config.tcl"
if {[file exists $_tool_config]} { source $_tool_config } else {
    puts "ERROR: Tool config not found: $_tool_config"
    puts "       Supported tools: $ad_schematic(supported_tools)"
    exit 1
}
unset -nocomplain _ad_exec_stages _s _sub

set ad_schematic(merge_handoff_stage)   release_data1
set ad_schematic(merge_parallel_stages) {release_data1}
