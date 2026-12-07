#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow FP — floorplan (opensource / openroad)
# Die / core, rows, tracks; child hard-macro placement (rail-pitch snapped
# for DL2 children); IO pins; well taps / endcaps.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "FP"
set STAGE_NAME "floorplan"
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
    set_thread_count [oss_get fp oss,threads]
    # Corners: one per MMMC view of the init_design node; liberty per lib set
    # (standard cells, memory macros, child-block timing models)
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

# Die / core, rows, tracks; child hard-macro placement.
# Die / core: fp(oss,fp,die_area) wins over utilization sizing.
# Utilization sizing: oss,fp,core_utilization is the STANDARD-CELL
# utilization. Without hard macros OpenROAD sizes the core directly; with
# hard macros the core is macro area (incl. halo) + std-cell area / util,
# wide enough for the macros side by side (sum of widths + halos) and as tall
# as the tallest — so a parent block is not inflated by its children's area
# and its children fit in one row from the core corner.
# Child hard blocks: oss,macro,placement file (place_macro commands), row,
# or rtl_macro_placer; DL2 children snapped to the rail pitch.
flow_proc floorplan {
    global blocks
    set _site [oss_trk site]
    set _m    [oss_get fp oss,fp,core_margin]
    set _die  [oss_fp_opt oss,fp,die_area]
    if {$_die ne ""} {
        lassign $_die _x0 _y0 _x1 _y1
        initialize_floorplan -site $_site -die_area $_die \
            -core_area [list [expr {$_x0 + $_m}] [expr {$_y0 + $_m}] [expr {$_x1 - $_m}] [expr {$_y1 - $_m}]]
    } else {
        set _util [oss_get fp oss,fp,core_utilization]
        set _ar   [oss_get fp oss,fp,aspect_ratio]
        set _halo [oss_get fp oss,macro,halo]
        set _chan [oss_get fp oss,fp,macro_channel]
        set _dbu  [[ord::get_db_tech] getDbUnitsPerMicron]
        set _std 0.0; set _mac 0.0; set _mw 0.0; set _mh 0.0; set _sumw 0.0
        foreach _i [[ord::get_db_block] getInsts] {
            set _ms [$_i getMaster]
            set _w [expr {[$_ms getWidth] / double($_dbu)}]
            set _h [expr {[$_ms getHeight] / double($_dbu)}]
            if {[$_ms isBlock]} {
                set _mac [expr {$_mac + ($_w + 2*$_halo) * ($_h + 2*$_halo)}]
                set _mw [expr {max($_mw, $_w + 2*$_halo)}]
                set _sumw [expr {$_sumw + $_w + 2*$_halo}]
                set _mh [expr {max($_mh, $_h + 2*$_halo)}]
            } else {
                set _std [expr {$_std + $_w * $_h}]
            }
        }
        if {$_mac == 0.0} {
            initialize_floorplan -site $_site -utilization $_util \
                -aspect_ratio $_ar -core_space $_m
        } else {
            # macro_channel: std-cell / routing band kept around and between macros
            set _nmac [llength [lsearch -all -inline [lmap _i [[ord::get_db_block] getInsts] {expr {[[$_i getMaster] isBlock]}}] 1]]
            set _area [expr {$_mac + $_std / ($_util / 100.0)}]
            set _cw [expr {max($_area / sqrt($_area * $_ar), $_sumw + ($_nmac + 1) * $_chan)}]
            set _ch [expr {max($_area / $_cw, $_mh + 2 * $_chan)}]
            handle_info [format "Floorplan: std-cell %.0f um^2 @ %s%% + macros %.0f um^2 -> core %.1f x %.1f um" \
                             $_std $_util $_mac $_cw $_ch]
            initialize_floorplan -site $_site \
                -die_area  [list 0 0 [expr {$_cw + 2*$_m}] [expr {$_ch + 2*$_m}]] \
                -core_area [list $_m $_m [expr {$_cw + $_m}] [expr {$_ch + $_m}]]
        }
    }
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
    # Every hard macro: child blocks and memory macros (none: nothing to place)
    if {[llength $blocks] > 0 || [llength [oss_memory_insts $blocks]] > 0} {
        set _halo [oss_get fp oss,macro,halo]
        set _pl   [oss_fp_opt oss,macro,placement]
        if {$_pl eq "row"} {
            # One row from the core corner, macro_channel apart (see the die sizing above)
            set _chan [oss_get fp oss,fp,macro_channel]
            set _dbu  [[ord::get_db_tech] getDbUnitsPerMicron]
            set _core [[ord::get_db_block] getCoreArea]
            set _x [expr {[$_core xMin] / double($_dbu) + $_chan}]
            set _y [expr {[$_core yMin] / double($_dbu) + $_chan}]
            foreach _i [[ord::get_db_block] getInsts] {
                if {![[$_i getMaster] isBlock]} continue
                place_macro -macro_name [$_i getName] -location [list $_x $_y] -orientation R0
                set _x [expr {$_x + [[$_i getMaster] getWidth] / double($_dbu) + $_chan}]
            }
        } elseif {$_pl ne ""} {
            # a place_macro file (or the legacy inline list): oss_macro_placement
            foreach {_inst _x _y _o _flags} [oss_macro_placement $_pl] {
                place_macro -macro_name $_inst -location [list $_x $_y] -orientation $_o {*}$_flags
            }
        } else {
            # min channel between macros = the halo (the -halo_width/-halo_height
            # flags are deprecated: MPL-0074)
            rtl_macro_placer -min_channel_size $_halo
        }
        # Children that export horizontal-strap pins (DL2) must sit on the rail
        # cycle pitch so their straps abut ours with the same net order.
        set _pitch [oss_rail_pitch]
        set _dbu [[ord::get_db_tech] getDbUnitsPerMicron]
        foreach _b $blocks {
            if {[llength [hier_children $_b]] == 0} continue
            foreach _inst [oss_block_insts $_b] {
                set _i [[ord::get_db_block] findInst $_inst]
                set _x [expr {[lindex [$_i getLocation] 0] / double($_dbu)}]
                set _y [expr {[lindex [$_i getLocation] 1] / double($_dbu)}]
                set _ys [expr {round($_y / $_pitch) * $_pitch}]
                if {abs($_ys - $_y) > 1e-6} {
                    handle_info "  $_inst y $_y -> $_ys (rail pitch $_pitch)"
                    place_macro -macro_name $_inst -location [list $_x $_ys] -orientation [$_i getOrient]
                }
            }
        }
    }
}

