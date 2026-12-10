#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow FCFP — placement (opensource / openroad)
# Well taps / endcaps, block-side blockages, coarse placement of the top glue + timing estimate.
# FC create_placement (coarse, timing-driven) + push_down_objects. OpenROAD:
# tapcell around the placed blocks, fcfp(oss,macro,blockage_sides) blockages,
# global_placement -skip_io of the top-level cells (IO pins are placed later, in
# place_pins), then the placement-parasitics timing estimate per path group.
# Nothing is pushed down: the children are hardened.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "FCFP"
set STAGE_NAME "placement"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"
# Load: previous stage's database, liberty from the init_design node's MMMC views, placement wire RC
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
    # Per-layer wire RC per view (tech(<stack>,layer_rc|via_rc,<rc corner>), calibrated to
    # OpenRCX): before set_wire_rc, which takes its layer's values
    foreach _v $_views {
        set _rcc [oss_view_attr $_v rc_corner]
        foreach {_l _cr} [oss_ms layer_rc,$_rcc] {
            set_layer_rc -corner $_v -layer $_l -capacitance [lindex $_cr 0] -resistance [lindex $_cr 1]
        }
        foreach {_l _r} [oss_ms via_rc,$_rcc] { set_layer_rc -corner $_v -via $_l -resistance $_r }
    }
    set_wire_rc -signal -layer [oss_ms wire_rc_signal_layer]
    set_wire_rc -clock  -layer [oss_ms wire_rc_clock_layer]
}

# Constraints: SDC + OCV derate (project mmmc_config timing_derate_early / late);
# path groups fcfp(oss,path_groups) (R2R I2R R2O I2O CG MEM_IN MEM_OUT; a group
# with nothing in the design is skipped)
flow_proc read_constraints {
    read_sdc [oss_sdc_file]
    foreach _k {early late} {
        if {![info exists ::mmmc_config(timing_derate_$_k)]} {
            error "mmmc_config(timing_derate_$_k) is not set — project mmmc_config.tcl"
        }
    }
    set_timing_derate -early $::mmmc_config(timing_derate_early)
    set_timing_derate -late  $::mmmc_config(timing_derate_late)
    handle_info "OCV derate early $::mmmc_config(timing_derate_early) late $::mmmc_config(timing_derate_late)"
    foreach {_g _ft} [oss_get fcfp oss,path_groups] {
        set _a [oss_path_group_args {*}$_ft]
        if {[llength $_a]} { group_path -name $_g {*}$_a } else { handle_info "path group $_g: [join $_ft { -> }] has nothing in this design" }
    }
}

