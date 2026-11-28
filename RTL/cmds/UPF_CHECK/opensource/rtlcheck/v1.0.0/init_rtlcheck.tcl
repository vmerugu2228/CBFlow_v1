#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow UPF_CHECK — init (opensource / container tclsh)
# The RTL release staged (input rtl: the RTL_SPEC filelist): the sources
# (sources.f) and blackbox stubs of the memories / child blocks (stubs.v).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "UPF_CHECK"
set STAGE_NAME "init"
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

flow_proc init {
    set _src [rtl_sources]
    oss_write_file [oss_stage_out sources.f] "[join $_src \n]\n"
    # blackbox stubs (ports only) of the memories of the library tag and the
    # child blocks — the RTL instantiates them; Verilator warnings inside the
    # stubs are switched off
    set _cmds {}
    foreach _m [oss_memory_files verilog] { lappend _cmds "read_verilog -lib $_m" }
    foreach _b [hier_children $::design_name] {
        lappend _cmds "read_verilog -lib [dict get [hier_block_views $_b] netlist]"
    }
    set _raw "[file rootname [oss_stage_out stubs.v]].raw.v"
    if {[llength $_cmds]} {
        lappend _cmds "write_verilog -blackboxes -noattr $_raw"
        oss_run "$::REPORTS_DIR/stubs.log" yosys -q -p [join $_cmds "; "]
        set _fh [open $_raw]; set _body [read $_fh]; close $_fh
    } else {
        set _body ""
    }
    oss_write_file [oss_stage_out stubs.v] "/* verilator lint_off */\n// CBflow: blackbox stubs (memories / child blocks)\n$_body/* verilator lint_on */\n"
    handle_info "[llength $_src] RTL source(s), top [rtl_top]"
}

oss_exec_all
exit
