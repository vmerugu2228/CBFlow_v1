#!/usr/bin/env tclsh
# CBFlow AL_ABSTRACT INPUTS Subnode Handler — abstract (SCAFFOLD)
# Subnodes: gds netlist_lvs model

if {$argc < 1} { puts "ERROR: Missing subnode argument"; exit 1 }
set subnode_name [lindex $argv 0]
if {$argc > 1} {
    set run_dir [lindex $argv 1]
} elseif {[info exists ::env(CBFLOW_RUN_DIR)] && $::env(CBFLOW_RUN_DIR) ne ""} {
    set run_dir $::env(CBFLOW_RUN_DIR)
} else {
    puts stderr "ERROR: run_dir not provided as argv and CBFLOW_RUN_DIR not set in env"
    exit 1
}
set node_name [expr {$argc > 2 ? [lindex $argv 2] : ""}]

if {[file exists "$run_dir/.run.cbflow.tcl"]} {
    source "$run_dir/.run.cbflow.tcl"
} else {
    puts "ERROR: .run.cbflow.tcl not found"; exit 1
}
source "$::env(SCRIPTS_ROOT)/utilities/$::env(UTILITIES_VERSION)/error_utils.tcl"
source "$::env(SCRIPTS_ROOT)/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set flow_config "$::env(CONFIG_ROOT)/flow/$::env(FLOW_CONFIG_VERSION)/flow_config.tcl"
if {[file exists $flow_config]} { source $flow_config }
set node_config "$::env(CONFIG_ROOT)/flow/$::env(FLOW_CONFIG_VERSION)/node_configs/AL_ABSTRACT_config.tcl"
if {[file exists $node_config]} { source $node_config }
if {[file exists "$run_dir/setup/user_config.tcl"]} { source "$run_dir/setup/user_config.tcl" }

set ::flow_type "AL_ABSTRACT"
set stage_name  "inputs"
if {$node_name eq ""} { set node_name $stage_name }

set _ts [expr {[catch {clock format [clock seconds] -format {%Y-%m-%d %H:%M:%S}} _t] ? "epoch [clock seconds]" : $_t}]
proc _gen_input_subnode {flow node_name sub} {
    upvar 1 _ts _ts
    global run_dir
    set wd "$run_dir/work/$flow/$node_name/$sub"
    file mkdir $wd
    set fh [open "$wd/${sub}_info.tcl" "w"]
    puts $fh "set ${sub}_info(timestamp) \"$_ts\""
    puts $fh "set ${sub}_info(status) \"loaded\""
    close $fh
    puts "INFO: AL_ABSTRACT $sub input prepared (abstract scaffold)"
}

set valid_subnodes {gds netlist_lvs model}
if {[lsearch -exact $valid_subnodes $subnode_name] == -1} {
    puts "ERROR: Invalid subnode '$subnode_name' for AL_ABSTRACT inputs"
    exit 1
}
_gen_input_subnode "AL_ABSTRACT" $node_name $subnode_name
