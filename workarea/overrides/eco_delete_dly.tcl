# ═══════════════════════════════════════════════════════════════════════════════
# Post-route ECO for the PNR pro stage (opensource / openroad): delete the
# delay cells design repair used as fanout buffers, then incremental
# post-route optimization and re-route.
#
# Hooked from the run:  setup/override_setup.<pro node>.tcl
#     flow_proc_append load_design { source "$::env(FLOW_DIR)/workarea/overrides/eco_delete_dly.tcl" }
# Knobs:                setup/override_config.<pro node>.tcl
#     pnr(oss,eco,delete_cells)  master globs to delete (buffers: one input, one output)
#     pnr(oss,eco,route_scope)   nets = re-route only the nets the ECO touched | full
#
# Runs after load_design (routed database of the route stage, before fillers
# and extraction): delete -> set_dont_use -> repair_design -> repair_timing
# setup / hold (pnr(oss,repair,*)) -> legalize -> re-route. pro then goes on
# with fill / save / extract / report on the result.
# Reports: reports/pro_eco_changes.rpt, pro_eco_check_placement.rpt,
# pro_eco_grt.rpt, pro_eco_route_drc.rpt.
# ═══════════════════════════════════════════════════════════════════════════════

# Signal input pins with no net — must not rise
proc pro_eco_floating_inputs {} {
    set _n 0
    foreach _i [[ord::get_db_block] getInsts] {
        foreach _it [$_i getITerms] {
            set _mt [$_it getMTerm]
            if {[$_mt getIoType] eq "INPUT" && [$_mt getSigType] in {SIGNAL CLOCK} && [$_it getNet] eq "NULL"} { incr _n }
        }
    }
    return $_n
}

# inst -> {master x y}
proc pro_eco_inst_state {} {
    set _s [dict create]
    foreach _i [[ord::get_db_block] getInsts] {
        dict set _s [$_i getName] [list [[$_i getMaster] getName] {*}[$_i getLocation]]
    }
    return $_s
}

# net -> {pin count, sum of pin ids}: differs when a pin joined / left the net
proc pro_eco_net_state {} {
    set _s [dict create]
    foreach _n [[ord::get_db_block] getNets] {
        if {[$_n isSpecial] || [$_n getSigType] in {POWER GROUND}} continue
        set _c 0; set _sum 0
        foreach _it [$_n getITerms] { incr _c; incr _sum [$_it getId] }
        dict set _s [$_n getName] [list $_c $_sum]
    }
    return $_s
}

# Delete every instance whose master matches one of the globs: its loads move
# to its input net (OpenDB, as eco_insert_buffer in the ECO flow), the
# instance and its output net are destroyed. Kept (and listed): dont_touch,
# not a buffer, clock nets, an output net that drives a port.
proc pro_eco_delete_cells {patterns rpt_var} {
    upvar 1 $rpt_var _rpt
    set _blk [ord::get_db_block]
    set _del 0; set _kept 0
    set _masters [dict create]
    foreach _i [$_blk getInsts] {
        set _m [[$_i getMaster] getName]
        set _hit 0
        foreach _p $patterns { if {[string match $_p $_m]} { set _hit 1; break } }
        if {!$_hit} continue
        set _nm [$_i getName]
        set _in {}; set _out {}
        foreach _it [$_i getITerms] {
            set _mt [$_it getMTerm]
            if {[$_mt getSigType] ni {SIGNAL CLOCK}} continue
            if {[$_mt getIoType] eq "INPUT"} { lappend _in $_it } elseif {[$_mt getIoType] eq "OUTPUT"} { lappend _out $_it }
        }
        set _why ""
        if {[llength $_in] != 1 || [llength $_out] != 1} {
            set _why "not a buffer"
        } elseif {[$_i isDoNotTouch]} {
            set _why "dont_touch"
        } else {
            set _nin [[lindex $_in 0] getNet]; set _nout [[lindex $_out 0] getNet]
            if {$_nin eq "NULL" || $_nout eq "NULL"} {
                set _why "unconnected"
            } elseif {[$_nin getSigType] eq "CLOCK" || [$_nout getSigType] eq "CLOCK"} {
                set _why "clock net"
            } elseif {[llength [$_nout getBTerms]]} {
                set _why "drives port [[lindex [$_nout getBTerms] 0] getName]"
            } elseif {[$_nin isDoNotTouch] || [$_nout isDoNotTouch]} {
                set _why "dont_touch net"
            }
        }
        if {$_why ne ""} { lappend _rpt "kept    : $_nm $_m ($_why)"; incr _kept; continue }
        foreach _w [list [$_nin getWire] [$_nout getWire]] { if {$_w ne "NULL"} { odb::dbWire_destroy $_w } }
        set _oit [lindex $_out 0]
        foreach _it [$_nout getITerms] {
            if {$_it eq $_oit} continue
            $_it disconnect; $_it connect $_nin
        }
        odb::dbInst_destroy $_i
        odb::dbNet_destroy $_nout
        dict incr _masters $_m
        incr _del
    }
    dict for {_m _c} $_masters { lappend _rpt "deleted : $_c x $_m" }
    return [list $_del $_kept]
}

