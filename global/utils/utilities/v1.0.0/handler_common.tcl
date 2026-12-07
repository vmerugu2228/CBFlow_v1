#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow — Shared Handler Utilities
# Common procedures used by ALL subnode handlers to eliminate duplication.
# Source this at the top of every handler instead of copy-pasting 200 lines.
# ═══════════════════════════════════════════════════════════════════════════════

# Directory of this file, captured at source time ([info script] inside a
# proc returns the CALLER's script, not this one).
set ::_cbflow_handler_common_dir [file dirname [file normalize [info script]]]

# Source utils.tcl so is_true/is_false/handle_error/handle_info/atomic_write
# are available in the top-level namespace. Pre-fix: handler_common used
# `is_true` but did NOT source utils.tcl, and most subnode handlers only
# sourced handler_common + launch_utils (not utils.tcl). First invocation
# of handler_is_test_mode on any PNR/STA/PV/etc. real handler crashed
# with `invalid command name "is_true"`. Guard with `info commands` so
# a caller that already sourced utils.tcl isn't double-sourced.
#
# Capture the catch error var so a broken utils.tcl (merge conflict,
# bad perms, syntax error after a hand-edit) surfaces the real cause
# on stderr instead of silently falling through to a misleading
# `invalid command name "is_true"` 50 lines deeper.
if {[info commands ::is_true] eq ""} {
    set _cb_utils_src ""
    if {[info exists ::env(FLOW_DIR)] && [info exists ::env(UTILITIES_VERSION)]} {
        set _cb_utils_src "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"
    } elseif {[info exists ::env(SCRIPTS_ROOT)] && [info exists ::env(UTILITIES_VERSION)]} {
        set _cb_utils_src "$::env(SCRIPTS_ROOT)/utilities/$::env(UTILITIES_VERSION)/utils.tcl"
    }
    if {$_cb_utils_src ne ""} {
        if {[catch { source $_cb_utils_src } _cb_src_err]} {
            puts stderr "ERROR: handler_common.tcl could not source $_cb_utils_src: $_cb_src_err"
            puts stderr "       Downstream calls to is_true / handle_* would crash. Fix utils.tcl or"
            puts stderr "       re-check FLOW_DIR + UTILITIES_VERSION in your run env."
            # Fail fast so the actionable message is the LAST thing in
            # the log. Pre-fix the handler fell through and crashed 50
            # lines deeper with a misleading `invalid command name
            # "is_true"`, burying the real root cause.
            exit 1
        }
    } else {
        # Neither FLOW_DIR+UTILITIES_VERSION nor SCRIPTS_ROOT+UTILITIES_VERSION
        # is set. Falling through would hit the same misleading
        # `invalid command name "is_true"` crash the diagnostic above
        # prevents — so emit the real cause here too.
        puts stderr "ERROR: handler_common.tcl: neither FLOW_DIR+UTILITIES_VERSION nor"
        puts stderr "       SCRIPTS_ROOT+UTILITIES_VERSION is set in env — cannot locate utils.tcl."
        puts stderr "       Export CBFLOW_ROOT and source bin/_cbflow_paths.sh, or launch via bin/cbflow."
        exit 1
    }
    unset -nocomplain _cb_utils_src _cb_src_err
}

# ── Parse handler arguments ──────────────────────────────────────────────────
# Returns: subnode_name, run_dir, node_name
# Usage: lassign [handler_parse_args $argv $argc] subnode_name run_dir node_name
proc handler_parse_args {argv argc} {
    if {$argc < 1} {
        puts "ERROR: Missing subnode argument"
        puts "Usage: tclsh <handler>.tcl <subnode_name> \[run_dir\] \[node_name\]"
        exit 1
    }
    set subnode_name [lindex $argv 0]
    set run_dir [expr {$argc > 1 ? [lindex $argv 1] : [pwd]}]
    set node_name [expr {$argc > 2 ? [lindex $argv 2] : ""}]
    return [list $subnode_name $run_dir $node_name]
}

# ── Load standard configs for a handler ──────────────────────────────────────
# Sources: .run.cbflow.tcl, error_utils, flow_config, node_config, user_config, tool_launch_config
# Command version of this stage (cmds/<FLOW>/<vendor>/<tool>/<version>/): the
# tool's env override (<TOOL>_VERSION, e.g. OPENROAD_VERSION) > CBFLOW_TOOL_VERSION >
# <arr>(tool,version) of the run's config (the node overlay's, or the flow release's
# pin that workspace create appends to the run's user_config) > the version
# directory this handler runs from (the engine chose it from the same config).
proc handler_tool_version {{tool_env ""}} {
    if {$tool_env ne "" && [info exists ::env($tool_env)] && $::env($tool_env) ne ""} { return $::env($tool_env) }
    if {[info exists ::env(CBFLOW_TOOL_VERSION)] && $::env(CBFLOW_TOOL_VERSION) ne ""} { return $::env(CBFLOW_TOOL_VERSION) }
    if {[info exists ::flow_type]} {
        set _arr [string tolower $::flow_type]
        if {[info exists ::${_arr}(tool,version)] && [set ::${_arr}(tool,version)] ne ""} {
            return [set ::${_arr}(tool,version)]
        }
    }
    return [file tail [file dirname [file normalize [info script]]]]
}

