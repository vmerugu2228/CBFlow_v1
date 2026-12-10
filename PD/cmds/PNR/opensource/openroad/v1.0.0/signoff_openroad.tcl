#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow PNR — signoff (opensource / openroad)
# Final timing on extracted parasitics, deliverables: DEF, netlists
# (logical + power-aware for LVS), abstract LEF + per-lib-set timing models
# (consumed by the parent block), CDL, database.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "PNR"
set STAGE_NAME "signoff"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

# Load: timing views + previous stage's database (SDC + propagated clocks: read_constraints),
# the pro node's SPEF per view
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
    foreach _v [oss_node_views $::NODE_NAME] {
        read_spef -corner $_v [oss_node_output [oss_upstream_node] final_[oss_view_attr $_v rc_corner].spef]
    }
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

# Power intent check: every UPF supply one connected network
flow_proc check_power_intent {
    global oss_upf design_name
    set _upf "$::UPF_DIR/${design_name}.upf"
    if {![file exists $_upf]} { error "UPF not staged: $_upf (pnr(input,upf_file))" }
    oss_upf_parse $_upf
    # Per-net check that every supply is one connected network (feedthrough
    # rails — no instance pin — skipped)
    if {![oss_pdn_enabled]} {
        handle_info "PDN off (project(pdn,enable)) — power grid check skipped"
    } else {
        set _bad {}
        foreach _n [lsort -unique [concat $oss_upf(nets) [oss_get project power,rail_nets]]] {
            set _net [[ord::get_db_block] findNet $_n]
            if {$_net eq "NULL"} continue
            if {[llength [$_net getITerms]] == 0} { continue }    ;# feedthrough rail
            if {[catch {check_power_grid -net $_n} _e]} { lappend _bad $_n }
        }
        if {[llength $_bad] > 0} {
            set _msg "power grid not connected for: $_bad (see the PSM warnings above)"
            if {[is_true [oss_get pnr oss,fail_on_violations]]} { error $_msg }
            handle_warning "$_msg — reported, flow continues"
        } else {
            handle_info "Power grid connectivity OK"
        }
    }
}

# Reports: QoR, timing, area, checklist metrics, timing snapshot, DRV,
# power per view (+ power metrics appended to the checklist report)
flow_proc report {
    oss_write_qor signoff
    oss_report "$::REPORTS_DIR/signoff_drv.rpt" report_check_types -max_slew -max_capacitance -max_fanout -violators
    # One power report per MMMC view (multi-corner STA needs the corner).
    set _copt [oss_corner_opt report_power]
    foreach _v [oss_node_views $::NODE_NAME] {
        oss_report "$::REPORTS_DIR/signoff_power_${_v}.rpt" report_power $_copt $_v
    }
    oss_power_metrics [oss_node_views $::NODE_NAME]
}

# Append "# category: power" to this node's checklist metrics (published as
# the release metrics.rpt): total/internal/switching/leakage per view in mW
# from the report_power "Total" row, plus the worst view's total.
proc oss_power_metrics {views} {
    set _rpt "$::REPORTS_DIR/[file tail [oss_get pnr checklist,report]]"
    if {![file exists $_rpt]} { error "checklist metrics not written: $_rpt" }
    # Worst view first (checklist patterns match the first "Total power mW"),
    # then one '# scenario:' section per view (SmartGrid per-scenario table).
    set S [list "# category: scenario"]
    set _worst ""; set _worst_v ""
    foreach _v $views {
        set _fh [open "$::REPORTS_DIR/signoff_power_${_v}.rpt"]; set _t [read $_fh]; close $_fh
        if {![regexp -line {^Total\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)} $_t -> _int _sw _lk _tot]} {
            error "no Total row in signoff_power_${_v}.rpt"
        }
        lappend S "# scenario: $_v"
        foreach {_k _w} [list Internal $_int Switching $_sw Lkg $_lk Total $_tot] {
            lappend S "$_k power mW : [format %.4g [expr {$_w * 1e3}]]"
        }
        if {$_worst eq "" || $_tot > $_worst} { set _worst $_tot; set _worst_v $_v }
    }
    set L [list "# category: power" "Total power mW : [format %.4g [expr {$_worst * 1e3}]]" \
                "Worst power view : $_worst_v" {*}$S]
    set _fh [open $_rpt a]; puts $_fh [join $L \n]; close $_fh
}

# Save the deliverables: DEF, netlists (logical + power-aware for LVS),
# abstract LEF, CDL, SDC, database, then a timing model per lib set — the
# parent reads <design>__<lib_set>.lib per corner.
flow_proc save_design {
    global design_name blocks
    file copy -force [oss_sdc_file] [oss_stage_out final.sdc]
    # DEF, netlists, abstract LEF, CDL, database (oss_deliverable_cmds — the
    # same set export_data writes when it releases an earlier stage)
    foreach _c [oss_deliverable_cmds "$::WORK_DIR/outputs" $blocks] { eval $_c }
    foreach _v [oss_node_views $::NODE_NAME] {
        set _ls [oss_view_attr $_v lib_set_ref]
        write_timing_model [oss_corner_opt write_timing_model] $_v -library_name ${design_name}__${_ls} \
            [oss_stage_out final__${_ls}.lib]
    }
}

flow_exec_all
exit
