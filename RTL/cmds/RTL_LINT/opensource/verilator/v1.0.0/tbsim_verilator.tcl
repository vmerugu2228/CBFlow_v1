#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow RTL_LINT — tbsim (opensource / container tclsh → verilator | cocotb make)
# Self-checking (non-UVM) testbench simulation of the RTL release, opt-in per
# run (lappend rtl_lint(stages) tbsim1). Inputs: rtl_lint(oss,tbsim,tb) — SV
# testbench file(s) or a cocotb directory (Makefile); the RTL (rtl_sources,
# hard-macro behavioural models included) + the library tag's memory models
# (tech(verilog,memory)) + rtl_lint(oss,tbsim,files).
#   SV     verilator --binary --timing --assert --top-module <tb top>, run
#   cocotb make -C <dir> SIM=verilator VERILOG_SOURCES=… TOPLEVEL=<rtl top>
# PASS = exit 0 + a line matching oss,tbsim,pass_regex + none matching
# oss,tbsim,fail_regex → reports/tbsim.rpt (Status), outputs/tbsim.status;
# a FAIL fails the node.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "RTL_LINT"
set STAGE_NAME "tbsim"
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

flow_proc tbsim {
    set _tb [oss_get rtl_lint oss,tbsim,tb]
    foreach _f $_tb { if {![file exists $_f]} { error "rtl_lint(oss,tbsim,tb): $_f not found" } }
    set _extra [oss_get_opt rtl_lint oss,tbsim,files]
    foreach _f $_extra { if {![file exists $_f]} { error "rtl_lint(oss,tbsim,files): $_f not found" } }
    # the RTL with the behavioural models of hard macros (simulation needs them), the memory models
    set _fl  [rtl_filelist]
    set _rtl [concat [oss_memory_files verilog] [dict get $_fl files] $_extra]
    set _sim [cbflow_node_dir $::NODE_NAME]/sim
    file delete -force $_sim
    file mkdir "$_sim/obj"
    set _log "$::REPORTS_DIR/tbsim.log"
    set ::tbsim_cocotb [expr {[llength $_tb] == 1 && [file isdirectory [lindex $_tb 0]]}]
    if {$::tbsim_cocotb} {
        set _dir [lindex $_tb 0]
        if {![file exists "$_dir/Makefile"]} { error "rtl_lint(oss,tbsim,tb): $_dir has no Makefile (cocotb)" }
        set ::tbsim_top [rtl_top]
        set ::tbsim_cmd "make -C $_dir SIM=verilator TOPLEVEL=$::tbsim_top SIM_BUILD=$_sim/obj"
        set ::tbsim_rc [catch {oss_run $_log make -C $_dir SIM=verilator TOPLEVEL=$::tbsim_top SIM_BUILD=$_sim/obj \
            "VERILOG_SOURCES=[join $_rtl { }]" {*}[oss_get_opt rtl_lint oss,tbsim,make_args]} ::tbsim_err]
    } else {
        set ::tbsim_top [oss_get_opt rtl_lint oss,tbsim,top]
        if {$::tbsim_top eq ""} {
            set _fh [open [lindex $_tb 0]]; set _t [read $_fh]; close $_fh
            if {![regexp -line {^\s*module\s+(\w+)} $_t -> ::tbsim_top]} { error "no module in [lindex $_tb 0] — set rtl_lint(oss,tbsim,top)" }
        }
        set ::tbsim_cmd "verilator --binary --timing --assert --top-module $::tbsim_top [oss_get_opt rtl_lint oss,tbsim,flags]"
        set ::tbsim_rc [catch {oss_run "$::REPORTS_DIR/tbsim_build.log" env OBJCACHE=ccache verilator --binary --timing --assert -j 0 \
            {*}[oss_get_opt rtl_lint oss,tbsim,flags] --top-module $::tbsim_top -Mdir "$_sim/obj" -o Vtb \
            {*}[oss_fl_args $_fl verilator] {*}$_rtl {*}$_tb} ::tbsim_err]
        if {$::tbsim_rc} {
            file copy -force "$::REPORTS_DIR/tbsim_build.log" $_log
        } else {
            set _here [pwd]; cd $_sim
            set ::tbsim_rc [catch {oss_run $_log "$_sim/obj/Vtb" {*}[oss_get_opt rtl_lint oss,tbsim,plusargs]} ::tbsim_err]
            cd $_here
        }
    }
}

flow_proc verdict {
    set _log "$::REPORTS_DIR/tbsim.log"
    set _t ""
    if {[file exists $_log]} { set _fh [open $_log]; set _t [read $_fh]; close $_fh }
    set _pass [regexp -all -line -- [oss_get rtl_lint oss,tbsim,pass_regex] $_t]
    set _fails {}
    foreach _l [split $_t \n] {
        if {[regexp -- [oss_get rtl_lint oss,tbsim,fail_regex] $_l]} { lappend _fails [string range [string trim $_l] 0 199] }
    }
    set _st [expr {$::tbsim_rc == 0 && $_pass > 0 && ![llength $_fails] ? "PASS" : "FAIL"}]
    set L [list "CBflow RTL_LINT tbsim — $::design_name" \
        "Testbench       : [oss_get rtl_lint oss,tbsim,tb]" \
        "Kind            : [expr {$::tbsim_cocotb ? {cocotb (make)} : {SystemVerilog (verilator)}}]" \
        "Top             : $::tbsim_top" \
        "Command         : $::tbsim_cmd" \
        "Exit            : [expr {$::tbsim_rc ? {non-zero} : 0}]" \
        "PASS lines      : $_pass" \
        "FAIL lines      : [llength $_fails]" \
        "Log             : $_log" \
        "Status          : $_st"]
    if {[llength $_fails]} { lappend L "" "First failures:" {*}[lmap _x [lrange $_fails 0 11] {set _x "  $_x"}] }
    if {$::tbsim_rc && ![llength $_fails]} {
        lappend L "" "Tool error:" {*}[lmap _x [lrange [split [string trim $::tbsim_err] \n] 0 11] {set _x "  $_x"}]
    }
    oss_write_file "$::REPORTS_DIR/tbsim.rpt" "[join $L \n]\n"
    oss_write_file [oss_stage_out tbsim.status] "$_st\n"
    if {$_st ne "PASS"} {
        error "testbench simulation FAILED: [llength $_fails] FAIL line(s), $_pass PASS line(s) — $::REPORTS_DIR/tbsim.rpt"
    }
    handle_info "testbench simulation PASS ($::tbsim_top)"
}

oss_exec_all
exit
