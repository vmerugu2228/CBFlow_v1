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
# Child hard blocks: explicit oss,macro,placement {inst x y orient ...}, row,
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
            foreach {_inst _x _y _o} $_pl {
                place_macro -macro_name $_inst -location [list $_x $_y] -orientation $_o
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
    if {![info exists ::fp(oss,macro,blockage_sides)]} { error "fp(oss,macro,blockage_sides) is not set" }
    set _sides $::fp(oss,macro,blockage_sides)
    if {[llength $_sides] > 0} {
        foreach _s $_sides {
            if {$_s ni {left right bottom top}} { error "fp(oss,macro,blockage_sides): unknown side '$_s' (left right bottom top)" }
        }
        set _blk  [ord::get_db_block]
        set _dbu  [[ord::get_db_tech] getDbUnitsPerMicron]
        set _halo [expr {round([oss_get fp oss,macro,halo] * $_dbu)}]
        set _c    [$_blk getCoreArea]
        lassign [list [$_c xMin] [$_c yMin] [$_c xMax] [$_c yMax]] _cx0 _cy0 _cx1 _cy1
        set _ecm  [[ord::get_db] findMaster [oss_trk endcap]]
        if {$_ecm eq "NULL"} { error "endcap master [oss_trk endcap] not in the LEFs" }
        set _ecw  [$_ecm getWidth]
        foreach _i [$_blk getInsts] {
            if {![[$_i getMaster] isBlock]} continue
            set _b [$_i getBBox]
            lassign [list [$_b xMin] [$_b yMin] [$_b xMax] [$_b yMax]] _x0 _y0 _x1 _y1
            set _rects {}
            foreach _s $_sides {
                switch $_s {
                    left   { lappend _rects $_s $_cx0 $_cy0 $_x0 [expr {$_y1 + $_halo}] }
                    right  { lappend _rects $_s $_x1 $_cy0 $_cx1 [expr {$_y1 + $_halo}] }
                    bottom { lappend _rects $_s $_x0 $_cy0 $_x1 $_y0 }
                    top    { lappend _rects $_s $_x0 $_y1 $_x1 $_cy1 }
                }
            }
            foreach {_s _a _bb _cc _d} $_rects {
                set _a [expr {max($_a, $_cx0)}]; set _bb [expr {max($_bb, $_cy0)}]
                set _cc [expr {min($_cc, $_cx1)}]; set _d [expr {min($_d, $_cy1)}]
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
                    handle_info "  [$_i getName] $_s: no rows between macro and core edge — no blockage"
                    continue
                }
                dict for {_k _y} $_spans {
                    lassign $_k _sx0 _sx1
                    lassign $_y _sy0 _sy1
                    odb::dbBlockage_create $_blk $_sx0 $_sy0 $_sx1 $_sy1
                    handle_info [format "  placement blockage [$_i getName] %-6s (%.2f %.2f %.2f %.2f)" $_s \
                        [expr {$_sx0 / double($_dbu)}] [expr {$_sy0 / double($_dbu)}] [expr {$_sx1 / double($_dbu)}] [expr {$_sy1 / double($_dbu)}]]
                }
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
