#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow FP — init_design (opensource / openroad)
# Read the SYNTH-released netlist + SDC and link against the LEF / liberty
# views (child hard blocks from the library tag).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "FP"
set STAGE_NAME "init_design"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

# Load: synthesized netlist linked against the LEF / liberty views + SDC
flow_proc load_design {
    global design_name blocks
    set_thread_count [oss_get fp oss,threads]
    # LEFs: tech LEF, cell LEFs (track + memory macros), child-block LEFs
    read_lef [oss_ms "[oss_track],lef_tech"]
    foreach _l [oss_cell_lefs] { read_lef $_l }
    foreach _b $blocks { read_lef [dict get [hier_block_views $_b] lef] }
    # Corners: one per MMMC view of this node; liberty per lib set
    # (standard cells, memory macros, child-block timing models)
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
    read_verilog [lindex [glob -nocomplain "$::NETLIST_DIR/${design_name}.v" "$::NETLIST_DIR/*.v"] 0]
    link_design $design_name
}

# Constraints: SDC + OCV derate (project mmmc_config timing_derate_early / late)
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
}

# No operation / report step: init_design only loads and links the netlist.

# Save the linked design
flow_proc save_design {
    write_db [oss_stage_out init_design.odb]
}

flow_exec_all
exit
