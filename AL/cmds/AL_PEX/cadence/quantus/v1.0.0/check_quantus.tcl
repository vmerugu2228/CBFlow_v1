#!/usr/bin/env tclsh
# CBflow AL_PEX check — cadence quantus (SCAFFOLD)
# Owner team: fill in the quantus-specific commands.

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE  "AL_PEX"
set STAGE_NAME "check"
set NODE_NAME  [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME

flow_proc emit_check_script {
    global run_dir NODE_NAME FLOW_TYPE
    handle_info "Emitting quantus check stub..."
    set work "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run"
    file mkdir $work
    set fh [open "$work/check_quantus.cmd" w]
    puts $fh "# quantus check — SCAFFOLD. Fill in real tool commands."
    close $fh
    handle_info "  Wrote: $work/check_quantus.cmd"
}

flow_exec_all
exit
