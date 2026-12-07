#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AD_SIM — release_data (opensource / container tclsh)
# Publish <release,path>/<phase>/<design>/AD_SIM/<tag> (tag: SCHEMATIC_SIGNOFF (the exit of ad_sim(input,release_tag))
# unless project(release,tag)): reports/cace_summary.rpt, reports/<d>_cace.csv,
# reports/<d>_cace_results.json (AD_MODEL reads it: handshake AD_MODEL,simres),
# reports/<d>_cace_summary.md (CACE), the stage reports.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AD_SIM"
set STAGE_NAME "release_data"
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
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/release_utils.tcl"

flow_proc publish {
    global design_name
    set _dir [::CBFlow::Release::init $::FLOW_TYPE $design_name $::DIRS(run) [cbflow_run_phase]]
    set _rp [cbflow_node_dir [oss_chain_node cace_report]]
    ::CBFlow::Release::copy_file "$_rp/outputs/cace_results.json" reports ${design_name}_cace_results.json
    ::CBFlow::Release::copy_file "$_rp/outputs/cace.csv" reports ${design_name}_cace.csv
    ::CBFlow::Release::copy_file "$_rp/reports/cace_summary.md" reports ${design_name}_cace_summary.md
    foreach _t {cace_setup cace_report} {
        ::CBFlow::Release::copy_glob "[cbflow_node_dir [oss_chain_node $_t]]/reports/*.rpt" reports
    }
    # SmartGrid metrics + verdict of this release (metrics.rpt, "# category:" groups)
    exec python3 "$::env(FLOW_DIR)/global/utils/oss/analog_metrics.py" --flow $::FLOW_TYPE \
        --release $_dir --design $design_name
    ::CBFlow::Release::generate_manifest
    ::CBFlow::Release::stamp_complete
    oss_write_file [oss_stage_out release.manifest] "release_dir $_dir\ndesign $design_name\nmilestone [ad_release_tag]\n"
    handle_info "Released $design_name characterization -> $_dir"
}

oss_exec_all
exit
