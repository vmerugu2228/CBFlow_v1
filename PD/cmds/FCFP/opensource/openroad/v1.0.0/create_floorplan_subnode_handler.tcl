#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow FCFP (opensource) — create_floorplan Subnode Handler
# Subnodes: setup, run, validate, finish (delegated to handler_dispatch)
# Tool binary per stage: fcfp(oss,tool,create_floorplan) (openroad | oss_tclsh)
# ═══════════════════════════════════════════════════════════════════════════════

source "$::env(SCRIPTS_ROOT)/utilities/$::env(UTILITIES_VERSION)/handler_common.tcl"
source "$::env(SCRIPTS_ROOT)/utilities/$::env(UTILITIES_VERSION)/launch_utils.tcl"

lassign [handler_parse_args $argv $argc] subnode_name run_dir node_name
handler_load_configs $run_dir "FCFP"

set ::flow_type "FCFP"
set stage_name "create_floorplan"
if {$node_name eq ""} { set node_name [cbflow_node_name] }

set _tool_ver [handler_tool_version OPENROAD_VERSION]
set cmd_file "$::env(FLOW_DIR)/PD/cmds/FCFP/opensource/openroad/$_tool_ver/create_floorplan_openroad.tcl"

set test_mode [handler_is_test_mode]
if {![info exists ::fcfp(oss,tool,$stage_name)]} {
    puts "ERROR: fcfp(oss,tool,$stage_name) not set — FCFP_openroad_config.tcl not loaded?"
    exit 1
}
set _tool $::fcfp(oss,tool,$stage_name)

handler_dispatch $subnode_name $run_dir $::flow_type $node_name $stage_name \
                 $cmd_file $test_mode $_tool
