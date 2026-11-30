#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow FP — probe (opensource / openroad)
# Early congestion / track estimate of the floorplan (fp(oss,probe,enable)):
# a quick global placement + global route on the powerplan database — nothing
# is saved; the floorplan release is unaffected. reports/probe.rpt: per-layer
# routing resource / demand / usage / overflow, total overflow, wirelength,
# placement overflow. Off the export chain (deps powerplan1); used by the
# floorplan skill to compare candidate sizes.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "FP"
set STAGE_NAME "probe"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]
set ::probe_on  [is_true [oss_get fp oss,probe,enable]]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

flow_proc load_design {
    global blocks
    if {!$::probe_on} return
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
    read_db [oss_prev_odb [oss_chain_node powerplan]]
    # Placement-stage wire RC from the metal stack's representative layers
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

# Constraints: SDC + OCV derate (project mmmc_config timing_derate_early / late)
flow_proc read_constraints {
    if {!$::probe_on} return
    read_sdc [oss_sdc_file]
    foreach _k {early late} {
        if {![info exists ::mmmc_config(timing_derate_$_k)]} {
            error "mmmc_config(timing_derate_$_k) is not set — project mmmc_config.tcl"
        }
    }
    set_timing_derate -early $::mmmc_config(timing_derate_early)
    set_timing_derate -late  $::mmmc_config(timing_derate_late)
    handle_info "OCV derate early $::mmmc_config(timing_derate_early) late $::mmmc_config(timing_derate_late)"
}

# Channel buffers (<flow>(oss,macro,channel_buffer) {<cell>/<in>/<out> <channel um>}; "" = off):
# every signal pin on a macro's top / bottom edge that faces another macro across a row channel
# (gap <= channel um, spans overlapping) gets a buffer, FIXED on a free site in that channel at
# the macro end nearest the pin (next to the column gap / edge strip). The pin-to-buffer net runs
# along the channel and the buffer-to-logic net down the gap: two nets whose boxes cover the
# L-shaped route the global router would otherwise not detour (it crosses the inner macro).
flow_proc channel_buffers {
    if {!$::probe_on} return
    set _cb [oss_fp_opt oss,macro,channel_buffer]
    if {$_cb eq ""} { handle_info "channel buffers off (oss,macro,channel_buffer)"; return }
    lassign $_cb _cpin _chum
    lassign [split $_cpin /] _cell _ip _op
    set _db  [ord::get_db]
    set _blk [ord::get_db_block]
    set _dbu [[$_db getTech] getDbUnitsPerMicron]
    set _m   [$_db findMaster $_cell]
    if {$_m eq "NULL"} { error "oss,macro,channel_buffer: cell $_cell not in the LEFs" }
    set _bw  [$_m getWidth]
    # spacing between buffers: the detailed-placement padding (sites each side) when the flow
    # sets one (<flow>(oss,place,detail_padding)), else one site
    set _pad [oss_fp_opt oss,place,detail_padding]
    set _gap [expr {$_pad eq "" ? 1 : max(1, [lindex $_pad 0] + [lindex $_pad 1])}]
    set _ch  [expr {round($_chum * $_dbu)}]
    set _macros [lmap _i [$_blk getInsts] { expr {[[$_i getMaster] isBlock] ? $_i : [continue]} }]
    # occupied x intervals per row y (fixed cells already placed: taps, endcaps)
    set _occ [dict create]
    foreach _i [$_blk getInsts] {
        if {[[$_i getMaster] isBlock] || ![$_i isPlaced]} continue
        set _b [$_i getBBox]
        dict lappend _occ [$_b yMin] [list [$_b xMin] [$_b xMax]]
    }
    set _rows {}
    foreach _r [$_blk getRows] {
        set _b [$_r getBBox]
        lappend _rows [list [$_b xMin] [$_b yMin] [$_b xMax] [$_b yMax] [$_r getOrient] [[$_r getSite] getWidth] [lindex [$_r getOrigin] 0]]
    }
    # clock nets (SDC clock sources) are left to CTS
    set _clk {}
    foreach _c [all_clocks] {
        foreach _src [get_property $_c sources] {
            set _bt [$_blk findBTerm [get_full_name $_src]]
            if {$_bt ne "NULL" && [$_bt getNet] ne "NULL"} { lappend _clk [[$_bt getNet] getName] }
        }
    }
    set _groups [dict create]
    foreach _A $_macros {
        set _a [$_A getBBox]
        lassign [list [$_a xMin] [$_a yMin] [$_a xMax] [$_a yMax]] _ax0 _ay0 _ax1 _ay1
        foreach _it [$_A getITerms] {
            set _n [$_it getNet]
            if {$_n eq "NULL" || [$_n getSigType] in {POWER GROUND CLOCK} || [$_n getName] in $_clk} continue
            if {[llength [$_n getITerms]] + [llength [$_n getBTerms]] < 2} continue
            if {[catch {$_it getBBox} _pb]} continue
            set _px [expr {([$_pb xMin] + [$_pb xMax]) / 2}]; set _py [expr {([$_pb yMin] + [$_pb yMax]) / 2}]
            set _side [expr {($_py - $_ay0) < ($_ay1 - $_py) ? "bottom" : "top"}]
            if {min($_py - $_ay0, $_ay1 - $_py) > min($_px - $_ax0, $_ax1 - $_px)} continue   ;# a side (left / right) pin
            # the macro facing this edge across a channel
            set _cy0 ""; set _cy1 ""
            foreach _B $_macros {
                if {$_B eq $_A} continue
                set _b [$_B getBBox]
                if {[$_b xMax] <= $_ax0 || [$_b xMin] >= $_ax1} continue
                if {$_side eq "top" && [$_b yMin] >= $_ay1 && [$_b yMin] - $_ay1 <= $_ch} { set _cy0 $_ay1; set _cy1 [$_b yMin] }
                if {$_side eq "bottom" && [$_b yMax] <= $_ay0 && $_ay0 - [$_b yMax] <= $_ch} { set _cy0 [$_b yMax]; set _cy1 $_ay0 }
            }
            if {$_cy0 eq ""} continue
            set _end [expr {($_px - $_ax0) < ($_ax1 - $_px) ? "L" : "R"}]
            dict lappend _groups [list $_ax0 $_ax1 $_cy0 $_cy1 $_end] $_it
        }
    }
    set _k 0
    dict for {_g _its} $_groups {
        lassign $_g _ax0 _ax1 _cy0 _cy1 _end
        # free slots in the channel rows, from the macro end inward
        set _slots {}
        foreach _r $_rows {
            lassign $_r _rx0 _ry0 _rx1 _ry1 _ro _sw _rox
            if {$_ry0 < $_cy0 || $_ry1 > $_cy1} continue
            set _lo [expr {max($_rx0, $_ax0)}]; set _hi [expr {min($_rx1, $_ax1)}]
            set _busy [expr {[dict exists $_occ $_ry0] ? [dict get $_occ $_ry0] : {}}]
            set _xs {}
            for {set _x [expr {$_rox + ceil(double($_lo - $_rox) / $_sw) * $_sw}]} {$_x + $_bw <= $_hi} {set _x [expr {$_x + $_bw + $_gap * $_sw}]} {
                set _ok 1
                foreach _iv $_busy { if {$_x < [lindex $_iv 1] + $_gap * $_sw && $_x + $_bw + $_gap * $_sw > [lindex $_iv 0]} { set _ok 0; break } }
                if {$_ok} { lappend _xs [expr {int($_x)}] }
            }
            if {$_end eq "R"} { set _xs [lreverse $_xs] }
            foreach _x $_xs { lappend _slots [list [expr {abs($_end eq "L" ? $_x - $_ax0 : $_ax1 - $_x)}] $_x $_ry0 $_ro] }
        }
        set _slots [lsort -real -index 0 $_slots]
        if {[llength $_slots] < [llength $_its]} { error "channel buffers: [llength $_its] pins, [llength $_slots] free sites in channel $_g" }
        # nearest pins to the end take the nearest slots
        set _its [lsort -command [list apply {{e a b} {
            set xa [expr {([[$a getBBox] xMin])}]; set xb [expr {([[$b getBBox] xMin])}]
            expr {$e eq "L" ? ($xa < $xb ? -1 : $xa > $xb) : ($xa > $xb ? -1 : $xa < $xb)}
        }} $_end] $_its]
        foreach _it $_its _s [lrange $_slots 0 [expr {[llength $_its] - 1}]] {
            lassign $_s _d _x _y _ro
            set _n  [$_it getNet]
            set _nn [odb::dbNet_create $_blk "chbuf_net_$_k"]
            set _bi [odb::dbInst_create $_blk $_m "chbuf_$_k"]
            $_it disconnect
            $_it connect $_nn
            if {[$_it isOutputSignal]} {
                [$_bi findITerm $_ip] connect $_nn; [$_bi findITerm $_op] connect $_n
            } else {
                [$_bi findITerm $_ip] connect $_n;  [$_bi findITerm $_op] connect $_nn
            }
            $_bi setOrient $_ro
            $_bi setLocation $_x $_y
            $_bi setPlacementStatus FIRM
            # remove the slot from the row's free list for the next group sharing the row
            dict lappend _occ $_y [list $_x [expr {$_x + $_bw}]]
            incr _k
        }
        handle_info [format "channel buffers: %d pins of the %s end, channel y %.1f-%.1f" [llength $_its] $_end [expr {$_cy0 / double($_dbu)}] [expr {$_cy1 / double($_dbu)}]]
    }
    global_connect
    handle_info "channel buffers: $_k inserted ($_cell)"
}

# Quick placement + global route (routing layers as PNR uses them)
flow_proc probe {
    global design_name blocks
    if {!$::probe_on} return
    set ::probe_t0 [clock seconds]
    oss_report "$::REPORTS_DIR/probe_gpl.rpt" global_placement -density [oss_get fp oss,probe,density] -skip_io
    lassign [oss_signal_layers $design_name $blocks] _min _max
    set_routing_layers -signal ${_min}-${_max}
    oss_report "$::REPORTS_DIR/probe_grt.rpt" global_route -allow_congestion -verbose \
        -congestion_report_file "$::REPORTS_DIR/probe_congestion.rpt"
}

# probe.rpt: the GRT usage table per layer + totals, placement overflow
flow_proc report {
    global design_name
    set L [list "# FP probe — $design_name (quick global placement + global route; nothing saved)"]
    if {!$::probe_on} {
        lappend L "Probe : disabled (fp(oss,probe,enable) false)"
    } else {
        set _fh [open "$::REPORTS_DIR/probe_grt.rpt"]; set _g [read $_fh]; close $_fh
        set _fh [open "$::REPORTS_DIR/probe_gpl.rpt"]; set _p [read $_fh]; close $_fh
        set _dbu [[ord::get_db_tech] getDbUnitsPerMicron]
        set _core [[ord::get_db_block] getCoreArea]
        lappend L "Probe : enabled"
        lappend L [format "Core um : %.2f x %.2f" [expr {[$_core dx] / double($_dbu)}] [expr {[$_core dy] / double($_dbu)}]]
        lappend L "Placement density target : [oss_get fp oss,probe,density]"
        # final global-placement overflow (last "overflow:" value printed)
        set _ov [regexp -all -inline {overflow:\s*([0-9.]+)} $_p]
        if {[llength $_ov]} { lappend L "Placement overflow : [lindex $_ov end]" }
        # GRT table rows: Layer  Resource  Demand  Usage(%)  Max H / Max V / Total Overflow
        set _tot ""
        foreach _ln [split $_g \n] {
            if {[regexp {^\s*(\S+)\s+(\d+)\s+(\d+)\s+([0-9.]+)%\s+(\d+)\s*/\s*(\d+)\s*/\s*(\d+)} $_ln -> _l _res _dem _use _oh _ov2 _ot]} {
                if {$_l eq "Total"} { set _tot [list $_res $_dem $_use $_ot]; continue }
                lappend L [format "Layer %-6s : resource %8d demand %8d usage %6.2f %% overflow %d (H %d / V %d)" $_l $_res $_dem $_use $_ot $_oh $_ov2]
            }
        }
        if {$_tot ne ""} {
            lassign $_tot _res _dem _use _ot
            lappend L [format "Total routing usage : %.2f %%" $_use]
            lappend L "Total overflow : $_ot"
        } else {
            lappend L "# GRT usage table not found in probe_grt.rpt"
        }
        if {[regexp {Total wirelength:\s*([0-9.]+)\s*um} $_g -> _wl] || [regexp {[Ww]irelength[^0-9]*([0-9.]+)\s*um} $_g -> _wl]} {
            lappend L "Estimated wirelength um : $_wl"
        }
        lappend L "Probe runtime s : [expr {[clock seconds] - $::probe_t0}]"
    }
    set _fh [open "$::REPORTS_DIR/probe.rpt" w]; puts $_fh [join $L \n]; close $_fh
    file copy -force "$::REPORTS_DIR/probe.rpt" [oss_stage_out probe.rpt]
    handle_info [join [lrange $L 1 end] "; "]
}

flow_exec_all
exit
