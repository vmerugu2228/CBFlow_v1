#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow FCFP — top_compile (opensource / openroad)
# Top-level placement + optimization around the hard blocks.
# FC compile_fusion (top). OpenROAD: global placement of the top-level cells
# (IO now placed), repair_design (buffers on the long inter-block / IO nets,
# slew / cap / fanout), setup repair_timing on the placement estimate, legalized
# detailed placement. The children are hard macros: never sized or touched.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "FCFP"
set STAGE_NAME "top_compile"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"
# Load: previous stage's database, liberty from the init_design node's MMMC views, placement wire RC
flow_proc load_design {
    global blocks
    set_thread_count [oss_get fcfp oss,threads]
    # Corners: one per MMMC view of the init_design node; liberty per lib set
    # (standard cells, memory macros, child-block timing models) — read before
    # the database so OpenSTA binds the liberty cells to the LEF masters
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

# Constraints: SDC + OCV derate (project mmmc_config timing_derate_early / late);
# path groups fcfp(oss,path_groups) (R2R I2R R2O I2O CG MEM_IN MEM_OUT; a group
# with nothing in the design is skipped)
flow_proc read_constraints {
    read_sdc [oss_sdc_file]
    foreach _k {early late} {
        if {![info exists ::mmmc_config(timing_derate_$_k)]} {
            error "mmmc_config(timing_derate_$_k) is not set — project mmmc_config.tcl"
        }
    }
    set_timing_derate -early $::mmmc_config(timing_derate_early)
    set_timing_derate -late  $::mmmc_config(timing_derate_late)
    handle_info "OCV derate early $::mmmc_config(timing_derate_early) late $::mmmc_config(timing_derate_late)"
    foreach {_g _ft} [oss_get fcfp oss,path_groups] {
        set _a [oss_path_group_args {*}$_ft]
        if {[llength $_a]} { group_path -name $_g {*}$_a } else { handle_info "path group $_g: [join $_ft { -> }] has nothing in this design" }
    }
}

# Design constraints: don't-use cells, routing layers, global-route layer adjustments
flow_proc design_constraints {
    set_dont_use [oss_pnr_dont_use]
    set_routing_layers -signal [oss_layer_range signal] -clock [oss_layer_range clock]
    foreach {_l _a} [oss_get fcfp oss,route,layer_adjustments] { set_global_routing_layer_adjustment $_l $_a }
}

flow_proc top_compile {
    set _n 0
    foreach _i [[ord::get_db_block] getInsts] { if {![[$_i getMaster] isBlock] && ![$_i isFixed]} { incr _n } }
    if {$_n > 0} { global_placement -density [oss_get fcfp oss,place,density] }
    estimate_parasitics -placement
    repair_design -max_utilization [oss_get fcfp oss,max_utilization] \
        -slew_margin [oss_get fcfp oss,repair,slew_margin] -cap_margin [oss_get fcfp oss,repair,cap_margin] \
        {*}[oss_opt_nz -max_wire_length [oss_get fcfp oss,repair,max_wire_length]]
    estimate_parasitics -placement
    repair_timing -setup -setup_margin [oss_get fcfp oss,repair,setup_margin] \
        -max_utilization [oss_get fcfp oss,max_utilization] -max_buffer_percent [oss_get fcfp oss,repair,max_buffer_percent]
    detailed_placement
    check_placement -verbose
    estimate_parasitics -placement
}

flow_proc report {
    oss_group_timing [get_node_scenarios init_design setup] "$::REPORTS_DIR/top_compile"
    oss_write_qor top_compile
    file copy -force "$::REPORTS_DIR/top_compile_area.rpt" "$::REPORTS_DIR/report_qor.rpt"
}

flow_proc save_design {
    global_connect
    write_db [oss_stage_out top_compile.odb]
}

flow_exec_all
exit
