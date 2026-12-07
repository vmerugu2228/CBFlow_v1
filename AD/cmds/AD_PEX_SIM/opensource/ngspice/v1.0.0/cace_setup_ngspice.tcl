#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AD_PEX_SIM — cace_setup (opensource / container tclsh)
# CACE project in outputs/cace_proj (ad_tool.py cace-prep): cace/ = the released
# datasheet dir (templates, DUT symbol), xschem/ = the DUT symbol only,
# netlist/schematic/<d>.spice = the extracted netlist (AL_PEX), its .subckt ports put in the schematic order
# — CACE simulates it as is. Physical-check parameters (magic_area, DRC, LVS)
# are skipped (AL owns them). The netlist ports are checked against the spec.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AD_PEX_SIM"
set STAGE_NAME "cace_setup"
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

flow_proc setup {
    global design_name ad_tool
    oss_py "$::REPORTS_DIR/cace_setup.log" $ad_tool spec-check --no-cace --spec [oss_input spec] --block $design_name \
        -o [oss_stage_out spec.json] --report "$::REPORTS_DIR/spec_pins.rpt"
    set _cace [oss_input cace]
    set _sch [oss_input sch]
    # DUT symbol: the schematic release's schematic/<d>.sym (testbenches call it)
    set _sym [file join [file dirname [file dirname $_sch]] schematic ${design_name}.sym]
    set _extra {}
    if {[file exists $_sym]} { lappend _extra --sym $_sym }
    set _mc [oss_get ad_pex_sim oss,mc,iterations]
    if {$_mc > 0} { lappend _extra --mc-iterations $_mc }
    set _skip [oss_get_opt ad_pex_sim oss,cace,skip]
    if {[llength $_skip]} { lappend _extra --skip {*}$_skip }
    oss_py "$::REPORTS_DIR/cace_setup.log" $ad_tool cace-prep --spec [oss_stage_out spec.json] --cace $_cace \
        --netlist [oss_input pex] --order-from [oss_input sch] --proj [oss_stage_out cace_proj] {*}$_extra
    # the DUT netlist the testbenches include: ports vs the spec
    oss_py "$::REPORTS_DIR/cace_setup.log" $ad_tool sch-check --spec [oss_stage_out spec.json] \
        --netlist "[oss_stage_out cace_proj]/netlist/schematic/${design_name}.spice" --report "$::REPORTS_DIR/dut_ports.rpt"
}

flow_proc report {
    global design_name
    set _r "$::REPORTS_DIR/dut_ports.rpt"
    set _p "[oss_stage_out cace_proj]/cace/${design_name}.yaml"
    if {![file exists $_p]} { error "CACE project datasheet missing: $_p" }
    oss_write_file [oss_stage_out cace_setup.status] "project [oss_stage_out cace_proj]\nport_mismatches [oss_report_value $_r Mismatches]\n"
    handle_info "CACE project [oss_stage_out cace_proj] — DUT port mismatches [oss_report_value $_r Mismatches]"
}

oss_exec_all
exit
