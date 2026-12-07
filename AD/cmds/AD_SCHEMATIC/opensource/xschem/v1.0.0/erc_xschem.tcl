#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AD_SCHEMATIC — erc (opensource / container tclsh)
# Schematic checks (ad_tool.py sch-check) against the AD_SPEC spec: the top
# .subckt ports of both netlists and the symbol pins vs the spec pins (name,
# direction), sub-circuits IS MISSING, ports not connected inside a
# sub-circuit, single-connection nets (warnings; errors with
# ad_schematic(oss,erc,fail_on_warning)).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AD_SCHEMATIC"
set STAGE_NAME "erc"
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
    set _nl "[cbflow_node_dir [oss_chain_node netlist]]/outputs/netlist"
    set _sym "[ad_input_dir schematic]/${design_name}.sym"
    oss_py "$::REPORTS_DIR/erc.log" $ad_tool spec-check --no-cace --spec [oss_input spec] --block $design_name \
        -o [oss_stage_out spec.json] --report "$::REPORTS_DIR/spec_pins.rpt"
    set _symarg [expr {[file exists $_sym] ? [list --sym $_sym] : {}}]
    if {![llength $_symarg]} { handle_warning "no symbol ${design_name}.sym in the schematic directory — symbol pins not checked" }
    oss_py "$::REPORTS_DIR/erc.log" $ad_tool sch-check --spec [oss_stage_out spec.json] \
        --netlist "$_nl/${design_name}.spice" --lvs "$_nl/${design_name}.lvs.spice" {*}$_symarg \
        --report "$::REPORTS_DIR/erc.rpt"
}

flow_proc verdict {
    set _r "$::REPORTS_DIR/erc.rpt"
    set _e [oss_report_value $_r Errors]
    set _w [oss_report_value $_r Warnings]
    set _m [oss_report_value $_r Mismatches]
    if {$_w > 0 && [is_true [oss_get ad_schematic oss,erc,fail_on_warning]]} {
        error "$_w schematic warning(s) with ad_schematic(oss,erc,fail_on_warning) (see $_r)"
    }
    oss_write_file [oss_stage_out erc.status] "errors $_e\nwarnings $_w\nmismatches $_m\n"
    handle_info "schematic check: $_m port mismatches, $_e errors, $_w warnings"
}

oss_exec_all
exit
