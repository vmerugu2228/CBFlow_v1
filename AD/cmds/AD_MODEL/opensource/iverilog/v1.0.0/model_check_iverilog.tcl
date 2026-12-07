#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AD_MODEL — model_check (opensource / container tclsh -> iverilog, openvaf)
# The behavioural model against the spec and the schematic: model ports vs the
# spec pins (name, direction) and the schematic .subckt ports (ad_tool.py
# model-ports), the model compiles (iverilog <ad_model(oss,iverilog,flags)>),
# every Verilog-A model of ad_model(oss,veriloga) compiles (openvaf -> .osdi).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AD_MODEL"
set STAGE_NAME "model_check"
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
    oss_py "$::REPORTS_DIR/model_check.log" $ad_tool spec-check --no-cace --spec [oss_input spec] --block $design_name \
        -o [oss_stage_out spec.json] --report "$::REPORTS_DIR/spec_pins.rpt"
    set _m [oss_input model]
    oss_py "$::REPORTS_DIR/model_check.log" $ad_tool model-ports --spec [oss_stage_out spec.json] --model $_m \
        --netlist [oss_input sch] --report "$::REPORTS_DIR/model_ports.rpt"
    oss_run "$::REPORTS_DIR/iverilog_compile.log" iverilog {*}[oss_get ad_model oss,iverilog,flags] \
        -s $design_name -o "$::WORK_DIR/run/model_compile.vvp" $_m
    foreach _va [oss_get_opt ad_model oss,veriloga] {
        oss_run "$::REPORTS_DIR/openvaf.log" openvaf $_va -o [oss_stage_out [file rootname [file tail $_va]].osdi]
    }
}

flow_proc report {
    set _r "$::REPORTS_DIR/model_ports.rpt"
    oss_write_file [oss_stage_out model_check.status] \
        "model [oss_input model]\nports [oss_report_value $_r {Model ports}]\nmismatches [oss_report_value $_r Mismatches]\n"
    handle_info "model ports: [oss_report_value $_r {Model ports}], mismatches [oss_report_value $_r Mismatches]; compiled"
}

oss_exec_all
exit
