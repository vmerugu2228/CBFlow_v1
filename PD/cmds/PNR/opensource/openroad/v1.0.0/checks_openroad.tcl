#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow — checklist library reports for a finished node (opensource / openroad)
# Report-only: loads the node's own database (+ timing views, SDC, the pro
# SPEF from pro on) and writes the check reports (oss_checks_run) into its
# reports/ — no implementation step re-runs. Launched by global/bin/
# cbflow-oss-checks <run_dir> <node> (FP and PNR nodes).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE $::env(CBFLOW_FLOW_TYPE)
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
set STAGE_NAME [cbflow_node_type $NODE_NAME]
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

# Load: timing views (the node's MMMC views; FP nodes: the FP run's
# init_design node's) + this node's database (outputs/<stage>.odb, else
# final.odb, else any .odb)
flow_proc load_design {
    global blocks
    set _st [cbflow_node_type $::NODE_NAME]
    set_thread_count [oss_get [oss_flow_arr] oss,threads]
    set _vn [oss_view_node $::NODE_NAME]
    set _views [oss_node_views $_vn]
    define_corners {*}$_views
    foreach _v $_views {
        set _ls [oss_view_attr $_v lib_set_ref]
        foreach _lib [oss_lib_set_files $_ls] { read_liberty -corner $_v $_lib }
        foreach _lib [oss_memory_libs $_ls] { read_liberty -corner $_v $_lib }
        foreach _b $blocks {
            read_liberty -corner $_v [hier_block_lib [hier_block_views $_b] $_b $_ls]
        }
    }
    set _out "[cbflow_node_dir $::NODE_NAME]/outputs"
    set _odb [lindex [glob -nocomplain "$_out/$_st.odb" "$_out/final.odb" "$_out/*.odb"] 0]
    if {$_odb eq ""} { error "no database in $_out — did $::NODE_NAME complete?" }
    read_db $_odb
}

# Parasitics: the pro SPEF per view from pro on (signoff: its pro node's),
# else placement-estimated parasitics with the metal stack's wire RC
flow_proc load_parasitics {
    set _st [cbflow_node_type $::NODE_NAME]
    set _vn [oss_view_node $::NODE_NAME]
    set _pro ""
    if {$_st eq "pro"} { set _pro $::NODE_NAME } elseif {$_st eq "signoff"} { set _pro [lindex [cbflow_node_deps $::NODE_NAME] 0] }
    if {$_pro ne ""} {
        foreach _v [oss_node_views $_vn] {
            set _s "[cbflow_node_dir $_pro]/outputs/final_[oss_view_attr $_v rc_corner].spef"
            if {[file exists $_s]} { read_spef -corner $_v $_s }
        }
    } else {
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
        catch { estimate_parasitics -placement }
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
    # Path groups <flow>(oss,path_groups): R2R I2R R2O I2O CG MEM_IN MEM_OUT
    # (NAME {from to}; regs / inputs / outputs / mems / icgs / any — every
    # timed path in one group); a group with nothing in the design is skipped
    foreach {_g _ft} [oss_get [oss_flow_arr] oss,path_groups] {
        set _a [oss_path_group_args {*}$_ft]
        if {[llength $_a]} { group_path -name $_g {*}$_a } else { handle_info "path group $_g: [join $_ft { -> }] has nothing in this design" }
    }
    # Propagated clocks once the clock tree exists (cts and later stages)
    if {[cbflow_node_type $::NODE_NAME] in {cts cts_opt route pro signoff}} { set_propagated_clock [all_clocks] }
}

# Design constraints: don't-use cells, don't-touch objects, routing layers for signals / clocks (pnr(oss,route,*_layers);
# power / ground = the FP PDN, never routed here), global-route capacity per
# layer, wire RC for estimates
flow_proc design_constraints {
    set_dont_use [oss_pnr_dont_use]
    # Don't-touch: <flow>(oss,dont_touch,instances|nets) name patterns ({} =
    # none; the key must exist) — a pattern that matches nothing is an error
    set _fa [oss_flow_arr]
    foreach {_k _get} {instances get_cells nets get_nets} {
        if {![info exists ::${_fa}(oss,dont_touch,$_k)]} { error "${_fa}(oss,dont_touch,$_k) is not set — required by the opensource flow ({} = none)" }
        foreach _p [set ::${_fa}(oss,dont_touch,$_k)] {
            set _o [$_get -quiet $_p]
            if {[llength $_o] == 0} { error "${_fa}(oss,dont_touch,$_k): '$_p' matches nothing" }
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

# Report: the checklist library reports of this stage
# (FP: the tag its export step reports under, "fp")
flow_proc report {
    oss_checks_run [expr {$::FLOW_TYPE eq "FP" ? "fp" : $::STAGE_NAME}]
}

flow_exec_all
exit
