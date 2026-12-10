#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow FCFP — init_compile (opensource / openroad)
# Area + timing estimate of the committed hierarchy before the floorplan.
# APPROXIMATE vs FC: FC re-compiles (compile_fusion -to logic_opto) for an area
# estimate. The open-source flow does not re-synthesize here — the SYNTH release
# is the compiled netlist — so init_compile measures it: std-cell area of the top
# glue, every child's hard-block area with its halo against the fixed die's core
# (fcfp(oss,fp,die_area) - core_margin), and an ideal-wire (zero wire load)
# timing estimate per path group.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "FCFP"
set STAGE_NAME "init_compile"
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

# Area budget: children with halos + glue at the core
flow_proc area_estimate {
    global design_name
    set _blk [ord::get_db_block]
    set _dbu [[ord::get_db_tech] getDbUnitsPerMicron]
    set _halo [oss_get fcfp oss,macro,halo]
    set _die [oss_get fcfp oss,fp,die_area]
    set _m [oss_get fcfp oss,fp,core_margin]
    lassign $_die _x0 _y0 _x1 _y1
    set _core [expr {($_x1 - $_x0 - 2*$_m) * ($_y1 - $_y0 - 2*$_m)}]
    set _std 0.0; set _mac 0.0; set L {}
    foreach _i [$_blk getInsts] {
        set _ms [$_i getMaster]
        set _w [expr {[$_ms getWidth] / double($_dbu)}]; set _h [expr {[$_ms getHeight] / double($_dbu)}]
        if {[$_ms isBlock]} {
            set _a [expr {($_w + 2*$_halo) * ($_h + 2*$_halo)}]
            set _mac [expr {$_mac + $_a}]
            lappend L [format "Block %-16s %-12s %9.2f x %9.2f um  with halo %14.1f um2" [$_i getName] [$_ms getName] $_w $_h $_a]
        } else {
            set _std [expr {$_std + $_w * $_h}]
        }
    }
    set H [list "# FCFP init_compile — $design_name area estimate (no re-synthesis: the SYNTH release is the compiled netlist)" \
               [format "Core (fixed die - margin) um2 : %.1f" $_core] [format "Blocks with halo um2 : %.1f" $_mac] \
               [format "Top glue std-cell um2 : %.1f" $_std] [format "Block area / core : %.1f %%" [expr {100.0 * $_mac / $_core}]] \
               [format "Glue / free core : %.3f %%" [expr {$_core > $_mac ? 100.0 * $_std / ($_core - $_mac) : 1e9}]]]
    if {$_mac >= $_core} { error [format "the children with halos (%.0f um2) do not fit the fixed core (%.0f um2)" $_mac $_core] }
    set _fh [open "$::REPORTS_DIR/init_compile.rpt" w]; puts $_fh [join [concat $H $L] \n]; close $_fh
    handle_info [join [lrange $H 1 end] "; "]
}

# Ideal-wire timing per path group (no placement yet)
flow_proc report {
    oss_group_timing [oss_node_views [oss_chain_node init_design]] "$::REPORTS_DIR/init_compile"
    oss_report "$::REPORTS_DIR/init_compile_setup.rpt" report_checks -path_delay max -group_path_count 5
}

# Save (unchanged database: nothing is re-synthesized)
flow_proc save_design {
    write_db [oss_stage_out init_compile.odb]
}

flow_exec_all
exit
