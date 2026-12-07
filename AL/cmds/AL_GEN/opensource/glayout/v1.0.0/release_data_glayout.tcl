#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AL_GEN — release_data (opensource / glayout)
# Publish <release,path>/<phase>/<design>/AL_GEN/<tag> (LAYOUT_GEN unless
# project(release,tag)): gds/<d>.gds (handshake AL_LAYOUT,layout), the
# generator's netlist as netlist/<d>.gen.spice when it wrote one, the generator
# script and reports/layout_check.rpt.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AL_GEN"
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
    ::CBFlow::Release::copy_file [al_node_out generate ${design_name}.gds] {*}[oss_release_name AL_LAYOUT layout]
    if {[file exists [al_node_out generate ${design_name}.spice]]} {
        ::CBFlow::Release::copy_file [al_node_out generate ${design_name}.spice] netlist ${design_name}.gen.spice
    }
    ::CBFlow::Release::copy_file [oss_input generator] data [file tail [oss_input generator]]
    ::CBFlow::Release::copy_glob "[cbflow_node_dir [oss_chain_node check]]/reports/*.rpt" reports
    ::CBFlow::Release::generate_manifest
    ::CBFlow::Release::stamp_complete
    oss_write_file [oss_stage_out release.manifest] \
        "release_dir $_dir\ndesign $design_name\ncell [al_top]\nmilestone $::CBFlow::Release::release_tag\n"
    handle_info "Released $design_name generated layout -> $_dir"
}

oss_exec_all
exit
