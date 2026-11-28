#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow PNR — pro (opensource / openroad)
# Post-route: filler insertion, OpenRCX extraction per RC corner of the
# node's views, post-route timing.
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
