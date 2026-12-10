#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow FCFP — export_data (opensource / openroad)
# Full-chip floorplan deliverables: DEF, database, netlist, GDS + LVS netlist (PV at
# floorplan), SDC, UPF, child budgets, partition record.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "FCFP"
set STAGE_NAME "export_data"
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

# No operation step: export_data only writes the floorplan deliverables.

# Reports: design area + FP_EXIT checklist metrics
flow_proc report {
    oss_report "$::REPORTS_DIR/design_area.rpt" report_design_area
    # tag fp: the floorplan-stage metrics set (no per-node scenario section), as the FP flow
    oss_checklist_safe fp
}

# Save the deliverables: DEF, database, netlists, GDS, SDC, UPF
flow_proc save_design {
    global design_name blocks
    write_def     [oss_stage_out final.def]
    write_db      [oss_stage_out final.odb]
    write_verilog [oss_stage_out final.v]
    # PV inputs at floorplan: power-aware LVS netlist (no physical-only cells)
    # and the floorplan streamed to GDS
    write_verilog -include_pwr_gnd -remove_cells [concat [oss_trk fillers] [oss_trk well_tap]] \
        [oss_stage_out final.lvs.v]
    # min_area_layers may be {} (repair off) — oss_get rejects empty values
    if {![info exists ::fcfp(oss,export,min_area_layers)]} { error "fcfp(oss,export,min_area_layers) is not set" }
    # DEF -> GDS with KLayout (inside the tool container): the DEF over the
    # tech + track LEFs, every macro filled from its GDS (std cells, child
    # blocks). min_area {layer datatype area_um2 ...}: grow undersized polygons
    # to the layer AREA rule ({} = off). Errors when a cell has no GDS geometry.
    set _def      [oss_stage_out final.def]
    set _gds_out  [oss_stage_out final.gds]
    set _min_area $::fcfp(oss,export,min_area_layers)
    set _klayout  [oss_get fcfp oss,export,klayout_batch]
    set _design [oss_get flow design_name]
    set _lefs [list [oss_ms "[oss_track],lef_tech"] {*}[oss_cell_lefs]]
    set _gds [list [oss_trk gds_stdcell]]
    lappend _gds  {*}[oss_memory_files gds]
    foreach _b $blocks {
        set _v [hier_block_views $_b]
        lappend _lefs [dict get $_v lef]
        lappend _gds  [dict get $_v gds]
    }
    set _py "$::WORK_DIR/def2gds.py"
    set _fh [open $_py w]
    puts $_fh "import pya, sys, math"
    puts $_fh "opts = pya.LoadLayoutOptions()"
    puts $_fh "cfg = opts.lefdef_config"
    puts $_fh "cfg.map_file = '[oss_get tech klayout,def_layer_map]'"
    puts $_fh "cfg.lef_files = \[[join [lmap _l $_lefs {format "'%s'" $_l}] {, }]\]"
    puts $_fh "cfg.macro_resolution_mode = 2"      ;# macros only from their GDS
    puts $_fh "cfg.read_lef_with_def = False"
    puts $_fh "ly = pya.Layout()"
    puts $_fh "ly.read('$_def', opts)"
    foreach _g $_gds { puts $_fh "ly.read('$_g')" }
    puts $_fh "top = ly.cell('$_design')"
    puts $_fh "out = pya.Layout(); out.dbu = ly.dbu"
    puts $_fh "out.create_cell('$_design').copy_tree(top)"
    puts $_fh "empty = sorted(c.name for c in out.each_cell() if c.is_empty() and c.name != '$_design')"
    puts $_fh "if empty:"
    puts $_fh "    print('ERROR: cells without GDS geometry: ' + ' '.join(empty)); sys.exit(1)"
    puts $_fh "fixes = \[\]"
    if {[llength $_min_area]} {
        puts $_fh "dbu = out.dbu; grid = int(round([oss_get tech manufacturing_grid] / dbu))"
    }
    foreach {_gl _gd _amin} $_min_area {
        puts $_fh "li = out.layer($_gl, $_gd); amin = int(round($_amin / (dbu * dbu)))"
        puts $_fh "for p in pya.Region(out.top_cell().begin_shapes_rec(li)).merged().each():"
        puts $_fh "    if p.area() >= amin: continue"
        puts $_fh "    b = p.bbox(); w, h = b.width(), b.height()"
        puts $_fh "    if w >= h:"
        puts $_fh "        need = int(math.ceil((amin / h - w) / 2.0 / grid)) * grid + grid"
        puts $_fh "        nb = pya.Box(b.left - need, b.bottom, b.right + need, b.top)"
        puts $_fh "    else:"
        puts $_fh "        need = int(math.ceil((amin / w - h) / 2.0 / grid)) * grid + grid"
        puts $_fh "        nb = pya.Box(b.left, b.bottom - need, b.right, b.top + need)"
        puts $_fh "    out.top_cell().shapes(li).insert(nb)"
        puts $_fh "    fixes.append('$_gl/$_gd %.4f um2 at (%.3f,%.3f) -> %.4f um2' % (p.area()*dbu*dbu, b.left*dbu, b.bottom*dbu, nb.area()*dbu*dbu))"
    }
    puts $_fh "open('$::REPORTS_DIR/export_min_area_fixes.rpt', 'w').write('min-area patches (GDS only, not in DEF): %d\\n' % len(fixes) + '\\n'.join(fixes) + '\\n')"
    puts $_fh "out.write('$_gds_out')"
    puts $_fh "print('GDS written: $_gds_out cells=%d' % out.cells())"
    close $_fh
    if {[is_true $::flow(test_mode)]} {
        puts "  TEST_CMD: $_klayout $_py"
    } else {
        set _log "$::REPORTS_DIR/export_klayout.log"
        if {[catch {exec {*}$_klayout $_py >& $_log} _err]} {
            error "KLayout DEF->GDS failed (see $_log): $_err"
        }
        handle_info [exec tail -1 $_log]
    }
    file copy -force [oss_sdc_file] [oss_stage_out final.sdc]
    # child budgets (timing_budget) + the partition record (commit_blocks)
    file mkdir [oss_stage_out budgets]
    set _bm [oss_node_output [oss_chain_node timing_budget] budgets.manifest]
    set _fh [open $_bm]; set _bl [split [string trim [read $_fh]] \n]; close $_fh
    foreach _sf $_bl { if {$_sf ne ""} { file copy -force $_sf [oss_stage_out budgets/[file tail $_sf]] } }
    file copy -force [oss_node_output [oss_chain_node commit_blocks] partition.json] [oss_stage_out partition.json]
    # UPF: required when fcfp(mandatory_outputs,<this node>) lists final.upf.
    set _upf "$::UPF_DIR/${design_name}.upf"
    if {[file exists $_upf]} {
        file copy -force $_upf [oss_stage_out final.upf]
    } elseif {"final.upf" in [oss_get fcfp mandatory_outputs,$::NODE_NAME]} {
        error "UPF not staged: $_upf (fcfp(mandatory_outputs,$::NODE_NAME) requires final.upf)"
    }
}


flow_exec_all
exit
