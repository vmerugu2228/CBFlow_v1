#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AD_SCHEMATIC (opensource) — release_data Subnode Handler
# Subnodes: setup, run, validate, finish (delegated to handler_dispatch)
# Tool binary: ad_schematic(oss,tool,release_data)
# ═══════════════════════════════════════════════════════════════════════════════

source "$::env(SCRIPTS_ROOT)/utilities/$::env(UTILITIES_VERSION)/handler_common.tcl"
source "$::env(SCRIPTS_ROOT)/utilities/$::env(UTILITIES_VERSION)/launch_utils.tcl"

lassign [handler_parse_args $argv $argc] subnode_name run_dir node_name
handler_load_configs $run_dir "AD_SCHEMATIC"

set ::flow_type "AD_SCHEMATIC"
set stage_name "release_data"
if {$node_name eq ""} { set node_name [cbflow_node_name] }

set _tool_ver [handler_tool_version]
set cmd_file "$::env(CBFLOW_AD_DIR)/cmds/AD_SCHEMATIC/opensource/xschem/$_tool_ver/release_data_xschem.tcl"

set test_mode [handler_is_test_mode]
if {![info exists ::ad_schematic(oss,tool,$stage_name)]} {
    puts "ERROR: ad_schematic(oss,tool,$stage_name) not set — AD_SCHEMATIC_xschem_config.tcl not loaded?"
    exit 1
}
set _tool $::ad_schematic(oss,tool,$stage_name)

handler_dispatch $subnode_name $run_dir $::flow_type $node_name $stage_name \
                 $cmd_file $test_mode $_tool
