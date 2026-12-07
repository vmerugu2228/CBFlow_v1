#!/usr/bin/env tclsh
# CBflow AD_SCHEMATIC erc — cadence virtuoso (SCAFFOLD)
# Owner team: fill in the virtuoso commands (Virtuoso si / CDL netlisting).

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE  "AD_SCHEMATIC"
set STAGE_NAME "erc"
set NODE_NAME  [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME

flow_proc emit_erc_script {
    global run_dir NODE_NAME FLOW_TYPE
    handle_info "Emitting virtuoso erc stub..."
    set work "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run"
    file mkdir $work
    set fh [open "$work/erc_virtuoso.ocn" w]
    puts $fh "; virtuoso erc — SCAFFOLD (Virtuoso si / CDL netlisting). Fill in real tool commands."
    close $fh
    handle_info "  Wrote: $work/erc_virtuoso.ocn"
}

flow_proc erc_run { emit_erc_script }
flow_exec_all          ;# runs every registered flow_proc (erc_run ...) in order
