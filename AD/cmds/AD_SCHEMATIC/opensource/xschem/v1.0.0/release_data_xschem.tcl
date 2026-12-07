#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AD_SCHEMATIC — release_data (opensource / container tclsh)
# Publish <release,path>/<phase>/<design>/AD_SCHEMATIC/<tag> (tag:
# SCHEMATIC_SIGNOFF unless project(release,tag)): netlist/<d>.spice (AD_SIM),
# netlist/<d>.lvs.spice (AL_PV), schematic/ (every .sch / .sym + xschemrc of
# the schematic directory), spec/<d>.analog.yaml + cace/ (carried from AD_SPEC
# for AD_SIM / AD_PEX_SIM / AD_MODEL), reports/.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AD_SCHEMATIC"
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
    set _nl "[cbflow_node_dir [oss_chain_node netlist]]/outputs/netlist"
    ::CBFlow::Release::copy_file "$_nl/${design_name}.spice" netlist ${design_name}.spice
    ::CBFlow::Release::copy_file "$_nl/${design_name}.lvs.spice" netlist ${design_name}.lvs.spice
    set _sd [ad_input_dir schematic]
    foreach _f [lsort [glob -nocomplain -directory $_sd *.sch *.sym xschemrc]] {
        ::CBFlow::Release::copy_file $_f schematic [file tail $_f]
    }
    ::CBFlow::Release::copy_file [oss_input spec] spec ${design_name}.analog.yaml
    set _cace [oss_input cace]
    ::CBFlow::Release::copy_file $_cace cace ${design_name}.yaml
    foreach _e [glob -nocomplain -directory [file dirname $_cace] *] {
        if {[file tail $_e] in [list ${design_name}.yaml runs]} continue
        if {[file isdirectory $_e]} { ad_release_tree $_e "cace/[file tail $_e]" } else {
            ::CBFlow::Release::copy_file $_e cace [file tail $_e]
        }
    }
    foreach _t {netlist erc} {
        ::CBFlow::Release::copy_glob "[cbflow_node_dir [oss_chain_node $_t]]/reports/*.rpt" reports
    }
    # SmartGrid metrics + verdict of this release (metrics.rpt, "# category:" groups)
    exec python3 "$::env(FLOW_DIR)/global/utils/oss/analog_metrics.py" --flow $::FLOW_TYPE \
        --release $_dir --design $design_name
    ::CBFlow::Release::generate_manifest
    ::CBFlow::Release::stamp_complete
    oss_write_file [oss_stage_out release.manifest] "release_dir $_dir\ndesign $design_name\nmilestone [ad_release_tag]\n"
    handle_info "Released $design_name schematic + netlists -> $_dir"
}

oss_exec_all
exit
