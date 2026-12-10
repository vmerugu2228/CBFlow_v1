#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow FCFP — create_floorplan (opensource / openroad)
# Die / core of the FIXED die, rows, routing tracks.
# FC initialize_floorplan + boundary / tap cells: OpenROAD initialize_floorplan
# on fcfp(oss,fp,die_area) (required — a full-chip top is never sized from
# utilization), tracks from the metal stack's tracks file. Well taps / endcaps
# go in after the blocks are placed (placement stage), so none sit under a block.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "FCFP"
set STAGE_NAME "create_floorplan"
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

flow_proc create_floorplan {
    set _site [oss_trk site]
    set _m    [oss_get fcfp oss,fp,core_margin]
    set _die  [oss_get fcfp oss,fp,die_area]
    lassign $_die _x0 _y0 _x1 _y1
    initialize_floorplan -site $_site -die_area $_die \
        -core_area [list [expr {$_x0 + $_m}] [expr {$_y0 + $_m}] [expr {$_x1 - $_m}] [expr {$_y1 - $_m}]]
    # Routing tracks per layer from the metal stack's tracks file
    # (<layer> X|Y <offset> <pitch>)
    set _f [oss_ms tracks_file]
    set _fh [open $_f]
    set _trk [dict create]
    foreach _line [split [read $_fh] "\n"] {
        if {[llength $_line] == 4} {
            dict set _trk [lindex $_line 0] [lindex $_line 1] [lrange $_line 2 3]
        }
    }
    close $_fh
    foreach _l [oss_ms metal_layers] {
        if {![dict exists $_trk $_l X] || ![dict exists $_trk $_l Y]} {
            error "tracks file $_f has no X/Y entry for layer $_l"
        }
        lassign [dict get $_trk $_l X] _xo _xp
        lassign [dict get $_trk $_l Y] _yo _yp
        make_tracks $_l -x_offset $_xo -x_pitch $_xp -y_offset $_yo -y_pitch $_yp
    }
}

flow_proc report {
    global design_name
    set _blk [ord::get_db_block]
    set _dbu [[ord::get_db_tech] getDbUnitsPerMicron]
    set _d [$_blk getDieArea]; set _c [$_blk getCoreArea]
    set L [list "# FCFP create_floorplan — $design_name" \
        [format "Die um : %.2f %.2f %.2f %.2f" [expr {[$_d xMin]/double($_dbu)}] [expr {[$_d yMin]/double($_dbu)}] [expr {[$_d xMax]/double($_dbu)}] [expr {[$_d yMax]/double($_dbu)}]] \
        [format "Core um : %.2f %.2f %.2f %.2f" [expr {[$_c xMin]/double($_dbu)}] [expr {[$_c yMin]/double($_dbu)}] [expr {[$_c xMax]/double($_dbu)}] [expr {[$_c yMax]/double($_dbu)}]] \
        "Rows : [llength [$_blk getRows]]"]
    set _fh [open "$::REPORTS_DIR/report_design.rpt" w]; puts $_fh [join $L \n]; close $_fh
}

flow_proc save_design {
    write_db  [oss_stage_out create_floorplan.odb]
    write_def [oss_stage_out create_floorplan.def]
}

flow_exec_all
exit
