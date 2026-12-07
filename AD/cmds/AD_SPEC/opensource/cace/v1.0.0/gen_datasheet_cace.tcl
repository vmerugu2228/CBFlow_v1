#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AD_SPEC — gen_datasheet (opensource / container tclsh)
# The CACE datasheet (cace_format 5.2) from the checked spec: pins, default
# conditions (supplies, temperature, process corner, Monte Carlo iterations),
# one parameter per spec (ngspice testbench template, limits, PVT enumeration)
# merged over the upstream datasheet; templates + DUT symbols copied beside it;
# read back by CACE's datasheet reader (datasheet.rpt: Datasheet : VALID).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AD_SPEC"
set STAGE_NAME "gen_datasheet"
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

flow_proc generate {
    global design_name ad_tool
    set _sj "[cbflow_node_dir [oss_chain_node spec_check]]/outputs/spec.json"
    oss_py "$::REPORTS_DIR/datasheet.log" $ad_tool datasheet --spec $_sj \
        --out-dir [oss_stage_out cace] --report "$::REPORTS_DIR/datasheet.rpt"
}

flow_proc verdict {
    global design_name
    set _r "$::REPORTS_DIR/datasheet.rpt"
    set _ds "[oss_stage_out cace]/${design_name}.yaml"
    if {![file exists $_ds]} { error "CACE datasheet not written: $_ds" }
    set _fh [open $_r]; set _t [read $_fh]; close $_fh
    if {![regexp -line {^Datasheet\s*:\s*VALID} $_t]} {
        error "CACE datasheet not validated by CACE (see $_r)"
    }
    set _n [oss_report_value $_r Parameters]
    oss_write_file [oss_stage_out datasheet.status] "datasheet $_ds\nparameters $_n\n"
    handle_info "CACE datasheet $_ds: $_n parameters"
}

oss_exec_all
exit
