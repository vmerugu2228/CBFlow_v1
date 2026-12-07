#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AL_LAYOUT — check (opensource / magic)
# Layout check-in, step 2: the streamed GDS holds the top cell; its ports equal
# the .subckt pins of the schematic LVS netlist (al_layout(oss,pins,must_match)
# fails on a difference; oss,pins,ignore globs); size / area ->
# reports/layout_check.rpt, outputs/layout_check.status.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AL_LAYOUT"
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
    global design_name
    set _ign [oss_get_opt al_layout oss,pins,ignore]
    al_py "$::REPORTS_DIR/layout_check.log" layout-check \
        --gds [al_node_out stream ${design_name}.gds] --cell [al_top] \
        --ports [al_node_out stream ports.txt] --bbox [al_node_out stream bbox.txt] \
        --netlist [oss_input netlist_lvs] \
        --must-match [expr {[is_true [oss_get al_layout oss,pins,must_match]] ? "true" : "false"}] \
        {*}[expr {[llength $_ign] ? [list --ignore {*}$_ign] : {}}] \
        -o "$::REPORTS_DIR/layout_check.rpt" --status [oss_stage_out layout_check.status]
}

# Gate — last, so the report exists when it fails
flow_proc gate {
    al_gate [oss_stage_out layout_check.status] "layout check FAILED (top cell / pins vs schematic) — see $::REPORTS_DIR/layout_check.rpt"
    handle_info "layout check PASS — $::REPORTS_DIR/layout_check.rpt"
}

oss_exec_all
exit
