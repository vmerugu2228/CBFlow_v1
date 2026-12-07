#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AL_ABSTRACT — abstract (opensource / magic)
# LEF abstract: Magic reads the signed-off GDS and lists the top cell's ports
# (outputs/ports.txt); each port gets its direction / use (al_tool.py
# pin-classes: supplies from al_abstract(oss,power_pins|ground_pins), directions
# from the staged AD_MODEL model) -> outputs/pin_classes.txt; Magic sets them
# (port <p> class|use) and writes the abstract with `lef write -hide` (pins +
# one obstruction over the cell) -> outputs/abstract.lef.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AL_ABSTRACT"
set STAGE_NAME "abstract"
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
    set ::abs_gds [oss_input gds]
    set ::abs_model [al_input_opt model]
}

# Magic: the top cell's ports
flow_proc ports {
    set _out "$::WORK_DIR/outputs"
    file mkdir $_out
    al_magic abstract_ports [list "gds read $::abs_gds" "load $::al_cell" \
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

# Direction / use per port
flow_proc pin_classes {
    set _pw [oss_get_opt al_abstract oss,power_pins]
    set _gn [oss_get_opt al_abstract oss,ground_pins]
    al_py "$::REPORTS_DIR/pin_classes.log" pin-classes --ports [oss_stage_out ports.txt] --cell $::al_cell \
        {*}[expr {$::abs_model ne "" ? [list --model $::abs_model] : {}}] \
        {*}[expr {[llength $_pw] ? [list --power {*}$_pw] : {}}] \
        {*}[expr {[llength $_gn] ? [list --ground {*}$_gn] : {}}] \
        -o [oss_stage_out pin_classes.txt]
}

# Magic: port classes + LEF abstract
flow_proc abstract {
    set _cmds [list "gds read $::abs_gds" "load $::al_cell" "select top cell"]
    set _fh [open [oss_stage_out pin_classes.txt]]
    foreach _l [split [read $_fh] \n] {
        if {[llength $_l] != 3} continue
        lassign $_l _p _cls _use
        if {$_cls ne "default"} { lappend _cmds "port $_p class $_cls" }
        if {$_use ne "signal"}  { lappend _cmds "port $_p use $_use" }
    }
    close $_fh
    lappend _cmds "lef write [oss_stage_out abstract.lef] -hide"
    al_magic abstract_lef $_cmds
    if {![file exists [oss_stage_out abstract.lef]]} { error "Magic wrote no LEF (see $::REPORTS_DIR/abstract_lef.log)" }
    handle_info "LEF abstract of $::al_cell -> [oss_stage_out abstract.lef]"
}

oss_exec_all
exit