# IO pins: fp(oss,pins,constraints) groups + fp(oss,pins,region), then place_pins
# (fp(oss,pins,hor_layer|ver_layer))
flow_proc place_pins {
    # fp(oss,pins,constraints): per-group port placement — a list of
    # {region pin_glob ...} (region as set_io_pin_constraint: top:*,
    # left:100-400 …); each group's pins stay together (-group) in its region.
    # A glob matching no signal pin is an error.
    # fp(oss,pins,region): region for every signal pin no group took
    # (e.g. top:* — a macro's pins facing its parent's logic); "" = all edges
    if {![info exists ::fp(oss,pins,region)]} { error "fp(oss,pins,region) is not set" }
    set _rg $::fp(oss,pins,region)
    set _sig {}
    foreach _bt [[ord::get_db_block] getBTerms] {
        if {[$_bt getSigType] ni {POWER GROUND}} { lappend _sig [$_bt getName] }
    }
    set _taken {}
    foreach _grp [oss_fp_opt oss,pins,constraints] {
        set _reg [lindex $_grp 0]
        set _names {}
        foreach _g [lrange $_grp 1 end] {
            set _m [lsearch -all -inline -glob $_sig $_g]
            if {![llength $_m]} { error "fp(oss,pins,constraints): '$_g' matches no signal pin" }
            foreach _n $_m { if {$_n ni $_taken && $_n ni $_names} { lappend _names $_n } }
        }
        if {![llength $_names]} continue
        set_io_pin_constraint -pin_names $_names -region $_reg -group
        lappend _taken {*}$_names
        handle_info "IO pins: [llength $_names] pins grouped on $_reg ([join [lrange $_grp 1 end] { }])"
    }
    set _rest [lmap _n $_sig { expr {$_n in $_taken ? [continue] : $_n} }]
    if {$_rg ne "" && [llength $_rest]} {
        set_io_pin_constraint -pin_names $_rest -region $_rg
        handle_info "IO pins: [llength $_rest] signal pins on $_rg"
    }
    place_pins -hor_layers [oss_get fp oss,pins,hor_layer] \
               -ver_layers [oss_get fp oss,pins,ver_layer]
}

# Well taps every tech(<track>,well_tap_distance) um and endcaps
# (tech(<track>,endcap)) at both ends of every row, kept off the macro halos;
# then the macro-side placement blockages (clipped to the remaining rows)
flow_proc tapcells {
    set _halo [oss_get fp oss,macro,halo]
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
    if {![info exists ::fp(oss,macro,blockage_sides)]} { error "fp(oss,macro,blockage_sides) is not set" }
    set _sides $::fp(oss,macro,blockage_sides)
    if {[llength $_sides] > 0} {
        foreach _s $_sides {
            if {$_s ni {left right bottom top edge}} { error "fp(oss,macro,blockage_sides): unknown side '$_s' (left right bottom top, or edge)" }
        }
        if {"edge" in $_sides && [llength $_sides] > 1} { error "fp(oss,macro,blockage_sides): edge is used alone" }
        set _blk  [ord::get_db_block]
        set _dbu  [[ord::get_db_tech] getDbUnitsPerMicron]
        set _halo [expr {round([oss_get fp oss,macro,halo] * $_dbu)}]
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
            set _ch [expr {round([oss_get fp oss,fp,macro_channel] * $_dbu)}]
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

# Reports: macro placement, IO pin placement, design area
flow_proc report {
    global blocks
    oss_fp_macro_report $blocks
    oss_fp_io_report
    oss_report "$::REPORTS_DIR/design_area.rpt" report_design_area
}

# Save the floorplanned database + DEF
flow_proc save_design {
    write_db  [oss_stage_out floorplan.odb]
    write_def [oss_stage_out floorplan.def]
}

flow_exec_all
exit
