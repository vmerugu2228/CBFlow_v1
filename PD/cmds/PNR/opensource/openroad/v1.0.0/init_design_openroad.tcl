#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow PNR — init_design (opensource / openroad)
# Load the FP-released floorplan (DEF: die, rows, tracks, placed hard macros,
# IO pins, well taps, power grid) + the SYNTH SDC, re-apply the power intent
# (UPF supplies / global connections). The floorplan itself is built by the
# FP flow (PD/cmds/FP/opensource/openroad/).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "PNR"
set STAGE_NAME "init_design"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"

set design_name [oss_get flow design_name]
set blocks      [hier_children $design_name]

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

# Load: LEF / liberty views, FP-released floorplan DEF, SDC, DRV limits
flow_proc load_design {
    global design_name blocks
    set_thread_count [oss_get pnr oss,threads]
    oss_read_lefs $blocks
    oss_read_corners $::NODE_NAME $blocks
    set _def "$::DEF_DIR/${design_name}.def"
    if {![file exists $_def]} { error "floorplan DEF not staged: $_def (pnr(input,def_file_release_tag) <phase>_FP_v<n>)" }
    handle_info "Floorplan: $_def"
    read_def $_def
    # DFT (project(dft,enable)): the scan chains SYNTH stitched — the SYNTH
    # release's scandef (handshake PNR,def_scan, staged with the def inputs)
    # is mandatory; read into the database, every later stage keeps them and
    # the exported DEF carries SCANCHAINS
    if {[is_true [oss_get project dft,enable]]} {
        set _sd "$::DEF_DIR/${design_name}.scandef"
        if {![file exists $_sd]} {
            error "DFT on (project(dft,enable)) but no scandef staged: $_sd — the SYNTH release of pnr(input,release_tag) must carry def/${design_name}.scandef (re-run SYNTH with DFT), or set project(dft,enable) false for a non-scan netlist"
        }
        read_def -incremental $_sd
        set _nc [llength [[[ord::get_db_block] getDft] getScanChains]]
        if {$_nc == 0} { error "scandef $_sd read but no scan chain in the database" }
        handle_info "Scan chains: $_nc from $_sd"
    }
}

# Constraints: SDC + OCV derate (project mmmc_config timing_derate_early / late)
flow_proc read_constraints {
    read_sdc [oss_sdc_file]
    oss_apply_derate
    oss_path_groups                  ;# pnr(oss,path_groups): R2R / I2R / R2O / I2O
    oss_drv_limits                   ;# pnr(oss,drv,max_fanout) from overrides
}

# Design constraints: don't-use cells, don't-touch objects, routing layers for signals / clocks (pnr(oss,route,*_layers);
# power / ground = the FP PDN, never routed here), global-route capacity per
# layer, wire RC for estimates
flow_proc design_constraints {
    set_dont_use [oss_pnr_dont_use]
    oss_dont_touch                       ;# pnr(oss,dont_touch,instances|nets)
    set_routing_layers -signal [oss_layer_range signal] -clock [oss_layer_range clock]
    foreach {_l _a} [oss_get pnr oss,route,layer_adjustments] { set_global_routing_layer_adjustment $_l $_a }
    oss_set_wire_rc
}

# Power intent (UPF supplies / global connections) + connectivity check
flow_proc power_intent {
    global design_name
    oss_apply_upf $design_name
    oss_check_power
}

# Netlist preparation: one tie cell per tie pin (pnr(oss,tie,separation)) and
# port buffers (pnr(oss,buffer_ports)) within pnr(oss,max_utilization)
flow_proc netlist_prep {
    foreach _p [lsort -unique [list [oss_trk tie_hi] [oss_trk tie_lo]]] {
        repair_tie_fanout -separation [oss_get pnr oss,tie,separation] $_p
    }
    set _bp [oss_get pnr oss,buffer_ports]
    if {$_bp ne "none"} {
        buffer_ports {*}[lmap _x $_bp {string cat - $_x}] -max_utilization [oss_get pnr oss,max_utilization]
    }
}

# Save the database — before report: the checklist's first timing update
# adds resizer properties (limit_sizing_*) to the block, which would land
# in init_design.odb if saved after it
flow_proc save_design {
    write_db [oss_stage_out init_design.odb]
}

# Reports: init_design checklist metrics
flow_proc report {
    oss_checklist_safe init_design
}

flow_exec_all
exit
