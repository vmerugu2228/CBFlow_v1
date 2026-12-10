#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow FCFP — timing_budget (opensource / openroad)
# Per-child boundary budgets from the fullchip-explorer plan, checked against the top's timing.
# APPROXIMATE vs FC: FC budget_timing derives the budgets from the estimated
# top timing. OpenROAD has no budgeter: the budgets come from fullchip-explorer
# (fce_budget.py: fcfp(oss,budget,file), per child port the setup input /
# output delay vs the child clock, bus slack split between the two ends) and
# are CHECKED here against the placed top (top_compile, placement parasitics):
#   child input  pin: top arrival      <= budget input delay
#   child output pin: top required     >= T - budget output delay
# Writes outputs/budgets/<master>.budget.sdc (the child's IO constraints for its
# next implementation) + budget_check.rpt. Hold is not budgeted.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "FCFP"
set STAGE_NAME "timing_budget"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"
# Load: previous stage's database, liberty from the init_design node's MMMC views, placement wire RC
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

flow_proc timing_budget {
    global blocks
    estimate_parasitics -placement
    set _f [oss_get fcfp oss,budget,file]
    if {[file pathtype $_f] ne "absolute"} { set _f [file normalize [file join [file dirname $::env(CBFLOW_RUN_DIR)] $_f]] }
    if {![file isfile $_f]} { error "fcfp(oss,budget,file): $_f not found (fullchip-explorer fce_budget.py)" }
    array unset ::fce_budget
    namespace eval ::fcfp_budget {}
    uplevel #0 [list source $_f]
    set _T $::fce_budget(period)
    set _blk [ord::get_db_block]
    set L [list "# FCFP timing_budget — fullchip-explorer budgets $_f (candidate $::fce_budget(candidate), source share $::fce_budget(source_share))" \
               [format "%-16s %-14s %-6s %4s %9s %9s %9s %-7s %s" inst port dir bits budget top margin status partner]]
    set _out [file join $::WORK_DIR outputs budgets]
    file mkdir $_out
    set _files {}; set _fail 0; set _na 0
    foreach _inst $::fce_budget(insts) {
        set _i [$_blk findInst $_inst]
        if {$_i eq "NULL"} { error "budget file: instance $_inst not in the design" }
        set _master $::fce_budget($_inst,master)
        if {[[$_i getMaster] getName] ne $_master} { error "budget file: $_inst is [[$_i getMaster] getName], the budget is for $_master" }
        set _clk $::fce_budget($_inst,clock)
        set S [list "# $_master boundary budget (setup) — FCFP timing_budget, fullchip-explorer candidate $::fce_budget(candidate)" \
                    "# instance $_inst of [oss_get flow design_name]; clock $_clk (the child's own SDC defines it); period $_T ns" ""]
        foreach _r $::fce_budget($_inst,ports) {
            set _p [dict get $_r port]; set _d [dict get $_r dir]; set _bits [dict get $_r bits]; set _bv [dict get $_r delay]
            set _pins [get_pins -quiet "$_inst/$_p"]
            if {![llength $_pins]} { set _pins [get_pins -quiet "$_inst/${_p}\\\[*\\\]"] }
            if {![llength $_pins]} { error "budget file: $_inst has no pin $_p" }
            set _ports [expr {$_bits > 1 ? "{${_p}\[*\]}" : $_p}]
            if {$_d eq "input"} {
                lappend S "set_input_delay $_bv -clock \[get_clocks $_clk\] \[get_ports $_ports\]"
                set _m ""
                foreach _pin $_pins {
                    foreach _rf {rise fall} {
                        if {[catch {get_property $_pin arrival_max_$_rf} _a] || ![string is double -strict $_a] || abs($_a) > 1e20} continue
                        if {$_m eq "" || $_a > $_m} { set _m $_a }
                    }
                }
                set _marg [expr {$_m eq "" ? "" : $_bv - $_m}]
            } else {
                lappend S "set_output_delay $_bv -clock \[get_clocks $_clk\] \[get_ports $_ports\]"
                set _m ""
                foreach _pin $_pins {
                    foreach _rf {rise fall} {
                        if {[catch {get_property $_pin arrival_max_$_rf} _a] || [catch {get_property $_pin slack_max_$_rf} _s]} continue
                        if {![string is double -strict $_a] || ![string is double -strict $_s] || abs($_s) > 1e20} continue
                        set _rq [expr {$_a + $_s}]
                        if {$_m eq "" || $_rq < $_m} { set _m $_rq }
                    }
                }
                set _marg [expr {$_m eq "" ? "" : $_m - ($_T - $_bv)}]
            }
            if {$_marg eq ""} { set _st n/a; incr _na } elseif {$_marg < 0} { set _st FAIL; incr _fail } else { set _st ok }
            lappend L [format "%-16s %-14s %-6s %4d %9.3f %9s %9s %-7s %s" $_inst $_p $_d $_bits $_bv \
                           [expr {$_m eq "" ? "-" : [format %.3f $_m]}] [expr {$_marg eq "" ? "-" : [format %.3f $_marg]}] $_st [dict get $_r partner]]
        }
        if {[llength $::fce_budget($_inst,untimed)]} { lappend S "" "# untimed (false path / no launch-capture data): $::fce_budget($_inst,untimed)" }
        set _sf [file join $_out ${_master}.budget.sdc]
        set _fh [open $_sf w]; puts $_fh [join $S \n]; close $_fh
        lappend _files $_sf
    }
    lappend L "" "Budget ports failing in the top : $_fail" "Budget ports not timed in the top : $_na"
    set _fh [open "$::REPORTS_DIR/budget_check.rpt" w]; puts $_fh [join $L \n]; close $_fh
    set _fh [open [oss_stage_out budgets.manifest] w]; puts $_fh [join $_files \n]; close $_fh
    handle_info "budgets: [llength $_files] child SDC(s), $_fail port(s) failing in the top, $_na not timed (budget_check.rpt)"
    if {$_fail} {
        set _msg "$_fail budget port(s) not met by the placed top (budget_check.rpt)"
        if {[is_true [oss_get fcfp oss,fail_on_violations]]} { error $_msg }
        handle_warning "$_msg — reported, flow continues"
    }
}

flow_proc report {
    oss_group_timing [get_node_scenarios init_design setup] "$::REPORTS_DIR/timing_budget"
    oss_report "$::REPORTS_DIR/report_qor.rpt" report_checks -path_delay max -group_path_count 5
}

flow_proc save_design {
    write_db [oss_stage_out timing_budget.odb]
}

flow_exec_all
exit
