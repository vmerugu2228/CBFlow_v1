#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AD_SIM (opensource) — release_data Subnode Handler
# Subnodes: setup, run, validate, finish (delegated to handler_dispatch)
# Tool binary: ad_sim(oss,tool,release_data)
# ═══════════════════════════════════════════════════════════════════════════════

source "$::env(SCRIPTS_ROOT)/utilities/$::env(UTILITIES_VERSION)/handler_common.tcl"
source "$::env(SCRIPTS_ROOT)/utilities/$::env(UTILITIES_VERSION)/launch_utils.tcl"

lassign [handler_parse_args $argv $argc] subnode_name run_dir node_name
handler_load_configs $run_dir "AD_SIM"

set ::flow_type "AD_SIM"
set stage_name "release_data"
if {$node_name eq ""} { set node_name [cbflow_node_name] }

set _tool_ver [handler_tool_version]
set cmd_file "$::env(CBFLOW_AD_DIR)/cmds/AD_SIM/opensource/ngspice/$_tool_ver/release_data_ngspice.tcl"

set test_mode [handler_is_test_mode]
if {![info exists ::ad_sim(oss,tool,$stage_name)]} {
    puts "ERROR: ad_sim(oss,tool,$stage_name) not set — AD_SIM_ngspice_config.tcl not loaded?"
    exit 1
}
set _tool $::ad_sim(oss,tool,$stage_name)

handler_dispatch $subnode_name $run_dir $::flow_type $node_name $stage_name \
                 $cmd_file $test_mode $_tool
