#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AL_ABSTRACT — release_data (opensource / magic)
# Publish <release,path>/<phase>/<design>/AL_ABSTRACT/<tag> (ABSTRACT_EXIT
# unless project(release,tag)) — the analog macro's views, laid out for
# `library-manager add --category analog --path <release dir>`:
# lef/<d>.lef, gds/<d>.gds, cdl/<d>.cdl (the schematic LVS netlist),
# model/<d>.v (AD_MODEL, when staged), reports/abstract.rpt. No Liberty view.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AL_ABSTRACT"
set STAGE_NAME "release_data"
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

source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/release_utils.tcl"

flow_proc publish {
    global design_name
    set _dir [::CBFlow::Release::init $::FLOW_TYPE $design_name $::DIRS(run) [cbflow_run_phase]]
    ::CBFlow::Release::copy_file [al_node_out abstract abstract.lef] lef ${design_name}.lef
    ::CBFlow::Release::copy_file [oss_input gds] gds ${design_name}.gds
    ::CBFlow::Release::copy_file [oss_input netlist_lvs] cdl ${design_name}.cdl
    set _m [al_input_opt model]
    if {$_m ne ""} { ::CBFlow::Release::copy_file $_m model ${design_name}.v }
    ::CBFlow::Release::copy_glob "[cbflow_node_dir [oss_chain_node check]]/reports/*.rpt" reports
    # empty category dirs of project(release,structure) would read as missing views
    foreach _d [glob -nocomplain -types d -directory $_dir *] {
        if {![llength [glob -nocomplain -directory $_d *]]} { file delete $_d }
    }
    # SmartGrid metrics + verdict of this release (metrics.rpt, "# category:" groups)
    exec python3 "$::env(FLOW_DIR)/global/utils/oss/analog_metrics.py" --flow $::FLOW_TYPE \
        --release $_dir --design $design_name
    ::CBFlow::Release::generate_manifest
    ::CBFlow::Release::stamp_complete
    oss_write_file [oss_stage_out release.manifest] \
        "release_dir $_dir\ndesign $design_name\ncell [al_top]\nmilestone $::CBFlow::Release::release_tag\n"
    handle_info "Released $design_name analog abstract (lef / gds / cdl[expr {$_m ne {} ? { / model} : {}}]) -> $_dir"
}

oss_exec_all
exit
