#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow STA — merge_reports (opensource / tclsh)
# Merge the per-scenario QoR: worst setup / hold slack and TNS per scenario
# and overall, and per path group (sta(oss,path_groups)) -> outputs/
# sta_summary.rpt (+ sta_summary.tcl).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "STA"
set STAGE_NAME "merge_reports"
# Dynamic subnodes (per RC corner / per scenario) pass their node in the
# context script (::OSS_NODE); otherwise the launch wrapper's node.
set NODE_NAME [expr {[info exists ::OSS_NODE] ? $::OSS_NODE : [cbflow_node_name]}]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

# Load: every timing scenario's QoR (<timing node>/<scenario>/reports/
# <sta(oss,scenario_qor_file)>), one qor array per scenario
flow_proc load_design {
    set _tnode [oss_chain_node timing]
    set ::sta_qor {}
    foreach _q [lsort [glob -nocomplain "[cbflow_node_dir $_tnode]/*/reports/[oss_get sta oss,scenario_qor_file]"]] {
        array unset qor
        source $_q
        lappend ::sta_qor [array get qor]
    }
    if {[llength $::sta_qor] == 0 && ![is_true $::flow(test_mode)]} { error "no per-scenario QoR under [cbflow_node_dir $_tnode]" }
}

# Merge: per-scenario rows, worst setup / hold WNS + TNS, NVP, DRV and
# netlist-check counts, power over all scenarios
flow_proc merge {
    global sta_merge
    set _rows {}; set _prows {}
    set _ts 0.0; set _th 0.0; set _tran 0; set _cap 0; set _fan 0; set _fail 0; set _pw ""
    set _du 0; set _dtm 0; set _dtn 0; set _nvs 0; set _nvh 0; set _pau 0; set _pap 0
    set _grows {}
    foreach _qd $::sta_qor {
        array unset qor
        array set qor $_qd
        # path groups: "<Setup|Hold> <group> <WNS|TNS|NVP> : value" per scenario
        if {![info exists qor(path_groups)] && ![is_true $::flow(test_mode)]} { error "scenario $qor(scenario): no path-group timing in its QoR" }
        foreach _ln [expr {[info exists qor(path_groups)] ? $qor(path_groups) : {}}] {
            if {[regexp {^(Setup|Hold) (\S+) (WNS|TNS|NVP) : (\S+)$} $_ln -> _c _g _k _val]} {
                dict set _grows $_c $_g $qor(scenario) $_k $_val
            }
        }
        lappend _rows [list $qor(scenario) $qor(wns_setup) $qor(tns_setup) $qor(wns_hold) $qor(tns_hold)]
        if {[info exists qor(power_total)]} {
            lappend _prows [list $qor(scenario) $qor(power_total) $qor(power_internal) $qor(power_switching) $qor(power_leakage)]
        }
        if {$qor(tns_setup) < $_ts} { set _ts $qor(tns_setup) }
        if {$qor(tns_hold) < $_th} { set _th $qor(tns_hold) }
        # violations: the worst scenario's count (the same nets repeat per scenario)
        if {$qor(max_tran_violations) > $_tran} { set _tran $qor(max_tran_violations) }
        if {$qor(max_cap_violations) > $_cap} { set _cap $qor(max_cap_violations) }
        if {$qor(max_fanout_violations) > $_fan} { set _fan $qor(max_fanout_violations) }
        if {$qor(wns_setup) < [oss_get sta signoff,min_setup_wns] || $qor(wns_hold) < [oss_get sta signoff,min_hold_wns]} { incr _fail }
        if {[info exists qor(power_total)] && ($_pw eq "" || $qor(power_total) > $_pw)} { set _pw $qor(power_total) }
        if {[info exists qor(nvp_setup)] && $qor(nvp_setup) > $_nvs} { set _nvs $qor(nvp_setup) }
        if {[info exists qor(nvp_hold)] && $qor(nvp_hold) > $_nvh} { set _nvh $qor(nvp_hold) }
        # netlist checks: same netlist in every scenario — worst seen
        if {$qor(dont_use_cells) > $_du} { set _du $qor(dont_use_cells) }
        if {$qor(dont_touch_missing) > $_dtm} { set _dtm $qor(dont_touch_missing) }
        set _dtn $qor(dont_touch_instances)
        # parasitic annotation: worst scenario (each reads its RC corner's SPEFs)
        if {![info exists qor(parasitic_unannotated)]} { error "scenario $qor(scenario): no parasitic annotation in its QoR" }
        if {$qor(parasitic_unannotated) > $_pau} { set _pau $qor(parasitic_unannotated) }
        if {$qor(parasitic_partial) > $_pap} { set _pap $qor(parasitic_partial) }
    }
    set _ws 1e9; set _wh 1e9
    foreach _r $_rows {
        lassign $_r _s _wsn _tsn _whn _thn
        if {$_wsn < $_ws} { set _ws $_wsn }
        if {$_whn < $_wh} { set _wh $_whn }
    }
    array unset sta_merge
    foreach _k {rows prows ws wh ts th tran cap fan fail pw du dtm dtn nvs nvh pau pap grows} { set sta_merge($_k) [set _$_k] }
}

