#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AD_PEX_SIM — cace_report (opensource / container tclsh)
# Per-spec pass / fail from the CACE summary (ad_tool.py cace-report): measured
# min / typ / max vs the limits of every datasheet parameter -> reports/
# cace_summary.rpt (Parameters / Passed / Failed / Sim errors / Skipped /
# Unmeasured specs), outputs/cace.csv, outputs/cace_results.json. Fails when a
# spec fails, errors or is not measured (ad_pex_sim(oss,signoff,fail_on_spec)).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AD_PEX_SIM"
set STAGE_NAME "cace_report"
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

flow_proc report {
    global design_name ad_tool
    set _runs "[cbflow_node_dir [oss_chain_node cace_run]]/outputs/runs"
    set _proj "[cbflow_node_dir [oss_chain_node cace_setup]]/outputs/cace_proj"
    set _sj "[cbflow_node_dir [oss_chain_node cace_setup]]/outputs/spec.json"
    oss_py "$::REPORTS_DIR/cace_report.log" $ad_tool cace-report --proj $_proj --run-path $_runs --spec $_sj \
        --cace "$_proj/cace/${design_name}.yaml" --source [oss_get ad_pex_sim oss,cace,source] \
        --report "$::REPORTS_DIR/cace_summary.rpt" --csv [oss_stage_out cace.csv] --json [oss_stage_out cace_results.json]
    file copy -force [ad_cace_summary $_runs] "$::REPORTS_DIR/cace_summary.md"
}

flow_proc verdict {
    set _r "$::REPORTS_DIR/cace_summary.rpt"
    set _bad 0
    foreach _k {Failed {Sim errors} {Unmeasured specs}} { incr _bad [oss_report_value $_r $_k] }
    handle_info "CACE: [oss_report_value $_r Parameters] results, [oss_report_value $_r Passed] passed,\
                 [oss_report_value $_r Failed] failed, [oss_report_value $_r {Sim errors}] errors,\
                 [oss_report_value $_r {Unmeasured specs}] unmeasured specs"
    if {$_bad > 0 && [is_true [oss_get ad_pex_sim oss,signoff,fail_on_spec]]} {
        error "$_bad spec result(s) fail / error / unmeasured — see $_r"
    }
}

oss_exec_all
exit
