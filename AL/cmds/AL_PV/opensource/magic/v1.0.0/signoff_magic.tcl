#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AL_PV — signoff (opensource / magic)
# LAYOUT_EXIT sign-off: open DRC (after waivers) <= al_pv(signoff,max_drc) and
# the Netgen result matches al_pv(signoff,lvs_pass) ->
# reports/al_pv_signoff.rpt, outputs/signoff.status; a FAIL fails the stage.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AL_PV"
set STAGE_NAME "signoff"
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

flow_proc signoff {
    global design_name
    al_py "$::REPORTS_DIR/signoff.log" pv-signoff \
        --violations [al_node_out waiver_apply violations_final.csv] --lvs [al_node_out lvs lvs.rpt] \
        --design $design_name --max-drc [oss_get al_pv signoff,max_drc] \
        -o "$::REPORTS_DIR/al_pv_signoff.rpt" --status [oss_stage_out signoff.status]
}

flow_proc gate {
    set _r "$::REPORTS_DIR/al_pv_signoff.rpt"
    al_gate [oss_stage_out signoff.status] \
        "LAYOUT_EXIT sign-off FAILED: [oss_report_value $_r {Open DRC}] open DRC, LVS mismatch [oss_report_value $_r {LVS mismatch}] — $_r"
    handle_info "LAYOUT_EXIT sign-off PASS — $_r"
}

oss_exec_all
exit
