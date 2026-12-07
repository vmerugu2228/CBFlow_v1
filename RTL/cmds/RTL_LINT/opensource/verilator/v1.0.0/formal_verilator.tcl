#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow RTL_LINT — formal (opensource / container tclsh → SymbiYosys)
# SymbiYosys on rtl_lint(oss,formal,sby), opt-in per run (lappend
# rtl_lint(stages) formal1). In the .sby, @FILES@ (basenames) and @FILELIST@
# (paths, the [files] section) become the RTL (init sources.f) +
# rtl_lint(oss,formal,files) (formal harness <top>_ftop.sv, <top>_sva.sv …);
# the blackbox stubs of the memories / hard macros (init stubs.v) are read with
# read_verilog -formal (outputs free) and read_slang gets --extern-modules.
# PASS = "DONE (PASS" → reports/formal.rpt (Status, counterexample trace),
# outputs/formal.status; a FAIL fails the node. sby work dir: <node>/formal/.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "RTL_LINT"
set STAGE_NAME "formal"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_flow_utils.tcl"

set design_name [oss_get flow design_name]
source "$::env(CBFLOW_RTL_DIR)/utils/utilities/$::env(UTILITIES_VERSION)/oss_rtl_utils.tcl"

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

flow_proc formal {
    set ::formal_sby [oss_get rtl_lint oss,formal,sby]
    if {![file exists $::formal_sby]} { error "rtl_lint(oss,formal,sby): $::formal_sby not found" }
    set _extra [oss_get_opt rtl_lint oss,formal,files]
    foreach _f $_extra { if {![file exists $_f]} { error "rtl_lint(oss,formal,files): $_f not found" } }
    set _files [concat [rtl_init_sources] $_extra]
    # memory / hard-macro stubs: only when stubs.v declares a module
    set _stubs {}
    set _fh [open [rtl_init_out stubs.v]]; set _st [read $_fh]; close $_fh
    if {[regexp -line {^\s*module\s} $_st]} { set _stubs [list [rtl_init_out stubs.v]] }
    set _fh [open $::formal_sby]; set _txt [read $_fh]; close $_fh
    if {[llength $_stubs] && [string first "read_slang" $_txt] >= 0} {
        set _rd [join [lmap _s $_stubs {set _x "read_verilog -formal [file tail $_s]"}] \n]
        regsub -line {^(\s*)read_slang\M} $_txt "$_rd\n\\1read_slang --extern-modules" _txt
    }
    set _txt [string map [list @FILES@ [join [lmap _f $_files {file tail $_f}] " "] \
                               @FILELIST@ [join [concat $_stubs $_files] \n]] $_txt]
    set _dir [cbflow_node_dir $::NODE_NAME]/formal
    file delete -force $_dir
    file mkdir $_dir
    set ::formal_run "$_dir/[file rootname [file tail $::formal_sby]]_run.sby"
    oss_write_file $::formal_run $_txt
    set ::formal_work "[file rootname $::formal_run]"
    # sby through its real path (the image's bin/sby symlink breaks its module lookup)
    set _sby [exec readlink -f [lindex [auto_execok sby] 0]]
    set _here [pwd]; cd $_dir
    set ::formal_rc [catch {oss_run "$::REPORTS_DIR/formal.log" $_sby -f $::formal_run} ::formal_err]
    cd $_here
}

flow_proc verdict {
    set _log "$::REPORTS_DIR/formal.log"
    set _t ""
    if {[file exists $_log]} { set _fh [open $_log]; set _t [read $_fh]; close $_fh }
    set _ok [expr {[string first "DONE (PASS" $_t] >= 0}]
    set _st [expr {$_ok ? "PASS" : "FAIL"}]
    set _sum {}
    foreach _l [split $_t \n] {
        if {[regexp {summary:|Assert failed|ERROR|counterexample trace|DONE \(} $_l]} {
            regsub {^\s*SBY\s+\S+\s+\[[^]]*\]\s*} $_l "" _l
            lappend _sum [string range [string trim $_l] 0 199]
        }
    }
    set _trace [lsort [glob -nocomplain "$::formal_work/engine_*/trace*.vcd"]]
    set L [list "CBflow RTL_LINT formal — $::design_name" \
        "SBY             : $::formal_sby" \
        "Run config      : $::formal_run" \
        "Work dir        : $::formal_work" \
        "Counterexample  : [expr {[llength $_trace] ? [join $_trace { }] : {none}}]" \
        "Log             : $_log" \
        "Status          : $_st"]
    if {[llength $_sum]} { lappend L "" "Summary:" {*}[lmap _x [lrange $_sum 0 19] {set _x "  $_x"}] }
    if {!$_ok && $::formal_rc && ![llength $_sum]} {
        lappend L "" "Tool error:" {*}[lmap _x [lrange [split [string trim $::formal_err] \n] 0 11] {set _x "  $_x"}]
    }
    oss_write_file "$::REPORTS_DIR/formal.rpt" "[join $L \n]\n"
    oss_write_file [oss_stage_out formal.status] "$_st\n"
    if {!$_ok} { error "formal FAILED — $::REPORTS_DIR/formal.rpt" }
    handle_info "formal PASS ([file tail $::formal_sby])"
}

oss_exec_all
exit
