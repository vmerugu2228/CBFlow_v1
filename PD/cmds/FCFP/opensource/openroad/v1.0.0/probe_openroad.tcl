#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow FCFP — probe (opensource / openroad)
# Candidate probe: quick global placement + global route + timing estimate; nothing saved.
# Like the FP flow's probe1 (fcfp(oss,probe,enable)): on the candidate's
# place_pins database, global_placement (density fcfp(oss,probe,density)) of the
# top cells, global_route -allow_congestion (overflow / usage per layer,
# wirelength), then estimate_parasitics -global_routing and the setup WNS / TNS
# per path group of every setup view. probe.rpt is what fullchip-explorer's
# compare ranks (one probe per candidate branch of ONE FCFP run).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "FCFP"
set STAGE_NAME "probe"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]
set ::probe_on  [is_true [oss_get fcfp oss,probe,enable]]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"
# Load: previous stage's database, liberty from the init_design node's MMMC views, placement wire RC
flow_proc load_design {
    global blocks
    if {!$::probe_on} return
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
    read_db [oss_prev_odb [oss_chain_node place_pins]]
    # Per-layer wire RC per view (tech(<stack>,layer_rc|via_rc,<rc corner>), calibrated to
    # OpenRCX): before set_wire_rc, which takes its layer's values
    foreach _v $_views {
        set _rcc [oss_view_attr $_v rc_corner]
        foreach {_l _cr} [oss_ms layer_rc,$_rcc] {
            set_layer_rc -corner $_v -layer $_l -capacitance [lindex $_cr 0] -resistance [lindex $_cr 1]
        }
        foreach {_l _r} [oss_ms via_rc,$_rcc] { set_layer_rc -corner $_v -via $_l -resistance $_r }
    }
    set_wire_rc -signal -layer [oss_ms wire_rc_signal_layer]
    set_wire_rc -clock  -layer [oss_ms wire_rc_clock_layer]
}

# Constraints: SDC + OCV derate (project mmmc_config timing_derate_early / late);
# path groups fcfp(oss,path_groups) (R2R I2R R2O I2O CG MEM_IN MEM_OUT; a group
# with nothing in the design is skipped)
flow_proc read_constraints {
    if {!$::probe_on} return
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

# Quick placement + global route (routing layers as PNR uses them)
flow_proc probe {
    global design_name blocks
    if {!$::probe_on} return
    set ::probe_t0 [clock seconds]
    oss_report "$::REPORTS_DIR/probe_gpl.rpt" global_placement -density [oss_get fcfp oss,probe,density]
    lassign [oss_signal_layers $design_name $blocks] _min _max
    set_routing_layers -signal ${_min}-${_max}
    oss_report "$::REPORTS_DIR/probe_grt.rpt" global_route -allow_congestion -verbose \
        -congestion_report_file "$::REPORTS_DIR/probe_congestion.rpt"
    # timing on the global-route parasitics, per path group (setup views)
    estimate_parasitics -global_routing
    set ::probe_timing [oss_group_timing [get_node_scenarios init_design setup] "$::REPORTS_DIR/probe"]
}

# probe.rpt: the GRT usage table per layer + totals, placement overflow
flow_proc report {
    global design_name
    set L [list "# FCFP probe — $design_name (quick global placement + global route; nothing saved)"]
    if {!$::probe_on} {
        lappend L "Probe : disabled (fcfp(oss,probe,enable) false)"
    } else {
        set _fh [open "$::REPORTS_DIR/probe_grt.rpt"]; set _g [read $_fh]; close $_fh
        set _fh [open "$::REPORTS_DIR/probe_gpl.rpt"]; set _p [read $_fh]; close $_fh
        set _dbu [[ord::get_db_tech] getDbUnitsPerMicron]
        set _core [[ord::get_db_block] getCoreArea]
        lappend L "Probe : enabled"
        lappend L [format "Core um : %.2f x %.2f" [expr {[$_core dx] / double($_dbu)}] [expr {[$_core dy] / double($_dbu)}]]
        lappend L "Placement density target : [oss_get fcfp oss,probe,density]"
        # final global-placement overflow (last "overflow:" value printed)
        set _ov [regexp -all -inline {overflow:\s*([0-9.]+)} $_p]
        if {[llength $_ov]} { lappend L "Placement overflow : [lindex $_ov end]" }
        # GRT table rows: Layer  Resource  Demand  Usage(%)  Max H / Max V / Total Overflow
        set _tot ""
        foreach _ln [split $_g \n] {
            if {[regexp {^\s*(\S+)\s+(\d+)\s+(\d+)\s+([0-9.]+)%\s+(\d+)\s*/\s*(\d+)\s*/\s*(\d+)} $_ln -> _l _res _dem _use _oh _ov2 _ot]} {
                if {$_l eq "Total"} { set _tot [list $_res $_dem $_use $_ot]; continue }
                lappend L [format "Layer %-6s : resource %8d demand %8d usage %6.2f %% overflow %d (H %d / V %d)" $_l $_res $_dem $_use $_ot $_oh $_ov2]
            }
        }
        if {$_tot ne ""} {
            lassign $_tot _res _dem _use _ot
            lappend L [format "Total routing usage : %.2f %%" $_use]
            lappend L "Total overflow : $_ot"
        } else {
            lappend L "# GRT usage table not found in probe_grt.rpt"
        }
        if {[regexp {Total wirelength:\s*([0-9.]+)\s*um} $_g -> _wl] || [regexp {[Ww]irelength[^0-9]*([0-9.]+)\s*um} $_g -> _wl]} {
            lappend L "Estimated wirelength um : $_wl"
        }
        # setup WNS / TNS per path group and view (oss_group_timing)
        foreach {_v _lines} $::probe_timing {
            foreach _ln $_lines { if {[string match "Setup *" $_ln]} { lappend L "[expr {$_v eq "" ? "" : "$_v "}]$_ln" } }
        }
        lappend L "Setup WNS : [cbflow_fmt_slack [sta::worst_slack -max]]"
        lappend L "Setup TNS : [cbflow_fmt_slack [sta::total_negative_slack -max]]"
        lappend L "Probe runtime s : [expr {[clock seconds] - $::probe_t0}]"
    }
    set _fh [open "$::REPORTS_DIR/probe.rpt" w]; puts $_fh [join $L \n]; close $_fh
    file copy -force "$::REPORTS_DIR/probe.rpt" [oss_stage_out probe.rpt]
    handle_info [join [lrange $L 1 end] "; "]
}


flow_exec_all
exit
