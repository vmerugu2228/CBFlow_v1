#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AD_MODEL — model_sim (opensource / container tclsh -> iverilog / vvp)
# Directed checks of the model from the spec's model.checks (ad_tool.py
# model-tb): input settings, expected output levels, output toggling over a
# window -> frequency, compared (ad_tool.py model-compare) against the AD_SIM
# CACE results of the named spec (typ measured; else the spec typ) within
# project(ad,model,tolerance_pct). No mixed-signal co-simulation.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AD_MODEL"
set STAGE_NAME "model_sim"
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

flow_proc simulate {
    global design_name ad_tool
    set _sj "[cbflow_node_dir [oss_chain_node model_check]]/outputs/spec.json"
    set _tb "$::WORK_DIR/run/model_tb.v"
    oss_py "$::REPORTS_DIR/model_sim.log" $ad_tool model-tb --spec $_sj -o $_tb
    oss_run "$::REPORTS_DIR/iverilog_tb.log" iverilog {*}[oss_get ad_model oss,iverilog,flags] \
        -o "$::WORK_DIR/run/model_tb.vvp" $_tb [oss_input model]
    oss_run "$::REPORTS_DIR/model_vvp.log" vvp -n "$::WORK_DIR/run/model_tb.vvp"
}

flow_proc compare {
    global ad_tool
    set _sj "[cbflow_node_dir [oss_chain_node model_check]]/outputs/spec.json"
    set _res [ad_optional_input simres]
    if {$_res eq ""} { handle_warning "no AD_SIM CACE results (simres input) — model checks compare against the spec typ only" }
    oss_py "$::REPORTS_DIR/model_compare.log" $ad_tool model-compare --spec $_sj --log "$::REPORTS_DIR/model_vvp.log" \
        {*}[expr {$_res ne "" ? [list --results $_res] : {}}] \
        --tolerance [oss_get project ad,model,tolerance_pct] --report "$::REPORTS_DIR/model_compare.rpt"
    set _r "$::REPORTS_DIR/model_compare.rpt"
    oss_write_file [oss_stage_out model_sim.status] \
        "checks [oss_report_value $_r Checks]\npassed [oss_report_value $_r Passed]\ncompared [oss_report_value $_r {Compared to SPICE}]\n"
    handle_info "model checks: [oss_report_value $_r Passed] / [oss_report_value $_r Checks] passed,\
                 [oss_report_value $_r {Compared to SPICE}] compared to SPICE"
}

oss_exec_all
exit
