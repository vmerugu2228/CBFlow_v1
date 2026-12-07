#!/usr/bin/env tclsh
# CBflow AD_MODEL model_sim — cadence ams (SCAFFOLD)
# Owner team: fill in the ams commands (AMS Designer / Xcelium real-number model checks).

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE  "AD_MODEL"
set STAGE_NAME "model_sim"
set NODE_NAME  [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME

flow_proc emit_model_sim_script {
    global run_dir NODE_NAME FLOW_TYPE
    handle_info "Emitting ams model_sim stub..."
    set work "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run"
    file mkdir $work
    set fh [open "$work/model_sim_ams.ocn" w]
    puts $fh "; ams model_sim — SCAFFOLD (AMS Designer / Xcelium real-number model checks). Fill in real tool commands."
    close $fh
    handle_info "  Wrote: $work/model_sim_ams.ocn"
}

flow_proc model_sim_run { emit_model_sim_script }
flow_exec_all          ;# runs every registered flow_proc (model_sim_run ...) in order
