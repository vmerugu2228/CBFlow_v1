#!/usr/bin/env tclsh
# CBflow AL_ABSTRACT abstract — cadence abstract (SCAFFOLD)
# Owner team: fill in the abstract-specific commands.

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE  "AL_ABSTRACT"
set STAGE_NAME "abstract"
set NODE_NAME  [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME

flow_proc emit_abstract_script {
    global run_dir NODE_NAME FLOW_TYPE
    handle_info "Emitting abstract abstract stub..."
    set work "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run"
    file mkdir $work
    set fh [open "$work/abstract_abstract.cmd" w]
    puts $fh "# abstract abstract — SCAFFOLD. Fill in real tool commands."
    close $fh
    handle_info "  Wrote: $work/abstract_abstract.cmd"
}

flow_exec_all
exit
