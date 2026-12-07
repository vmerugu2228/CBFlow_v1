#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AD_SPEC (opensource) — gen_datasheet Subnode Handler
# Subnodes: setup, run, validate, finish (delegated to handler_dispatch)
# Tool binary: ad_spec(oss,tool,gen_datasheet)
# ═══════════════════════════════════════════════════════════════════════════════

source "$::env(SCRIPTS_ROOT)/utilities/$::env(UTILITIES_VERSION)/handler_common.tcl"
source "$::env(SCRIPTS_ROOT)/utilities/$::env(UTILITIES_VERSION)/launch_utils.tcl"

lassign [handler_parse_args $argv $argc] subnode_name run_dir node_name
handler_load_configs $run_dir "AD_SPEC"

set ::flow_type "AD_SPEC"
set stage_name "gen_datasheet"
if {$node_name eq ""} { set node_name [cbflow_node_name] }

set _tool_ver [handler_tool_version]
set cmd_file "$::env(CBFLOW_AD_DIR)/cmds/AD_SPEC/opensource/cace/$_tool_ver/gen_datasheet_cace.tcl"

set test_mode [handler_is_test_mode]
if {![info exists ::ad_spec(oss,tool,$stage_name)]} {
    puts "ERROR: ad_spec(oss,tool,$stage_name) not set — AD_SPEC_cace_config.tcl not loaded?"
    exit 1
}
set _tool $::ad_spec(oss,tool,$stage_name)

handler_dispatch $subnode_name $run_dir $::flow_type $node_name $stage_name \
                 $cmd_file $test_mode $_tool
