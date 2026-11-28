#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow PNR — cts (opensource / openroad)
# Clock tree synthesis on the placed database.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "PNR"
set STAGE_NAME "cts"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

# Load: previous stage's database + timing views + SDC
flow_proc load_design { oss_load_stage [oss_upstream_node] 0 }

# Constraints: SDC + OCV derate (project mmmc_config timing_derate_early / late)
flow_proc read_constraints {
    read_sdc [oss_sdc_file]
    oss_apply_derate
    oss_path_groups                  ;# pnr(oss,path_groups): R2R / I2R / R2O / I2O
    oss_drv_limits                   ;# pnr(oss,drv,*) after the SDC
}

# Design constraints: don't-use cells, don't-touch objects, routing layers for signals / clocks (pnr(oss,route,*_layers);
# power / ground = the FP PDN, never routed here), global-route capacity per
# layer, wire RC for estimates
flow_proc design_constraints {
    set_dont_use [oss_pnr_dont_use]
    oss_dont_touch                       ;# pnr(oss,dont_touch,instances|nets)
    set_routing_layers -signal [oss_layer_range signal] -clock [oss_layer_range clock]
    foreach {_l _a} [oss_get pnr oss,route,layer_adjustments] { set_global_routing_layer_adjustment $_l $_a }
    oss_set_wire_rc
}

# Clock tree synthesis, clock net repair, legalization
flow_proc clock_tree {
    set _sc [oss_get pnr oss,cts,sink_clustering]
    set _cl [expr {[dict get $_sc enable] ? [list -sink_clustering_enable -sink_clustering_size [dict get $_sc size] \
                    -sink_clustering_max_diameter [dict get $_sc max_diameter]] : {}}]
    # clock NDR: CTS's double-width / double-space rule on root_only | half | full of the tree
    clock_tree_synthesis -root_buf [oss_trk clock_root_buffer] -buf_list [oss_trk clock_buffers] \
        -apply_ndr [oss_get pnr oss,cts,apply_ndr] {*}$_cl
    set_propagated_clock [all_clocks]
    repair_clock_nets {*}[oss_opt_nz -max_wire_length [oss_get pnr oss,cts,max_wire_length]]
    detailed_placement -max_displacement [oss_get pnr oss,place,max_displacement]
    estimate_parasitics -placement
}

# Reports: clock tree, QoR, timing, area, checklist metrics, timing snapshot
flow_proc report {
    oss_report "$::REPORTS_DIR/cts.rpt" report_cts
    oss_write_qor cts
}

# Save the clock-tree database
flow_proc save_design {
    global_connect                    ;# supply pins of cells added in this stage (UPF rules in the db)
    write_db [oss_stage_out cts.odb]
}

flow_exec_all
exit
