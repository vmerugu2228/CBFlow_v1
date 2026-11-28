#!/usr/bin/env tclsh
# PNR cts_opt - Cadence Innovus

# -- Bootstrap -----------------------------------------------------------------
set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "PNR"
set STAGE_NAME "cts_opt"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME


# ==============================================================================
# flow_proc: load_design
# Description: Restore design from cts stage
# ==============================================================================
flow_proc load_design {
    global run_dir flow

    # Upstream checkpoint from the node graph (pnr(dependencies,*)): walk the
    # chain most-recent first; the nearest stage that recorded a block wins,
    # else the direct upstream node's <type>.enc.dat.
    set _up [cbflow_upstream_node]
    set _chain {}
    for {set _n $_up} {$_n ne "" && $_n ni $_chain && [cbflow_node_type $_n] ne "inputs"} {set _n [lindex [cbflow_node_deps $_n] 0]} {
        lappend _chain $_n
    }
    set _stages {}
    foreach _n $_chain { lappend _stages [cbflow_node_type $_n] }
    set _db [cbflow_resolve_head_block "[cbflow_node_dir $_up]/outputs/[cbflow_node_type $_up].enc.dat" $_stages]
    if {![file exists $_db]} {
        handle_warning "cts database not found: $_db"
        return
    }
    handle_info "Restoring design: $_db"
    restoreDesign $_db $flow(design_name)
    handle_info "Design restored: $flow(design_name)"
}



flow_proc enable_mmmc {
    # Enable MMMC scenarios for cts_opt stage
    global analysis_views mmmc
    
    handle_info "Enabling MMMC scenarios for cts_opt stage"
    
    # Load MMMC configuration
    if {![load_mmmc_config]} {
        handle_info "MMMC not configured, skipping scenario setup"
        return
    }
    
    # Get effective scenarios (user override or hardcoded defaults)
    set setup_scenarios [get_effective_scenarios "cts_opt" "setup"]
    set hold_scenarios [get_effective_scenarios "cts_opt" "hold"]
    
    if {![llength $setup_scenarios] && ![llength $hold_scenarios]} {
        handle_info "No MMMC scenarios configured for cts_opt, using default single-corner mode"
        return
    }
    
    # Combine setup and hold scenarios
    set all_scenarios [get_node_all_scenarios "cts_opt"]
    
    handle_info "cts_opt MMMC scenarios:"
    handle_info "  Setup scenarios ([llength $setup_scenarios]): [join $setup_scenarios { }]"
    handle_info "  Hold scenarios ([llength $hold_scenarios]): [join $hold_scenarios { }]"
    handle_info "  Total unique scenarios: [llength $all_scenarios]"
    
    # Tool-specific MMMC scenario setup would go here
    handle_info "MMMC scenarios configured for cts_opt stage"
}

flow_proc optimize_clock_tree {
    handle_info "Running clock tree optimization..."
    
    # VT flavor selection: project(vt_flavors) allowed; excluded VT patterns
    # tech(vt_pattern,<vt>) get setDontUse (existing dont_use / dont_touch kept)
    if {[info exists ::project(vt_flavors)] && [info exists ::tech(vt_variants_available)]} {
        set _vt_use $::project(vt_flavors)
        set _vt_excluded 0
        foreach _vt $::tech(vt_variants_available) {
            if {[lsearch -exact $_vt_use $_vt] < 0 && [info exists ::tech(vt_pattern,$_vt)]} {
                set _vt_pattern $::tech(vt_pattern,$_vt)
                catch { setDontUse $_vt_pattern true }
                puts "INFO: VT dont_use (Innovus): $_vt ($_vt_pattern)"
                incr _vt_excluded
            }
        }
        if {$_vt_excluded > 0} {
            puts "INFO: VT selection: using {$_vt_use}, excluded $_vt_excluded cells/patterns"
        }
    }
    # Advanced CTS optimization
    global pnr
    set optimization_effort [cbflow_require pnr cts_opt,effort]
    set fix_hold_violations [cbflow_require pnr cts_opt,fix_hold]
    
    handle_info "CTS optimization parameters:"
    handle_info "  Optimization effort: $optimization_effort"
    handle_info "  Fix hold violations: $fix_hold_violations"
    
    # Tool-specific optimization
    optDesign -postCTS -effort $optimization_effort
    if {$fix_hold_violations} {
        optDesign -postCTS -hold
    }
    
    handle_info "Clock tree optimization completed"
}

