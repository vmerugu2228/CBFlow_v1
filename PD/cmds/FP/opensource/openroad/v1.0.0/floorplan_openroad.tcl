#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow FP — floorplan (opensource / openroad)
# Die / core, rows, tracks; child hard-macro placement (rail-pitch snapped
# for DL2 children); IO pins; well taps / endcaps.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "FP"
set STAGE_NAME "floorplan"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

# Load: previous stage's database, liberty from the init_design node's MMMC views
flow_proc load_design {
    global blocks
    set_thread_count [oss_get fp oss,threads]
    oss_read_corners [oss_chain_node init_design] $blocks
    read_db [oss_prev_odb [oss_upstream_node]]
}

# Die / core, rows, tracks; child hard-macro placement
flow_proc floorplan {
    global blocks
    oss_fp_floorplan
    oss_fp_place_macros $blocks
}

# IO pins (fp(oss,pins,constraints|region|hor_layer|ver_layer))
flow_proc place_pins {
    oss_fp_pins
}

# Well taps every tech(<track>,well_tap_distance) um and endcaps
# (tech(<track>,endcap)) at both ends of every row, kept off the macro halos;
# then the macro-side placement blockages (clipped to the remaining rows)
flow_proc tapcells {
    set _halo [oss_get fp oss,macro,halo]
    tapcell -distance [oss_trk well_tap_distance] \
            -tapcell_master [oss_trk well_tap] -endcap_master [oss_trk endcap] \
            -halo_width_x $_halo -halo_width_y $_halo
    oss_fp_macro_blockages
}

# Reports: macro placement, IO pin placement, design area
flow_proc report {
    global blocks
    oss_fp_macro_report $blocks
    oss_fp_io_report
    oss_report "$::REPORTS_DIR/design_area.rpt" report_design_area
}

# Save the floorplanned database + DEF
flow_proc save_design {
    write_db  [oss_stage_out floorplan.odb]
    write_def [oss_stage_out floorplan.def]
}

flow_exec_all
exit
