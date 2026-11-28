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

# Libraries: technology LEF, cell LEFs (the track's, then the memory macros'),
# child block LEFs; one timing corner per MMMC view of the node — the lib
# set's liberty, the memory macros' libs and each child block's timing model
flow_proc read_libraries {
    global blocks
    set_thread_count [oss_get pnr oss,threads]
    read_lef [oss_ms "[oss_track],lef_tech"]
    foreach _l [oss_cell_lefs] { read_lef $_l }
    foreach _b $blocks { read_lef [dict get [hier_block_views $_b] lef] }
    set _views [oss_node_views $::NODE_NAME]
    define_corners {*}$_views
    foreach _v $_views {
        set _ls [oss_view_attr $_v lib_set_ref]
        foreach _lib [oss_lib_set_files $_ls] { read_liberty -corner $_v $_lib }
        foreach _lib [oss_memory_libs $_ls] { read_liberty -corner $_v $_lib }
        foreach _b $blocks {
            read_liberty -corner $_v [hier_block_lib [hier_block_views $_b] $_b $_ls]
        }
    }
}

# Load: FP-released floorplan DEF (+ the SYNTH scandef with DFT on)
flow_proc load_design {
    global design_name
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
    # OCV derate on cell and net delays — not stored in the database: every
    # session that times the design sets it after read_sdc; no default
    foreach _k {early late} {
        if {![info exists ::mmmc_config(timing_derate_$_k)]} {
            error "mmmc_config(timing_derate_$_k) is not set — project mmmc_config.tcl"
        }
    }
    set_timing_derate -early $::mmmc_config(timing_derate_early)
    set_timing_derate -late  $::mmmc_config(timing_derate_late)
    handle_info "OCV derate early $::mmmc_config(timing_derate_early) late $::mmmc_config(timing_derate_late)"
    # Path groups pnr(oss,path_groups): R2R / I2R / R2O / I2O (NAME {from to},
    # from / to: all_registers | all_inputs | all_outputs)
    foreach {_g _ft} [oss_get pnr oss,path_groups] {
        lassign $_ft _from _to
        group_path -name $_g -from [$_from] -to [$_to]
    }
    # Design-rule limits: pnr(oss,drv,max_fanout) from overrides, when set,
    # becomes a design max-fanout constraint (unset = SDC / library limits only)
    if {[info exists ::pnr(oss,drv,max_fanout)] && $::pnr(oss,drv,max_fanout) ne ""} {
        set_max_fanout $::pnr(oss,drv,max_fanout) [current_design]
        handle_info "max fanout $::pnr(oss,drv,max_fanout) (pnr(oss,drv,max_fanout))"
    }
}

# Design constraints: don't-use cells, don't-touch objects, routing layers for signals / clocks (pnr(oss,route,*_layers);
# power / ground = the FP PDN, never routed here), global-route capacity per
# layer, wire RC for estimates
flow_proc design_constraints {
    set_dont_use [oss_pnr_dont_use]
    # Don't-touch: pnr(oss,dont_touch,instances|nets) name patterns ({} = none;
    # the key must exist) — a pattern that matches nothing is an error
    foreach {_k _get} {instances get_cells nets get_nets} {
        if {![info exists ::pnr(oss,dont_touch,$_k)]} { error "pnr(oss,dont_touch,$_k) is not set — required by the opensource flow ({} = none)" }
        foreach _p $::pnr(oss,dont_touch,$_k) {
            set _o [$_get -quiet $_p]
            if {[llength $_o] == 0} { error "pnr(oss,dont_touch,$_k): '$_p' matches nothing" }
            set_dont_touch $_o
            handle_info "dont_touch $_k $_p ([llength $_o])"
        }
    }
    set_routing_layers -signal [oss_layer_range signal] -clock [oss_layer_range clock]
    foreach {_l _a} [oss_get pnr oss,route,layer_adjustments] { set_global_routing_layer_adjustment $_l $_a }
    # Wire RC for estimates: the metal stack's representative layers
    set_wire_rc -signal -layer [oss_ms wire_rc_signal_layer]
    set_wire_rc -clock  -layer [oss_ms wire_rc_clock_layer]
}

# Power intent: the staged UPF parsed (oss_upf), its OpenROAD-supported
# subset forwarded to read_upf
flow_proc power_intent {
    global design_name oss_upf
    set _upf [lindex [glob -nocomplain "$::UPF_DIR/${design_name}.upf" "$::UPF_DIR/*.upf"] 0]
    if {$_upf eq ""} { error "no UPF staged in $::UPF_DIR (synth_pnr(input,upf_file))" }
    oss_upf_parse $_upf
    if {![info exists oss_upf(top_domain)]} { error "UPF $_upf: no create_power_domain -include_scope" }
    set _sub "$::WORK_DIR/${design_name}.openroad.upf"
    set _fh [open $_sub w]
    puts $_fh "# OpenROAD read_upf subset of $_upf (generated by oss_apply_upf)"
    set oss_upf(dropped_opts) {}
    foreach _c $oss_upf(forward) { puts $_fh [oss_upf_fit $_c] }
    close $_fh
    read_upf -file $_sub
}