proc handler_load_configs {run_dir flow_type} {
    # Source everything at global scope (uplevel #0) so variables are accessible
    # Why: TCL 'source' inside a proc creates local variables. Config files
    # set global arrays (flow, synth, pnr, etc.) that must be in global scope.

    # Run environment (mandatory)
    if {[file exists "$run_dir/.run.cbflow.tcl"]} {
        uplevel #0 [list source "$run_dir/.run.cbflow.tcl"]
    } else {
        puts "ERROR: Cannot find .run.cbflow.tcl in $run_dir"
        exit 1
    }

    # Error utilities
    if {[info exists ::env(SCRIPTS_ROOT)] && [info exists ::env(UTILITIES_VERSION)]} {
        set _eu "$::env(SCRIPTS_ROOT)/utilities/$::env(UTILITIES_VERSION)/error_utils.tcl"
        if {[file exists $_eu]} { uplevel #0 [list source $_eu] }
    }

    # Flow config
    if {[info exists ::env(CONFIG_ROOT)] && [info exists ::env(FLOW_CONFIG_VERSION)]} {
        set _fc "$::env(CONFIG_ROOT)/flow/$::env(FLOW_CONFIG_VERSION)/flow_config.tcl"
        if {[file exists $_fc]} { uplevel #0 [list source $_fc] }

        # Node config — discipline-aware resolution.
        # PD configs live under $CONFIG_ROOT = PD/config.
        # DFT/DV configs live under their own discipline tree:
        #   $CBFLOW_DFT_DIR/config/flow/<ver>/node_configs/<FLOW>_config.tcl
        #   $CBFLOW_DV_DIR/config/flow/<ver>/node_configs/<FLOW>_config.tcl
        # Pre-fix: the handler always looked under CONFIG_ROOT (PD) and
        # silently fell through when the DFT/DV file wasn't there — every
        # DFT/DV run was missing its node_config variables (stages, deps,
        # mandatory_outputs, etc.), surfacing later as 'empty-stages'
        # bugs. Try discipline-specific root first, then PD-root fallback
        # for cross-discipline flows that may still live under PD.
        set _fcv $::env(FLOW_CONFIG_VERSION)
        set _node_cfg_candidates [list]
        if {[info exists ::env(CBFLOW_DFT_DIR)] && $::env(CBFLOW_DFT_DIR) ne ""} {
            lappend _node_cfg_candidates \
                "$::env(CBFLOW_DFT_DIR)/config/flow/$_fcv/node_configs/${flow_type}_config.tcl"
        }
        if {[info exists ::env(CBFLOW_DV_DIR)] && $::env(CBFLOW_DV_DIR) ne ""} {
            lappend _node_cfg_candidates \
                "$::env(CBFLOW_DV_DIR)/config/flow/$_fcv/node_configs/${flow_type}_config.tcl"
        }
        foreach _de {CBFLOW_RTL_DIR CBFLOW_AD_DIR CBFLOW_AL_DIR} {
            if {[info exists ::env($_de)] && $::env($_de) ne ""} {
                lappend _node_cfg_candidates \
                    "$::env($_de)/config/flow/$_fcv/node_configs/${flow_type}_config.tcl"
            }
        }
        lappend _node_cfg_candidates \
            "$::env(CONFIG_ROOT)/flow/$_fcv/node_configs/${flow_type}_config.tcl"
        foreach _nc $_node_cfg_candidates {
            if {[file exists $_nc]} {
                uplevel #0 [list source $_nc]
                break
            }
        }
    }

    # Project config (global identity + PD overlay). handler_resolve_inputs
    # needs project(release,path) / project(release,phase) to expand
    # per-input release_tag markers. Pre-Phase-3 this was picked up
    # indirectly via the consolidated config generated by handler_setup, but
    # the inputs subnodes run BEFORE that consolidated file exists, so we
    # source the project configs directly here.
    set _proj [expr {[info exists ::env(CBFLOW_PROJECT_NAME)] ? $::env(CBFLOW_PROJECT_NAME) : \
                    [expr {[info exists ::env(PROJECT_NAME)] ? $::env(PROJECT_NAME) : ""}]}]
    set _pver [expr {[info exists ::env(PROJECT_CONFIG_VERSION)] ? $::env(PROJECT_CONFIG_VERSION) : "v1.0.0"}]
    if {$_proj ne ""} {
        # Global identity — project(technology|top_module|power,*|design_hierarchy|...)
        # Projects name these <proj>_config.tcl / <proj>_pd_config.tcl; the
        # generic project_config.tcl / project_pd_config.tcl names are accepted too.
        if {[info exists ::env(CBFLOW_GLOBAL_DIR)] && $::env(CBFLOW_GLOBAL_DIR) ne ""} {
            foreach _gp [list "$::env(CBFLOW_GLOBAL_DIR)/config/project/$_proj/$_pver/${_proj}_config.tcl" \
                              "$::env(CBFLOW_GLOBAL_DIR)/config/project/$_proj/$_pver/project_config.tcl"] {
                if {[file exists $_gp]} { uplevel #0 [list source $_gp]; break }
            }
        }
        # Discipline overlays — the same walk as generate_setup.tcl (1b):
        # every <proj>_<disc>_config.tcl on disk (DFT, DV, RTL, AD, AL, PD). The PD overlay
        # carries project(release,*|workarea_path|metal_stack|lib_root|...),
        # which a DFT / DV handler needs as much as a PD one ($CONFIG_ROOT is
        # the owning discipline's config tree, so it cannot be the only place
        # looked at).
        foreach {_disc_env _disc_short} {CBFLOW_DFT_DIR dft CBFLOW_DV_DIR dv CBFLOW_RTL_DIR rtl CBFLOW_AD_DIR ad CBFLOW_AL_DIR al CBFLOW_CORE_DIR pd} {
            if {![info exists ::env($_disc_env)] || ![file isdirectory $::env($_disc_env)]} { continue }
            foreach _pp [list "$::env($_disc_env)/config/project/$_proj/$_pver/${_proj}_${_disc_short}_config.tcl" \
                              "$::env($_disc_env)/config/project/$_proj/$_pver/project_${_disc_short}_config.tcl"] {
                if {[file exists $_pp]} { uplevel #0 [list source $_pp]; break }
            }
        }
        # Tech config (after the project: it reads project(lib_root)) — the
        # launch wrapper needs tech(pdk_root|pdk) for containerised tools.
        if {[info exists ::project(technology)] && [info exists ::env(CBFLOW_GLOBAL_DIR)]} {
            set _tver [expr {[info exists ::env(TECH_CONFIG_VERSION)] ? $::env(TECH_CONFIG_VERSION) : "v1.0.0"}]
            set _tc "$::env(CBFLOW_GLOBAL_DIR)/config/tech/$::project(technology)/$_tver/tech_config.tcl"
            if {[file exists $_tc]} { uplevel #0 [list source $_tc] }
        }
    }

    # User config (overrides all)
    if {[file exists "$run_dir/setup/user_config.tcl"]} {
        uplevel #0 [list source "$run_dir/setup/user_config.tcl"]
    }
    # A tool chosen in user_config gets its own overlay (the node config
    # loaded the default tool's) — see tool_overlay.tcl.
    if {[info exists _nc] && [file exists $_nc]} {
        uplevel #0 [list source [file join $::_cbflow_handler_common_dir tool_overlay.tcl]]
        cbflow_reload_tool_overlay $flow_type [file dirname $_nc] "$run_dir/setup/user_config.tcl"
    }

    # Tool launch config (module load, tool shell, bsub, xterm)
    if {[info exists ::env(CONFIG_ROOT)] && [info exists ::env(FLOW_CONFIG_VERSION)]} {
        set _lc "$::env(CONFIG_ROOT)/flow/$::env(FLOW_CONFIG_VERSION)/tool_launch_config.tcl"
        if {[file exists $_lc]} { uplevel #0 [list source $_lc] }
    }
}

# ── Classify tool exit — fatal vs. violation ─────────────────────────────────
# Many EDA tools (Calibre, Formality, Conformal, Tempus) return non-zero
# when they find real design violations (DRC, LVS mismatch, non-equivalence),
# which is DIFFERENT from a tool crash (license expired, bad runset, OOM).
# Pre-fix every PV / LEC / CLP handler demoted non-zero to a plain warning,
# so an expired license looked identical to real DRC violations — tape-out
# gates signed off on silent tool crashes. This helper grep-classifies the
# log tail: if any fatal marker is present, return "FATAL" (caller should
# handle_error + exit); otherwise return "VIOLATION" (caller may continue
# but must surface the exit code downstream for the gate to catch).
proc classify_tool_exit_log {log_path} {
    if {![file exists $log_path]} { return "FATAL" }
    if {[catch {
        set _fh [open $log_path r]
        set _content [read $_fh]
        close $_fh
    }]} { return "FATAL" }
    # Fatal markers — tool stack problem, NOT a design violation.
    foreach _marker {
        "LICENSE" "License server" "cannot checkout"
        "FATAL" "Fatal error" "fatal:"
        "cannot open" "No such file" "Permission denied"
        "Segmentation fault" "core dumped" "Aborted"
        "Internal error" "INTERNAL ERROR"
        "Out of memory" "memory exhausted"
    } {
        if {[string first $_marker $_content] >= 0} { return "FATAL" }
    }
    return "VIOLATION"
}

# ── Detect test mode ─────────────────────────────────────────────────────────
proc handler_is_test_mode {} {
    if {[info exists ::flow(test_mode)] && [is_true $::flow(test_mode)]} {
        return true
    }
    return false
}

# ── Setup subnode: create directories + generate config ──────────────────────
proc handler_setup {run_dir flow_type node_name} {
    file mkdir "$run_dir/work/$flow_type/$node_name/run"
    file mkdir "$run_dir/work/$flow_type/$node_name/setup"

    # Generate config.tcl + setup.tcl via config cascade.
    #
    # Prior behavior wrapped this in a bare `catch { ... }` that discarded
    # the generator's exit code AND stderr. If generate_setup.tcl crashed
    # (missing lib_tag_root, bad project config, etc.) the handler would
    # continue as if setup succeeded — downstream subnodes then ran against
    # the half-written or missing config.tcl, producing the "run completes
    # in seconds with empty log" symptom.
    #
    # Fix: capture both the exit status AND stderr; log them loudly; return
    # a non-zero code so the caller can propagate failure. In production
    # (test_mode=false) a config generation failure MUST abort the stage;
    # in test_mode the stub pipeline is permissive enough to continue, but
    # the error is still printed so it's not invisible.
    # GENERATION_VERSION must be set by the launcher; a bare shell / cron /
    # container without the env propagated will have it unset. Pre-fix we
    # silently returned 0, reporting setup success without ever running
    # the generator — the exact silent-pass symptom we're trying to kill.
    if {![info exists ::env(GENERATION_VERSION)] || $::env(GENERATION_VERSION) eq ""} {
        set _tm "false"
        if {[info exists ::flow(test_mode)]} { set _tm $::flow(test_mode) }
        puts stderr "ERROR: GENERATION_VERSION env var not set — cannot invoke generate_setup.tcl"
        puts stderr "       The launcher should set this; a bare shell / cron / container may not."
        puts stderr "       Export CBFLOW_ROOT and source bin/_cbflow_paths.sh, or launch via bin/cbflow."
        if {[is_true $_tm]} {
            puts stderr "       test_mode=true — continuing (stubs will be used)."
            return 0
        }
        return 1
    }
    set _gen "$::env(FLOW_DIR)/global/utils/generation/$::env(GENERATION_VERSION)/generate_setup.tcl"
    if {![file exists $_gen]} {
        puts stderr "ERROR: generate_setup.tcl not found at $_gen"
        return 1
    }
    if {1} {
        set _gen_out ""
        set _rc [catch {
            set _gen_out [exec tclsh $_gen $flow_type $node_name \
                              ${node_name}_default $run_dir 2>@1]
        } _err]
        # Always echo generator output so it lands in the subnode log.
        if {$_gen_out ne ""} {
            puts $_gen_out
        }
        if {$_rc != 0} {
            puts stderr "ERROR: generate_setup.tcl failed for ${flow_type}/${node_name}"
            if {$_err ne ""} { puts stderr "       $_err" }
            # Verify the critical output landed. If config.tcl is missing,
            # every downstream subnode will fail cryptically — fail now
            # with the actual root cause visible. Honor test_mode: stub
            # pipelines must stay permissive so e2e doesn't crack on an
            # orthogonal setup gripe.
            set _cfg "$run_dir/work/$flow_type/$node_name/run/config.tcl"
            set _tm "false"
            if {[info exists ::flow(test_mode)]} { set _tm $::flow(test_mode) }
            if {![file exists $_cfg]} {
                puts stderr "       config.tcl was NOT written: $_cfg"
                puts stderr "       Downstream subnodes would run against a missing config."
                if {[is_true $_tm]} {
                    puts stderr "       test_mode=true — continuing (stubs will be used)."
                    return 0
                }
                puts stderr "       Aborting ${flow_type}/${node_name} setup."
                return 1
            }
            # Generator exited non-zero but DID write config.tcl — still
            # a failure in production, acceptable in test_mode.
            if {[is_true $_tm]} { return 0 }
            return 1
        }
        # Even on exit 0, defend against a silent write failure
        # (generator early-return, swallowed exception, perms race after
        # mkdir). The downstream subnode would crash cryptically; fail
        # here with the real reason visible. Honor test_mode so e2e stubs
        # continue, matching the rc!=0 branch above.
        set _cfg "$run_dir/work/$flow_type/$node_name/run/config.tcl"
        if {![file exists $_cfg]} {
            set _tm "false"
            if {[info exists ::flow(test_mode)]} { set _tm $::flow(test_mode) }
            puts stderr "ERROR: generate_setup.tcl returned 0 but config.tcl is missing"
            puts stderr "       Path: $_cfg"
            if {[is_true $_tm]} {
                puts stderr "       test_mode=true — continuing (stubs will be used)."
                return 0
            }
            puts stderr "       Aborting ${flow_type}/${node_name} setup."
            return 1
        }
    }
    return 0
}

# ── Finish subnode: create timestamp file ─────────────────────────────────────
proc handler_finish {run_dir flow_type node_name stage_name} {
    set finish_file "$run_dir/work/$flow_type/$node_name/run/${stage_name}_finish.timestamp"
    file mkdir [file dirname $finish_file]
    set fh [open $finish_file "w"]
    puts $fh "Completed: [clock format [clock seconds]]"
    close $fh
    handler_publish_release $run_dir $flow_type $node_name
}

# Release node finished: publish its release to SmartGrid when the node's
# config asks for it — project(release,publish) true (set per node from the
# run GUI's release form into setup/override_config.<node>.tcl);
# project(release,publish_override) true replaces an existing entry.
proc handler_publish_release {run_dir flow_type node_name} {
    upvar #0 [string tolower $flow_type] _fa
    # node type: node config, or the runtime config for an added node
    set _rt "$run_dir/setup/runtime_flow_config.tcl"
    if {[file exists $_rt]} { uplevel #0 [list source $_rt] }
    set _type [expr {[info exists _fa(stages,$node_name,type)] ? $_fa(stages,$node_name,type)
                     : ([info exists _fa(node_types,$node_name)] ? $_fa(node_types,$node_name) : "")}]
    if {$_type ne "release_data"} return
    # The node's override (written by the release form) is merged into its
    # config.tcl at setup; finish reads it directly.
    set _ovr "$run_dir/setup/override_config.$node_name.tcl"
    if {[file exists $_ovr]} { uplevel #0 [list source $_ovr] }
    if {![info exists ::project(release,publish)] || ![is_true $::project(release,publish)]} return
    if {[handler_is_test_mode]} {
        puts "INFO: \[TEST MODE\] project(release,publish) set — not publishing stub outputs"
        return
    }
    # this node's release, to the milestone it released (its manifest)
    set _cmd [list "$::env(CBFLOW_ROOT)/bin/cbflow" run release --from-run $run_dir --node $node_name --publish]
    set _man "$run_dir/work/$flow_type/$node_name/outputs/release.manifest"
    if {[file exists $_man]} {
        set _fh [open $_man]; set _mt [read $_fh]; close $_fh
        if {[regexp -line {^milestone\s+(\S+)} $_mt -> _ms]} { lappend _cmd --tag $_ms }
    }
    if {[info exists ::project(release,publish_override)] && [is_true $::project(release,publish_override)]} {
        lappend _cmd --override
    }
    puts "INFO: publishing $node_name release to SmartGrid: [join [lrange $_cmd 1 end] { }]"
    set _cwd [pwd]
    cd [file dirname [file normalize $run_dir]]
    set _rc [catch {exec {*}$_cmd 2>@1} _out]
    cd $_cwd
    foreach _l [split $_out \n] {
        if {[regexp {Published:|Not published|ERROR|conflict} $_l]} { puts $_l }
    }
    if {$_rc} {
        puts "ERROR: SmartGrid publish failed for $node_name (project(release,publish) is true)"
        exit 1
    }
}

# ── Validate subnode: basic validation ────────────────────────────────────────
proc handler_validate {run_dir flow_type node_name stage_name test_mode} {
    if {$test_mode} {
        # Emit a SKIPPED marker so downstream (checklist, release-check,
        # dashboard, release manifest) can distinguish "verified" from
        # "test_mode stub never ran a check". Pre-fix this proc returned
        # with no record, so the caller logged "validation passed" and
        # every DAG stage looked clean on a test_mode run — enabling
        # BTO/MTO sign-off against stubs. Writing the marker file forces
        # downstream readers to treat the subnode as un-validated.
        puts "INFO: \[TEST MODE\] Validation SKIPPED — not verified"
        set _skip_marker "$run_dir/work/$flow_type/$node_name/run/${stage_name}_validate_SKIPPED"
        catch {
            file mkdir [file dirname $_skip_marker]
            set _fh [open $_skip_marker "w"]
            puts $_fh "status: SKIPPED"
            puts $_fh "reason: flow(test_mode)=true"
            puts $_fh "timestamp: [clock format [clock seconds]]"
            puts $_fh "stage: $stage_name"
            puts $_fh "note: Rerun with flow(test_mode)=false before sign-off."
            close $_fh
        }
        return
    }

    # Production mode — the node counts as finished only when every contract
    # holds; all results go to <node>_validate.json first, then a failure exits 1:
    #   1. <flow>(mandatory_outputs,<node|stage>) exist and are non-empty
    #   2. outputs/ (when the stage has one) holds at least one file
    #   3. the node's tool logs: a log that ran flow procedures ends with
    #      "All flow procedures completed", and holds no error line
    #      (flow(validate,error_patterns)) other than allowed codes
    #      (flow(validate,allow_errors) + <flow>(validate,allow_errors))
    #   4. every tool run of the node exited 0 (<log>.rusage, cbflow-oss)
    set flow_lower [string tolower $flow_type]
    set node_dir "$run_dir/work/$flow_type/$node_name"
    set outputs_dir "$node_dir/outputs"
    set checks {}
    set fails 0
    proc _hv_add {name ok detail} {
        upvar 1 checks checks fails fails
        lappend checks [list $name [expr {$ok ? "PASS" : "FAIL"}] $detail]
        if {!$ok} { incr fails }
    }
    # a waived finding: reported, does not fail the node
    proc _hv_waived {name detail} {
        upvar 1 checks checks
        lappend checks [list $name "WAIVED" $detail]
    }

    # ── Contract 1: mandatory outputs ────────────────────────────────────
    set _mand_key "mandatory_outputs,$node_name"
    set _is_declared [info exists ::${flow_lower}($_mand_key)]
    if {!$_is_declared && [info exists ::${flow_lower}(mandatory_outputs,$stage_name)]} {
        set _mand_key "mandatory_outputs,$stage_name"
        set _is_declared 1
    }
    # branch / add-node clones (floorplan2, probe3, ...): the base node's contract
    if {!$_is_declared && [info exists ::${flow_lower}(mandatory_outputs,${stage_name}1)]} {
        set _mand_key "mandatory_outputs,${stage_name}1"
        set _is_declared 1
    }
    set _is_inputs_stage [expr {$stage_name eq "inputs" || $stage_name eq "input"}]
    set _is_reporting_stage 0
    if {[info exists ::${flow_lower}(reporting_stages)]} {
        set _reporting_list [set ::${flow_lower}(reporting_stages)]
        if {[lsearch -exact $_reporting_list $stage_name] >= 0 || [lsearch -exact $_reporting_list $node_name] >= 0} {
            set _is_reporting_stage 1
        }
    }
    if {!$_is_declared && !$_is_inputs_stage && !$_is_reporting_stage} {
        puts "WARN: $stage_name validation — ${flow_lower}(mandatory_outputs,$node_name) not declared;"
        puts "      only outputs/ non-empty, the logs and the exit status are checked"
    }
    if {$_is_declared} {
        set missing_mand {}
        foreach _rel_path [set ::${flow_lower}($_mand_key)] {
            set _found ""
            foreach _c [list $_rel_path "$run_dir/$_rel_path" "$outputs_dir/$_rel_path" "$node_dir/$_rel_path"] {
                if {[file exists $_c] && [file size $_c] > 0} { set _found $_c; break }
            }
            if {$_found eq ""} { lappend missing_mand $_rel_path }
        }
        _hv_add mandatory_outputs [expr {[llength $missing_mand] == 0}] \
            [expr {[llength $missing_mand] ? "missing / empty: [join $missing_mand {, }] (${flow_lower}($_mand_key))" : "[llength [set ::${flow_lower}($_mand_key)]] declared, all present"}]
    }

    # ── Contract 2: outputs/ non-empty ───────────────────────────────────
    if {[file isdirectory $outputs_dir]} {
        set _n [llength [glob -nocomplain "$outputs_dir/*"]]
        _hv_add outputs_dir [expr {$_n > 0}] [expr {$_n ? "$_n file(s)" : "outputs/ is empty — the tool produced no artifacts"}]
    }

    # ── Contract 3: tool logs (node log + per-scenario subnode logs) ─────
    # flow(validate,*) live in the global registry, which a node's generated
    # config.tcl does not carry: read them from the registry when unset
    if {![info exists ::flow(validate,error_patterns)]} {
        if {![info exists ::env(FLOW_DIR)] || ![info exists ::env(FLOW_CONFIG_VERSION)]} {
            error "handler_validate: FLOW_DIR / FLOW_CONFIG_VERSION not set — cannot read flow(validate,*) from flow_registry.tcl"
        }
        set _reg "$::env(FLOW_DIR)/global/config/flow/$::env(FLOW_CONFIG_VERSION)/flow_registry.tcl"
        set _ri [interp create]
        $_ri eval {proc exit args {}}
        catch { $_ri eval [list source $_reg] }
        foreach _k {validate,error_patterns validate,allow_errors} {
            if {[$_ri eval [list info exists flow($_k)]]} { set ::flow($_k) [$_ri eval [list set flow($_k)]] }
        }
        interp delete $_ri
    }
    set _pats [expr {[info exists ::flow(validate,error_patterns)] ? $::flow(validate,error_patterns) : {}}]
    if {![llength $_pats]} { error "flow(validate,error_patterns) is not set (flow_registry.tcl)" }
    set _allow [expr {[info exists ::flow(validate,allow_errors)] ? $::flow(validate,allow_errors) : {}}]
    if {[info exists ::${flow_lower}(validate,allow_errors)]} { lappend _allow {*}[set ::${flow_lower}(validate,allow_errors)] }
    # Waivers: global/config/flow/<ver>/validate_waivers.tcl (flow(validate,waivers)),
    # read like the registry when the node's configs do not carry it
    if {![info exists ::flow(validate,waivers)] && [info exists ::env(FLOW_DIR)] && [info exists ::env(FLOW_CONFIG_VERSION)]} {
        set _wf "$::env(FLOW_DIR)/global/config/flow/$::env(FLOW_CONFIG_VERSION)/validate_waivers.tcl"
        if {[file exists $_wf]} {
            set _wi [interp create]
            $_wi eval {proc exit args {}}
            if {[catch { $_wi eval [list source $_wf] } _we]} { error "validate_waivers.tcl: $_we" }
            if {[$_wi eval {info exists flow(validate,waivers)}]} { set ::flow(validate,waivers) [$_wi eval {set flow(validate,waivers)}] }
            interp delete $_wi
        }
    }
    # this node's waivers: flow type and stage / node name match the entry's globs
    set _waivers {}
    foreach _w [expr {[info exists ::flow(validate,waivers)] ? $::flow(validate,waivers) : {}}] {
        if {[catch {dict size $_w}] || (![dict exists $_w code] && ![dict exists $_w pattern])} {
            error "flow(validate,waivers): entry needs code or pattern: $_w"
        }
        set _fok 0; set _sok 0
        foreach _g [expr {[dict exists $_w flows] ? [dict get $_w flows] : "*"}] { if {[string match $_g $flow_type]} { set _fok 1 } }
        foreach _g [expr {[dict exists $_w stages] ? [dict get $_w stages] : "*"}] {
            if {[string match $_g $stage_name] || [string match $_g $node_name]} { set _sok 1 }
        }
        if {$_fok && $_sok} { lappend _waivers $_w }
    }
    set _logs {}
    foreach _l [concat [glob -nocomplain "$node_dir/run/*.log"] [glob -nocomplain "$node_dir/*/run/*.log"]] {
        # the engine's own wrapper logs (setup / run / validate / finish) are not tool logs
        if {[regexp {_(setup|run|validate|finish)\.log$} $_l]} continue
        lappend _logs $_l
    }
    foreach _l $_logs {
        set _fh [open $_l r]; set _txt [read $_fh]; close $_fh
        set _short [file tail $_l]
        if {[string first "Executing flow procedure" $_txt] >= 0} {
            _hv_add "completed:$_short" [expr {[string first "All flow procedures completed" $_txt] >= 0}] \
                [expr {[string first "All flow procedures completed" $_txt] >= 0 ? "all flow procedures completed" :
                       "flow procedures started but did not complete — the tool stopped part-way"}]
        }
        # every error line is reported: failing ones, and waived ones with the waiver's reason
        set _errs {}
        set _waived {}
        foreach _line [split $_txt "\n"] {
            foreach _p $_pats {
                if {[regexp -- $_p $_line]} {
                    set _code ""
                    regexp {\[ERROR ([A-Z]+-[0-9]+)\]} $_line -> _code
                    set _t [string range [string trim $_line] 0 159]
                    if {$_code ne "" && [lsearch -exact $_allow $_code] >= 0} {
                        dict lappend _waived $_t "allowed (validate,allow_errors)"
                        break
                    }
                    set _hit ""
                    foreach _w $_waivers {
                        if {([dict exists $_w code] && $_code eq [dict get $_w code]) ||
                            ([dict exists $_w pattern] && [regexp -- [dict get $_w pattern] $_line])} {
                            set _hit "waiver [expr {[dict exists $_w code] ? [dict get $_w code] : [dict get $_w pattern]}] ([expr {[dict exists $_w owner] ? [dict get $_w owner] : {?}}] [expr {[dict exists $_w added] ? [dict get $_w added] : {}}]): [expr {[dict exists $_w reason] ? [dict get $_w reason] : {}}]"
                            break
                        }
                    }
                    if {$_hit ne ""} { dict lappend _waived $_t $_hit } else { lappend _errs $_t }
                    break
                }
            }
        }
        # unique lines with their counts
        set _ec [dict create]
        foreach _e $_errs { dict incr _ec $_e }
        set _ed {}
        dict for {_e _n} $_ec { lappend _ed [expr {$_n > 1 ? "$_e (x$_n)" : $_e}] }
        _hv_add "errors:$_short" [expr {[llength $_errs] == 0}] \
            [expr {[llength $_errs] ? "[llength $_errs] error line(s): [join $_ed { | }]" : "no error lines"}]
        if {[dict size $_waived]} {
            set _wd {}
            dict for {_e _why} $_waived { lappend _wd "$_e (x[llength $_why]) — [lindex $_why 0]" }
            _hv_waived "waived:$_short" "[join $_wd { | }]"
        }
    }

    # ── Contract 4: every tool run exited 0 (cbflow-oss <log>.rusage) ────
    foreach _r [concat [glob -nocomplain "$node_dir/run/*.rusage"] [glob -nocomplain "$node_dir/*/run/*.rusage"]] {
        set _fh [open $_r r]; set _rt [read $_fh]; close $_fh
        set _ex 0
        regexp {Exit status:\s*([0-9]+)} $_rt -> _ex
        _hv_add "exit:[file tail $_r]" [expr {$_ex == 0}] "tool exit status $_ex"
    }

    # ── report, then the verdict ─────────────────────────────────────────
    set _rep "$node_dir/run/${node_name}_validate.json"
    catch {
        set _items {}
        foreach _c $checks {
            lassign $_c _n _s _d
            lappend _items [format {{"check": "%s", "status": "%s", "detail": "%s"}} \
                [string map {\\ \\\\ \" \\\"} $_n] $_s [string map {\\ \\\\ \" \\\" "\n" " " "\t" " "} $_d]]
        }
        set _fh [open $_rep w]
        puts $_fh [format {{"node": "%s", "flow": "%s", "verdict": "%s", "checked_at": "%s", "checks": [%s]}} \
            $node_name $flow_type [expr {$fails ? "FAIL" : ([llength [lsearch -all -index 1 $checks WAIVED]] ? "PASS_WAIVED" : "PASS")}] [clock format [clock seconds] -format {%Y-%m-%dT%H:%M:%S}] \
            [join $_items ", "]]
        close $_fh
    }
    foreach _c $checks {
        lassign $_c _n _s _d
        puts [format "  %-6s %-34s %s" $_s $_n $_d]
    }
    if {$fails} {
        puts "ERROR: $stage_name validation FAILED — $fails check(s); report $_rep"
        puts "       first error + context: global/utils/commands/log_triage.py --run $run_dir --node $node_name"
        exit 1
    }
    puts "INFO: $stage_name validation passed — [llength $checks] check(s) ($_rep)"
}

# ── Timestamp helper (used by inputs handlers for *_info.tcl stamps) ─────────
proc handler_ts {} {
    if {[catch {clock format [clock seconds] -format {%Y-%m-%d %H:%M:%S}} _ts]} {
        return "epoch [clock seconds]"
    }
    return $_ts
}

# ── Standard 4-subnode dispatch (setup / run / validate / finish) ────────────
# Collapses the identical switch block that ~117 subnode handlers open-code.
# Each handler now supplies only its stage_name, resolved cmd_file, tool_name,
# and (optionally) a tool_suffix that triggers a local symlink at
#   $run_dir/work/$flow_type/$node_name/run/${node_name}.${tool_suffix}.tcl
# during `setup` — used by PNR-style handlers so `run` reads a canonical local
# path even when the source cmd file lives in $FLOW_DIR/cmds/.
# For handlers with no symlink pattern, pass an empty tool_suffix.
proc handler_dispatch {subnode_name run_dir flow_type node_name stage_name
                      cmd_file test_mode tool_name {tool_suffix ""}} {
    switch $subnode_name {
        "setup" {
            puts "INFO: $stage_name setup..."
            # handler_setup returns 1 on config-generation failure (and
            # honors test_mode internally). Also catch any THROWN Tcl
            # error (file mkdir fail, perms race) so the downstream
            # symlink + 'setup completed' message don't paper over a
            # broken config.tcl, and the error path is visible as a
            # clean message instead of a raw backtrace.
            if {[catch {handler_setup $run_dir $flow_type $node_name} _setup_rc]} {
                puts stderr "ERROR: $stage_name setup threw: $_setup_rc"
                exit 1
            }
            if {$_setup_rc != 0} {
                puts stderr "ERROR: $stage_name setup FAILED — aborting dispatch"
                exit $_setup_rc
            }
            if {$tool_suffix ne "" && [file exists $cmd_file]} {
                set _local "$run_dir/work/$flow_type/$node_name/run/${node_name}.${tool_suffix}.tcl"
                catch {file delete $_local}
                if {[catch {file link -symbolic $_local $cmd_file} _err]} {
                    puts "WARN: symlink failed ($_err); falling back to copy"
                    file copy -force $cmd_file $_local
                } else {
                    puts "INFO: Command file (symlink → $cmd_file): $_local"
                }
            }
            puts "INFO: $stage_name setup completed"
        }
        "run" {
            puts "INFO: $stage_name run..."
            set _actual $cmd_file
            if {$tool_suffix ne ""} {
                set _local "$run_dir/work/$flow_type/$node_name/run/${node_name}.${tool_suffix}.tcl"
                if {[file exists $_local]} { set _actual $_local }
            }
            handler_run $run_dir $flow_type $node_name $stage_name $_actual $test_mode $tool_name
        }
        "validate" {
            puts "INFO: $stage_name validate..."
            handler_validate $run_dir $flow_type $node_name $stage_name $test_mode
            puts "INFO: $stage_name validate completed"
        }
        "finish" {
            puts "INFO: $stage_name finish..."
            handler_finish $run_dir $flow_type $node_name $stage_name
            puts "INFO: $stage_name finish completed"
        }
        default {
            puts "ERROR: Unknown subnode: '$subnode_name' (stage=$stage_name flow=$flow_type)"
            puts "       Expected one of: setup, run, validate, finish"
            exit 1
        }
    }
}

# ── Inputs dispatch (setup / <input_type> / validate / finish) ───────────────
# The inputs stage has a different shape: each subnode corresponds to an input
# TYPE (netlist, sdc, def, library, upf, spef, ...) rather than a lifecycle
# phase. This proc handles the boilerplate that ~20 inputs handlers currently
# re-implement identically — mkdir per input type, write a *_info.tcl stamp,
# no-op validate/finish stamps.
#
# `input_types` is the flow's list of input types. For real (non-test) runs,
# ── Input-naming convention (enforced by handler_dispatch_inputs default) ──
# CBflow convention: every input file staged into the run must be named after
# the block, so downstream tools can find inputs at a stable pattern:
#   <design_name>.v             — netlist (or <design_name>.<variant>.v e.g. .pt.v)
#   <design_name>.<mode>.sdc    — SDC (mode from key: sdc_func_file → func)
#   <design_name>.def           — DEF
#   <design_name>.upf           — UPF
# Library / SPEF / other multi-file subnodes are skipped (`_input_ext` = "").
proc _input_ext {subnode} {
    switch $subnode {
        netlist  { return ".v"   }
        sdc      { return ".sdc" }
        def      { return ".def" }
        upf      { return ".upf" }
        default  { return ""     }
    }
}

# Extract "mode" (SDC scenario) or "variant" (netlist flavor) from an input key.
#   input,netlist                      → ""       (no mode/variant)
#   input,netlist_pt                   → "pt"     (netlist variant)
#   input,netlist_pt_file              → "pt"     (variant + _file marker)
#   input,sdc_func_file                → "func"
#   input,sdc_test                     → "test"
#   input,sdc,func                     → "func"   (comma-nested)
#   input,def_file / input,upf_file    → ""       (marker suffix, not a mode)
# Two-stage match — try the "_file" marker form first (greedy), then fall
# back to the bare form. A single lazy-quantifier regex mis-groups
# "input,netlist_pt_file" as m="pt_file" because ARE leftmost-longest.
proc _input_mode {key subnode} {
    if {[regexp "^input,${subnode},(.+)\$" $key -> m]} { return $m }
    if {[regexp "^input,${subnode}_(.+)_file\$" $key -> m]} {
        return $m
    }
    if {[regexp "^input,${subnode}_(.+)\$" $key -> m]} {
        if {$m eq "file"} { return "" }
        return $m
    }
    return ""
}

# Marker keys that DON'T carry a filesystem path — handshake hints consumed
# by resolve_flow_inputs upstream (release_tag / release_dir / from_run) and
# input attributes such as synth_pnr(input,rtl_format) "verilog" — must not
# be treated as source files by the input dispatcher.
proc _is_marker_key {key} {
    return [expr {[regexp {(_release_tag|_release_dir|_from_run|_format)$} $key]}]
}

proc _expected_input_name {design_name subnode key} {
    set ext [_input_ext $subnode]
    if {$ext eq ""} { return "" }         ;# no strict check for this subnode
    set mode [_input_mode $key $subnode]
    if {$mode ne ""} { return "${design_name}.${mode}${ext}" }
    return "${design_name}${ext}"
}

# Human-readable file size ("2.4 MB", "451 KB", "1,024 bytes")
proc _fmt_size {bytes} {
    if {$bytes < 1024}         { return "$bytes bytes" }
    if {$bytes < 1048576}      { return [format "%.1f KB" [expr {$bytes / 1024.0}]] }
    if {$bytes < 1073741824}   { return [format "%.1f MB" [expr {$bytes / 1048576.0}]] }
    return [format "%.2f GB" [expr {$bytes / 1073741824.0}]]
}

proc _fmt_mtime {path} {
    if {![file exists $path]} { return "n/a" }
    return [clock format [file mtime $path] -format "%Y-%m-%d %H:%M:%S"]
}

# resolve_flow_inputs from resolve_inputs.tcl runs in setup and materializes
# the actual files — the *_info.tcl stamps are metadata for the dashboard.
proc handler_dispatch_inputs {subnode_name run_dir flow_type node_name
                              input_types test_mode} {
    set stage_name "inputs"
    set node_dir "$run_dir/work/$flow_type/$node_name"

    switch $subnode_name {
        "setup" {
            puts "INFO: $flow_type $stage_name setup..."
            file mkdir $node_dir
            foreach _itype $input_types {
                file mkdir "$node_dir/$_itype"
            }
            # Generate config.tcl via config cascade. Error-propagation
            # pattern matches handler_setup — pre-fix a bare
            # `catch {exec tclsh $_gen ...}` silently swallowed generator
            # failures, so the inputs stage printed "setup completed" and
            # downstream subnodes ran against a missing config.tcl. Same
            # root-cause bug class, same fix.
            if {![info exists ::env(GENERATION_VERSION)] || $::env(GENERATION_VERSION) eq ""} {
                set _tm "false"
                if {[info exists ::flow(test_mode)]} { set _tm $::flow(test_mode) }
                puts stderr "ERROR: GENERATION_VERSION not set for $flow_type inputs stage"
                if {![is_true $_tm]} { exit 1 }
            } else {
                set _gen "$::env(FLOW_DIR)/global/utils/generation/$::env(GENERATION_VERSION)/generate_setup.tcl"
                if {![file exists $_gen]} {
                    puts stderr "ERROR: generate_setup.tcl not found at $_gen"
                    set _tm "false"
                    if {[info exists ::flow(test_mode)]} { set _tm $::flow(test_mode) }
                    if {![is_true $_tm]} { exit 1 }
                } else {
                    set _gen_out ""
                    set _rc [catch {
                        set _gen_out [exec tclsh $_gen $flow_type $node_name \
                                          ${node_name}_default $run_dir 2>@1]
                    } _err]
                    if {$_gen_out ne ""} { puts $_gen_out }
                    if {$_rc != 0} {
                        set _tm "false"
                        if {[info exists ::flow(test_mode)]} { set _tm $::flow(test_mode) }
                        puts stderr "ERROR: inputs generate_setup.tcl failed for ${flow_type}/${node_name}"
                        if {$_err ne ""} { puts stderr "       $_err" }
                        if {![is_true $_tm]} { exit 1 }
                        puts stderr "       test_mode=true — continuing (stubs will be used)."
                    }
                }
            }
            puts "INFO: $flow_type $stage_name setup completed"
        }
        "validate" {
            puts "INFO: $flow_type $stage_name validate..."
            if {$test_mode} {
                # Emit SKIPPED marker — stub pipeline hasn't verified anything.
                puts "INFO: \[TEST MODE\] Input validation SKIPPED — not verified"
                set _skip_marker "$node_dir/finish/${stage_name}_validate_SKIPPED"
                catch {
                    file mkdir [file dirname $_skip_marker]
                    set _fh [open $_skip_marker "w"]
                    puts $_fh "status: SKIPPED\nreason: flow(test_mode)=true\nstage: $stage_name"
                    close $_fh
                }
            } else {
                # Real validation: every input subdir must contain at least
                # one real file (not a stub) OR the stage declared no
                # mandatory inputs. Previously this branch just printed
                # "validation passed" without checking anything.
                set _missing [list]
                foreach _itype $input_types {
                    set _idir "$node_dir/$_itype"
                    if {![file isdirectory $_idir]} {
                        lappend _missing $_itype
                        continue
                    }
                    set _files [glob -nocomplain -directory $_idir *]
                    if {[llength $_files] == 0} {
                        lappend _missing $_itype
                    }
                }
                if {[llength $_missing] > 0} {
                    puts stderr "ERROR: $flow_type inputs validation FAILED — empty input types: $_missing"
                    exit 1
                }
                puts "INFO: $flow_type inputs validation passed ([llength $input_types] input types staged)"
            }
            puts "INFO: $flow_type $stage_name validate completed"
        }
        "finish" {
            puts "INFO: $flow_type $stage_name finish..."
            set _finish_file "$node_dir/finish/finish_info.tcl"
            file mkdir [file dirname $_finish_file]
            set _fh [open $_finish_file "w"]
            puts $_fh "set finish_info(timestamp) \"[handler_ts]\""
            close $_fh
            puts "INFO: $flow_type $stage_name finish completed"
        }
        default {
            if {[lsearch -exact $input_types $subnode_name] < 0} {
                puts "ERROR: Unknown subnode: '$subnode_name' (flow=$flow_type stage=$stage_name)"
                puts "       Expected: setup, validate, finish, or one of: $input_types"
                exit 1
            }

            set _t_start [clock seconds]
            set _flow_lower [string tolower $flow_type]
            set _sub_dir "$node_dir/$subnode_name"
            file mkdir $_sub_dir

            # ── Detail log: opened here, closed at every exit path ──────
            # Structured record for humans/auditors. The one-line stdout
            # messages are for RACE's job log; this file has the full trail.
            set _dlog "$_sub_dir/${subnode_name}_detail.log"
            set _dfh [open $_dlog "w"]
            set _dbar "================================================================================"
            puts $_dfh $_dbar
            puts $_dfh "CBflow Input Staging — Detailed Log"
            puts $_dfh $_dbar
            puts $_dfh [format "  %-14s %s" "Flow:"       $flow_type]
            puts $_dfh [format "  %-14s %s" "Stage:"      $stage_name]
            puts $_dfh [format "  %-14s %s" "Node:"       $node_name]
            puts $_dfh [format "  %-14s %s" "Subnode:"    $subnode_name]
            set _design_name ""
            if {[info exists ::flow(design_name)]} { set _design_name $::flow(design_name) }
            puts $_dfh [format "  %-14s %s" "Design:"     [expr {$_design_name eq "" ? "(unset)" : $_design_name}]]
            puts $_dfh [format "  %-14s %s" "Test mode:"  [expr {$test_mode ? "true" : "false"}]]
            puts $_dfh [format "  %-14s %s" "Run dir:"    $run_dir]
            puts $_dfh [format "  %-14s %s" "Node dir:"   $node_dir]
            puts $_dfh [format "  %-14s %s" "Started:"    [handler_ts]]
            puts $_dfh $_dbar
            puts $_dfh ""

            puts "INFO: $flow_type $stage_name $subnode_name..."

            # ── PHASE 1: source discovery ───────────────────────────────
            # The subnode name (netlist/sdc/def/upf/library) maps to one or
            # more Tcl vars set by the user_config or resolve_flow_inputs:
            #   pnr(input,netlist)          — flat, direct
            #   pnr(input,sdc_func_file)    — flat, suffixed
            #   pnr(input,sdc,func)         — comma-nested
            puts $_dfh "\[[handler_ts]\] PHASE 1 — SOURCE DISCOVERY"
            puts $_dfh "  Scanning ::${_flow_lower}(...) for keys matching:"
            puts $_dfh "    ^input,${subnode_name}(_.*)?\$"
            puts $_dfh "    ^input,${subnode_name},.*\$"
            puts $_dfh "  (skipping marker keys: *_release_tag, *_release_dir, *_from_run)"
            set _sources [list]                ;# {key1 path1 key2 path2 ...}
            set _skipped_markers [list]
            if {[array exists ::$_flow_lower]} {
                foreach _k [array names ::$_flow_lower] {
                    if {[regexp "^input,${subnode_name}(_.*)?\$" $_k] ||
                        [regexp "^input,${subnode_name}," $_k]} {
                        # Marker keys (release_tag / release_dir / from_run)
                        # are handshake hints for resolve_flow_inputs, not
                        # filesystem paths — never treat as sources.
                        if {[_is_marker_key $_k]} {
                            lappend _skipped_markers $_k
                            continue
                        }
                        set _val [set ::${_flow_lower}($_k)]
                        if {$_val ne ""} { lappend _sources $_k $_val }
                    }
                }
            }
            if {[llength $_skipped_markers] > 0} {
                puts $_dfh "  Skipped [llength $_skipped_markers] marker key(s) (handshake hints, not paths):"
                foreach _mk $_skipped_markers {
                    puts $_dfh "    ${_flow_lower}($_mk)"
                }
            }
            set _n_sources [expr {[llength $_sources] / 2}]
            puts $_dfh "  Found $_n_sources source key(s):"
            if {$_n_sources == 0} {
                puts $_dfh "    (none — no user_config declared this input)"
            } else {
                foreach {_k _v} $_sources {
                    puts $_dfh "    ${_flow_lower}($_k)"
                    puts $_dfh "        = $_v"
                }
            }
            puts $_dfh ""

            # ── PHASE 2: naming convention check ─────────────────────────
            # CBflow convention: <design_name>[.<mode>].<ext>. For subnode=netlist,
            # a variant tail is also accepted (<design>.<variant>.v — e.g.
            # cpu_core.pt.v from the STA handshake) because resolve_flow_inputs
            # produces those under a flat 'input,netlist' key.
            #
            # Enforcement mode is gated by flow(strict_input_naming):
            #   unset / false  →  advisory WARN, run continues (default)
            #   true           →  hard-fail with exit 1 (opt-in for new projects)
            # The gate lets shipped templates with generic names (netlist.v,
            # design.def) keep working while new projects can opt into strict
            # naming.
            set _strict 0
            if {[info exists ::flow(strict_input_naming)]} {
                set _sv [string tolower $::flow(strict_input_naming)]
                if {$_sv eq "true" || $_sv eq "1" || $_sv eq "yes"} { set _strict 1 }
            }
            puts $_dfh "\[[handler_ts]\] PHASE 2 — NAMING CONVENTION CHECK ([expr {$_strict ? {STRICT} : {ADVISORY}}])"
            set _naming_fail [list]        ;# {key expected actual src ...}
            set _ext [_input_ext $subnode_name]
            if {$_ext eq ""} {
                puts $_dfh "  Subnode '$subnode_name' has no naming rule — skipped."
            } elseif {$_design_name eq ""} {
                puts $_dfh "  WARN: flow(design_name) is unset — cannot enforce naming."
            } else {
                puts $_dfh "  Rule: <design_name>\[.<mode>\]${_ext}   (design_name = $_design_name)"
                if {$subnode_name eq "netlist"} {
                    puts $_dfh "        (netlist also accepts <design_name>.<variant>${_ext} — e.g. .pt.v, .lvs.v)"
                }
                foreach {_k _v} $_sources {
                    set _expected [_expected_input_name $_design_name $subnode_name $_k]
                    set _actual   [file tail $_v]
                    set _ok 0
                    if {$_expected eq "" || $_actual eq $_expected} { set _ok 1 }
                    # Netlist variant tail: accept <design>.<anything>.v for
                    # the flat 'input,netlist' key so STA/PV/CLP handshake
                    # outputs (cpu_core.pt.v, cpu_core.lvs.v) pass without
                    # needing to encode every possible variant here.
                    if {!$_ok && $subnode_name eq "netlist"
                        && [string match "${_design_name}.*${_ext}" $_actual]} {
                        set _ok 1
                    }
                    if {!$_ok} {
                        lappend _naming_fail $_k $_expected $_actual $_v
                        puts $_dfh "    \[[expr {$_strict ? {FAIL} : {WARN}}]\] ${_flow_lower}($_k)"
                        puts $_dfh "           expected: $_expected"
                        puts $_dfh "           actual:   $_actual"
                    } else {
                        puts $_dfh "    \[ OK \] ${_flow_lower}($_k): $_actual"
                    }
                }
            }
            puts $_dfh ""

            if {[llength $_naming_fail] > 0 && !$_strict} {
                # Advisory mode (default): warn to stdout, continue.
                set _n_nfail [expr {[llength $_naming_fail] / 4}]
                puts "WARN: $flow_type $subnode_name — $_n_nfail input(s) don't follow the <design_name>\[.<mode>\]${_ext} convention"
                puts "      Set flow(strict_input_naming) true in user_config to hard-fail on this."
                foreach {_k _exp _act _src} $_naming_fail {
                    puts "      ${_flow_lower}($_k): got '$_act', expected '$_exp'"
                }
                puts $_dfh "  ($_n_nfail advisory warning(s) — flow(strict_input_naming) not set)"
                # fall through to PHASE 3 staging
            } elseif {[llength $_naming_fail] > 0} {
                # Strict mode: hard-fail with fix guide.
                # Emit clear stdout errors so RACE surfaces them in its job log.
                puts ""
                puts "ERROR: Input file naming convention violation for $flow_type $subnode_name"
                puts "       CBflow requires input files to be named after the block:"
                puts "         <design_name>\[.<mode>\]${_ext}"
                puts ""
                set _n_nfail [expr {[llength $_naming_fail] / 4}]
                puts "       $_n_nfail file(s) violated the rule:"
                puts ""
                foreach {_k _exp _act _src} $_naming_fail {
                    # Single-quote paths in shell hints so filenames with
                    # spaces or metachars survive copy-paste. Any embedded
                    # single-quote is escaped '\'' the standard shell way.
                    set _src_q "'[string map {' '\\''} $_src]'"
                    set _dst_q "'[string map {' '\\''} [file dirname $_src]/$_exp]'"
                    puts "       ─ ${_flow_lower}($_k)"
                    puts "           source:   $_src"
                    puts "           expected: $_exp"
                    puts "           got:      $_act"
                    puts ""
                    puts "         Fix — pick one:"
                    puts "           (a) rename the source"
                    puts "               mv $_src_q $_dst_q"
                    puts "               then update user_config.tcl:"
                    puts "                 set ${_flow_lower}($_k) $_dst_q"
                    puts "           (b) OR add a properly-named symlink"
                    puts "               ln -s $_src_q $_dst_q"
                    puts "               then update user_config.tcl to point at the symlink"
                    puts ""
                }
                puts "       See detail log: $_dlog"

                # Persist to detail log + info stamp
                puts $_dfh "\[[handler_ts]\] PHASE 3 — STAGING (SKIPPED, naming failed)"
                puts $_dfh ""
                puts $_dfh $_dbar
                puts $_dfh "RESULT: FAIL_NAMING"
                puts $_dfh "  $_n_nfail file(s) violated the <design_name>\[.<mode>\]${_ext} rule."
                puts $_dfh $_dbar
                close $_dfh

                set _info_file "$_sub_dir/${subnode_name}_info.tcl"
                set _fh [open $_info_file "w"]
                puts $_fh "set ${subnode_name}_info(timestamp) \"[handler_ts]\""
                puts $_fh "set ${subnode_name}_info(status) \"FAIL_NAMING\""
                puts $_fh "set ${subnode_name}_info(naming_violations) $_n_nfail"
                foreach {_k _exp _act _src} $_naming_fail {
                    puts $_fh "set ${subnode_name}_info(bad_name,$_k) \"$_act (expected $_exp)\""
                }
                close $_fh
                puts "ERROR: $flow_type $stage_name $subnode_name FAILED — naming convention"
                exit 1
            }

            # ── PHASE 3: staging (symlink or copy) ──────────────────────
            puts $_dfh "\[[handler_ts]\] PHASE 3 — STAGING"
            set _staged [list]      ;# {key path key path ...} — real files
            set _stubbed [list]     ;# {key path key path ...} — test_mode stubs
            set _missing [list]     ;# {key path key path ...} — declared, not on disk
            foreach {_key _src} $_sources {
                set _dst "$_sub_dir/[file tail $_src]"
                puts $_dfh "  ${_flow_lower}($_key)"
                puts $_dfh "      source:    $_src"
                if {[file exists $_src]} {
                    set _sz    [file size $_src]
                    set _mt    [_fmt_mtime $_src]
                    puts $_dfh "        exists:  yes"
                    puts $_dfh "        size:    [_fmt_size $_sz]  ($_sz bytes)"
                    puts $_dfh "        mtime:   $_mt"
                    # Prefer symlink — cheap, preserves provenance and
                    # avoids duplicating large gates/spef/gds files. Fall
                    # back to copy on FS that reject symlinks.
                    set _method "symlink"
                    if {[catch {
                        file delete -force $_dst
                        file link -symbolic $_dst $_src
                    } _e]} {
                        file copy -force $_src $_dst
                        set _method "copy"
                    }
                    lappend _staged $_key $_dst
                    puts $_dfh "      dest:      $_dst"
                    puts $_dfh "        method:  $_method"
                    puts $_dfh "        result:  STAGED"
                    puts "INFO:   staged $_key -> [file tail $_src] ($_method, [_fmt_size $_sz])"
                } elseif {$test_mode} {
                    # Delete any prior stale symlink at $_dst before opening —
                    # on Linux/macOS, `open "w"` on a symlink writes THROUGH
                    # the link and can clobber an unrelated file (the target
                    # of a symlink left by a previous run).
                    file delete -force $_dst
                    set _sh [open $_dst "w"]
                    puts $_sh "// TEST_MODE stub for ${_flow_lower}($_key)"
                    puts $_sh "// Source declared but not present on disk:"
                    puts $_sh "//   $_src"
                    close $_sh
                    lappend _stubbed $_key $_dst
                    puts $_dfh "        exists:  NO (test_mode → stub fabricated)"
                    puts $_dfh "      dest:      $_dst"
                    puts $_dfh "        method:  stub"
                    puts $_dfh "        result:  TEST_STUB"
                    puts "INFO:   \[TEST MODE\] stub $_key -> [file tail $_src]"
                } else {
                    lappend _missing $_key $_src
                    puts $_dfh "        exists:  NO"
                    puts $_dfh "        result:  MISSING"
                    puts "ERROR:  missing input source for ${_flow_lower}($_key): $_src"
                }
                puts $_dfh ""
            }

            # ── Info stamp (dashboard audit trail) ──────────────────────
            set _info_file "$_sub_dir/${subnode_name}_info.tcl"
            set _fh [open $_info_file "w"]
            puts $_fh "set ${subnode_name}_info(timestamp) \"[handler_ts]\""
            set _n_staged  [expr {[llength $_staged]  / 2}]
            set _n_stubbed [expr {[llength $_stubbed] / 2}]
            set _n_missing [expr {[llength $_missing] / 2}]
            puts $_fh "set ${subnode_name}_info(staged_count)  $_n_staged"
            puts $_fh "set ${subnode_name}_info(stubbed_count) $_n_stubbed"
            puts $_fh "set ${subnode_name}_info(missing_count) $_n_missing"
            puts $_fh "set ${subnode_name}_info(detail_log)    \"$_dlog\""
            foreach {_k _d} $_staged  { puts $_fh "set ${subnode_name}_info(staged,$_k) \"$_d\"" }
            foreach {_k _d} $_stubbed { puts $_fh "set ${subnode_name}_info(stubbed,$_k) \"$_d\"" }
            foreach {_k _s} $_missing { puts $_fh "set ${subnode_name}_info(missing,$_k) \"$_s\"" }

            set _t_end [clock seconds]
            set _elapsed [expr {$_t_end - $_t_start}]
            puts $_dfh $_dbar

            if {$_n_missing > 0} {
                puts $_fh "set ${subnode_name}_info(status) \"MISSING\""
                close $_fh
                puts $_dfh "RESULT: FAIL_MISSING"
                puts $_dfh "  $_n_missing source(s) declared but not present on disk."
                puts $_dfh "  Elapsed: ${_elapsed}s"
                puts $_dfh $_dbar
                close $_dfh
                puts ""
                puts "ERROR: $flow_type $stage_name $subnode_name FAILED — $_n_missing source(s) missing"
                puts "       See detail log: $_dlog"
                exit 1
            }
            if {$_n_staged == 0 && $_n_stubbed == 0} {
                puts $_fh "set ${subnode_name}_info(status) \"NO_SOURCE\""
                close $_fh
                puts $_dfh "RESULT: NO_SOURCE"
                puts $_dfh "  No sources declared for this subnode (legitimate for optional inputs)."
                puts $_dfh "  Elapsed: ${_elapsed}s"
                puts $_dfh $_dbar
                close $_dfh
                # Emit the `completed` sentinel so RACE's job-log parser and
                # dashboard mark the subnode as finished (rather than stuck).
                puts "INFO: $flow_type $stage_name $subnode_name completed → NO_SOURCE (0 file(s), ${_elapsed}s, optional input)"
                puts "INFO: Detail log: $_dlog"
                return
            }
            # STAGED  = at least one real source found (regardless of test_mode)
            # TEST_STUB = only stubs (all sources were missing but test_mode
            #             is on, so we fabricated placeholders)
            set _status [expr {$_n_staged > 0 ? {STAGED} : {TEST_STUB}}]
            puts $_fh "set ${subnode_name}_info(status) \"$_status\""
            close $_fh
            set _total [expr {$_n_staged + $_n_stubbed}]
            puts $_dfh "RESULT: $_status"
            puts $_dfh "  Staged:  $_n_staged real file(s)"
            puts $_dfh "  Stubbed: $_n_stubbed placeholder(s)  (test_mode)"
            puts $_dfh "  Missing: 0"
            puts $_dfh "  Elapsed: ${_elapsed}s"
            puts $_dfh $_dbar
            close $_dfh
            puts "INFO: $flow_type $stage_name $subnode_name completed → $_status ($_total file(s), ${_elapsed}s)"
            puts "INFO: Detail log: $_dlog"
        }
    }
}

# ── Resolve upstream inputs (from_run / release_tag / direct paths) ──────────
# Sources resolve_inputs.tcl and invokes resolve_flow_inputs. Safe to call
# multiple times: the underlying proc checks for a persisted resolved_inputs.tcl
# and skips re-resolution if present.
proc handler_resolve_inputs {flow_type run_dir} {
    if {![info exists ::env(SCRIPTS_ROOT)] || ![info exists ::env(UTILITIES_VERSION)]} {
        return
    }
    set _lib "$::env(SCRIPTS_ROOT)/utilities/$::env(UTILITIES_VERSION)/resolve_inputs.tcl"
    if {[file exists $_lib]} {
        uplevel #0 [list source $_lib]
        uplevel #0 [list ::CBFlow::InputResolve::resolve_flow_inputs $flow_type $run_dir]
    }
}
