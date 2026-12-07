#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AD_PEX_SIM — cace_run (opensource / container tclsh -> cace / ngspice)
# CACE characterization of the CACE project (cace_setup) over the datasheet's
# PVT conditions / Monte Carlo:
#   cace <d>.yaml -s schematic -j <ad_pex_sim(oss,cace,jobs)> --run-path <out>/runs
#        --no-plot --no-progress-bar --nofail [-p <params>] [-sp <skip>]
# (run in <project>/cace; -s schematic = the project's netlist/schematic/<d>.spice,
# which cace_setup filled with the extracted netlist). The verdict comes from the
# CACE summary (cace_report) — a missing summary is an error here.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AD_PEX_SIM"
set STAGE_NAME "cace_run"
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

flow_proc characterize {
    global design_name
    set _proj "[cbflow_node_dir [oss_chain_node cace_setup]]/outputs/cace_proj"
    set _runs [file dirname [oss_stage_out runs/x]]
    file mkdir $_runs
    set _args [list ${design_name}.yaml -s schematic -j [oss_get ad_pex_sim oss,cace,jobs] --run-path $_runs \
                   --no-plot --no-progress-bar --nofail]
    set _p [oss_get_opt ad_pex_sim oss,cace,parameters]
    if {[llength $_p]} { lappend _args -p {*}$_p }
    set _sp [oss_get_opt ad_pex_sim oss,cace,skip]
    if {[llength $_sp]} { lappend _args -sp {*}$_sp }
    set _cwd [pwd]
    cd "$_proj/cace"
    set _t0 [clock seconds]
    oss_run "$::REPORTS_DIR/cace.log" cace {*}$_args
    cd $_cwd
    set _sum [ad_cace_summary $_runs]
    oss_write_file [oss_stage_out cace_run.status] "summary $_sum\nruntime_s [expr {[clock seconds] - $_t0}]\n"
    handle_info "CACE characterization done in [expr {[clock seconds] - $_t0}] s: $_sum"
}

oss_exec_all
exit