# Reports (outputs/): sta_summary.rpt (per scenario + worst), sta_power.rpt
# (sta(oss,report_power)), sta_checklist.rpt (STA_SIGNOFF checks: worst over
# all scenarios, one "Key : value" line per check — STA_opensta_config map)
flow_proc report {
    global sta_merge
    foreach _k [array names sta_merge] { set _$_k $sta_merge($_k) }
    set _fh [open [oss_stage_out sta_summary.rpt] w]
    puts $_fh [format "%-40s %12s %12s %12s %12s" scenario setup_wns setup_tns hold_wns hold_tns]
    foreach _r $_rows {
        lassign $_r _s _wsn _tsn _whn _thn
        puts $_fh [format "%-40s %12s %12s %12s %12s" $_s [cbflow_fmt_slack $_wsn] [cbflow_fmt_slack $_tsn] [cbflow_fmt_slack $_whn] [cbflow_fmt_slack $_thn]]
    }
    puts $_fh "\nworst setup WNS: [cbflow_fmt_slack $_ws]    worst hold WNS: [cbflow_fmt_slack $_wh]    scenarios: [llength $_rows]"
    # Path groups: worst scenario per group, then WNS (NVP) per scenario x group.
    # Per-group paths: <timing node>/<scenario>/reports/timing_<setup|hold>_<group>.rpt
    # (+ timing_path_groups.rpt); full paths: setup.rpt / hold.rpt.
    set _gnames [dict keys [oss_get sta oss,path_groups]]
    set _scens [lmap _r $_rows {lindex $_r 0}]
    set _sh(Setup) setup; set _sh(Hold) hold
    foreach _c {Setup Hold} {
        puts $_fh "\n$_c by path group (worst scenario)"
        puts $_fh [format "  %-9s %10s %12s %7s  %s" group WNS TNS NVP scenario]
        foreach _g $_gnames {
            set _best ""; set _bs ""; set _bt N/A; set _bn N/A
            if {[dict exists $_grows $_c $_g]} {
                dict for {_s _kv} [dict get $_grows $_c $_g] {
                    set _w [dict get $_kv WNS]
                    if {$_w eq "N/A"} continue
                    if {$_best eq "" || $_w < $_best} { set _best $_w; set _bs $_s; set _bt [dict get $_kv TNS]; set _bn [dict get $_kv NVP] }
                }
            }
            # (if, not an expr ternary: expr would turn "14.970" into 14.97)
            if {$_best eq ""} { set _best N/A; set _bs "(no paths in this design)" }
            puts $_fh [format "  %-9s %10s %12s %7s  %s" $_g $_best $_bt $_bn $_bs]
        }
        puts $_fh "\n$_c WNS (NVP) per scenario x path group"
        puts $_fh [format "  %-38s %s" scenario [join [lmap _g $_gnames {format %15s $_g}] ""]]
        foreach _s $_scens {
            set _cells {}
            foreach _g $_gnames {
                set _cell N/A
                if {[dict exists $_grows $_c $_g $_s WNS] && [dict get $_grows $_c $_g $_s WNS] ne "N/A"} {
                    set _cell "[dict get $_grows $_c $_g $_s WNS]([dict get $_grows $_c $_g $_s NVP])"
                }
                lappend _cells [format %15s $_cell]
            }
            puts $_fh [format "  %-38s %s" $_s [join $_cells ""]]
        }
    }
    puts $_fh "\nPer-group path reports: [oss_chain_node timing]/<scenario>/reports/timing_<setup|hold>_<group>.rpt (+ timing_path_groups.rpt); full: setup.rpt / hold.rpt"
    close $_fh
    # Power per scenario (mW) -> outputs/sta_power.rpt
    if {[is_true [oss_get sta oss,report_power]]} {
        if {[llength $_prows] != [llength $_rows]} { error "power missing for [expr {[llength $_rows] - [llength $_prows]}] scenario(s)" }
        set _fh [open [oss_stage_out sta_power.rpt] w]
        puts $_fh [format "%-40s %12s %12s %12s %12s" scenario total_mW internal_mW switching_mW leakage_mW]
        foreach _r $_prows {
            lassign $_r _s _t _i _w _l
            puts $_fh [format "%-40s %12.4g %12.4g %12.4g %12.4g" $_s [expr {$_t*1e3}] [expr {$_i*1e3}] [expr {$_w*1e3}] [expr {$_l*1e3}]]
        }
        close $_fh
    }
    set _C [list "Scenarios timed : [llength $_rows]" "Failing scenarios : $_fail" \
                 "Worst setup WNS : [cbflow_fmt_slack $_ws]" "Worst setup TNS : [cbflow_fmt_slack $_ts]" \
                 "Worst setup NVP : $_nvs" \
                 "Worst hold WNS : [cbflow_fmt_slack $_wh]" "Worst hold TNS : [cbflow_fmt_slack $_th]" \
                 "Worst hold NVP : $_nvh" \
                 "Tran violations : $_tran" "Cap violations : $_cap" "Fanout violations : $_fan" \
                 "Noise : N/A" "Dont use cells : $_du" "Dont touch missing : $_dtm" \
                 "Dont touch instances : $_dtn" \
                 "Unannotated nets : $_pau" "Partially annotated nets : $_pap"]
    if {$_pw ne ""} { lappend _C "Total power mW : [format %.4g [expr {$_pw * 1e3}]]" }
    set _fh [open [oss_stage_out sta_checklist.rpt] w]; puts $_fh [join $_C \n]; close $_fh
    handle_info "STA: worst setup WNS $_ws, worst hold WNS $_wh over [llength $_rows] scenarios"
}

# Save the machine-readable summary (release reads it for the verdict)
flow_proc save_design {
    global sta_merge
    set _fh [open [oss_stage_out sta_summary.tcl] w]
    puts $_fh "set sta_summary(wns_setup) $sta_merge(ws)\nset sta_summary(wns_hold) $sta_merge(wh)\nset sta_summary(scenarios) [llength $sta_merge(rows)]"
    close $_fh
}

flow_exec_all
exit
