#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow FCFP — commit_blocks (opensource / openroad)
# Partition, then commit the blocks.
# FC commit_block turns hierarchy into physical blocks. Here the top netlist is
# flattened with every declared child's netlist view (library tag; physical-only
# cells dropped) and partitioned by TritonPart (triton_part_design) into one
# part per child; the same metrics (cut nets, std / macro area per part, required
# core at the child's target utilization fcfp(oss,partition,target_util) vs its
# LEF) are taken for the declared hierarchy (module boundaries; top glue goes to
# the child it shares most nets with). partition.rpt / partition.json are what
# fullchip-explorer's partition tool compares. The commit itself
# (fcfp(oss,partition,commit) "declared") checks every child's hardened views
# and passes the init_design database on unchanged (the children already are
# hard blocks). "tritonpart" would need the children re-hardened along the new
# cut — a project(design_hierarchy) change that is the user's: refused here.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "FCFP"
set STAGE_NAME "commit_blocks"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

# Load: a FLAT view of the top for the partitioner — the declared children as
# netlists (their own hard macros, e.g. DL3 blocks, as LEF macros)
flow_proc load_design {
    global design_name blocks
    set_thread_count [oss_get fcfp oss,threads]
    read_lef [oss_ms "[oss_track],lef_tech"]
    foreach _l [oss_cell_lefs] { read_lef $_l }
    set _done {}
    foreach _b $blocks {
        foreach _d [hier_descendants $_b] {
            if {$_d in $_done} continue
            read_lef [dict get [hier_block_views $_d] lef]
            lappend _done $_d
        }
    }
    set _nl [lindex [glob -nocomplain "$::NETLIST_DIR/${design_name}.v" "$::NETLIST_DIR/*.v"] 0]
    if {$_nl eq ""} { error "no netlist staged in $::NETLIST_DIR" }
    # liberty of the first setup view (TritonPart is timing-aware): standard
    # cells, memory macros, the timing models of the children's own hard blocks
    set _sv [lindex [get_node_scenarios init_design setup] 0]
    if {$_sv eq ""} { error "no setup view assigned to init_design (mmmc_node_scenarios.tcl) — TritonPart needs one" }
    set _ls [oss_view_attr $_sv lib_set_ref]
    foreach _lib [oss_lib_set_files $_ls] { read_liberty $_lib }
    foreach _lib [oss_memory_libs $_ls] { read_liberty $_lib }
    foreach _d $_done { read_liberty [hier_block_lib [hier_block_views $_d] $_d $_ls] }
    read_verilog $_nl
    foreach _b $blocks { read_verilog [dict get [hier_block_views $_b] netlist] }
    link_design $design_name
    read_sdc [oss_sdc_file]
    handle_info "flat view timed at $_sv ($_ls)"
    # physical-only cells of the hardened children (fill, decap, taps, endcaps,
    # antenna diodes) carry no logic: out of the partition
    set _n 0
    foreach _i [[ord::get_db_block] getInsts] {
        set _m [$_i getMaster]
        set _ty [$_m getType]
        set _sig 0
        foreach _it [$_i getITerms] {
            if {[$_it getNet] ne "NULL" && [[$_it getNet] getSigType] ni {POWER GROUND}} { set _sig 1; break }
        }
        if {!$_sig || $_ty in {CORE_SPACER CORE_WELLTAP CORE_ANTENNACELL} || [string match ENDCAP* $_ty]} {
            odb::dbInst_destroy $_i; incr _n
        }
    }
    handle_info "flat view: [llength [[ord::get_db_block] getInsts]] logic instances ($_n physical-only removed)"
}

