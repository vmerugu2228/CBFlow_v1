#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AL_PV — release_data (opensource / magic)
# Publish <release,path>/<phase>/<design>/AL_PV/<tag> (LAYOUT_EXIT unless
# project(release,tag)): gds/<d>.gds — the checked GDS (handshake AL_PEX,gds /
# AL_ABSTRACT,gds) — reports/drc.rpt (sign-off: DRC per rule + LVS),
# reports/lvs.rpt (Netgen), waivers / violations / per-engine rule counts.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AL_PV"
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
    ::CBFlow::Release::copy_file [oss_input gds] {*}[oss_release_name AL_PEX gds]
    set _so [cbflow_node_dir [oss_chain_node signoff]]
    set _lv [cbflow_node_dir [oss_chain_node lvs]]
    set _wa [cbflow_node_dir [oss_chain_node waiver_apply]]
    ::CBFlow::Release::copy_file "$_so/reports/al_pv_signoff.rpt" reports drc.rpt
    ::CBFlow::Release::copy_file "$_so/reports/al_pv_signoff.rpt" reports al_pv_signoff.rpt
    ::CBFlow::Release::copy_file "$_lv/reports/lvs_netgen.rpt" reports lvs.rpt
    ::CBFlow::Release::copy_file "$_lv/outputs/lvs.rpt" reports lvs_result.rpt
    ::CBFlow::Release::copy_file "$_wa/outputs/violations_final.csv" reports violations_final.csv
    ::CBFlow::Release::copy_file "$_wa/reports/waivers.rpt" reports waivers.rpt
    ::CBFlow::Release::copy_file [al_node_out drc drc_klayout_why.rpt] reports drc_klayout_why.rpt
    ::CBFlow::Release::copy_file [al_node_out drc_full drc_magic_why.rpt] reports drc_magic_why.rpt
    set _w [oss_get_opt al_pv oss,waivers]
    if {$_w ne ""} { ::CBFlow::Release::copy_file $_w reports [file tail $_w] }
    # SmartGrid metrics + verdict of this release (metrics.rpt, "# category:" groups)
    exec python3 "$::env(FLOW_DIR)/global/utils/oss/analog_metrics.py" --flow $::FLOW_TYPE \
        --release $_dir --design $design_name
    ::CBFlow::Release::generate_manifest
    ::CBFlow::Release::stamp_complete
    oss_write_file [oss_stage_out release.manifest] \
        "release_dir $_dir\ndesign $design_name\ncell [al_top]\nmilestone $::CBFlow::Release::release_tag\n"
    handle_info "Released $design_name layout sign-off -> $_dir"
}

oss_exec_all
exit
