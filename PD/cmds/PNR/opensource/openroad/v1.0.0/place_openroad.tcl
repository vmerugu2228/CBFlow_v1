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

# Global + detailed placement, design repair
flow_proc global_place {
    set _e [oss_effort place]
    lassign [oss_get pnr oss,place,padding] _pl _pr
    global_placement -density [oss_get pnr oss,place,density] -pad_left $_pl -pad_right $_pr \
        {*}[oss_flag [dict get $_e timing_driven] -timing_driven] \
        {*}[oss_flag [dict get $_e routability_driven] -routability_driven]
}

# Low-power cells: isolation / level shifters next to the domain-boundary pin
# they serve (tech(<track>,isolation|level_shifter)); legalized below
flow_proc lp_cell_placement {
    oss_place_lp_cells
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
