#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow FCFP — shaping (opensource / openroad)
# Block outlines and locations from the fullchip-explorer plan.
# FC shape_blocks derives soft-block outlines and places them. Here every child
# is a hardened block (its LEF SIZE is its outline — never reshaped), so shaping
# = placing the outlines at the fullchip-explorer candidate's spots: the
# fcfp(oss,macro,placement) place_macro FILE (-exact; required), then the plan is
# CHECKED, not re-derived: inside the core, >= halo apart, DL2 children R0 with y
# on the rail-cycle pitch (oss_rail_pitch), every child placed. A violation fails
# the stage (fcfp(oss,fail_on_violations) true) or is reported.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "FCFP"
set STAGE_NAME "shaping"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"
# Load: previous stage's database, liberty from the init_design node's MMMC views
flow_proc load_design {
    global blocks
    set_thread_count [oss_get fcfp oss,threads]
    # Corners: one per MMMC view of the init_design node; liberty per lib set
    # (standard cells, memory macros, child-block timing models) — read before
    # the database so OpenSTA binds the liberty cells to the LEF masters
    set _views [oss_node_views [oss_chain_node init_design]]
    define_corners {*}$_views
    foreach _v $_views {
        set _ls [oss_view_attr $_v lib_set_ref]
        foreach _lib [oss_lib_set_files $_ls] { read_liberty -corner $_v $_lib }
        foreach _lib [oss_memory_libs $_ls] { read_liberty -corner $_v $_lib }
        foreach _b $blocks {
            read_liberty -corner $_v [hier_block_lib [hier_block_views $_b] $_b $_ls]
        }
    }
    read_db [oss_prev_odb [oss_upstream_node]]
}

flow_proc shaping {
    global blocks
    set _pl [oss_get fcfp oss,macro,placement]
    if {[llength $_pl] != 1} { error "fcfp(oss,macro,placement) must be a place_macro FILE (fullchip-explorer macro_placement_<c>.tcl), not inline coordinates" }
    foreach {_inst _x _y _o _flags} [oss_macro_placement $_pl] {
        place_macro -macro_name $_inst -location [list $_x $_y] -orientation $_o {*}$_flags
    }
}

# Plan checks: placed / core / halo spacing / rail pitch; shaping.rpt
flow_proc report {
    global blocks
    set _blk [ord::get_db_block]
    set _dbu [[ord::get_db_tech] getDbUnitsPerMicron]
    set _halo [expr {round([oss_get fcfp oss,macro,halo] * $_dbu)}]
    set _c [$_blk getCoreArea]
    set _pitch [oss_rail_pitch]
    set _bad {}; set L {}; set _boxes {}
    foreach _b $blocks {
        foreach _in [oss_block_insts $_b] {
            set _i [$_blk findInst $_in]
            if {![$_i isPlaced]} { lappend _bad "$_in not placed by the plan"; continue }
            $_i setPlacementStatus FIRM
            set _bb [$_i getBBox]
            lappend _boxes [list $_in [$_bb xMin] [$_bb yMin] [$_bb xMax] [$_bb yMax]]
            set _y [expr {[$_bb yMin] / double($_dbu)}]
            lappend L [format "%-16s %-12s %s  bbox %.2f %.2f %.2f %.2f" $_in $_b [$_i getOrient] [expr {[$_bb xMin]/double($_dbu)}] $_y [expr {[$_bb xMax]/double($_dbu)}] [expr {[$_bb yMax]/double($_dbu)}]]
            if {[$_bb xMin] < [$_c xMin] || [$_bb yMin] < [$_c yMin] || [$_bb xMax] > [$_c xMax] || [$_bb yMax] > [$_c yMax]} { lappend _bad "$_in outside the core" }
            if {[llength [hier_children $_b]] > 0} {
                if {[$_i getOrient] ne "R0"} { lappend _bad "$_in (DL2) must be R0" }
                # same rule as the FP flow: y = k x pitch (die origin)
                if {abs($_y - round($_y / $_pitch) * $_pitch) > 1e-3} {
                    lappend _bad "$_in y $_y not on the rail pitch $_pitch"
                }
            }
        }
    }
    foreach _a $_boxes {
        foreach _o $_boxes {
            if {[lindex $_a 0] >= [lindex $_o 0]} continue
            lassign $_a _na _ax0 _ay0 _ax1 _ay1; lassign $_o _nb _bx0 _by0 _bx1 _by1
            set _gx [expr {max($_bx0 - $_ax1, $_ax0 - $_bx1)}]; set _gy [expr {max($_by0 - $_ay1, $_ay0 - $_by1)}]
            if {max($_gx, $_gy) < $_halo} { lappend _bad [format "%s / %s %.2f um apart (< halo)" $_na $_nb [expr {max($_gx, $_gy) / double($_dbu)}]] }
        }
    }
    set _fh [open "$::REPORTS_DIR/shaping.rpt" w]
    puts $_fh "# FCFP shaping — hardened children placed from [oss_get fcfp oss,macro,placement]"
    puts $_fh [join $L \n]
    puts $_fh "Shaping violations : [llength $_bad]"
    foreach _x $_bad { puts $_fh "  $_x" }
    close $_fh
    oss_fp_macro_report $blocks
    if {[llength $_bad]} {
        set _msg "shaping: [llength $_bad] plan violation(s): [join $_bad {; }]"
        if {[is_true [oss_get fcfp oss,fail_on_violations]]} { error $_msg }
        handle_warning "$_msg — reported, flow continues"
    }
}

# Save + the placed result as a place_macro file (-exact)
flow_proc save_design {
    set _dbu [[ord::get_db_tech] getDbUnitsPerMicron]
    set _fh [open [oss_stage_out macro_placement.tcl] w]
    foreach _i [[ord::get_db_block] getInsts] {
        if {![[$_i getMaster] isBlock]} continue
        lassign [$_i getLocation] _x _y
        puts $_fh [format "place_macro -macro_name %s -location {%.3f %.3f} -orientation %s -exact" [$_i getName] [expr {$_x / double($_dbu)}] [expr {$_y / double($_dbu)}] [$_i getOrient]]
    }
    close $_fh
    write_db [oss_stage_out shaping.odb]
}

flow_exec_all
exit
