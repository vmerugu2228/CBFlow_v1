#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AL_ABSTRACT — check (opensource / magic)
# Abstract check: LEF MACRO = the top cell, LEF pins = the schematic's .subckt
# pins, the AD_MODEL model (when staged) defines the top module with the same
# ports; size -> reports/abstract.rpt, outputs/abstract_check.status
# (al_abstract(oss,pins,must_match) fails on a pin difference).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AL_ABSTRACT"
set STAGE_NAME "check"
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

flow_proc check {
    set _m [al_input_opt model]
    al_py "$::REPORTS_DIR/abstract_check.log" abstract-check --lef [al_node_out abstract abstract.lef] \
        --cell [al_top] --netlist [oss_input netlist_lvs] \
        {*}[expr {$_m ne "" ? [list --model $_m] : {}}] \
        --must-match [expr {[is_true [oss_get al_abstract oss,pins,must_match]] ? "true" : "false"}] \
        -o "$::REPORTS_DIR/abstract.rpt" --status [oss_stage_out abstract_check.status]
}

flow_proc gate {
    set _r "$::REPORTS_DIR/abstract.rpt"
    al_gate [oss_stage_out abstract_check.status] "abstract check FAILED: LEF / model vs schematic — $_r"
    handle_info "abstract check PASS — $_r"
}

oss_exec_all
exit
