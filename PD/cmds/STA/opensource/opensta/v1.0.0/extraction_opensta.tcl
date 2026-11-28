#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow STA — extraction (opensource / openroad)
# OpenRCX parasitic extraction of the staged (routed) DEF for one RC corner
# (::RC_CORNER, set by the extraction subnode handler) -> ::SPEF_OUT.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "STA"
set STAGE_NAME "extraction"
# Dynamic subnodes (per RC corner / per scenario) pass their node in the
# context script (::OSS_NODE); otherwise the launch wrapper's node.
set NODE_NAME [expr {[info exists ::OSS_NODE] ? $::OSS_NODE : [cbflow_node_name]}]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

# Load: LEFs + the staged routed DEF
flow_proc load_design {
    global design_name blocks
    set_thread_count [oss_get sta oss,threads]
    read_lef [oss_ms "[oss_track],lef_tech"]
    foreach _l [oss_cell_lefs] { read_lef $_l }
    foreach _b $blocks { read_lef [dict get [hier_block_views $_b] lef] }
    set _def "$::DEF_DIR/${design_name}.def"
    if {![file exists $_def]} { error "DEF not staged: $_def (sta(input,def_file) / release_tag)" }
    read_def $_def
}

# OpenRCX extraction for this RC corner
flow_proc extract {
    define_process_corner -ext_model_index 0 X
    # deck tech(rcx,<rc>,openrcx), then its scaling tech(rcx,<rc>,openrcx_adjust)
    # {res <f> cc <f> gndc <f>} when declared
    extract_parasitics -ext_model_file [oss_get tech rcx,$::RC_CORNER,openrcx]
    set _k "rcx,$::RC_CORNER,openrcx_adjust"
    if {[info exists ::tech($_k)] && $::tech($_k) ne ""} {
        set _a $::tech($_k)
        adjust_rc -res_factor [dict get $_a res] -cc_factor [dict get $_a cc] -gndc_factor [dict get $_a gndc]
        handle_info "RC corner $::RC_CORNER: adjust_rc res [dict get $_a res] cc [dict get $_a cc] gndc [dict get $_a gndc]"
    }
}

# No report step: extraction writes only the SPEF.

# Save the corner's SPEF -> ::SPEF_OUT
flow_proc save_design {
    file mkdir [file dirname $::SPEF_OUT]
    write_spef $::SPEF_OUT
    oss_spef_check $::SPEF_OUT $::RC_CORNER
    handle_info "SPEF $::RC_CORNER -> $::SPEF_OUT"
}

flow_exec_all
exit
