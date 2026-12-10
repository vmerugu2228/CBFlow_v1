#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow FCFP — init_design (opensource / openroad)
# Read the top's SYNTH-released netlist + SDC and link it against the LEF / liberty
# views; the declared children (project(design_hierarchy)) are hard blocks from
# the library tag (LEF + per-lib-set timing model).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "FCFP"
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

# Load: synthesized top netlist linked against the LEF / liberty views
flow_proc load_design {
    global design_name blocks
    set_thread_count [oss_get fcfp oss,threads]
    # LEFs: tech LEF, cell LEFs (track + memory macros), child-block LEFs
    read_lef [oss_ms "[oss_track],lef_tech"]
    foreach _l [oss_cell_lefs] { read_lef $_l }
    foreach _b $blocks { read_lef [dict get [hier_block_views $_b] lef] }
    # Corners: one per MMMC view of this node; liberty per lib set
    # (standard cells, memory macros, child-block timing models) — read before
    # the database so OpenSTA binds the liberty cells to the LEF masters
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
    set _nl [lindex [glob -nocomplain "$::NETLIST_DIR/${design_name}.v" "$::NETLIST_DIR/*.v"] 0]
    if {$_nl eq ""} { error "no netlist staged in $::NETLIST_DIR (fcfp(input,netlist) / release_tag)" }
    read_verilog $_nl
    link_design $design_name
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

# Report: every declared child must be instantiated as its hard block
flow_proc report {
    global design_name blocks
    set _blk [ord::get_db_block]
    set L [list "# FCFP init_design — $design_name" "Instances : [llength [$_blk getInsts]]"]
    foreach _b $blocks {
        set _i [oss_block_insts $_b]
        lappend L "Child $_b : [join $_i { }] ([llength $_i] instance(s), hard block from [oss_get project lib_config_tag])"
    }
    set _fh [open "$::REPORTS_DIR/init_design.rpt" w]; puts $_fh [join $L \n]; close $_fh
    oss_report "$::REPORTS_DIR/design_area.rpt" report_design_area
}

# Save the linked design
flow_proc save_design {
    write_db [oss_stage_out init_design.odb]
}

flow_exec_all
exit