# Supply connections: every connect_supply_net <net> -ports {<inst>/<pin>}
# (hard-macro supply pins) becomes a global connection — instance-specific
# rules FIRST: OpenROAD applies the first matching rule, so the generic
# std-cell rules must not shadow e.g. u_gcd/VPWR -> VPWR_GCD; standard cells
# (and memory macros) take the scope domain's primary supplies
flow_proc supply_connections {
    global oss_upf
    set _td $oss_upf(top_domain)
    set _vdd $oss_upf(power,$_td)
    set _vss $oss_upf(ground,$_td)
    set _grounds {}
    foreach _k [array names oss_upf ground,*] { lappend _grounds $oss_upf($_k) }
    foreach {_net _inst _pin} $oss_upf(conn) {
        set _kind [expr {[lsearch -exact $_grounds $_net] >= 0 ? "-ground" : "-power"}]
        add_global_connection -net $_net -inst_pattern "^[string map {[ \\[ ] \\]} $_inst]\$" -pin_pattern "^${_pin}\$" $_kind
    }
    foreach _p [oss_trk power_pins]  { add_global_connection -net $_vdd -pin_pattern "^${_p}\$" -power }
    foreach _p [oss_trk ground_pins] { add_global_connection -net $_vss -pin_pattern "^${_p}\$" -ground }
    if {[oss_has_memories]} {
        foreach _p [oss_get tech memory,power_pins]  { add_global_connection -net $_vdd -pin_pattern "^${_p}\$" -power }
        foreach _p [oss_get tech memory,ground_pins] { add_global_connection -net $_vss -pin_pattern "^${_p}\$" -ground }
    }
    global_connect
}

# Power intent report: reports/upf_subset.rpt (forwarded / dropped options /
# supply connections / intent OpenROAD does not implement)
flow_proc upf_report {
    global design_name oss_upf
    set _upf [lindex [glob -nocomplain "$::UPF_DIR/${design_name}.upf" "$::UPF_DIR/*.upf"] 0]
    set _td $oss_upf(top_domain)
    set _fh [open "$::REPORTS_DIR/upf_subset.rpt" w]
    puts $_fh "UPF: $_upf"
    puts $_fh "Scope domain: $_td  primary $oss_upf(power,$_td) / $oss_upf(ground,$_td)"
    puts $_fh "Domains: $oss_upf(domains)"
    puts $_fh "Supply nets: $oss_upf(nets)   supply ports: $oss_upf(ports)"
    puts $_fh "\nForwarded to OpenROAD read_upf ([llength $oss_upf(forward)]):"
    foreach _c $oss_upf(forward) { puts $_fh "  $_c" }
    puts $_fh "\nOptions this OpenROAD build does not accept (dropped):"
    foreach _d $oss_upf(dropped_opts) { puts $_fh "  $_d" }
    puts $_fh "\nSupply connections → add_global_connection:"
    foreach {_net _inst _pin} $oss_upf(conn) { puts $_fh "  $_inst/$_pin -> $_net" }
    puts $_fh "\nNot implemented by OpenROAD — documented intent only ([llength $oss_upf(skipped)]):"
    foreach _c $oss_upf(skipped) { puts $_fh "  $_c" }
    close $_fh
    handle_info "UPF applied: domains=$oss_upf(domains) forwarded=[llength $oss_upf(forward)] skipped=[llength $oss_upf(skipped)]"
}

# Power grid connectivity: every supply one connected network (feedthrough
# rails — no instance pin — skipped)
flow_proc power_check {
    global oss_upf
    if {![oss_pdn_enabled]} {
        handle_info "PDN off (project(pdn,enable)) — power grid check skipped"
    } else {
        set _bad {}
        foreach _n [lsort -unique [concat $oss_upf(nets) [oss_get project power,rail_nets]]] {
            set _net [[ord::get_db_block] findNet $_n]
            if {$_net eq "NULL"} continue
            if {[llength [$_net getITerms]] == 0} { continue }    ;# feedthrough rail
            if {[catch {check_power_grid -net $_n} _e]} { lappend _bad $_n }
        }
        if {[llength $_bad] > 0} {
            set _msg "power grid not connected for: $_bad (see the PSM warnings above)"
            if {[is_true [oss_get pnr oss,fail_on_violations]]} { error $_msg }
            handle_warning "$_msg — reported, flow continues"
        } else {
            handle_info "Power grid connectivity OK"
        }
    }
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