proc pro_eco_run {} {
    global design_name blocks
    set _pat   [oss_get pnr oss,eco,delete_cells]
    set _scope [oss_get pnr oss,eco,route_scope]
    if {$_scope ni {nets full}} { error "pnr(oss,eco,route_scope) must be nets or full, got '$_scope'" }
    set _blk [ord::get_db_block]
    set _rpt [list "# pro ECO — $design_name ($::NODE_NAME): delete {$_pat}, incremental repair, re-route ($_scope)"]

    # ── delete ───────────────────────────────────────────────────────────────
    set _float0 [pro_eco_floating_inputs]
    set _inst0  [pro_eco_inst_state]
    set _net0   [pro_eco_net_state]
    lassign [pro_eco_delete_cells $_pat _rpt] _del _kept
    handle_info "pro ECO: deleted $_del cells matching {$_pat}, kept $_kept"
    if {$_del == 0} { handle_warning "pro ECO: nothing to delete" }

    # ── incremental optimization — the deleted cells stay out ────────────────
    set_dont_use $_pat
    estimate_parasitics -placement
    repair_design
    repair_timing -setup -setup_margin [oss_get pnr oss,repair,setup_margin]
    repair_timing -hold  -hold_margin  [oss_get pnr oss,repair,hold_margin]
    detailed_placement
    oss_report "$::REPORTS_DIR/pro_eco_check_placement.rpt" check_placement -verbose

    # ── change list + the nets to re-route ───────────────────────────────────
    set _n [dict create added 0 resized 0 moved 0 removed 0]
    set _touch [dict create]
    foreach _i [$_blk getInsts] {
        set _nm [$_i getName]
        set _now [list [[$_i getMaster] getName] {*}[$_i getLocation]]
        if {![dict exists $_inst0 $_nm]} {
            dict incr _n added
        } else {
            set _was [dict get $_inst0 $_nm]
            if {$_was eq $_now} continue
            if {[lindex $_was 0] ne [lindex $_now 0]} {
                lappend _rpt "resized : $_nm [lindex $_was 0] -> [lindex $_now 0]"; dict incr _n resized
            } else {
                dict incr _n moved
            }
        }
        foreach _it [$_i getITerms] {
            set _net [$_it getNet]
            if {$_net ne "NULL"} { dict set _touch [$_net getName] 1 }
        }
    }
    set _added [dict create]
    foreach _i [$_blk getInsts] {
        if {![dict exists $_inst0 [$_i getName]]} { dict incr _added [[$_i getMaster] getName] }
    }
    dict for {_m _c} $_added { lappend _rpt "added   : $_c x $_m" }
    set _names [dict create]
    foreach _i [$_blk getInsts] { dict set _names [$_i getName] 1 }
    dict for {_nm -} $_inst0 { if {![dict exists $_names $_nm]} { dict incr _n removed } }
    dict for {_nm _st} [pro_eco_net_state] {
        if {![dict exists $_net0 $_nm] || [dict get $_net0 $_nm] ne $_st} { dict set _touch $_nm 1 }
    }
    set _float1 [pro_eco_floating_inputs]

    # ── re-route ─────────────────────────────────────────────────────────────
    set _strip 0
    foreach _net [$_blk getNets] {
        if {[$_net isSpecial] || [$_net getSigType] in {POWER GROUND}} continue
        if {$_scope eq "nets" && ![dict exists $_touch [$_net getName]]} continue
        set _w [$_net getWire]
        if {$_w ne "NULL"} { odb::dbWire_destroy $_w; incr _strip }
    }
    lappend _rpt "Summary : deleted $_del (kept $_kept), removed [dict get $_n removed], added [dict get $_n added], resized [dict get $_n resized], moved [dict get $_n moved]"
    lappend _rpt "Floating signal inputs : $_float0 -> $_float1"
    lappend _rpt "Route scope : $_scope — [dict size $_touch] nets touched, wiring of $_strip nets removed"
    set _fh [open "$::REPORTS_DIR/pro_eco_changes.rpt" w]; puts $_fh [join $_rpt \n]; close $_fh
    handle_info "pro ECO: removed [dict get $_n removed], added [dict get $_n added], resized [dict get $_n resized], moved [dict get $_n moved]; re-route ($_scope) $_strip nets"
    if {$_float1 > $_float0} {
        error "the pro ECO left [expr {$_float1 - $_float0}] signal input pin(s) unconnected — see $::REPORTS_DIR/pro_eco_changes.rpt"
    }

    lassign [oss_signal_layers $design_name $blocks] _min _max
    set _layers [oss_ms metal_layers]
    set _cmin [oss_ms clock_routing_layer_min]
    set _cmax [oss_ms clock_routing_layer_max]
    if {[lsearch -exact $_layers $_cmax] > [lsearch -exact $_layers $_max]} { set _cmax $_max }
    if {[lsearch -exact $_layers $_cmin] > [lsearch -exact $_layers $_cmax]} { set _cmin $_cmax }
    set_routing_layers -signal ${_min}-${_max} -clock ${_cmin}-${_cmax}
    oss_report "$::REPORTS_DIR/pro_eco_grt.rpt" global_route -allow_congestion
    estimate_parasitics -global_routing
    detailed_route -output_drc "$::REPORTS_DIR/pro_eco_route_drc.rpt" -verbose 1

    # ── DRC gate (as the route stage) ────────────────────────────────────────
    set _drc 0
    if {[file exists "$::REPORTS_DIR/pro_eco_route_drc.rpt"]} {
        set _fh [open "$::REPORTS_DIR/pro_eco_route_drc.rpt"]
        foreach _l [split [read $_fh] "\n"] { if {[string match "violation type:*" $_l]} { incr _drc } }
        close $_fh
    }
    handle_info "pro ECO detailed-route DRC violations: $_drc"
    set _fh [open "$::REPORTS_DIR/pro_eco_changes.rpt" a]; puts $_fh "Detailed-route DRC violations : $_drc"; close $_fh
    set _max [oss_get pnr oss,route,max_drc]
    if {$_drc > $_max} {
        set _msg "pro ECO re-route left $_drc DRC violations (max $_max) — see $::REPORTS_DIR/pro_eco_route_drc.rpt"
        if {[is_true [oss_get pnr oss,fail_on_violations]]} { error $_msg }
        handle_warning "$_msg — reported, flow continues"
    }
}

pro_eco_run
