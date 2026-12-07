#!/usr/bin/env tclsh
# CBflow AL_PV drc_full — cadence pegasus (SCAFFOLD)
# Owner team: fill in the pegasus-specific commands.

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE  "AL_PV"
set STAGE_NAME "drc_full"
set NODE_NAME  [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME

flow_proc emit_drc_full_script {
    global run_dir NODE_NAME FLOW_TYPE
    handle_info "Emitting pegasus drc_full stub..."
    set work "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run"
    file mkdir $work
    set fh [open "$work/drc_full_pegasus.cmd" w]
    puts $fh "# pegasus drc_full — SCAFFOLD. Fill in real tool commands."
    close $fh
    handle_info "  Wrote: $work/drc_full_pegasus.cmd"
}

flow_exec_all
exit
