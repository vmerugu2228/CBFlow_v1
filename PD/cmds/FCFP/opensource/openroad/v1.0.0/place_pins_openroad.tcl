#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow FCFP — place_pins (opensource / openroad)
# Top IO pins from the fullchip-explorer pin plan; children's pins checked against it.
# FC place_pins -self (+ block pins). Top IO: fcfp(oss,pins,constraints) (the
# fullchip-explorer pins_top_<c> value) + fcfp(oss,pins,region), then OpenROAD
# place_pins. The children's pins are fixed in their hardened LEFs: OpenROAD
# cannot move them, so their plan (fcfp(oss,pins,child_plan), the
# pins_<child>_<c>.tcl files) is CHECKED — child_pins.rpt lists every port whose
# LEF side differs (the re-pin hand-off: that child's own FP run, floorplan
# skill). No child is changed here.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "FCFP"
set STAGE_NAME "place_pins"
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

# IO pins: fcfp(oss,pins,constraints) groups + fp(oss,pins,region), then place_pins
# (fp(oss,pins,hor_layer|ver_layer))
flow_proc place_pins {
    # fp(oss,pins,constraints): per-group port placement — a list of
    # {region pin_glob ...} (region as set_io_pin_constraint: top:*,
    # left:100-400 …); each group's pins stay together (-group) in its region.
    # A glob matching no signal pin is an error.
    # fp(oss,pins,region): region for every signal pin no group took
    # (e.g. top:* — a macro's pins facing its parent's logic); "" = all edges
    if {![info exists ::fcfp(oss,pins,region)]} { error "fcfp(oss,pins,region) is not set" }
    set _rg $::fcfp(oss,pins,region)
    set _sig {}
    foreach _bt [[ord::get_db_block] getBTerms] {
        if {[$_bt getSigType] ni {POWER GROUND}} { lappend _sig [$_bt getName] }
    }
    set _taken {}
    foreach _grp [oss_fp_opt oss,pins,constraints] {
        set _reg [lindex $_grp 0]
        set _names {}
        foreach _g [lrange $_grp 1 end] {
            set _m [lsearch -all -inline -glob $_sig $_g]
            if {![llength $_m]} { error "fcfp(oss,pins,constraints): '$_g' matches no signal pin" }
            foreach _n $_m { if {$_n ni $_taken && $_n ni $_names} { lappend _names $_n } }
        }
        if {![llength $_names]} continue
        set_io_pin_constraint -pin_names $_names -region $_reg -group
        lappend _taken {*}$_names
        handle_info "IO pins: [llength $_names] pins grouped on $_reg ([join [lrange $_grp 1 end] { }])"
    }
    set _rest [lmap _n $_sig { expr {$_n in $_taken ? [continue] : $_n} }]
    if {$_rg ne "" && [llength $_rest]} {
        set_io_pin_constraint -pin_names $_rest -region $_rg
        handle_info "IO pins: [llength $_rest] signal pins on $_rg"
    }
    place_pins -hor_layers [oss_get fcfp oss,pins,hor_layer] \
               -ver_layers [oss_get fcfp oss,pins,ver_layer]
}

# Children's LEF pin sides vs the plan (report only)
flow_proc check_child_pins {
    set _plan [oss_fp_opt oss,pins,child_plan]
    set _blk [ord::get_db_block]
    set L [list "# FCFP place_pins — children's LEF pins vs the plan (fcfp(oss,pins,child_plan))"]
    set _nre 0
    foreach {_inst _f} $_plan {
        if {[file pathtype $_f] ne "absolute"} { set _f [file normalize [file join [file dirname $::env(CBFLOW_RUN_DIR)] $_f]] }
        if {![file isfile $_f]} { error "fcfp(oss,pins,child_plan): $_f not found" }
        set _fh [open $_f]; set _val [string trim [read $_fh]]; close $_fh
        # the file holds the fp(oss,pins,constraints) VALUE as written in a uc: {{region glob ...} ...}
        if {[llength $_val] == 1 && [llength [lindex $_val 0]] > 1} { set _val [lindex $_val 0] }
        set _i [$_blk findInst $_inst]
        if {$_i eq "NULL"} { error "fcfp(oss,pins,child_plan): no instance $_inst" }
        set _m [$_i getMaster]
        set _W [$_m getWidth]; set _H [$_m getHeight]
        # side of each master pin: the nearest outline edge of its first shape
        set _side [dict create]
        foreach _mt [$_m getMTerms] {
            if {[$_mt getSigType] in {POWER GROUND}} continue
            foreach _mp [$_mt getMPins] {
                set _b [$_mp getBBox]
                set _cx [expr {([$_b xMin] + [$_b xMax]) / 2.0}]; set _cy [expr {([$_b yMin] + [$_b yMax]) / 2.0}]
                set _d [list left $_cx right [expr {$_W - $_cx}] bottom $_cy top [expr {$_H - $_cy}]]
                set _s left; set _dv 1e18
                foreach {_k _v} $_d { if {$_v < $_dv} { set _s $_k; set _dv $_v } }
                dict set _side [$_mt getName] $_s
                break
            }
        }
        set _mis {}
        foreach _grp $_val {
            set _want [lindex [split [lindex $_grp 0] :] 0]
            foreach _g [lrange $_grp 1 end] {
                foreach _p [lsearch -all -inline -glob [dict keys $_side] $_g] {
                    if {[dict get $_side $_p] ne $_want} { lappend _mis "$_p [dict get $_side $_p]->$_want" }
                }
            }
        }
        incr _nre [llength $_mis]
        lappend L "$_inst ([$_m getName]) plan [file tail $_f]: [llength $_mis] pin(s) on another side than planned"
        foreach _x [lrange $_mis 0 40] { lappend L "  $_x" }
    }
    lappend L "Child re-pin needed : $_nre"
    set _fh [open "$::REPORTS_DIR/child_pins.rpt" w]; puts $_fh [join $L \n]; close $_fh
    if {$_nre} { handle_warning "$_nre child pin(s) differ from the plan — re-pin hand-off (child_pins.rpt); the children are not changed here" }
}

flow_proc report {
    oss_fp_io_report
}

flow_proc save_design {
    write_db  [oss_stage_out place_pins.odb]
    write_def [oss_stage_out place_pins.def]
}

flow_exec_all
exit
