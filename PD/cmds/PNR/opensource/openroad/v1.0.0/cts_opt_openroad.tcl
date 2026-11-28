#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow PNR — cts_opt (opensource / openroad)
# Post-CTS setup + hold repair across the node's MMMC corners.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "PNR"
set STAGE_NAME "cts_opt"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

# Load: timing views + previous stage's database (SDC: read_constraints), propagated clocks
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
    set_wire_rc -signal -layer [oss_ms wire_rc_signal_layer]
    set_wire_rc -clock  -layer [oss_ms wire_rc_clock_layer]
    set_propagated_clock [all_clocks]
    estimate_parasitics -placement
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
    # Path groups pnr(oss,path_groups): R2R / I2R / R2O / I2O (NAME {from to},
    # from / to: all_registers | all_inputs | all_outputs)
    foreach {_g _ft} [oss_get pnr oss,path_groups] {
        lassign $_ft _from _to
        group_path -name $_g -from [$_from] -to [$_to]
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
    set_wire_rc -signal -layer [oss_ms wire_rc_signal_layer]
    set_wire_rc -clock  -layer [oss_ms wire_rc_clock_layer]
}

# Setup + hold repair, legalization
flow_proc repair {
    set _e [oss_effort timing]
    set _lim [list -max_utilization [oss_get pnr oss,max_utilization] -max_buffer_percent [oss_get pnr oss,repair,max_buffer_percent]]
    # no repair_design after CTS: clock DRV is repair_clock_nets' (cts), and with
    # propagated clocks it would chase macro pin limits no cell can meet (sky130
    # SRAM liberty max_transition 0.04 ns)
    repair_timing -setup -setup_margin [oss_get pnr oss,repair,setup_margin] {*}$_lim \
        -repair_tns [dict get $_e repair_tns] -max_passes [dict get $_e max_passes] \
        {*}[oss_flag [dict get $_e skip_last_gasp] -skip_last_gasp]
    repair_timing -hold -hold_margin [oss_get pnr oss,repair,hold_margin] {*}$_lim
    detailed_placement -max_displacement [oss_get pnr oss,place,max_displacement]
    check_placement
    oss_check_utilization
    estimate_parasitics -placement
}

# Reports: QoR, timing, area, checklist metrics, timing snapshot
flow_proc report {
    oss_write_qor cts_opt
}

# Save the repaired database
flow_proc save_design {
    global_connect                    ;# supply pins of cells added in this stage (UPF rules in the db)
    write_db [oss_stage_out cts_opt.odb]
}

flow_exec_all
exit
