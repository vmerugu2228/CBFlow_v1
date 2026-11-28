#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow PNR — place (opensource / openroad)
# Global + detailed placement and design repair on the init_design floorplan.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "PNR"
set STAGE_NAME "place"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

# Load: timing views + previous stage's database (SDC: read_constraints)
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

# Global + detailed placement, design repair
flow_proc global_place {
    set _e [oss_effort place]
    lassign [oss_get pnr oss,place,padding] _pl _pr
    global_placement -density [oss_get pnr oss,place,density] -pad_left $_pl -pad_right $_pr \
        {*}[oss_flag [dict get $_e timing_driven] -timing_driven] \
        {*}[oss_flag [dict get $_e routability_driven] -routability_driven]
}

# Low-power cells: isolation / level shifters next to the domain-boundary pin
# they serve (tech(<track>,isolation|level_shifter)); legalized below. Each
# instance moves to the average of the hard-macro pins (another domain's
# block) and ports on its signal nets; the detailed placement snaps it to the
# nearest legal site. Report: lp_placement.rpt. No LP cells: nothing to do.
flow_proc lp_cell_placement {
    set _blk [ord::get_db_block]
    set _dbu [$_blk getDbUnitsPerMicron]
    set _masters [concat [oss_trk isolation] [oss_trk level_shifter]]
    set _rpt [list "Low-power cell placement (isolation / level shifters next to the domain boundary pin)"]
    set _n 0; set _skip 0
    foreach _i [$_blk getInsts] {
        set _m [[$_i getMaster] getName]
        if {$_m ni $_masters} continue
        set _xs {}; set _ys {}; set _what {}
        foreach _it [$_i getITerms] {
            set _net [$_it getNet]
            if {$_net eq "NULL" || [$_net getSigType] in {POWER GROUND}} continue
            foreach _o [$_net getITerms] {
                if {[$_o getInst] eq $_i || ![[[$_o getInst] getMaster] isBlock]} continue
                lassign [$_o getAvgXY] _ok _x _y
                if {$_ok} { lappend _xs $_x; lappend _ys $_y; lappend _what "[[$_o getInst] getName]/[[$_o getMTerm] getName]" }
            }
            foreach _bt [$_net getBTerms] {
                lassign [$_bt getFirstPinLocation] _ok _x _y
                if {$_ok} { lappend _xs $_x; lappend _ys $_y; lappend _what "port [$_bt getName]" }
            }
        }
        if {![llength $_xs]} { incr _skip; lappend _rpt "  [$_i getName] ($_m): no boundary pin on its nets — left to the placer"; continue }
        set _x [expr {([tcl::mathop::+ {*}$_xs] / [llength $_xs]) / double($_dbu)}]
        set _y [expr {([tcl::mathop::+ {*}$_ys] / [llength $_ys]) / double($_dbu)}]
        lassign [$_i getLocation] _ox _oy
        set _d [expr {(abs($_ox / double($_dbu) - $_x) + abs($_oy / double($_dbu) - $_y))}]
        place_inst -name [$_i getName] -location [list $_x $_y] -status PLACED
        lappend _rpt [format "  %s (%s) -> %.1f %.1f um near %s (moved %.1f um)" [$_i getName] $_m $_x $_y [join [lsort -unique $_what] {, }] $_d]
        incr _n
    }
    lappend _rpt "Placed: $_n   no boundary pin: $_skip"
    set _fh [open "$::REPORTS_DIR/lp_placement.rpt" w]; puts $_fh [join $_rpt \n]; close $_fh
    handle_info "low-power cells: $_n placed at their domain boundary pins, $_skip left to the placer (lp_placement.rpt)"
}

# Design repair, legalization (padding, displacement limit), refinement
flow_proc repair_legalize {
    set _e [oss_effort place]
    estimate_parasitics -placement
    repair_design -max_utilization [oss_get pnr oss,max_utilization] \
        -slew_margin [oss_get pnr oss,repair,slew_margin] -cap_margin [oss_get pnr oss,repair,cap_margin] \
        {*}[oss_opt_nz -max_wire_length [oss_get pnr oss,repair,max_wire_length]]
    lassign [oss_get pnr oss,place,detail_padding] _dl _dr
    set_placement_padding -global -left $_dl -right $_dr
    detailed_placement -max_displacement [oss_get pnr oss,place,max_displacement]
    if {[dict get $_e improve]} {
        improve_placement -max_displacement [oss_get pnr oss,place,max_displacement]
        optimize_mirroring
    }
    check_placement -verbose
    oss_check_utilization
}

# Reports: QoR, timing, area, checklist metrics, timing snapshot
flow_proc report {
    oss_write_qor place
}

# Save the placed database
flow_proc save_design {
    global_connect                    ;# supply pins of cells added in this stage (UPF rules in the db)
    write_db [oss_stage_out place.odb]
}

flow_exec_all
exit
