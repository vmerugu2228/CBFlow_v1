#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AD_SCHEMATIC — netlist (opensource / container tclsh -> xschem)
# Headless xschem netlisting of <schematic dir>/<d>.sch (run in that directory;
# xschemrc: the directory's own, else the PDK's):
#   simulation  xschem -n -s -r -x -q --rcfile <rc> --tcl "set top_is_subckt 1"
#               -o <out> -N <d>.spice <d>.sch
#   LVS         ... --tcl "set top_is_subckt 1; set lvs_netlist 1" -N <d>.lvs.spice
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AD_SCHEMATIC"
set STAGE_NAME "netlist"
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

flow_proc netlist {
    global design_name
    set _sd [ad_input_dir schematic]
    if {![file exists "$_sd/${design_name}.sch"]} { error "no ${design_name}.sch in the schematic directory $_sd" }
    set _rc [ad_xschemrc $_sd]
    set _out [file dirname [oss_stage_out netlist/x]]
    file mkdir $_out
    set _cwd [pwd]
    cd $_sd
    oss_run "$::REPORTS_DIR/xschem_sim.log" xschem -n -s -r -x -q --rcfile $_rc \
        --tcl "set top_is_subckt 1" -o $_out -N ${design_name}.spice ${design_name}.sch
    oss_run "$::REPORTS_DIR/xschem_lvs.log" xschem -n -s -r -x -q --rcfile $_rc \
        --tcl "set top_is_subckt 1; set lvs_netlist 1" -o $_out -N ${design_name}.lvs.spice ${design_name}.sch
    cd $_cwd
    handle_info "xschem netlists ($_rc): $_out"
}

flow_proc report {
    global design_name
    set _out [file dirname [oss_stage_out netlist/x]]
    set _st ""
    foreach _f [list ${design_name}.spice ${design_name}.lvs.spice] {
        set _p "$_out/$_f"
        if {![file exists $_p] || [file size $_p] == 0} { error "xschem wrote no $_f (see $::REPORTS_DIR/xschem_*.log)" }
        set _fh [open $_p]; set _t [read $_fh]; close $_fh
        if {![regexp -line -nocase "^\\.subckt\\s+$design_name\\s" $_t]} { error "$_f: top is not a .subckt $design_name" }
        set _n [llength [regexp -all -inline -line {^[xXmMrRcCdDqQ]\S*\s} $_t]]
        append _st "$_f $_n\n"
        handle_info "$_f: $_n device / instance lines"
    }
    oss_write_file [oss_stage_out netlist.status] $_st
}

oss_exec_all
exit