# Partition: TritonPart, one part per declared child, then both partitions measured
flow_proc partition {
    global design_name blocks
    set _blk [ord::get_db_block]
    set _dbu [[ord::get_db_tech] getDbUnitsPerMicron]
    set _k [llength $blocks]
    if {$_k < 2} { error "commit_blocks: $design_name has [llength $blocks] child(ren) in project(design_hierarchy) — nothing to partition" }
    set _sol "$::WORK_DIR/tritonpart.sol"
    triton_part_design -num_parts $_k -balance_constraint [oss_get fcfp oss,partition,balance] \
        -seed [oss_get fcfp oss,partition,seed] -solution_file $_sol
    # TritonPart solution: "<inst> <part>" per line (or one part id per instance, block order)
    set _fh [open $_sol]; set _lines [split [string trim [read $_fh]] \n]; close $_fh
    set _insts [$_blk getInsts]
    array unset ::fcfp_tp
    set _idx 0
    foreach _ln $_lines {
        set _ln [string trim $_ln]
        if {$_ln eq ""} continue
        # names keep their Verilog escapes (g_iso\[0\]) — not a Tcl list: regexp, raw
        if {[regexp {^(\S+)\s+(\S+)} $_ln -> _nm _pt]} {
            set ::fcfp_tp($_nm) $_pt
            set ::fcfp_tp([string map {\\ {}} $_nm]) $_pt
        } else {
            if {$_idx >= [llength $_insts]} break
            set ::fcfp_tp([[lindex $_insts $_idx] getName]) $_ln
        }
        incr _idx
    }
    # declared partition: the child instance prefix; top glue -> the child it shares most nets with
    set _cinst {}
    # child instance names from the top netlist (flattened away in this view)
    set _fh [open [lindex [glob -nocomplain "$::NETLIST_DIR/${design_name}.v" "$::NETLIST_DIR/*.v"] 0]]; set _tv [read $_fh]; close $_fh
    foreach _b $blocks {
        set _m [regexp -all -inline -line "^\\s*$_b\\s+(\\S+)\\s*\\(" $_tv]
        if {![llength $_m]} { error "child $_b is not instantiated in the $design_name netlist" }
        foreach {_x _i} $_m { lappend _cinst [string trimleft $_i \\] $_b }
    }
    array unset ::fcfp_dc
    set _glue {}
    foreach _i $_insts {
        set _n [$_i getName]
        set _hit ""
        foreach {_ci _b} $_cinst { if {[string first "$_ci/" $_n] == 0} { set _hit $_b; break } }
        if {$_hit ne ""} { set ::fcfp_dc($_n) $_hit } else { lappend _glue $_i }
    }
    foreach _i $_glue {
        set _cnt [dict create]
        foreach _it [$_i getITerms] {
            set _net [$_it getNet]
            if {$_net eq "NULL" || [$_net getSigType] in {POWER GROUND}} continue
            foreach _o [$_net getITerms] {
                set _on [[$_o getInst] getName]
                if {[info exists ::fcfp_dc($_on)]} { dict incr _cnt $::fcfp_dc($_on) }
            }
        }
        set _best [lindex $blocks 0]; set _bv -1
        dict for {_b _v} $_cnt { if {$_v > $_bv} { set _best $_b; set _bv $_v } }
        set ::fcfp_dc([$_i getName]) $_best
    }
    set ::fcfp_glue [llength $_glue]
    # per instance: area / macro flag
    array unset ::fcfp_ar
    foreach _i $_insts {
        set _m [$_i getMaster]
        set ::fcfp_ar([$_i getName]) [list [expr {[$_m getWidth] * double([$_m getHeight]) / ($_dbu * $_dbu)}] [$_m isBlock] \
                                          [expr {[$_m getWidth] / double($_dbu)}] [expr {[$_m getHeight] / double($_dbu)}]]
    }
    # metrics of a partition (array name): cut nets / cut pins, area per part
    set ::fcfp_metrics [dict create]
    foreach {_lab _arr} {tritonpart ::fcfp_tp declared ::fcfp_dc} {
        set _cut 0; set _cutio 0; set _nets 0
        foreach _net [$_blk getNets] {
            if {[$_net getSigType] in {POWER GROUND}} continue
            set _ps {}
            foreach _it [$_net getITerms] {
                set _on [[$_it getInst] getName]
                if {![info exists ${_arr}($_on)]} continue
                set _p [set ${_arr}($_on)]
                if {$_p ni $_ps} { lappend _ps $_p }
            }
            if {[llength $_ps] == 0} continue
            incr _nets
            if {[llength $_ps] > 1} { incr _cut; if {[llength [$_net getBTerms]]} { incr _cutio } }
        }
        set _parts [dict create]
        foreach _i $_insts {
            set _n [$_i getName]
            if {![info exists ${_arr}($_n)]} continue
            set _p [set ${_arr}($_n)]
            lassign $::fcfp_ar($_n) _a _isb _w _h
            if {![dict exists $_parts $_p]} { dict set _parts $_p [dict create std 0.0 macro 0.0 cells 0 macros {}] }
            if {$_isb} {
                dict set _parts $_p macro [expr {[dict get $_parts $_p macro] + $_a}]
                dict set _parts $_p macros [concat [dict get $_parts $_p macros] [list [list $_n $_w $_h]]]
            } else {
                dict set _parts $_p std [expr {[dict get $_parts $_p std] + $_a}]
            }
            dict set _parts $_p cells [expr {[dict get $_parts $_p cells] + 1}]
        }
        dict set ::fcfp_metrics $_lab [dict create cut $_cut cut_io $_cutio nets $_nets parts $_parts]
    }
}

