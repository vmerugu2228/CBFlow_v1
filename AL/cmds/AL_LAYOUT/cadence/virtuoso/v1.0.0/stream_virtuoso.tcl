#!/usr/bin/env tclsh
# CBflow AL_LAYOUT stream — cadence virtuoso (SCAFFOLD)
# Owner team: fill in the virtuoso-specific commands.

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE  "AL_LAYOUT"
set STAGE_NAME "stream"
set NODE_NAME  [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME

flow_proc emit_stream_script {
    global run_dir NODE_NAME FLOW_TYPE
    handle_info "Emitting virtuoso stream stub..."
    set work "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run"
    file mkdir $work
    set fh [open "$work/stream_virtuoso.cmd" w]
    puts $fh "# virtuoso stream — SCAFFOLD. Fill in real tool commands."
    close $fh
    handle_info "  Wrote: $work/stream_virtuoso.cmd"
}

flow_exec_all
exit
