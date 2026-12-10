#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow PNR — route (opensource / openroad)
# Global + detailed routing. Fails the stage when detailed-route DRC
# violations exceed pnr(oss,route,max_drc).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "PNR"
set STAGE_NAME "route"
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

# Global + detailed routing. The router's own logs land in reports/:
# route_grt.rpt (global route + congestion table), route_congestion.rpt,
# route_drc.rpt (detailed-route DRC).
flow_proc global_detailed_route {
    set _r [oss_effort route]
    set _t [oss_effort timing]
    # placement padding: the placer keeps it in memory only (set in place) — set it again
    # before legalizing, or new cells abut their neighbours and lose pin access (DRT-0085)
    lassign [oss_get pnr oss,place,detail_padding] _dl _dr
    set_placement_padding -global -left $_dl -right $_dr
    # -verbose prints the final congestion table (overflow per layer + total)
    oss_report "$::REPORTS_DIR/route_grt.rpt" global_route -allow_congestion -verbose \
        -congestion_iterations [dict get $_r congestion_iterations] \
        -critical_nets_percentage [dict get $_r critical_nets_percentage] \
        -congestion_report_file "$::REPORTS_DIR/route_congestion.rpt"
    estimate_parasitics -global_routing
    # timing repair on global-route parasitics (effort timing grt_repair)
    if {[dict get $_t grt_repair]} {
        set _lim [list -max_utilization [oss_get pnr oss,max_utilization] -max_buffer_percent [oss_get pnr oss,repair,max_buffer_percent]]
        global_route -start_incremental
        repair_timing -setup -setup_margin [oss_get pnr oss,repair,setup_margin] {*}$_lim \
            -repair_tns [dict get $_t repair_tns] -max_passes [dict get $_t max_passes]
        repair_timing -hold -hold_margin [oss_get pnr oss,repair,hold_margin] {*}$_lim
        detailed_placement -max_displacement [oss_get pnr oss,place,max_displacement]
        global_route -end_incremental -congestion_report_file "$::REPORTS_DIR/route_congestion_incr.rpt"
        estimate_parasitics -global_routing
    }
    # antennas: diodes / jumpers on the global route (pnr(oss,antenna,*))
    if {[is_true [oss_get pnr oss,antenna,repair]]} {
        oss_report "$::REPORTS_DIR/route_repair_antennas.rpt" repair_antennas [oss_trk diode_cell] \
            -iterations [oss_get pnr oss,antenna,iterations] -ratio_margin [oss_get pnr oss,antenna,ratio_margin]
        detailed_placement -max_displacement [oss_get pnr oss,place,max_displacement]
    }
    # wire RC from the global route for this stage's timing / clock metrics, then
    # detailed route (layers from set_routing_layers in design_constraints;
    # effort route droute_end_iter)
    detailed_route -output_drc "$::REPORTS_DIR/route_drc.rpt" -verbose 1 \
        -droute_end_iter [dict get $_r droute_end_iter]
    oss_report "$::REPORTS_DIR/route_antennas.rpt" check_antennas -report_violating_nets
}

# Reports: route checklist metrics (reads route_drc.rpt / route_grt.rpt)
flow_proc report {
    oss_checklist_safe route
}

# Save the routed database
flow_proc save_design {
    global_connect                    ;# supply pins of cells added in this stage (UPF rules in the db)
    write_db [oss_stage_out route.odb]
}

# DRC gate — last, so the routed database and reports exist when it fails
flow_proc check_drc {
    global pnr
    set _n 0
    if {[file exists "$::REPORTS_DIR/route_drc.rpt"]} {
        set _fh [open "$::REPORTS_DIR/route_drc.rpt"]
        foreach _l [split [read $_fh] "\n"] { if {[string match "violation type:*" $_l]} { incr _n } }
        close $_fh
    }
    handle_info "Detailed-route DRC violations: $_n"
    if {[file exists "$::REPORTS_DIR/route_antennas.rpt"]} {
        set _fh [open "$::REPORTS_DIR/route_antennas.rpt"]; set _at [read $_fh]; close $_fh
        if {[regexp {Found (\d+) net violations} $_at -> _na] && $_na > 0} {
            handle_warning "antenna: $_na net(s) still violate after repair — see $::REPORTS_DIR/route_antennas.rpt"
        }
    }
    set _max [oss_get pnr oss,route,max_drc]
    if {$_n > $_max} {
        set _msg "detailed route left $_n DRC violations (max $_max) — see $::REPORTS_DIR/route_drc.rpt"
        if {[is_true [oss_get pnr oss,fail_on_violations]]} { error $_msg }
        handle_warning "$_msg — reported, flow continues"
    }
}

flow_exec_all
exit