# Report: both partitions side by side; TritonPart parts matched to the declared
# child they overlap most (by area); required core at the child's target utilization
flow_proc report {
    global design_name blocks
    set _util [oss_get fcfp oss,partition,target_util]
    set _halo [oss_get fcfp oss,macro,halo]
    foreach _b $blocks {
        if {![dict exists $_util $_b]} { error "fcfp(oss,partition,target_util) has no utilization for child $_b ({<master> <util %> ...})" }
    }
    # overlap (area) declared child x tritonpart part
    set _ov [dict create]
    foreach {_n _b} [array get ::fcfp_dc] {
        if {![info exists ::fcfp_tp($_n)]} continue
        dict set _ov $_b $::fcfp_tp($_n) [expr {([dict exists $_ov $_b $::fcfp_tp($_n)] ? [dict get $_ov $_b $::fcfp_tp($_n)] : 0.0) + [lindex $::fcfp_ar($_n) 0]}]
    }
    set _map [dict create]
    set _free [dict keys [dict get $::fcfp_metrics tritonpart parts]]
    foreach _b $blocks {
        set _best ""; set _bv -1.0
        foreach _p $_free {
            set _v [expr {[dict exists $_ov $_b $_p] ? [dict get $_ov $_b $_p] : 0.0}]
            if {$_v > $_bv} { set _best $_p; set _bv $_v }
        }
        if {$_best ne ""} { dict set _map $_best $_b; set _free [lsearch -all -inline -not -exact $_free $_best] }
    }
    set L [list "# FCFP commit_blocks — partition of $design_name (flat: [array size ::fcfp_ar] logic instances, $::fcfp_glue top glue)" \
                "TritonPart: [llength $blocks] parts, balance [oss_get fcfp oss,partition,balance] %, seed [oss_get fcfp oss,partition,seed]" ""]
    set J {}
    foreach _lab {declared tritonpart} {
        set _m [dict get $::fcfp_metrics $_lab]
        lappend L "== $_lab: cut nets [dict get $_m cut] of [dict get $_m nets] (with IO [dict get $_m cut_io])"
        lappend L [format "  %-10s %-12s %8s %14s %14s %14s %14s %8s" part child cells std_um2 macro_um2 req_core_um2 lef_um2 req/lef]
        set _pj {}
        dict for {_p _d} [dict get $_m parts] {
            set _b [expr {$_lab eq "declared" ? $_p : ([dict exists $_map $_p] ? [dict get $_map $_p] : "-")}]
            set _u [expr {$_b ne "-" ? [dict get $_util $_b] : ""}]
            set _mh 0.0
            foreach _mc [dict get $_d macros] { lassign $_mc _mn _w _h; set _mh [expr {$_mh + ($_w + 2*$_halo) * ($_h + 2*$_halo)}] }
            set _req [expr {$_u ne "" ? [dict get $_d std] / ($_u / 100.0) + $_mh : 0.0}]
            set _lef 0.0
            if {$_b ne "-"} {
                set _fh [open [dict get [hier_block_views $_b] lef]]; set _lt [read $_fh]; close $_fh
                if {![regexp "MACRO\\s+$_b\\s.*?SIZE\\s+(\\S+)\\s+BY\\s+(\\S+)" $_lt -> _lw _lh]} { error "LEF of $_b has no SIZE" }
                set _lef [expr {$_lw * $_lh}]
            }
            lappend L [format "  %-10s %-12s %8d %14.1f %14.1f %14.1f %14.1f %8s" $_p $_b [dict get $_d cells] [dict get $_d std] \
                           [dict get $_d macro] $_req $_lef [expr {$_lef > 0 ? [format %.3f [expr {$_req / $_lef}]] : "-"}]]
            lappend _pj [format {{"part":"%s","child":"%s","cells":%d,"std_um2":%.1f,"macro_um2":%.1f,"macros":[%s],"target_util":%s,"req_core_um2":%.1f,"lef_um2":%.1f}} \
                $_p $_b [dict get $_d cells] [dict get $_d std] [dict get $_d macro] \
                [join [lmap _mc [dict get $_d macros] {format {"%s"} [lindex $_mc 0]}] ,] [expr {$_u eq "" ? "null" : $_u}] $_req $_lef]
        }
        lappend L ""
        lappend J [format {"%s":{"cut_nets":%d,"cut_nets_io":%d,"nets":%d,"parts":[%s]}} $_lab [dict get $_m cut] [dict get $_m cut_io] [dict get $_m nets] [join $_pj ,]]
    }
    lappend L "Overlap (area um2) declared child x TritonPart part:"
    set _oj {}
    dict for {_b _d} $_ov {
        lappend L "  $_b : [join [lmap {_p _a} $_d {format {%s=%.0f} $_p $_a}] {  }]"
        lappend _oj [format {"%s":{%s}} $_b [join [lmap {_p _a} $_d {format {"%s":%.1f} $_p $_a}] ,]]
    }
    set _commit [oss_get fcfp oss,partition,commit]
    lappend L "" "Commit : $_commit"
    set _fh [open "$::REPORTS_DIR/partition.rpt" w]; puts $_fh [join $L \n]; close $_fh
    set _fh [open [oss_stage_out partition.json] w]
    puts $_fh [format {{"design":"%s","children":[%s],"glue_cells":%d,"balance_pct":%s,"seed":%s,"commit":"%s",%s,"overlap":{%s}}} \
        $design_name [join [lmap _b $blocks {format {"%s"} $_b}] ,] $::fcfp_glue [oss_get fcfp oss,partition,balance] \
        [oss_get fcfp oss,partition,seed] $_commit [join $J ,] [join $_oj ,]]
    close $_fh
    file copy -force "$::REPORTS_DIR/partition.rpt" "$::REPORTS_DIR/commit_blocks.rpt"
    handle_info [join [lrange $L 2 end] "; "]
}

