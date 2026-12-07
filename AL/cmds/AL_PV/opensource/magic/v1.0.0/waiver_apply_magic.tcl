#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AL_PV — waiver_apply (opensource / magic)
# DRC waivers: the per-rule counts of both engines (drc1 / drc_full1) ->
# outputs/violations.csv (rule, engine, count, status); al_pv(oss,waivers) YAML
# (rule glob, engine?, reason, owner, expires) applied ->
# outputs/violations_final.csv, reports/waivers.rpt (expired / unused listed; a
# malformed waiver fails the stage).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AL_PV"
set STAGE_NAME "waiver_apply"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_flow_utils.tcl"

set design_name [oss_get flow design_name]
source "$::env(CBFLOW_AL_DIR)/utils/utilities/$::env(UTILITIES_VERSION)/oss_al_utils.tcl"

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

flow_proc collect {
    al_py "$::REPORTS_DIR/drc_collect.log" drc-collect \
        --klayout-why [al_node_out drc drc_klayout_why.rpt] \
        --magic-why [al_node_out drc_full drc_magic_why.rpt] -o [oss_stage_out violations.csv]
}

flow_proc waive {
    set _w [oss_get_opt al_pv oss,waivers]
    if {$_w ne "" && ![file exists $_w]} { error "al_pv(oss,waivers): $_w not found" }
    al_py "$::REPORTS_DIR/waive.log" waive --violations [oss_stage_out violations.csv] \
        {*}[expr {$_w ne "" ? [list --waivers $_w] : {}}] \
        -o [oss_stage_out violations_final.csv] --report "$::REPORTS_DIR/waivers.rpt"
    file copy -force [oss_stage_out violations_final.csv] "$::REPORTS_DIR/violations_final.csv"
}

oss_exec_all
exit
