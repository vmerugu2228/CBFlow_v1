#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AD_SPEC — spec_check (opensource / container tclsh)
# Analog block spec check (CBflow analog spec v1): block, pins (dir / type /
# domain), supplies (every supply / ground pin has one: nominal, min <= nom <=
# max), PVT corners (process / temperature / supply / Monte Carlo), specs (unique,
# a limit min / max, a measurement: testbench template, method, or a parameter of
# the upstream CACE datasheet), model checks — written as spec.json.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AD_SPEC"
set STAGE_NAME "spec_check"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_flow_utils.tcl"
source "$::env(CBFLOW_AD_DIR)/utils/utilities/$::env(UTILITIES_VERSION)/oss_ad_utils.tcl"

set design_name [oss_get flow design_name]
set ad_tool [ad_tool_py]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

flow_proc check {
    global design_name ad_tool
    set ::spec [oss_input spec]
    handle_info "spec $::spec"
    oss_py "$::REPORTS_DIR/spec_check.log" $ad_tool spec-check --spec $::spec --block $design_name \
        -o [oss_stage_out spec.json] --report "$::REPORTS_DIR/spec_check.rpt"
}

flow_proc report {
    set _r "$::REPORTS_DIR/spec_check.rpt"
    handle_info "spec: [oss_report_value $_r Pins] pins, [oss_report_value $_r Supplies] supplies,\
                 [oss_report_value $_r Specs] specs, [oss_report_value $_r Corners] PVT corners,\
                 [oss_report_value $_r Errors] errors, [oss_report_value $_r Warnings] warnings"
}

oss_exec_all
exit