flow_proc balance_clock_tree {
    handle_info "Balancing clock tree..."
    
    # Clock tree balancing
    global pnr
    set balance_effort [cbflow_require pnr cts_opt,balance_effort]
    
    handle_info "Clock tree balancing effort: $balance_effort"
    
    # Tool-specific balancing
    # ccopt_design -cts -effort $balance_effort
    
    handle_info "Clock tree balancing completed"
}

flow_proc refine_clock_tree {
    handle_info "Refining clock tree..."
    
    # Clock tree refinement
    global pnr
    set refine_iterations [cbflow_require pnr cts_opt,refine_iterations]
    
    handle_info "Clock tree refinement iterations: $refine_iterations"
    
    for {set i 1} {$i <= $refine_iterations} {incr i} {
        handle_info "Refinement iteration $i of $refine_iterations"
        optDesign -postCTS -prefix iter${i}
    }
    
    handle_info "Clock tree refinement completed"
}

flow_proc analyze_clock_optimization {
    handle_info "Analyzing clock tree optimization..."

    # Generate optimization reports
    file mkdir "$::REPORTS_DIR"

    # Standard CTS optimization analysis
    catch { report_ccopt_skew_groups > "$::REPORTS_DIR/report_ccopt_skew_groups.rpt" }
    catch { report_ccopt_clock_trees > "$::REPORTS_DIR/report_ccopt_clock_trees.rpt" }
    catch { report_clock_timing > "$::REPORTS_DIR/report_clock_timing.rpt" }

    # MMMC-aware timing analysis
    if {[is_mmmc_stage "cts_opt"]} {
        handle_info "Running MMMC timing analysis for CTS optimization..."
        set scenarios [get_mmmc_scenarios "cts_opt"]

        # Generate MMMC timing reports
        foreach scenario $scenarios {
            catch { report_timing -delay_type max -scenarios $scenario > "$::REPORTS_DIR/report_timing.setup.${scenario}.rpt" }
            catch { report_timing -delay_type min -scenarios $scenario > "$::REPORTS_DIR/report_timing.hold.${scenario}.rpt" }
        }

        # Generate MMMC summary reports
        catch { report_timing -scenarios $scenarios > "$::REPORTS_DIR/report_timing.mmmc_cts_opt.rpt" }
        catch { report_constraint -scenarios $scenarios > "$::REPORTS_DIR/report_constraint.mmmc_cts_opt.rpt" }

        handle_info "MMMC analysis completed for scenarios: $scenarios"
    } else {
        # Standard single-corner analysis
        catch { report_timing -delay_type max > "$::REPORTS_DIR/report_timing.setup.rpt" }
        catch { report_timing -delay_type min > "$::REPORTS_DIR/report_timing.hold.rpt" }
    }

    handle_info "Clock tree optimization analysis completed"
}

flow_proc cts_opt_complete {
    handle_info "CTS optimization stage complete"

    # Save checkpoint
    set _outputs "$::WORK_DIR/outputs"
    file mkdir $_outputs
    saveDesign "$_outputs/${::STAGE_NAME}.enc"
    cbflow_record_block_state $::STAGE_NAME "$_outputs/${::STAGE_NAME}.enc.dat" $::NODE_NAME

    # Final CTS optimization verification
    catch { verifyConnectivity -report "$::REPORTS_DIR/verify_connectivity.rpt" }
    catch { timeDesign -postCTS -outDir "$::REPORTS_DIR" -prefix postCTS_opt }

    log_stage_status "cts_opt" "COMPLETE" "Clock tree optimization completed successfully"
}


# Exit tool after stage completion

flow_exec_all
exit
