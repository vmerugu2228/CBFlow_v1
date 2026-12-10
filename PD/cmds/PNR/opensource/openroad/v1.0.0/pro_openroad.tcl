#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow PNR — pro (opensource / openroad)
# Post-route: design-rule + setup / hold repair on global-route parasitics with a
# full re-route, filler insertion, OpenRCX extraction per RC corner of the node's
# views, post-route timing.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "PNR"
set STAGE_NAME "pro"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

# Load: timing views + previous stage's database (SDC + propagated clocks: read_constraints)
flow_proc load_design {
    global blocks
    set _prev [oss_upstream_node]
    set_thread_count [oss_get pnr oss,threads]
    # Timing views: one corner per MMMC view of the node — the lib set's
    # liberty, the memory macros' libs and each child block's timing model —
    # read BEFORE the database: OpenSTA binds liberty cells to the LEF masters when
    # the block is loaded (CTS/repair need the physical masters)
    set _views [oss_node_views $::NODE_NAME]
    define_corners {*}$_views
    foreach _v $_views {
        set _ls [oss_view_attr $_v lib_set_ref]
        foreach _lib [oss_lib_set_files $_ls] { read_liberty -corner $_v $_lib }
        foreach _lib [oss_memory_libs $_ls] { read_liberty -corner $_v $_lib }
        foreach _b $blocks {
            read_liberty -corner $_v [hier_block_lib [hier_block_views $_b] $_b $_ls]
        }
    }
    read_db [oss_prev_odb $_prev]
    # Placement-stage wire RC from the metal stack's representative layers
    # Per-layer wire RC per view (tech(<stack>,layer_rc|via_rc,<rc corner>), calibrated to
    # OpenRCX): before set_wire_rc, which takes its layer's values
    foreach _v [oss_node_views $::NODE_NAME] {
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
    read_sdc [oss_sdc_file]
    # OCV derate on cell and net delays — not stored in the database: every
    # session that times the design sets it after read_sdc; no default
    foreach _k {early late} {
        if {![info exists ::mmmc_config(timing_derate_$_k)]} {
            error "mmmc_config(timing_derate_$_k) is not set — project mmmc_config.tcl"
        }
    }
    set_timing_derate -early $::mmmc_config(timing_derate_early)
    set_timing_derate -late  $::mmmc_config(timing_derate_late)
    handle_info "OCV derate early $::mmmc_config(timing_derate_early) late $::mmmc_config(timing_derate_late)"
    # Propagated clocks (the clock tree exists): after read_sdc — its create_clock
    # re-creates the clocks as ideal, so setting them in load_design was undone
    set_propagated_clock [all_clocks]
    # Path groups pnr(oss,path_groups): R2R I2R R2O I2O CG MEM_IN MEM_OUT
    # (NAME {from to}; regs / inputs / outputs / mems / icgs / any — every
    # timed path in one group); a group with nothing in the design is skipped
    foreach {_g _ft} [oss_get pnr oss,path_groups] {
        set _a [oss_path_group_args {*}$_ft]
        if {[llength $_a]} { group_path -name $_g {*}$_a } else { handle_info "path group $_g: [join $_ft { -> }] has nothing in this design" }
    }
    # Design-rule limits: pnr(oss,drv,max_fanout) from overrides, when set,
    # becomes a design max-fanout constraint (unset = SDC / library limits only)
    if {[info exists ::pnr(oss,drv,max_fanout)] && $::pnr(oss,drv,max_fanout) ne ""} {
        set_max_fanout $::pnr(oss,drv,max_fanout) [current_design]
        handle_info "max fanout $::pnr(oss,drv,max_fanout) (pnr(oss,drv,max_fanout))"
    }
}

# Design constraints: don't-use cells, don't-touch objects, routing layers for signals / clocks (pnr(oss,route,*_layers);
# power / ground = the FP PDN, never routed here), global-route capacity per
# layer, wire RC for estimates
flow_proc design_constraints {
    set_dont_use [oss_pnr_dont_use]
    # Don't-touch: pnr(oss,dont_touch,instances|nets) name patterns ({} = none;
    # the key must exist) — a pattern that matches nothing is an error
    foreach {_k _get} {instances get_cells nets get_nets} {
        if {![info exists ::pnr(oss,dont_touch,$_k)]} { error "pnr(oss,dont_touch,$_k) is not set — required by the opensource flow ({} = none)" }
        foreach _p $::pnr(oss,dont_touch,$_k) {
            set _o [$_get -quiet $_p]
            if {[llength $_o] == 0} { error "pnr(oss,dont_touch,$_k): '$_p' matches nothing" }
            set_dont_touch $_o
            handle_info "dont_touch $_k $_p ([llength $_o])"
        }
    }
    set_routing_layers -signal [oss_layer_range signal] -clock [oss_layer_range clock]
    foreach {_l _a} [oss_get pnr oss,route,layer_adjustments] { set_global_routing_layer_adjustment $_l $_a }
    # Wire RC for estimates: the metal stack's representative layers
    # Per-layer wire RC per view (tech(<stack>,layer_rc|via_rc,<rc corner>), calibrated to
    # OpenRCX): before set_wire_rc, which takes its layer's values
    foreach _v [oss_node_views $::NODE_NAME] {
        set _rcc [oss_view_attr $_v rc_corner]
        foreach {_l _cr} [oss_ms layer_rc,$_rcc] {
            set_layer_rc -corner $_v -layer $_l -capacitance [lindex $_cr 0] -resistance [lindex $_cr 1]
        }
        foreach {_l _r} [oss_ms via_rc,$_rcc] { set_layer_rc -corner $_v -via $_l -resistance $_r }
    }
    set_wire_rc -signal -layer [oss_ms wire_rc_signal_layer]
    set_wire_rc -clock  -layer [oss_ms wire_rc_clock_layer]
}

# Post-route repair on global-route parasitics, then a full re-route. The route
# database's global routes predate route's own repair buffers, and global routing
# over the detailed wiring leaves pins without a route (RSZ-0074 / EST-0026), so the
# signal / clock wiring goes first (power / ground special wiring is kept); then
# global route → design rules (slew / cap / fanout) → setup + hold repair → legalize →
# global + detailed route. Effort pnr(oss,effort,timing|route).
flow_proc repair_timing {
    set _t [oss_effort timing]
    set _r [oss_effort route]
    set _lim [list -max_utilization [oss_get pnr oss,max_utilization] -max_buffer_percent [oss_get pnr oss,repair,max_buffer_percent]]
    set _nw 0
    foreach _net [[ord::get_db_block] getNets] {
        if {[$_net isSpecial] || [$_net getSigType] in {POWER GROUND}} continue
        set _w [$_net getWire]
        if {$_w ne "NULL"} { odb::dbWire_destroy $_w; incr _nw }
        $_net clearGuides
    }
    handle_info "pro repair: removed the wiring and route guides of $_nw signal / clock nets"
    oss_report "$::REPORTS_DIR/pro_repair_grt.rpt" global_route -allow_congestion \
        -congestion_iterations [dict get $_r congestion_iterations] \
        -critical_nets_percentage [dict get $_r critical_nets_percentage]
    estimate_parasitics -global_routing
    # no incremental global route around the repair (GRT-0304 / GRT-0232 on the nets the
    # repair moves / adds): changed nets are estimated by the resizer, then the block is
    # globally routed again before the detailed route
    oss_report "$::REPORTS_DIR/pro_repair_design.rpt" repair_design -max_utilization [oss_get pnr oss,max_utilization] \
        -slew_margin [oss_get pnr oss,repair,slew_margin] -cap_margin [oss_get pnr oss,repair,cap_margin] \
        {*}[oss_opt_nz -max_wire_length [oss_get pnr oss,repair,max_wire_length]]
    oss_report "$::REPORTS_DIR/pro_repair_timing.rpt" repair_timing -setup -setup_margin [oss_get pnr oss,repair,setup_margin] {*}$_lim \
        -repair_tns [dict get $_t repair_tns] -max_passes [dict get $_t max_passes] \
        {*}[oss_flag [dict get $_t skip_last_gasp] -skip_last_gasp]
    oss_report "$::REPORTS_DIR/pro_repair_hold.rpt" repair_timing -hold -hold_margin [oss_get pnr oss,repair,hold_margin] {*}$_lim
    # placement padding lives in the placer's memory only (set in place): set it again, or
    # new cells abut their neighbours and lose pin access (DRT-0085)
    lassign [oss_get pnr oss,place,detail_padding] _dl _dr
    set_placement_padding -global -left $_dl -right $_dr
    detailed_placement -max_displacement [oss_get pnr oss,place,max_displacement]
    check_placement
    oss_report "$::REPORTS_DIR/pro_route_grt.rpt" global_route -allow_congestion \
        -congestion_iterations [dict get $_r congestion_iterations] \
        -critical_nets_percentage [dict get $_r critical_nets_percentage] \
        -congestion_report_file "$::REPORTS_DIR/pro_congestion.rpt"
    # antennas: the block is re-routed from scratch, so diodes / jumpers again (as route)
    if {[is_true [oss_get pnr oss,antenna,repair]]} {
        oss_report "$::REPORTS_DIR/pro_repair_antennas.rpt" repair_antennas [oss_trk diode_cell] \
            -iterations [oss_get pnr oss,antenna,iterations] -ratio_margin [oss_get pnr oss,antenna,ratio_margin]
        detailed_placement -max_displacement [oss_get pnr oss,place,max_displacement]
    }
    estimate_parasitics -global_routing
    detailed_route -output_drc "$::REPORTS_DIR/pro_route_drc.rpt" -verbose 1 \
        -droute_end_iter [dict get $_r droute_end_iter]
    oss_report "$::REPORTS_DIR/pro_antennas.rpt" check_antennas -report_violating_nets
}

# Filler insertion, supply connections of the new cells
flow_proc fill {
    filler_placement [oss_trk fillers]
    global_connect                    ;# UPF-derived rules are stored in the database
    check_placement
}

# Save the post-route database — before extraction: OpenRCX re-encodes the
# wires in the database (the detailed router then rejects them, DRT-1010, and
# check_drc reports false markers), so pro.odb / signoff's final.odb / the
# release keep the routed wiring as detailed route wrote it.
flow_proc save_design {
    write_db [oss_stage_out pro.odb]
}

# One SPEF per RC corner; each view reads the SPEF of its rc_corner. The
# SPEFs (outputs/final_<rc>.spef) are written here, not in save_design:
# read_spef loads them back for the post-route timing reports.
flow_proc extract {
    set _done {}
    define_process_corner -ext_model_index 0 X
    foreach _v [oss_node_views $::NODE_NAME] {
        set _rc [oss_view_attr $_v rc_corner]
        if {[lsearch -exact $_done $_rc] < 0} {
            # OpenRCX with the corner's deck tech(rcx,<rc>,openrcx), then its
            # scaling tech(rcx,<rc>,openrcx_adjust) {res <f> cc <f> gndc <f>}
            # when declared
            extract_parasitics -ext_model_file [oss_get tech rcx,$_rc,openrcx]
            set _k "rcx,$_rc,openrcx_adjust"
            if {[info exists ::tech($_k)] && $::tech($_k) ne ""} {
                set _a $::tech($_k)
                adjust_rc -res_factor [dict get $_a res] -cc_factor [dict get $_a cc] -gndc_factor [dict get $_a gndc]
                handle_info "RC corner $_rc: adjust_rc res [dict get $_a res] cc [dict get $_a cc] gndc [dict get $_a gndc]"
            }
            write_spef [oss_stage_out final_${_rc}.spef]
            oss_spef_check [oss_stage_out final_${_rc}.spef] $_rc
            lappend _done $_rc
        }
        read_spef -corner $_v [oss_stage_out final_${_rc}.spef]
    }
}

# Reports: post-route QoR, timing, area, checklist metrics, timing snapshot
flow_proc report {
    oss_write_qor pro
}

flow_exec_all
exit
