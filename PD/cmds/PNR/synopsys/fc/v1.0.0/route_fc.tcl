#!/usr/bin/env tclsh
# CBFlow shared (PNR + SYNTH_PNR) — synopsys/fc — route (route_auto) - Synopsys Fusion Compiler
# FC-RM: route_auto.tcl -- Automatic signal routing, redundant vias, shields,
#         StarRC in-design extraction, virtual metal fill
# Aligned with FC-RM Y-2026.03

# ── Bootstrap ────────────────────────────────────────────────────────────────
set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

if {![info exists ::flow_type] || $::flow_type eq ""} { set ::flow_type $::env(CBFLOW_FLOW_TYPE) }
set FLOW_TYPE $::flow_type
set STAGE_NAME "route"
set NODE_NAME "route1"

# ── Config (full cascade: project → tech → flow → node → mmmc → tool → user) ─
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"

# ── Directories ──────────────────────────────────────────────────────────────
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME

# Active flow config array — pnr() or synth_pnr() depending on the run.
# Use $cfg(...) / [info exists cfg(...)] throughout the file body.
upvar #0 [string tolower $::flow_type] cfg

# ==============================================================================
# flow_proc: load_design
# FC-RM: open_lib, copy_block from clock_opt_opto, link_block, hier abstracts
# ==============================================================================
flow_proc load_design {
    handle_info "Loading design for route_auto..."
    global cfg flow

    set design_name [expr {$cfg(common,design_name) ne "" ? $cfg(common,design_name) : $flow(design_name)}]
    set lib_name [expr {$cfg(common,design_lib_name) ne "" ? $cfg(common,design_lib_name) : "${design_name}.nlib"}]

    open_lib $lib_name
    set _from_block [cbflow_resolve_head_block "clock_opt_opto" {cts_opt cts place init_design}]
    handle_info "load_design: copying from ${design_name}/${_from_block} (head-block manifest)"
    copy_block -from ${design_name}/${_from_block} -to ${design_name}/route_auto
    current_block ${design_name}/route_auto
    link_block

    # FC-RM: Hierarchical — swap abstracts
    set _run_type $flow(run_type)
    if {$_run_type eq "hier"} {
        if {[info exists cfg(common,block_abstract_for_route)] && $cfg(common,block_abstract_for_route) ne ""} {
            change_abstract -references [get_blocks -hierarchical] \
                -label [lindex $cfg(common,block_abstract_for_route) 0] \
                -view [lindex $cfg(common,block_abstract_for_route) 1]
            report_abstracts
        }
    }

    handle_info "Design loaded: ${design_name}/route_auto"
# ==============================================================================
# flow_proc: set_active_scenarios
# FC-RM: set_scenario_status for route
# ==============================================================================
}
flow_proc set_active_scenarios {
    handle_info "Setting active scenarios for route_auto..."
    global cfg

    # Priority: user override > mmmc_config get_node_scenarios("route")
    if {[info exists cfg(common,route_auto,active_scenarios)] && $cfg(common,route_auto,active_scenarios) ne ""} {
        set_scenario_status -active false [get_scenarios -filter active]
        set_scenario_status -active true $cfg(common,route_auto,active_scenarios)
        handle_info "Active scenarios (user override): $cfg(common,route_auto,active_scenarios)"
    } elseif {[info commands get_node_scenarios] ne ""} {
        set node_scenarios [get_node_scenarios "route" "all"]
        if {[llength $node_scenarios] > 0} {
            set_scenario_status -active false [get_scenarios -filter active]
            set_scenario_status -active true $node_scenarios
            handle_info "Active scenarios (mmmc_config/route): $node_scenarios"
        }
    }

    # FC-RM: Adjustment file
    if {[info exists cfg(common,mcmm_adjustment_file)] && $cfg(common,mcmm_adjustment_file) ne "" && [file exists $cfg(common,mcmm_adjustment_file)]} {
        source $cfg(common,mcmm_adjustment_file)
    }

    handle_info "Active scenarios configured"
# ==============================================================================
# flow_proc: set_qor_strategy
# FC-RM: set_qor_strategy -stage route, instance prefix
# ==============================================================================
}
flow_proc set_qor_strategy {
    handle_info "Setting QoR strategy for route..."
    global cfg

    if {[info exists cfg(common,compile,qor_version)] && $cfg(common,compile,qor_version) ne ""} {
        set_app_options -name flow.set_qor_strategy.version -value $cfg(common,compile,qor_version)
    }

    set cmd "set_qor_strategy -stage route"
    set metric "timing"
    set mode "balanced"
    if {[info exists cfg(common,compile,qor_metric)] && $cfg(common,compile,qor_metric) ne ""} { set metric $cfg(common,compile,qor_metric) }
    if {[info exists cfg(common,compile,qor_mode)] && $cfg(common,compile,qor_mode) ne ""}   { set mode $cfg(common,compile,qor_mode) }
    lappend cmd -metric $metric -mode $mode

    if {[info exists cfg(common,compile,reduced_effort)] && $cfg(common,compile,reduced_effort) ne "" && $cfg(common,compile,reduced_effort)} {
        lappend cmd -reduced_effort
    }

    handle_info "Running: $cmd"
    redirect -file $::REPORTS_DIR/set_qor_strategy { eval $cmd -report_only }
    eval $cmd

    # FC-RM: Instance prefix
    set_app_options -name opt.common.user_instance_name_prefix -value route_auto_

    handle_info "QoR strategy set: metric=$metric, mode=$mode"
# ==============================================================================
# flow_proc: configure_route
# FC-RM: lib_cell_purpose, sidefile, non-persistent, multi-Vt,
#         pre-route reports, sub-block timing disable
# ==============================================================================
}
flow_proc configure_route {
    handle_info "Configuring route settings..."
    global flow cfg tech
    # VT flavor selection: project(vt_flavors) allowed; cells of excluded VT
    # patterns tech(vt_pattern,<vt>) get set_lib_cell_purpose -exclude
    # optimization (existing dont_use / dont_touch kept)
    if {[info exists ::project(vt_flavors)] && [info exists ::tech(vt_variants_available)]} {
        set _vt_use $::project(vt_flavors)
        set _vt_excluded 0
        foreach _vt $::tech(vt_variants_available) {
            if {[lsearch -exact $_vt_use $_vt] < 0 && [info exists ::tech(vt_pattern,$_vt)]} {
                set _vt_pattern $::tech(vt_pattern,$_vt)
                set _vt_cells [get_lib_cells $_vt_pattern -quiet]
                if {$_vt_cells ne "" && [sizeof_collection $_vt_cells] > 0} {
                    set_lib_cell_purpose -exclude optimization $_vt_cells
                    set _vt_count [sizeof_collection $_vt_cells]
                    puts "INFO: VT dont_use: $_vt ($_vt_pattern) — $_vt_count cells excluded"
                    incr _vt_excluded $_vt_count
                }
            }
        }
        if {$_vt_excluded > 0} {
            puts "INFO: VT selection: using {$_vt_use}, excluded $_vt_excluded cells/patterns"
        }
    }

    # FC-RM: Lib cell purpose
    if {[info exists cfg(common,lib_cell_purpose_file)] && $cfg(common,lib_cell_purpose_file) ne "" && [file exists $cfg(common,lib_cell_purpose_file)]} {
        source $cfg(common,lib_cell_purpose_file)
    } elseif {[info exists tech(lib_cell_purpose_file)] && [file exists $tech(lib_cell_purpose_file)]} {
        source $tech(lib_cell_purpose_file)
    }

    # FC-RM: Route sidefile
    if {[info exists cfg(route,route_sidefile)] && $cfg(route,route_sidefile) ne "" && [file exists $cfg(route,route_sidefile)]} {
        source $cfg(route,route_sidefile)
    }

    # FC-RM: Non-persistent settings
    if {[info exists cfg(common,non_persistent_script)] && $cfg(common,non_persistent_script) ne "" && [file exists $cfg(common,non_persistent_script)]} {
        source $cfg(common,non_persistent_script)
    }

    # FC-RM: Multi-Vt constraint
    if {[info exists cfg(common,multi_vt_constraint_file)] && $cfg(common,multi_vt_constraint_file) ne "" && [file exists $cfg(common,multi_vt_constraint_file)]} {
        source $cfg(common,multi_vt_constraint_file)
    }

    # FC-RM: User pre-route script
    if {[info exists cfg(route,route_pre_script)] && $cfg(route,route_pre_script) ne "" && [file exists $cfg(route,route_pre_script)]} {
        source $cfg(route,route_pre_script)
    }

    # FC-RM: Routing layer constraints
    if {[info exists cfg(common,route_max_layer)] && $cfg(common,route_max_layer) ne ""} {
        set_ignored_layers -max_routing_layer $cfg(common,route_max_layer)
        handle_info "Max routing layer: $cfg(common,route_max_layer)"
    }
    if {[info exists cfg(common,route_min_layer)] && $cfg(common,route_min_layer) ne ""} {
        set_ignored_layers -min_routing_layer $cfg(common,route_min_layer)
        handle_info "Min routing layer: $cfg(common,route_min_layer)"
    }

    # FC-RM: Process antenna rules before routing
    if {[info exists tech($project(metal_stack),antenna_rule_file)] && [file exists $tech($project(metal_stack),antenna_rule_file)]} {
        handle_info "Processing antenna rules: $tech($project(metal_stack),antenna_rule_file)"
        source $tech($project(metal_stack),antenna_rule_file)
        process_antenna_rules
    }

    # FC-RM: Pre-route reports
    redirect -file $::REPORTS_DIR/report_app_options.start { report_app_options -non_default * }
    redirect -file $::REPORTS_DIR/report_lib_cell_purpose {
        report_lib_cell -objects [get_lib_cells] -column {full_name:20 valid_purposes}
    }

    # FC-RM: check_design -checks pre_route_stage
    handle_info "Running pre-route design checks"
    redirect -file $::REPORTS_DIR/check_design.pre_route { check_design -checks pre_route_stage }

    # FC-RM: Disable sub-block timing for hierarchical
    set _run_type $flow(run_type)
    if {$_run_type eq "hier"} {
        set_timing_paths_disabled_blocks -all_sub_blocks
    }

    handle_info "Route configuration completed"
# ==============================================================================
# flow_proc: run_route_auto
# FC-RM: route_auto
# ==============================================================================
}
flow_proc run_route_auto {
    handle_info "Running route_auto..."
    global cfg flow

    set design_name [expr {$cfg(common,design_name) ne "" ? $cfg(common,design_name) : $flow(design_name)}]

    # FC-RM: set_svf
    set_svf $::OUTPUTS_DIR/${design_name}_route_auto.svf

    # FC-RM: route_auto
    handle_info "Running route_auto command"
    route_auto

    # FC-RM: Initial post-route optimization (route_opt initial_opto)
    handle_info "Running route_opt -from initial_opto -to initial_opto"
    route_opt -from initial_opto -to initial_opto

    save_block -as ${design_name}/route_auto
    handle_info "route_auto completed"
# ==============================================================================
# flow_proc: post_route_auto
# FC-RM: Redundant via insertion, shield extraction options,
#         user post-script, connect_pg_net, check_routes
# ==============================================================================
}
flow_proc post_route_auto {
    handle_info "Running post-route tasks..."
    global flow cfg tech

    # FC-RM: Redundant via insertion
    if {[info exists cfg(route,route_auto,enable_redundant_via)] && $cfg(route,route_auto,enable_redundant_via) ne "" && $cfg(route,route_auto,enable_redundant_via)} {
        handle_info "Adding redundant vias"
        add_redundant_vias
    }

    # FC-RM: Shield extraction options (if shields were created during CTS)
    if {[info exists cfg(cts,cts,enable_shields)] && $cfg(cts,cts,enable_shields) ne "" && $cfg(cts,cts,enable_shields)} {
        set_extraction_options -virtual_shield_extraction false
    }

    # FC-RM: User post-route script
    if {[info exists cfg(route,route_post_script)] && $cfg(route,route_post_script) ne "" && [file exists $cfg(route,route_post_script)]} {
        source $cfg(route,route_post_script)
    }

    # FC-RM: connect_pg_net
    if {[info exists cfg(common,connect_pg_net_script)] && $cfg(common,connect_pg_net_script) ne "" && [file exists $cfg(common,connect_pg_net_script)]} {
        source $cfg(common,connect_pg_net_script)
    } else {
        connect_pg_net
    }

    # FC-RM: check_routes
    redirect -file $::REPORTS_DIR/check_routes { check_routes }

    handle_info "Post-route tasks completed"
# ==============================================================================
# flow_proc: setup_starrc_extraction
# FC-RM: set_starrc_in_design for in-design parasitic extraction
# ==============================================================================
}
flow_proc setup_starrc_extraction {
    handle_info "Setting up StarRC in-design extraction..."
    global flow cfg

    # FC-RM: StarRC config file for in-design extraction
    if {[info exists cfg(common,route_opt,starrc_config)] && $cfg(common,route_opt,starrc_config) ne ""} {
        if {[file exists $cfg(common,route_opt,starrc_config)]} {
            set config_file [file normalize $cfg(common,route_opt,starrc_config)]
            set cmd "set_starrc_in_design -config $config_file"
            if {[info exists cfg(common,route_opt,starrc_options)] && $cfg(common,route_opt,starrc_options) ne ""} {
                append cmd " $cfg(common,route_opt,starrc_options)"
            }
            handle_info "Running: $cmd"
            eval $cmd
            save_block
        } else {
            handle_warning "StarRC config not found: $cfg(common,route_opt,starrc_config)"
        }
    }

    handle_info "StarRC extraction setup completed"
# ==============================================================================
# flow_proc: setup_virtual_metal_fill
# FC-RM: set_extraction_options -virtual_metalfill_parameter_file
# ==============================================================================
}
flow_proc setup_virtual_metal_fill {
    handle_info "Setting up virtual metal fill..."
    global flow cfg

    # FC-RM: VMF parameter file
    if {[info exists cfg(common,route_opt,vmf_parameter_file)] && $cfg(common,route_opt,vmf_parameter_file) ne ""} {
        if {[file exists $cfg(common,route_opt,vmf_parameter_file)]} {
            set vmf_file [file normalize $cfg(common,route_opt,vmf_parameter_file)]
            set cmd "set_extraction_options -virtual_metalfill_parameter_file $vmf_file"
            # FC-RM: Advanced VMF mode
            if {[info exists cfg(common,route_opt,enable_advanced_vmf)] && $cfg(common,route_opt,enable_advanced_vmf) ne "" && $cfg(common,route_opt,enable_advanced_vmf)} {
                set_app_options -name extract.fusion_starrc_vmf -value advanced
            }
            handle_info "Running: $cmd"
            eval $cmd
        } else {
            handle_warning "VMF parameter file not found: $cfg(common,route_opt,vmf_parameter_file)"
        }
    }

    handle_info "Virtual metal fill setup completed"
# ==============================================================================
# flow_proc: create_abstracts
# FC-RM: create_abstract, create_frame for hierarchical
# ==============================================================================
}
flow_proc create_abstracts {
    handle_info "Creating abstracts..."
    global flow cfg

    set _run_type $flow(run_type)

    if {$_run_type eq "hier"} {
        set hier_level "bottom"
        if {[info exists cfg(common,physical_hierarchy_level)] && $cfg(common,physical_hierarchy_level) ne ""} { set hier_level $cfg(common,physical_hierarchy_level) }
        if {$hier_level ne "top"} {
            handle_info "Creating abstract and frame (level=$hier_level)"
            create_abstract -read_only
            create_frame -block_all true
        }
    }

    handle_info "Abstracts completed"
# ==============================================================================
# flow_proc: save_design
# FC-RM: save_block, set_svf -off
# ==============================================================================
}
flow_proc save_design {
    handle_info "Saving route_auto design..."
    global cfg flow

    set design_name [expr {$cfg(common,design_name) ne "" ? $cfg(common,design_name) : $flow(design_name)}]

    save_block
    if {[info exists cfg(common,output,block_labeling)] && $cfg(common,output,block_labeling) ne "" && $cfg(common,output,block_labeling)} {
        save_block -as ${design_name}/route_auto
        handle_info "Block saved: ${design_name}/route_auto"
    }
    cbflow_record_block_state $::STAGE_NAME "route_auto" $::NODE_NAME

    set_svf -off
    handle_info "Route design saved"
# ==============================================================================
# flow_proc: generate_reports
# FC-RM: Timing settings for routed designs (AWP, CCS receiver, SI),
#         report_qor, report_timing, write_qor_data, run_end
# ==============================================================================
}
flow_proc generate_reports {
    handle_info "Generating route reports..."
    global cfg

    set max_paths [expr {$cfg(common,analysis,max_paths) ne "" ? $cfg(common,analysis,max_paths) : 100}]

    # FC-RM: Recommended timing settings for routed designs
    set_app_options -name time.delay_calc_waveform_analysis_mode -value full_design
    set_app_options -name time.enable_ccs_rcv_cap -value true

    # FC-RM: Timing
    redirect -file $::REPORTS_DIR/report_timing.max.rpt {
        report_timing -max_paths $max_paths -delay_type max -nosplit
    }
    redirect -file $::REPORTS_DIR/report_timing.min.rpt {
        report_timing -max_paths $max_paths -delay_type min -nosplit
    }

    # FC-RM: QoR
    redirect -file $::REPORTS_DIR/report_qor.rpt { report_qor -nosplit }
    redirect -file $::REPORTS_DIR/report_qor_summary.rpt { report_qor -summary -nosplit }

    # FC-RM: Design
    redirect -file $::REPORTS_DIR/report_design.rpt { report_design -summary }
    redirect -file $::REPORTS_DIR/report_utilization.rpt { report_utilization }

    # FC-RM: Routing-specific reports
    redirect -file $::REPORTS_DIR/report_routing.rpt { report_routing_rules -verbose }
    redirect -file $::REPORTS_DIR/report_congestion.rpt { report_congestion }

    # FC-RM: Power
    redirect -file $::REPORTS_DIR/report_power.rpt { report_power }

    # FC-RM: Clock QoR post-route
    redirect -file $::REPORTS_DIR/report_clock_qor.rpt { report_clock_qor }

    # FC-RM: Threshold voltage group
    redirect -file $::REPORTS_DIR/report_threshold_voltage_group.rpt { report_threshold_voltage_group }

    # FC-RM: App options
    redirect -file $::REPORTS_DIR/report_app_options.end.rpt { report_app_options -non_default * }

    # FC-RM: write_qor_data
    catch {
        write_qor_data -report_list "performance host_machine report_app_options" \
            -label route_auto -output $run_dir/qor_data
    }

    # FC-RM: run_end
    # run_end removed (not a valid FC command)
    redirect -file $::REPORTS_DIR/report_msg_summary.rpt { report_msg -summary }

    handle_info "Route reports generated in: $::REPORTS_DIR"
# ==============================================================================
# ==============================================================================
}
flow_exec_all

# Exit tool after stage completion
exit
