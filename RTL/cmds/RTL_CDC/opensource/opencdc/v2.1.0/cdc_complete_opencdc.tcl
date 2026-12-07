#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow RTL_CDC — cdc_complete (opensource / container tclsh → yosys + python3)
# Structural CDC completeness: every crossing of the flat CDC netlist (cdc_setup
# design_sv2v.v, init stubs.v as black boxes) enumerated exactly — opencdc truncates
# its traversal at 10000 paths per register — and matched against the CDC waiver
# groups (<arr>(oss,waivers): CDC0* waivers with a message regex) and the
# synchroniser patterns (<arr>(oss,complete,sync_patterns)).
#   reports/completeness.rpt          flops, clock signatures, every crossing + cover
#   outputs/completeness_violations.csv  uncovered crossings as CDC-STRUCT errors
#                                      (merged into the findings by waiver_apply)
# Helper: RTL/utils/oss/cdc_complete.py
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "RTL_CDC"
set STAGE_NAME "cdc_complete"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_flow_utils.tcl"

set design_name [oss_get flow design_name]
source "$::env(CBFLOW_RTL_DIR)/utils/utilities/$::env(UTILITIES_VERSION)/oss_rtl_utils.tcl"

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

# the flat CDC netlist (as opencdc reads it) -> yosys JSON
flow_proc netlist {
    set _su "[cbflow_node_dir [oss_chain_node cdc_setup]]/outputs"
    oss_run "$::REPORTS_DIR/netlist.log" yosys -q -p "read_verilog -lib [rtl_init_out stubs.v]; read_verilog -sv $_su/design_sv2v.v; hierarchy -top [rtl_top]; proc; opt_clean; write_json [oss_stage_out cdc_netlist.json]"
}

# crossings vs waiver groups + synchronisers -> completeness.rpt + CDC-STRUCT rows
flow_proc check {
    set _arr [oss_flow_arr]
    if {![info exists ::${_arr}(oss,complete,sync_patterns)]} {
        error "${_arr}(oss,complete,sync_patterns) is not set — RTL_CDC_opencdc_config.tcl not loaded?"
    }
    set _sync {}
    foreach _p [set ::${_arr}(oss,complete,sync_patterns)] { lappend _sync --sync $_p }
    set _w [oss_get_opt $_arr oss,waivers]
    if {$_w ne "" && ![file exists $_w]} { error "${_arr}(oss,waivers): $_w not found" }
    set _wa [expr {$_w ne "" ? [list --waivers $_w] : {}}]
    oss_py "$::REPORTS_DIR/cdc_complete.log" "$::env(CBFLOW_RTL_DIR)/utils/oss/cdc_complete.py" \
        --json [oss_stage_out cdc_netlist.json] --design $::design_name \
        --file "work/$::FLOW_TYPE/[oss_chain_node cdc_setup]/outputs/design_sv2v.v" \
        {*}$_wa {*}$_sync --report "$::REPORTS_DIR/completeness.rpt" -o [oss_stage_out completeness_violations.csv]
    set _r "$::REPORTS_DIR/completeness.rpt"
    handle_info "CDC completeness: [oss_report_value $_r Crossings] crossing(s), [oss_report_value $_r Uncovered] uncovered (CDC-STRUCT) — $_r"
}

oss_exec_all
exit
