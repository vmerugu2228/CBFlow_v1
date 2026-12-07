#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AL_PEX — check (opensource / magic)
# PEX check: the top .subckt of the extracted netlist carries exactly the
# schematic's pins; it is rewritten in the schematic's pin order (the AD_PEX_SIM
# testbenches instantiate the cell positionally) -> outputs/<d>.pex.spice;
# R / C / device counts in reports/pex.rpt; outputs/pex_check.status. A pin
# difference fails the stage.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AL_PEX"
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
    al_py "$::REPORTS_DIR/pex_check.log" pex-check --pex [al_node_out extract pex_raw.spice] --cell [al_top] \
        --netlist [oss_input netlist_lvs] -o [oss_stage_out ${design_name}.pex.spice] \
        --report "$::REPORTS_DIR/pex.rpt" --status [oss_stage_out pex_check.status]
}

flow_proc gate {
    set _r "$::REPORTS_DIR/pex.rpt"
    al_gate [oss_stage_out pex_check.status] "PEX check FAILED: [oss_report_value $_r {Pin mismatches}] pin mismatch(es) vs the schematic — $_r"
    handle_info "PEX check PASS: [oss_report_value $_r Resistors] R, [oss_report_value $_r Capacitors] C — $_r"
}

oss_exec_all
exit
