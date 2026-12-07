#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AL_PEX — extract (opensource / magic)
# RC extraction: Magic reads the signed-off GDS, flattens the top
# (al_pex(oss,pex,flatten)), extracts (extract all) and — al_pex(oss,pex,mode)
# rc — adds the wire resistance network (ext2sim + extresist), then writes SPICE
# (ext2spice cthresh / rthresh al_pex(oss,pex,cthresh|rthresh), extresist on,
# top as .subckt) -> outputs/pex_raw.spice.
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AL_PEX"
set STAGE_NAME "extract"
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
    set ::pex_gds [oss_input gds]
    set ::pex_dir "$::WORK_DIR/pex"
    file mkdir $::pex_dir
}

flow_proc extract {
    set _c $::al_cell
    set _rc [expr {[oss_get al_pex oss,pex,mode] eq "rc"}]
    if {[oss_get al_pex oss,pex,mode] ni {rc c}} { error "al_pex(oss,pex,mode) '[oss_get al_pex oss,pex,mode]' — expected rc or c" }
    set _cmds [list "gds read $::pex_gds" "load $_c" "cd $::pex_dir"]
    # flattened copy renamed to the top: one netlist, parasitics across sub-cells
    if {[is_true [oss_get al_pex oss,pex,flatten]]} {
        lappend _cmds "flatten ${_c}__pexflat" "load ${_c}__pexflat" \
                      "cellname delete $_c" "cellname rename ${_c}__pexflat $_c"
    }
    lappend _cmds "select top cell" \
        "extract do resistance" "extract do capacitance" "extract do coupling" "extract do adjust" \
        "extract all"
    if {$_rc} {
        lappend _cmds "ext2sim labels on" "ext2sim" \
            "extresist tolerance [oss_get al_pex oss,pex,extresist_tolerance]" "extresist all"
    }
    lappend _cmds "ext2spice lvs" \
        "ext2spice cthresh [oss_get al_pex oss,pex,cthresh]" \
        "ext2spice rthresh [oss_get al_pex oss,pex,rthresh]" \
        "ext2spice extresist [expr {$_rc ? "on" : "off"}]" \
        "ext2spice subcircuit top on" \
        "ext2spice -o [oss_stage_out pex_raw.spice]"
    al_magic pex_extract $_cmds
    if {![file exists [oss_stage_out pex_raw.spice]]} { error "Magic wrote no extracted netlist (see $::REPORTS_DIR/pex_extract.log)" }
    handle_info "extracted $_c ([oss_get al_pex oss,pex,mode]) -> [oss_stage_out pex_raw.spice]"
}

oss_exec_all
exit
