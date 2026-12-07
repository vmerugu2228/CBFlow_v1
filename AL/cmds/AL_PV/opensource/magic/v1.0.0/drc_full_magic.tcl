#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AL_PV — drc_full (opensource / magic)
# DRC, engine 2: Magic's full rule set (drc style al_pv(oss,drc,style),
# drc(full)) on the staged GDS -> per-rule counts outputs/drc_magic_why.rpt,
# outputs/drc.status. Gated (with waivers) in signoff1.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AL_PV"
set STAGE_NAME "drc_full"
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

# Magic: full DRC, total + per-rule ("why") counts
flow_proc drc {
    set _why [oss_stage_out drc_magic_why.rpt]
    al_magic drc_magic [list \
        "gds read $::drc_gds" \
        "load $::al_cell" \
        "select top cell" \
        "drc euclidean on" \
        "drc style [oss_get al_pv oss,drc,style]" \
        "drc check" \
        "drc catchup" \
        "puts \"MAGIC_DRC_TOTAL \[drc list count total\]\"" \
        "set _fh \[open $_why w\]" \
        "foreach {_w _b} \[drc listall why\] { puts \$_fh \"\[llength \$_b\] \$_w\" }" \
        "close \$_fh"]
}

# Report: the total from the log; errors no rule names (total above the
# per-rule sum) are counted as rule "unclassified"
flow_proc report {
    set _fh [open "$::REPORTS_DIR/drc_magic.log"]; set _t [read $_fh]; close $_fh
    if {![regexp {MAGIC_DRC_TOTAL\s+(\d+)} $_t -> _n]} { error "Magic DRC produced no result (see $::REPORTS_DIR/drc_magic.log)" }
    set _why [oss_stage_out drc_magic_why.rpt]
    set _sum 0
    set _fh [open $_why]
    foreach _l [split [read $_fh] \n] { if {[regexp {^(\d+)\s} $_l -> _k]} { incr _sum $_k } }
    close $_fh
    if {$_n > $_sum} {
        set _fh [open $_why a]; puts $_fh "[expr {$_n - $_sum}] unclassified"; close $_fh
    }
    if {[file size $_why] == 0} { oss_write_file $_why "0 none\n" }
    oss_write_file [oss_stage_out drc.status] "engine magic\nstyle [oss_get al_pv oss,drc,style]\ngds $::drc_gds\ndrc_errors $_n\n"
    handle_info "Magic DRC ([oss_get al_pv oss,drc,style]): $_n violation(s)"
}

oss_exec_all
exit
