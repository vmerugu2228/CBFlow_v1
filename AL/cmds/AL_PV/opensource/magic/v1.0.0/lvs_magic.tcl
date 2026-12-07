#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AL_PV — lvs (opensource / magic)
# LVS: Magic extracts the staged GDS (extract all, ext2spice lvs) ->
# outputs/extracted.spice; Netgen (tech(netgen,setup)) compares it with the
# schematic LVS netlist — PDK diodes normalised and the sky130_fd_sc_* SPICE
# libraries of undefined std cells read first into circuit 2 (al_tool.py
# lvs-prep, the IP-pool qualification's handling) — reports/lvs_netgen.rpt;
# outputs/lvs.rpt: result + match (al_pv(signoff,lvs_pass)). Gated in signoff1.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AL_PV"
set STAGE_NAME "lvs"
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

flow_proc load_design {
    set ::al_cell [al_top]
    set ::lvs_gds [oss_input gds]
    set ::lvs_ref [oss_input netlist_lvs]
    file mkdir "$::WORK_DIR/ext"
}

# Magic extraction (LVS mode) of the layout
flow_proc extract {
    al_magic lvs_extract [list \
        "cd $::WORK_DIR/ext" \
        "gds read $::lvs_gds" \
        "load $::al_cell" \
        "select top cell" \
        "extract do local" \
        "extract all" \
        "ext2spice lvs" \
        "ext2spice -o [oss_stage_out extracted.spice]"]
    if {![file exists [oss_stage_out extracted.spice]]} { error "Magic extraction wrote no netlist (see $::REPORTS_DIR/lvs_extract.log)" }
}

# Netgen: extracted layout (circuit 1) vs the schematic (circuit 2)
flow_proc compare {
    set _x [oss_get_opt al_pv oss,lvs,extra_netlists]
    set _list "$::WORK_DIR/lvs_circuit2.txt"
    al_py "$::REPORTS_DIR/lvs_prep.log" lvs-prep --ref $::lvs_ref \
        {*}[expr {[llength $_x] ? [list --extra {*}$_x] : {}}] \
        --pdk [al_pdk] --work "$::WORK_DIR/lvs" -o $_list
    set _fh [open $_list]; set _c2 [split [string trim [read $_fh]] \n]; close $_fh
    set ::lvs_rpt "$::REPORTS_DIR/lvs_netgen.rpt"
    set _cmds [list "set c1 \[readnet spice [oss_stage_out extracted.spice]\]" \
                    "set c2 \[readnet spice [lindex $_c2 0]\]"]
    foreach _f [lrange $_c2 1 end] { lappend _cmds "readnet spice $_f \$c2" }
    lappend _cmds "lvs \"\$c1 $::al_cell\" \"\$c2 $::al_cell\" [oss_get tech netgen,setup] $::lvs_rpt" "quit"
    oss_write_file "$::WORK_DIR/lvs_netgen.tcl" "[join $_cmds \n]\n"
    oss_exec_tool netgen "$::WORK_DIR/lvs_netgen.tcl" "$::REPORTS_DIR/lvs_netgen.log"
}

# Result: Netgen's final result vs al_pv(signoff,lvs_pass) -> outputs/lvs.rpt
flow_proc report {
    global design_name
    al_py "$::REPORTS_DIR/lvs_result.log" lvs-result --rpt $::lvs_rpt --pass [oss_get al_pv signoff,lvs_pass] \
        --design $design_name --ext [oss_stage_out extracted.spice] --ref $::lvs_ref -o [oss_stage_out lvs.rpt]
    set _fh [open [oss_stage_out lvs.rpt]]; set _t [read $_fh]; close $_fh
    regexp -line {^result (.*)$} $_t -> _res
    handle_info "Netgen LVS: $_res"
}

oss_exec_all
exit
