#!/usr/bin/env tclsh
# CBflow AL_PEX release_data — cadence quantus (SCAFFOLD)
# Owner team: fill in the quantus-specific commands.

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE  "AL_PEX"
set STAGE_NAME "release_data"
set NODE_NAME  [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME

flow_proc emit_release_data_script {
    global run_dir NODE_NAME FLOW_TYPE
    handle_info "Emitting quantus release_data stub..."
    set work "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run"
    file mkdir $work
    set fh [open "$work/release_data_quantus.cmd" w]
    puts $fh "# quantus release_data — SCAFFOLD. Fill in real tool commands."
    close $fh
    handle_info "  Wrote: $work/release_data_quantus.cmd"
}

flow_exec_all
exit