# Well taps every tech(<track>,well_tap_distance) um and endcaps
# (tech(<track>,endcap)) at both ends of every row, kept off the macro halos;
# then the macro-side placement blockages (clipped to the remaining rows)
flow_proc tapcells {
    set _halo [oss_get fcfp oss,macro,halo]
    tapcell -distance [oss_trk well_tap_distance] \
            -tapcell_master [oss_trk well_tap] -endcap_master [oss_trk endcap] \
            -halo_width_x $_halo -halo_width_y $_halo
    # fp(oss,macro,blockage_sides) {left right bottom top}: hard placement
    # blockages from each child macro out to the core edge on those sides (side
    # strips run from the core bottom to the macro top + halo), so standard
    # cells sit only where the floorplan leaves room. Each region is clipped to
    # the rows that remain after tapcell, leaving the endcap sites at every row
    # end outside it (detailed placement rejects fixed cells under a blockage).
    # Written to the DEF (BLOCKAGES).
    #   edge: macros within oss,fp,macro_channel of each other (in x and y) form a
    #   cluster; a SOFT blockage over the cluster's envelope (every gap between its
    #   macros and every junction where gaps meet: global placement keeps logic
    #   out, repair / timing buffers may still go there) and a hard blockage from
    #   the cluster to each core edge it sits within oss,fp,macro_channel of,
    #   across the cluster width, to the core corner when it is near both edges
    #   (no cells between macros and the die edge; macro bands at the die edges,
    #   pins facing the core).
    if {![info exists ::fcfp(oss,macro,blockage_sides)]} { error "fcfp(oss,macro,blockage_sides) is not set" }
    set _sides $::fcfp(oss,macro,blockage_sides)
    if {[llength $_sides] > 0} {
        foreach _s $_sides {
            if {$_s ni {left right bottom top edge}} { error "fcfp(oss,macro,blockage_sides): unknown side '$_s' (left right bottom top, or edge)" }
        }
        if {"edge" in $_sides && [llength $_sides] > 1} { error "fcfp(oss,macro,blockage_sides): edge is used alone" }
        set _blk  [ord::get_db_block]
        set _dbu  [[ord::get_db_tech] getDbUnitsPerMicron]
        set _halo [expr {round([oss_get fcfp oss,macro,halo] * $_dbu)}]
        set _c    [$_blk getCoreArea]
        lassign [list [$_c xMin] [$_c yMin] [$_c xMax] [$_c yMax]] _cx0 _cy0 _cx1 _cy1
        set _ecm  [[ord::get_db] findMaster [oss_trk endcap]]
        if {$_ecm eq "NULL"} { error "endcap master [oss_trk endcap] not in the LEFs" }
        set _ecw  [$_ecm getWidth]
        set _macros {}
        foreach _i [$_blk getInsts] {
            if {[[$_i getMaster] isBlock]} { lappend _macros $_i }
        }
        # regions: {label side x0 y0 x1 y1}
        set _regions {}
        if {$_sides eq "edge"} {
            set _ch [expr {round([oss_get fcfp oss,fp,macro_channel] * $_dbu)}]
            # Clusters: macros whose boxes are within macro_channel in x and y (gap
            # neighbours and diagonal neighbours across a junction) belong together
            set _nm [llength $_macros]
            for {set _p 0} {$_p < $_nm} {incr _p} { set _cl($_p) $_p }
            for {set _p 0} {$_p < $_nm} {incr _p} {
                set _A [[lindex $_macros $_p] getBBox]
                for {set _q [expr {$_p + 1}]} {$_q < $_nm} {incr _q} {
                    set _B [[lindex $_macros $_q] getBBox]
                    set _gx [expr {max([$_B xMin] - [$_A xMax], [$_A xMin] - [$_B xMax])}]
                    set _gy [expr {max([$_B yMin] - [$_A yMax], [$_A yMin] - [$_B yMax])}]
                    if {$_gx <= $_ch && $_gy <= $_ch} {
                        set _ra $_cl($_p); while {$_cl($_ra) != $_ra} { set _ra $_cl($_ra) }
                        set _rb $_cl($_q); while {$_cl($_rb) != $_rb} { set _rb $_cl($_rb) }
                        set _cl($_rb) $_ra
                    }
                }
            }
            set _cbox [dict create]
            set _cnam [dict create]
            for {set _p 0} {$_p < $_nm} {incr _p} {
                set _r $_p; while {$_cl($_r) != $_r} { set _r $_cl($_r) }
                set _b [[lindex $_macros $_p] getBBox]
                set _bb [list [$_b xMin] [$_b yMin] [$_b xMax] [$_b yMax]]
                if {[dict exists $_cbox $_r]} {
                    lassign [dict get $_cbox $_r] _a0 _b0 _a1 _b1
                    set _bb [list [expr {min($_a0, [lindex $_bb 0])}] [expr {min($_b0, [lindex $_bb 1])}] \
                                  [expr {max($_a1, [lindex $_bb 2])}] [expr {max($_b1, [lindex $_bb 3])}]]
                }
                dict set _cbox $_r $_bb
                dict lappend _cnam $_r [[lindex $_macros $_p] getName]
            }
            dict for {_r _bb} $_cbox {
                lassign $_bb _x0 _y0 _x1 _y1
                set _ns [dict get $_cnam $_r]
                set _n [expr {[llength $_ns] == 1 ? [lindex $_ns 0] : "[lindex $_ns 0]+[expr {[llength $_ns] - 1}]"}]
                set _nl [expr {$_x0 - $_cx0 <= $_ch}]; set _nr [expr {$_cx1 - $_x1 <= $_ch}]
                set _nb [expr {$_y0 - $_cy0 <= $_ch}]; set _nt [expr {$_cy1 - $_y1 <= $_ch}]
                # every free row inside the cluster envelope — gaps between macros, the
                # junctions where gaps meet, and the gap ends / corners out to each core edge
                # the cluster sits within macro_channel of — soft (buffers only, no logic).
                # Soft, not hard: those rows carry well taps, and detailed placement rejects
                # fixed cells under a hard blockage.
                if {[llength $_ns] > 1} {
                    lappend _regions $_n gap [expr {$_nl ? $_cx0 : $_x0}] [expr {$_nb ? $_cy0 : $_y0}] \
                                             [expr {$_nr ? $_cx1 : $_x1}] [expr {$_nt ? $_cy1 : $_y1}]
                }
                # hard from each macro of the cluster to each core edge the cluster sits within
                # macro_channel of, over the macro's own span (no cells between macro and edge)
                foreach _i $_macros {
                    if {[$_i getName] ni $_ns} continue
                    set _b [$_i getBBox]
                    lassign [list [$_b xMin] [$_b yMin] [$_b xMax] [$_b yMax]] _mx0 _my0 _mx1 _my1
                    set _mn [$_i getName]
                    if {$_nl && $_mx0 - $_cx0 <= $_ch} { lappend _regions $_mn left   $_cx0 $_my0 $_mx0 $_my1 }
                    if {$_nr && $_cx1 - $_mx1 <= $_ch} { lappend _regions $_mn right  $_mx1 $_my0 $_cx1 $_my1 }
                    if {$_nb && $_my0 - $_cy0 <= $_ch} { lappend _regions $_mn bottom $_mx0 $_cy0 $_mx1 $_my0 }
                    if {$_nt && $_cy1 - $_my1 <= $_ch} { lappend _regions $_mn top    $_mx0 $_my1 $_mx1 $_cy1 }
                }
            }
        } else {
            foreach _i $_macros {
                set _b [$_i getBBox]
                lassign [list [$_b xMin] [$_b yMin] [$_b xMax] [$_b yMax]] _x0 _y0 _x1 _y1
                foreach _s $_sides {
                    switch $_s {
                        left   { lappend _regions [$_i getName] $_s $_cx0 $_cy0 $_x0 [expr {$_y1 + $_halo}] }
                        right  { lappend _regions [$_i getName] $_s $_x1 $_cy0 $_cx1 [expr {$_y1 + $_halo}] }
                        bottom { lappend _regions [$_i getName] $_s $_x0 $_cy0 $_x1 $_y0 }
                        top    { lappend _regions [$_i getName] $_s $_x0 $_y1 $_x1 $_cy1 }
                    }
                }
            }
        }
        foreach {_lab _s _a _bb _cc _d} $_regions {
            set _a [expr {max($_a, $_cx0)}]; set _bb [expr {max($_bb, $_cy0)}]
            set _cc [expr {min($_cc, $_cx1)}]; set _d [expr {min($_d, $_cy1)}]
            if {$_cc <= $_a || $_d <= $_bb} continue
            # rows inside the region, minus their endcap sites; rows with the
            # same x span merge into one blockage
            set _spans [dict create]
            foreach _r [$_blk getRows] {
                set _rb [$_r getBBox]
                if {[$_rb yMax] <= $_bb || [$_rb yMin] >= $_d} continue
                set _sx0 [expr {max($_a, [$_rb xMin] + $_ecw)}]
                set _sx1 [expr {min($_cc, [$_rb xMax] - $_ecw)}]
                if {$_sx1 <= $_sx0} continue
                set _k "$_sx0 $_sx1"
                if {[dict exists $_spans $_k]} {
                    lassign [dict get $_spans $_k] _ya _yb
                    dict set _spans $_k [list [expr {min($_ya, [$_rb yMin])}] [expr {max($_yb, [$_rb yMax])}]]
                } else {
                    dict set _spans $_k [list [$_rb yMin] [$_rb yMax]]
                }
            }
            if {[dict size $_spans] == 0} {
                handle_info "  $_lab $_s: no rows in the region — no blockage"
                continue
            }
            dict for {_k _y} $_spans {
                lassign $_k _sx0 _sx1
                lassign $_y _sy0 _sy1
                set _bk [odb::dbBlockage_create $_blk $_sx0 $_sy0 $_sx1 $_sy1]
                # channels between macros: soft (buffers only); everything else hard
                if {$_s eq "gap"} { $_bk setSoft }
                # no cell can go under a hard blockage, so its well taps serve nothing — and
                # detailed placement rejects fixed cells there (DPL-0004): remove them
                if {$_s ne "gap"} {
                    set _nt 0
                    foreach _i [$_blk getInsts] {
                        if {[[$_i getMaster] getName] ne [oss_trk well_tap]} continue
                        set _ib [$_i getBBox]
                        if {[$_ib xMin] >= $_sx0 && [$_ib xMax] <= $_sx1 && [$_ib yMin] >= $_sy0 && [$_ib yMax] <= $_sy1} {
                            odb::dbInst_destroy $_i; incr _nt
                        }
                    }
                    if {$_nt} { handle_info "  $_lab $_s: $_nt well taps under the blockage removed" }
                }
                handle_info [format "  placement blockage %s %-6s %s (%.2f %.2f %.2f %.2f)" $_lab $_s \
                    [expr {$_s eq "gap" ? "soft" : "hard"}] \
                    [expr {$_sx0 / double($_dbu)}] [expr {$_sy0 / double($_dbu)}] [expr {$_sx1 / double($_dbu)}] [expr {$_sy1 / double($_dbu)}]]
            }
        }
    }
}


# Coarse placement of the top-level cells (IO not placed yet)
flow_proc coarse_place {
    set _n 0
    foreach _i [[ord::get_db_block] getInsts] { if {![[$_i getMaster] isBlock] && ![$_i isFixed]} { incr _n } }
    if {$_n == 0} { handle_info "no movable top-level cells"; return }
    global_placement -density [oss_get fcfp oss,place,density] -skip_io
    estimate_parasitics -placement
}

flow_proc report {
    global blocks
    oss_fp_macro_report $blocks
    oss_group_timing [get_node_scenarios init_design setup] "$::REPORTS_DIR/placement"
    oss_report "$::REPORTS_DIR/report_timing.max.rpt" report_checks -path_delay max -group_path_count 5
    oss_report "$::REPORTS_DIR/report_qor.rpt" report_design_area
}

flow_proc save_design {
    write_db [oss_stage_out placement.odb]
}

flow_exec_all
exit
