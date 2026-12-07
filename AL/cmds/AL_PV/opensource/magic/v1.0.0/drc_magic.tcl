#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AL_PV — drc (opensource / magic)
# DRC, engine 1: the foundry KLayout manufacturing deck (tech(klayout,drc),
# sky130A_mr.drc) with al_pv(oss,drc,klayout_options) on the staged GDS ->
# reports/drc_klayout.lyrdb, per-rule counts outputs/drc_klayout_why.rpt
# ("<count> <rule>"), outputs/drc.status. Gated (with waivers) in signoff1.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AL_PV"
set STAGE_NAME "drc"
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

flow_proc load_design {
    set ::al_cell [al_top]
    set ::drc_gds [oss_input gds]
}

# KLayout: the deck in batch mode -> report database
flow_proc drc {
    set ::drc_rdb "$::REPORTS_DIR/drc_klayout.lyrdb"
    set _rd [list -rd input=$::drc_gds -rd top_cell=$::al_cell -rd report=$::drc_rdb \
                  -rd thr=[oss_get al_pv oss,drc,klayout_threads]]
    foreach {_k _v} [oss_get al_pv oss,drc,klayout_options] { lappend _rd -rd $_k=$_v }
    oss_exec_tool klayout [oss_get tech klayout,drc] "$::REPORTS_DIR/drc_klayout.log" $_rd
}

# Report: one <item> per violation, its rule in <category> -> per-rule counts
flow_proc report {
    if {![file exists $::drc_rdb]} { error "KLayout DRC wrote no report database (see $::REPORTS_DIR/drc_klayout.log)" }
    set _fh [open $::drc_rdb]; set _x [read $_fh]; close $_fh
    if {![regexp {<items>(.*)</items>} $_x -> _items]} { set _items "" }
    array set _cnt {}
    set _n 0
    foreach {_ _cat} [regexp -all -inline {<category>'?([^<']+)'?</category>} $_items] { incr _n; incr _cnt($_cat) }
    set _why {}
    foreach _c [lsort [array names _cnt]] { lappend _why "$_cnt($_c) $_c" }
    if {![llength $_why]} { set _why [list "0 none"] }
    oss_write_file [oss_stage_out drc_klayout_why.rpt] "[join $_why \n]\n"
    oss_write_file [oss_stage_out drc.status] "engine klayout\ndeck [oss_get tech klayout,drc]\ngds $::drc_gds\ndrc_errors $_n\n"
    handle_info "KLayout DRC: $_n violation(s) in [array size _cnt] rule(s)"
}

oss_exec_all
exit
