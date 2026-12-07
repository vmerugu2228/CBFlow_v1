#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AL_GEN — check (opensource / glayout)
# Generated-layout check: Magic reads the GDS, lists the top cell's ports and
# bounding box (outputs/ports.txt, bbox.txt); the GDS holds the top cell ->
# reports/layout_check.rpt (no schematic yet: pins reported, not compared).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AL_GEN"
set STAGE_NAME "check"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_flow_utils.tcl"

set design_name [oss_get flow design_name]
source "$::env(CBFLOW_AL_DIR)/utils/utilities/$::env(UTILITIES_VERSION)/oss_al_utils.tcl"

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

flow_proc ports {
    global design_name
    set _out "$::WORK_DIR/outputs"
    file mkdir $_out
    al_magic gen_ports [list "gds read [al_node_out generate ${design_name}.gds]" "load [al_top]" \
        "select top cell" \
        "units microns" \
        "set _bb {}" \
        "catch { set _bb \[property FIXED_BBOX\] }" \
        "if {\[llength \$_bb\] != 4} { set _bb \[box values\] }" \
        "set _fh \[open $_out/bbox.txt w\]; puts \$_fh \$_bb; close \$_fh" \
        "set _ports {}" \
        "if {!\[catch {port first} _i\]} { while {\$_i >= 0} { lappend _ports \[port \$_i name\]; set _i \[port \$_i next\] } }" \
        "set _fh \[open $_out/ports.txt w\]; foreach _p \$_ports { puts \$_fh \$_p }; close \$_fh" \
    ]
}

flow_proc check {
    global design_name
    al_py "$::REPORTS_DIR/layout_check.log" layout-check --gds [al_node_out generate ${design_name}.gds] \
        --cell [al_top] --ports [oss_stage_out ports.txt] --bbox [oss_stage_out bbox.txt] \
        -o "$::REPORTS_DIR/layout_check.rpt" --status [oss_stage_out layout_check.status]
    al_gate [oss_stage_out layout_check.status] "generated layout check FAILED (top cell [al_top] not in the GDS) — $::REPORTS_DIR/layout_check.rpt"
}

oss_exec_all
exit