# Commit: the partition the downstream stages use. declared = the hardened
# children: each one's views (LEF, GDS, netlist, DEF, a timing model per lib set
# of the init_design views) must be in the library tag
flow_proc commit {
    global blocks
    set _c [oss_get fcfp oss,partition,commit]
    if {$_c eq "tritonpart"} {
        error "fcfp(oss,partition,commit) tritonpart: the TritonPart cut needs the children re-hardened along it (a project(design_hierarchy) change — the user's call); downstream stages use hardened blocks only"
    }
    if {$_c ne "declared"} { error "fcfp(oss,partition,commit) must be declared | tritonpart, got '$_c'" }
    set L {}
    foreach _b $blocks {
        set _v [hier_block_views $_b]
        set _def [oss_get tech block,$_b,def]
        if {![file exists $_def]} { error "child $_b: def view missing in the tag: $_def" }
        foreach _vw [oss_node_views [oss_chain_node init_design]] {
            set _lib [hier_block_lib $_v $_b [oss_view_attr $_vw lib_set_ref]]
            if {![file exists $_lib]} { error "child $_b: timing model missing: $_lib" }
        }
        lappend L "Committed $_b : release [dict get $_v release]"
    }
    set _fh [open "$::REPORTS_DIR/commit_blocks.rpt" a]; puts $_fh [join [concat {""} $L] \n]; close $_fh
}

# Save: the init_design database (children = the committed hard blocks)
flow_proc save_design {
    file copy -force [oss_prev_odb [oss_chain_node init_design]] [oss_stage_out commit_blocks.odb]
}

flow_exec_all
exit
