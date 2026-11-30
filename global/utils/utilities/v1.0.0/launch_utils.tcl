#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow — Launch Wrapper Utilities
# Generates tool launch scripts and handles LSF/xterm/local execution.
# Extracted from 102 duplicate copies across subnode handlers.
# ═══════════════════════════════════════════════════════════════════════════════

# ── Tool launch flags per vendor ─────────────────────────────────────────────
# Why: Cadence and Synopsys use different CLI flags. This is the single
# source of truth — handlers never hardcode tool flags.
proc _get_tool_flags {tool_name} {
    # Config wins: `set lsf(tool_flags,<tool>) {<script_flag> <log_flag>}`
    # (tool_launch_config.tcl). Lets a tool be added without editing this
    # switch — e.g. the open-source tools, whose launcher (cbflow-oss)
    # takes `<cmd_file> <log_file>` positionally and so sets {"" ""}.
    global lsf
    if {[info exists lsf(tool_flags,$tool_name)]} {
        return $lsf(tool_flags,$tool_name)
    }
    switch -glob $tool_name {
        "genus"       { return [list "-f" "-log"] }
        "innovus"     { return [list "-files" "-log"] }
        "tempus"      { return [list "-files" "-log"] }
        "voltus"      { return [list "-files" "-log"] }
        "conformal"   { return [list "-dofile" "-logfile"] }
        "conformal_lp" { return [list "-dofile" "-logfile"] }
        "lec"         { return [list "-dofile" "-logfile"] }
        "calibre"     { return [list "REDIRECT" "|& tee"] }
        "fc*"         { return [list "-f" "-output_log_file"] }
        "pt*"         { return [list "-f" "-output_log_file"] }
        "fm*"         { return [list "-f" "-output_log_file"] }
        default       { return [list "-f" "-log"] }
    }
}

# ── Generate launch wrapper script ──────────────────────────────────────────
# Creates a .csh wrapper that invokes the EDA tool with correct flags.
# Returns the wrapper path.
proc generate_launch_wrapper {work_dir stage_name cmd_file tool_name {log_file ""}} {
    global lsf

    if {$log_file eq ""} {
        set log_file "$work_dir/[file rootname [file tail $cmd_file]].log"
    }

    # Resolve tool shell and module load
    set tool_shell $tool_name
    set module_cmd ""
    set wrapper_shell "/bin/csh -f"
    catch { if {[info exists lsf(tool_shell,$tool_name)]} { set tool_shell $lsf(tool_shell,$tool_name) } }
    catch { if {[info exists lsf(module,$tool_name)]} { set module_cmd $lsf(module,$tool_name) } }
    catch { if {[info exists lsf(tool_wrapper_shell)]} { set wrapper_shell $lsf(tool_wrapper_shell) } }

    # Get correct flags for this tool
    set flags [_get_tool_flags $tool_name]
    set script_flag [lindex $flags 0]
    set log_flag [lindex $flags 1]

    # Build launch command
    if {$script_flag eq "REDIRECT"} {
        # Calibre: uses shell redirect for logging
        set launch_line "$tool_shell $cmd_file $log_flag $log_file"
    } else {
        # Empty flags (lsf(tool_flags,<tool>) {"" ""}) collapse to
        # "<tool_shell> <cmd_file> <log_file>".
        set launch_line [join [concat $tool_shell \
            [expr {$script_flag ne "" ? [list $script_flag] : {}}] [list $cmd_file] \
            [expr {$log_flag ne "" ? [list $log_flag] : {}}] [list $log_file]] " "]
    }

    # Open-source tools run in a container via cbflow-oss: tell it which
    # image to use and which host paths (PDK, lib tags, workarea) must be
    # visible inside it at identical locations.
    set oss_env ""
    if {[string match "*cbflow-oss*" $tool_shell]} {
        global project tech
        set _mounts {}
        foreach _p [list \
                [expr {[info exists project(workarea_path)] ? $project(workarea_path) : ""}] \
                [expr {[info exists project(lib_tag_root)] ? $project(lib_tag_root) : ""}] \
                [expr {[info exists ::env(CBFLOW_LIB_TAG_ROOT)] ? $::env(CBFLOW_LIB_TAG_ROOT) : ""}] \
                [expr {[info exists project(lib_root)] ? $project(lib_root) : ""}] \
                [expr {[info exists project(release,path)] ? $project(release,path) : ""}]] {
            if {$_p ne "" && [lsearch -exact $_mounts $_p] < 0} { lappend _mounts $_p }
        }
        # release disks: a release version lives on one of them (symlinked from release,path)
        if {[info exists project(release,disks)]} {
            foreach _p $project(release,disks) {
                if {$_p ne "" && [lsearch -exact $_mounts $_p] < 0} { lappend _mounts $_p }
            }
        }
        if {[llength $_mounts]} {
            append oss_env "setenv CBFLOW_OSS_MOUNTS \"[join $_mounts :]\"\n"
        }
        if {[info exists tech(pdk_root)] && $tech(pdk_root) ne ""} {
            append oss_env "setenv CBFLOW_OSS_PDK_ROOT \"$tech(pdk_root)\"\n"
        }
        if {[info exists tech(pdk)] && $tech(pdk) ne ""} {
            append oss_env "setenv PDK \"$tech(pdk)\"\n"
        }
        if {[info exists lsf(oss,image)] && $lsf(oss,image) ne ""} {
            append oss_env "setenv CBFLOW_OSS_IMAGE \"$lsf(oss,image)\"\n"
        }
        if {[info exists lsf(oss,tools_dir)] && $lsf(oss,tools_dir) ne ""} {
            append oss_env "setenv CBFLOW_OSS_TOOLS \"$lsf(oss,tools_dir)\"\n"
        }
    }

    # Write wrapper atomically. Pre-fix, open-w + series of puts was
    # non-atomic: kill between the shebang puts and the final
    # tool-invocation puts could leave a wrapper with a valid shebang
    # but no `module load` and no tool-exec line. Subsequent bsub ran
    # an empty wrapper, exited 0, handler saw rc=0, stage marked DONE
    # against prior-run outputs. Silent-prod-success. S-tier.
    set wrapper_path "$work_dir/launch_${stage_name}.csh"
    set wrapper_content "#!$wrapper_shell\n"
    append wrapper_content "# CBflow tool launch wrapper — $stage_name\n"
    append wrapper_content "# Generated: [clock format [clock seconds]]\n"
    if {$module_cmd ne ""} { append wrapper_content "$module_cmd\n" }
    # The node this wrapper runs (work/<FLOW>/<node>/run/): command files
    # shared by every node of a stage type (place1, branch place2, …) read
    # it instead of assuming <stage>1.
    append wrapper_content "setenv CBFLOW_NODE_NAME \"[file tail [file dirname $work_dir]]\"\n"
    append wrapper_content "setenv CBFLOW_STAGE_NAME \"$stage_name\"\n"
    append wrapper_content $oss_env
    append wrapper_content "$launch_line\n"
    atomic_write $wrapper_path $wrapper_content
    catch { file attributes $wrapper_path -permissions rwxr-xr-x }

    return $wrapper_path
}

# ── Determine launch mode ────────────────────────────────────────────────────
# Returns: list of {use_lsf use_xterm}
proc determine_launch_mode {} {
    set use_lsf false
    set use_xterm false

    if {[info exists ::env(CBFLOW_BSUB_CMD)] && $::env(CBFLOW_BSUB_CMD) ne ""} {
        set use_lsf true
    } elseif {[info exists ::flow(use_lsf)] && [is_true $::flow(use_lsf)]} {
        set use_lsf true
    } elseif {[info exists ::env(CBFLOW_USE_LSF)] && $::env(CBFLOW_USE_LSF) eq "1"} {
        set use_lsf true
    }

    if {[info exists ::flow(use_xterm)] && [is_true $::flow(use_xterm)]} {
        set use_xterm true
    } elseif {[info exists ::env(CBFLOW_USE_XTERM)] && $::env(CBFLOW_USE_XTERM) eq "1"} {
        set use_xterm true
    }

    return [list $use_lsf $use_xterm]
}

# ── Submit/execute job ────────────────────────────────────────────────────────
# Handles LSF batch, LSF interactive (xterm), xterm local, and local execution.
proc submit_job {wrapper flow_type stage_name node_name work_dir} {
    global lsf

    lassign [determine_launch_mode] use_lsf use_xterm

    # Window title: <run>::<stage> — the run directory name (unique across
    # flows, e.g. P0_run_PNR_oss_r1) and the node (place1, place2 for branches).
    set _run_name [expr {[info exists ::env(CBFLOW_RUN_DIR)] && $::env(CBFLOW_RUN_DIR) ne ""
                         ? [file tail $::env(CBFLOW_RUN_DIR)] : $flow_type}]
    set xterm_title "${_run_name}::${node_name}"

    # Resolve xterm settings only if needed
    set xterm_cmd "xterm"
    set xterm_geom "200x50"
    if {$use_xterm || $use_lsf} {
        if {[info exists lsf(xterm,command)]} {
            set xterm_cmd $lsf(xterm,command)
        }
        if {[info exists lsf(xterm,geometry)]} {
            set xterm_geom $lsf(xterm,geometry)
        }
    }

    if {$use_lsf} {
        # Build bsub command
        if {[info exists ::env(CBFLOW_BSUB_CMD)] && $::env(CBFLOW_BSUB_CMD) ne ""} {
            set bsub_cmd $::env(CBFLOW_BSUB_CMD)
        } else {
            # Resolve queue type with block-level override chain.
            # Priority (highest first):
            #   1. lsf(block,<design>,<stage>,queue)
            #   2. lsf(block,<design>,queue)
            #   3. lsf(flow_mapping,<FLOW>,<stage>)
            #   4. lsf(default_queue_type)
            set design ""
            if {[info exists ::flow(design_name)]} { set design $::flow(design_name) }
            set qtype ""
            if {$design ne "" && [info exists lsf(block,$design,$stage_name,queue)]} {
                set qtype $lsf(block,$design,$stage_name,queue)
            } elseif {$design ne "" && [info exists lsf(block,$design,queue)]} {
                set qtype $lsf(block,$design,queue)
            } elseif {[info exists lsf(flow_mapping,$flow_type,$stage_name)]} {
                set qtype $lsf(flow_mapping,$flow_type,$stage_name)
            } elseif {[info exists lsf(default_queue_type)]} {
                set qtype $lsf(default_queue_type)
            } else {
                puts "ERROR: no queue resolved for $flow_type/$stage_name (design=$design); set lsf(flow_mapping,...) or lsf(default_queue_type)"
                exit 1
            }
            # Resource limits — queue defaults from lsf_config, overridable per
            # block+stage.
            if {![info exists lsf(queue_types,$qtype,memory)]} {
                puts "ERROR: lsf(queue_types,$qtype,memory) not set in lsf_config.tcl"; exit 1
            }
            set mem $lsf(queue_types,$qtype,memory)
            set cpu $lsf(queue_types,$qtype,cpu)
            set runtime $lsf(queue_types,$qtype,runtime_limit)
            if {$design ne ""} {
                if {[info exists lsf(block,$design,$stage_name,memory)]} {
                    set mem $lsf(block,$design,$stage_name,memory)
                }
                if {[info exists lsf(block,$design,$stage_name,cpu)]} {
                    set cpu $lsf(block,$design,$stage_name,cpu)
                }
                if {[info exists lsf(block,$design,$stage_name,runtime)]} {
                    set runtime $lsf(block,$design,$stage_name,runtime)
                }
            }
            # bsub command settings — from config
            if {![info exists lsf(bsub,command)]} {
                puts "ERROR: lsf(bsub,command) not set in lsf_config.tcl"; exit 1
            }
            set bsub $lsf(bsub,command)
            # Queue must come from lsf_config.tcl. The old `"normal"`
            # fallback silently sent jobs to a queue that may not exist or
            # may be underpowered for the stage — the job runs, outputs
            # looks "done", but on wrong hardware.
            if {![info exists lsf(bsub,queue)] || $lsf(bsub,queue) eq ""} {
                puts "ERROR: lsf(bsub,queue) not set in lsf_config.tcl"; exit 1
            }
            set queue $lsf(bsub,queue)
            # Project + affinity are legitimately optional (not every site has
            # per-project LSF accounting or NUMA affinity rules).
            set project [expr {[info exists lsf(bsub,project)] ? $lsf(bsub,project) : ""}]
            set affinity [expr {[info exists lsf(bsub,affinity)] ? $lsf(bsub,affinity) : ""}]
            # Build bsub cmd as a Tcl LIST, not a whitespace-joined string.
            # The prior form appended `-R \"rusage\[mem=$mem\]\"` into a
            # string and used `exec {*}$bsub_cmd` — {*} splits on
            # whitespace but does NOT interpret shell quoting, so bsub
            # received the literal `"rusage[mem=100]"` (with embedded
            # double-quotes as characters), rejecting the resource spec.
            # A proper Tcl list preserves whitespace within each element.
            set bsub_cmd [list $bsub]
            if {$project ne ""} { lappend bsub_cmd -P $project }
            lappend bsub_cmd -J cbflow_${flow_type}_${stage_name}
            if {$use_xterm} { lappend bsub_cmd -Is }
            lappend bsub_cmd -q $queue -n $cpu -W $runtime
            if {$design ne "" && [info exists lsf(block,$design,$stage_name,host)]} {
                lappend bsub_cmd -m $lsf(block,$design,$stage_name,host)
            }
            set extra_resource ""
            if {$design ne "" && [info exists lsf(block,$design,$stage_name,resource)]} {
                set extra_resource $lsf(block,$design,$stage_name,resource)
            }
            # Build the -R argument as ONE list element. Extra clauses
            # are appended with spaces INTO the same argument so bsub
            # sees a single -R value.
            set _R "rusage\[mem=$mem\]"
            if {$affinity ne ""}       { append _R " $affinity" }
            if {$extra_resource ne ""} { append _R " $extra_resource" }
            lappend bsub_cmd -R $_R
            lappend bsub_cmd -o "$work_dir/lsf_${node_name}_%J.log"
            lappend bsub_cmd -e "$work_dir/lsf_${node_name}_%J.err"
        }
        if {$use_xterm} {
            # LSF+xterm: $DISPLAY must propagate to the compute node. If
            # the user runs via nohup/cron/ssh without -X, xterm will
            # fail cryptically after bsub -Is dispatches. Round-1 only
            # guarded the non-LSF xterm branch — now check both.
            if {![info exists ::env(DISPLAY)] || $::env(DISPLAY) eq ""} {
                puts "ERROR: flow(use_lsf)=true and flow(use_xterm)=true require \$DISPLAY."
                puts "       Running via nohup/cron/ssh without X forwarding?"
                puts "       Either set DISPLAY, run with -X, or set flow(use_xterm) false."
                exit 1
            }
            puts "INFO: Submitting via LSF (xterm): $bsub_cmd $xterm_cmd ..."
            if {[catch {exec {*}$bsub_cmd $xterm_cmd -geometry $xterm_geom -title $xterm_title -e $wrapper} result]} {
                puts "ERROR: LSF submit failed: $result"; exit 1
            }
        } else {
            # Non-interactive LSF: `bsub <wrapper>` returns 0 as soon as
            # the job is queued, NOT when it finishes. Pre-fix the
            # handler printed "INFO: $stage_name run completed" right
            # after this returned → RACE engine marked the subnode DONE
            # while LSF still had the job PENDING; downstream stages
            # launched against empty outputs (silent-prod-success).
            # Fix: force synchronous mode via `-K`, so bsub blocks until
            # the job finishes and the exit code of the job is bsub's
            # exit code. Caller already captures and asserts rc.
            set bsub_cmd_sync [linsert $bsub_cmd 1 "-K"]
            puts "INFO: Submitting via LSF (batch, -K sync): $bsub_cmd_sync $wrapper"
            # bsub -K prints `<<Waiting for dispatch ...>>`, `<<Starting
            # on ...>>` and `<<Job is finished>>` status lines to stderr.
            # Tcl `exec` raises on ANY stderr output unless we redirect
            # or use -ignorestderr — without this, every LSF batch stage
            # was failing with 'ERROR: LSF submit/exec failed: <bsub
            # status noise>' even when the job itself returned 0.
            # Merge stderr into stdout via `2>@1` so the status lines
            # land in the handler log and only the real exit code
            # drives the catch result.
            if {[catch {exec {*}$bsub_cmd_sync $wrapper 2>@1} result]} {
                puts "ERROR: LSF submit/exec failed: $result"; exit 1
            }
        }
        puts $result
    } elseif {$use_xterm} {
        # Sanity: `exec xterm ... &` is fire-and-forget. If DISPLAY isn't
        # set or the wrapper is missing, xterm will fail after the parent
        # has already moved on — silent no-op, node marked DONE, empty
        # outputs. Catch both upfront.
        if {![info exists ::env(DISPLAY)] || $::env(DISPLAY) eq ""} {
            puts "ERROR: flow(use_xterm)=true but \$DISPLAY is not set."
            puts "       Either set DISPLAY (X server), disable xterm with"
            puts "       flow(use_xterm) \"false\", or run in test_mode."
            exit 1
        }
        if {![file executable $wrapper]} {
            puts "ERROR: Launch wrapper is not executable: $wrapper"
            exit 1
        }
        # xterm's exit code reflects whether xterm itself ran (closed
        # window, X errors) — NOT the `-e <command>`'s exit code. Pre-
        # fix an EDA tool that failed with non-zero rc inside xterm
        # exited through xterm with status 0; handler marked stage DONE.
        # Fix: wrap the wrapper in a tiny shell that captures the real
        # rc into a file, then read the file after xterm exits. The
        # outer `catch` on the exec still catches xterm-level failures.
        set _rc_file "$work_dir/.launch_rc_${stage_name}"
        catch { file delete -- $_rc_file }
        set _rc_wrap "/bin/sh -c \"$wrapper; echo \\\$? > $_rc_file\""
        puts "INFO: Launching in xterm '$xterm_title': $xterm_cmd -geometry $xterm_geom -e <rc-capturing sh wrapper>"
        # xterm commonly writes font / locale / charset conversion
        # warnings to stderr (`Warning: Missing charsets in String to
        # FontSet conversion`) even on successful launch. Tcl `exec`
        # raises on ANY stderr output, so without `2>@1` xterm's
        # harmless warnings surface as 'ERROR: xterm launch failed'.
        # The real exit code of the EDA tool is captured via $_rc_file
        # just below, so merging stderr into stdout is safe.
        if {[catch {exec $xterm_cmd -geometry $xterm_geom -title $xterm_title -e sh -c "$wrapper; echo \$? > $_rc_file" 2>@1} result]} {
            puts "ERROR: xterm launch failed: $result"; exit 1
        }
        # Read captured rc. Missing rc file → xterm never ran the
        # wrapper (DISPLAY killed in-flight, user closed window before
        # wrapper started) → treat as failure.
        set _real_rc 1
        if {[file exists $_rc_file]} {
            set _rfh [open $_rc_file r]
            set _real_rc [string trim [read $_rfh]]
            close $_rfh
            catch { file delete -- $_rc_file }
        }
        if {$_real_rc ne "0"} {
            puts "ERROR: wrapper-inside-xterm exited rc=$_real_rc for $stage_name"
            exit 1
        }
    } else {
        puts "INFO: Executing locally: $wrapper"
        if {[catch {exec $wrapper} result]} {
            puts "ERROR: $stage_name failed: $result"; exit 1
        }
        puts $result
    }
}

# ── Run subnode (full handler) ────────────────────────────────────────────────
# Complete run subnode handler: test mode display + real execution.
proc handler_run {run_dir flow_type node_name stage_name cmd_file test_mode {tool_name ""}} {
    set work_dir "$run_dir/work/$flow_type/$node_name/run"
    file mkdir $work_dir
    set log_file "$work_dir/${node_name}.log"

    # Resolve tool name — no hardcoded fallback
    if {$tool_name eq ""} {
        set fl [string tolower $flow_type]
        if {[info exists ::${fl}(tool,name)]} {
            set tool_name [set ::${fl}(tool,name)]
        } else {
            puts "ERROR: tool,name not set for flow $flow_type — set ${fl}(tool,name) in user_config or node_config"
            exit 1
        }
    }

    # Generate launch wrapper
    set wrapper [generate_launch_wrapper $work_dir $stage_name $cmd_file $tool_name $log_file]

    if {$test_mode} {
        puts "INFO: \[TEST MODE\] Running flow_procs with variable substitution"
        puts "INFO: Command file: [file tail $cmd_file]"

        # Execute the generated command file through tclsh
        # flow_exec in utils.tcl detects test_mode and intercepts EDA commands
        # Track whether the stub execution itself crashed so the dummy
        # output pipeline below can REFUSE to write "PASS" markers over
        # a failed stub run. Pre-fix the catch result was captured in
        # `_output` but both branches just `puts $_output` and continued,
        # letting a Tcl parse error in the generated command file produce
        # "PASS (test_mode)" artifacts the release-check would then accept.
        set _stub_exec_ok 1
        set _gen_file "$work_dir/${node_name}.${tool_name}.tcl"
        if {[file exists $_gen_file]} {
            puts "INFO: Executing: $_gen_file"
            if {[catch {exec tclsh $_gen_file 2>@1} _output]} {
                puts stderr "ERROR: test_mode exec of $_gen_file FAILED (tclsh returned non-zero)"
                puts stderr "       $_output"
                set _stub_exec_ok 0
            } else {
                puts "$_output"
            }
        } elseif {[file exists $cmd_file]} {
            puts "INFO: Executing: $cmd_file"
            if {[catch {exec tclsh $cmd_file 2>@1} _output]} {
                puts stderr "ERROR: test_mode exec of $cmd_file FAILED (tclsh returned non-zero)"
                puts stderr "       $_output"
                set _stub_exec_ok 0
            } else {
                puts "$_output"
            }
        } else {
            puts stderr "WARNING: Command file not found: $cmd_file"
            set _stub_exec_ok 0
        }
        if {!$_stub_exec_ok} {
            # Stub execution failed. Write a FAILURE marker instead of
            # the usual stub artifacts so downstream (handler_validate,
            # release-check) sees the failure. Then propagate rc.
            set _fail_dir "$run_dir/work/$flow_type/$node_name/outputs"
            catch { file mkdir $_fail_dir }
            catch {
                set _fh [open "$_fail_dir/.TEST_MODE_EXEC_FAILED" w]
                puts $_fh "stub execution failed at [clock format [clock seconds]]"
                close $_fh
            }
            exit 1
        }
        # Generate dummy output files for release testing. design_name is
        # mandatory — the old `"design"` fallback silently produced
        # `design.v` stubs which would then fail release-check against
        # the actual `${block}.v` expectation (and release-check accepted
        # the stub, masking the misconfiguration).
        if {![info exists ::flow(design_name)] || $::flow(design_name) eq ""} {
            puts "ERROR: flow(design_name) not set — required for test-mode stub generation"
            exit 1
        }
        set _design $::flow(design_name)
        set _outputs_dir "$run_dir/work/$flow_type/$node_name/outputs"
        set _reports_dir "$run_dir/work/$flow_type/$node_name/reports"
        file mkdir $_outputs_dir
        file mkdir $_reports_dir

        # Stage-specific dummy outputs
        set _ts "[clock format [clock seconds]]"
        switch -glob -- $stage_name {
            "init_design" {
                file mkdir "$_outputs_dir/init_design.enc.dat"
                set _f [open "$_outputs_dir/init_design.enc.dat/init_design.globals" w]
                puts $_f "# Test mode init_design checkpoint - $_ts"; close $_f
            }
            "synthesis" {
                set _f [open "$_outputs_dir/${_design}.v" w]
                puts $_f "// Synthesized netlist - $_ts\nmodule ${_design} (); endmodule"; close $_f
                set _f [open "$_outputs_dir/${_design}.sdc" w]
                puts $_f "# SDC constraints - $_ts"; close $_f
                set _f [open "$_reports_dir/qor.rpt" w]
                puts $_f "QoR Report - $_ts\nWNS: 0.000ns TNS: 0.000ns"; close $_f
            }
            "place" - "placement" {
                file mkdir "$_outputs_dir/place.enc.dat"
                set _f [open "$_outputs_dir/place.enc.dat/place.globals" w]
                puts $_f "# Test mode place checkpoint - $_ts"; close $_f
                set _f [open "$_reports_dir/qor.rpt" w]
                puts $_f "QoR Report - $_ts\nWNS: 0.000ns TNS: 0.000ns"; close $_f
            }
            "floorplan" {
                file mkdir "$_outputs_dir/floorplan.enc.dat"
                set _f [open "$_outputs_dir/floorplan.enc.dat/floorplan.globals" w]
                puts $_f "# Test mode floorplan checkpoint - $_ts"; close $_f
                set _f [open "$_outputs_dir/${_design}.def" w]
                puts $_f "VERSION 5.8 ;\nDESIGN ${_design} ;\nEND DESIGN"; close $_f
            }
            "powerplan" {
                file mkdir "$_outputs_dir/powerplan.enc.dat"
                set _f [open "$_outputs_dir/powerplan.enc.dat/powerplan.globals" w]
                puts $_f "# Test mode powerplan checkpoint - $_ts"; close $_f
            }
            "cts" - "cts_opt" {
                file mkdir "$_outputs_dir/${stage_name}.enc.dat"
                set _f [open "$_outputs_dir/${stage_name}.enc.dat/${stage_name}.globals" w]
                puts $_f "# Test mode $stage_name checkpoint - $_ts"; close $_f
                set _f [open "$_reports_dir/clock_timing.rpt" w]
                puts $_f "Clock Timing - $_ts\nSkew: 0.050ns Latency: 0.200ns"; close $_f
            }
            "route" {
                file mkdir "$_outputs_dir/route.enc.dat"
                set _f [open "$_outputs_dir/route.enc.dat/route.globals" w]
                puts $_f "# Test mode route checkpoint - $_ts"; close $_f
            }
            "pro" {
                file mkdir "$_outputs_dir/pro.enc.dat"
                set _f [open "$_outputs_dir/pro.enc.dat/pro.globals" w]
                puts $_f "# Test mode pro checkpoint - $_ts"; close $_f
            }
            "signoff" {
                file mkdir "$_outputs_dir/signoff.enc.dat"
                set _f [open "$_outputs_dir/signoff.enc.dat/signoff.globals" w]
                puts $_f "# Test mode signoff checkpoint - $_ts"; close $_f
                set _f [open "$_outputs_dir/${_design}.v" w]
                puts $_f "// Signoff netlist - $_ts\nmodule ${_design} (); endmodule"; close $_f
                set _f [open "$_outputs_dir/${_design}.def" w]
                puts $_f "VERSION 5.8 ;\nDESIGN ${_design} ;\nEND DESIGN"; close $_f
                set _f [open "$_outputs_dir/${_design}.gds" w]
                puts $_f "HEADER 600\nLIBNAME ${_design}\nENDLIB"; close $_f
                set _f [open "$_outputs_dir/${_design}.spef" w]
                puts $_f "*SPEF \"IEEE 1481-1998\"\n*DESIGN \"${_design}\""; close $_f
                set _f [open "$_reports_dir/timing_signoff.rpt" w]
                puts $_f "Signoff Timing - $_ts\nSetup WNS: 0.000ns Hold WNS: 0.000ns"; close $_f
            }
            "export_data" {
                # Copy key outputs from previous stage to export
                set _f [open "$_outputs_dir/${_design}.v" w]
                puts $_f "// Export netlist - $_ts\nmodule ${_design} (); endmodule"; close $_f
                set _f [open "$_outputs_dir/${_design}.def" w]
                puts $_f "VERSION 5.8 ;\nDESIGN ${_design} ;\nEND DESIGN"; close $_f
                set _f [open "$_outputs_dir/${_design}.sdc" w]
                puts $_f "# Export SDC - $_ts"; close $_f
                # Write output_manifest.tcl
                set _mf [open "$_outputs_dir/output_manifest.tcl" w]
                puts $_mf "array set manifest {"
                puts $_mf "    flow     \"$flow_type\""
                puts $_mf "    design   \"$_design\""
                puts $_mf "    netlist  \"$_outputs_dir/${_design}.v\""
                puts $_mf "    def      \"$_outputs_dir/${_design}.def\""
                puts $_mf "    sdc      \"$_outputs_dir/${_design}.sdc\""
                puts $_mf "}"
                close $_mf
            }
            "compare" {
                set _f [open "$_reports_dir/lec_compare.rpt" w]
                puts $_f "LEC Compare - $_ts\nStatus: PASS Equivalent: YES"; close $_f
                set _f [open "$_outputs_dir/PASSED" w]
                puts $_f "LEC PASSED - $_ts"; close $_f
            }
            "clp" {
                set _f [open "$_reports_dir/clp_check.rpt" w]
                puts $_f "CLP Check - $_ts\nStatus: PASS Violations: 0"; close $_f
                set _f [open "$_outputs_dir/clp_status.rpt" w]
                puts $_f "CLP PASS - $_ts"; close $_f
            }
            "drc" - "lvs" - "fill" - "erc" - "perc" - "perc_ldl" - "xor" - "merge_data" {
                set _f [open "$_reports_dir/${stage_name}.rpt" w]
                puts $_f "${stage_name} Report - $_ts\nStatus: PASS"; close $_f
                set _f [open "$_outputs_dir/${stage_name}_summary.txt" w]
                puts $_f "${stage_name} Summary - $_ts\nViolations: 0\nStatus: PASS"; close $_f
            }
            "nettran" {
                # Netlist translation (v2lvs Verilog→SPICE for LVS)
                set _f [open "$_outputs_dir/${_design}.cdl" w]
                puts $_f "* Test mode CDL netlist - $_ts\n.SUBCKT ${_design}\n.ENDS ${_design}"; close $_f
                set _f [open "$_reports_dir/nettran_summary.rpt" w]
                puts $_f "Netlist Translation - $_ts\nStatus: PASS"; close $_f
            }
            "merge_gds" - "fill_merge_gds" - "decomp_merge_gds" {
                # GDS-emitting layout-manipulation stages
                set _f [open "$_outputs_dir/${_design}_${stage_name}.gds" w]
                puts $_f "HEADER 600\nLIBNAME ${_design}\nENDLIB\n# Test mode $stage_name - $_ts"; close $_f
                set _f [open "$_reports_dir/${stage_name}_summary.rpt" w]
                puts $_f "${stage_name} Summary - $_ts\nStatus: PASS"; close $_f
            }
            "decomp" {
                # Mask decomposition (multi-patterning colorization)
                set _f [open "$_outputs_dir/${_design}_colored.gds" w]
                puts $_f "HEADER 600\nLIBNAME ${_design}\nENDLIB\n# Test mode decomp - $_ts"; close $_f
                set _f [open "$_reports_dir/decomp_summary.rpt" w]
                puts $_f "Mask Decomposition - $_ts\nStatus: PASS\nColors: 2"; close $_f
            }
            "merge_reports" {
                set _f [open "$_reports_dir/${stage_name}.rpt" w]
                puts $_f "${stage_name} Report - $_ts\nStatus: PASS"; close $_f
                set _f [open "$_outputs_dir/merge_reports_summary.txt" w]
                puts $_f "MMMC Cross-Corner Merge Reports Summary - $_ts"; close $_f
            }
            "release_data" {
                # Test-mode release stub. CRITICAL: every artifact must
                # self-identify as test_mode so release-check / tape-out
                # gates can REFUSE to accept a stub release. Pre-fix we
                # wrote "Status: PASS (test_mode)" which grepped as PASS;
                # downstream `cbflow run release-check --tag BTO` returned
                # green on stub-only releases, enabling tape-out sign-off
                # against zero real data. We now write explicit TEST_MODE
                # markers at every level AND drop a sentinel `.TEST_MODE`
                # file release-check hard-rejects.
                set _f [open "$_outputs_dir/release_manifest.txt" w]
                puts $_f "# CBflow Release Manifest"
                puts $_f "# Flow:    $flow_type"
                puts $_f "# Design:  $_design"
                puts $_f "# Date:    $_ts"
                puts $_f "# Status:  TEST_MODE_STUB — NOT A REAL RELEASE"
                puts $_f "# WARNING: This directory was produced by a test_mode run."
                puts $_f "#          No real tool output exists. Do NOT sign off."
                close $_f
                set _f [open "$_outputs_dir/release_notes.md" w]
                puts $_f "# Release Notes ($_design, $flow_type)\n\nTEST_MODE_STUB — not a real release."; close $_f
                set _f [open "$_outputs_dir/RELEASE_COMPLETE" w]
                puts $_f "Release completed: $_ts (TEST_MODE_STUB)"; close $_f
                set _f [open "$_reports_dir/release_validation.rpt" w]
                puts $_f "Release Validation - $_ts\nStatus: TEST_MODE_STUB — NOT VERIFIED"; close $_f
                # Sentinel file — release-check must refuse to accept any
                # release whose directory contains this marker.
                set _f [open "$_outputs_dir/.TEST_MODE_STUB" w]
                puts $_f "flow(test_mode)=true during release_data"
                puts $_f "timestamp: $_ts"
                close $_f
            }
            "extraction" {
                set _f [open "$_outputs_dir/${_design}.spef" w]
                puts $_f "*SPEF \"IEEE 1481-1998\"\n*DESIGN \"${_design}\""; close $_f
                set _f [open "$_reports_dir/extraction.rpt" w]
                puts $_f "Extraction Report - $_ts\nStatus: PASS"; close $_f
            }
            "timing" {
                set _f [open "$_outputs_dir/${_design}_timing.rpt" w]
                puts $_f "Timing Report - $_ts\nSetup: 0.000ns Hold: 0.000ns"; close $_f
                set _f [open "$_reports_dir/timing_summary.rpt" w]
                puts $_f "Timing Summary - $_ts\nStatus: PASS"; close $_f
            }
            "power_spec" {
                set _f [open "$_outputs_dir/${_design}.upf" w]
                puts $_f "# UPF - $_ts\nset_design_top ${_design}"; close $_f
            }

            # ── DFT discipline (Tessent / TestMAX / VCS / Questa) ────────────
            "init_dft" - "init_scan" - "init_atpg" - "init_sim" {
                set _f [open "$_reports_dir/${stage_name}.rpt" w]
                puts $_f "${stage_name} init - $_ts\nStatus: OK"; close $_f
                set _f [open "$_outputs_dir/${stage_name}_setup.tcl" w]
                puts $_f "# ${stage_name} environment - $_ts"; close $_f
            }
            "insert_mbist" {
                set _f [open "$_outputs_dir/${_design}.mbist.v" w]
                puts $_f "// MBIST insertion - $_ts\nmodule ${_design}_mbist (); endmodule"; close $_f
                set _f [open "$_reports_dir/mbist_insertion.rpt" w]
                puts $_f "MBIST Report - $_ts\nMemories instrumented: 4\nStatus: PASS"; close $_f
            }
            "insert_occ" {
                set _f [open "$_outputs_dir/${_design}.occ.v" w]
                puts $_f "// OCC insertion - $_ts\nmodule ${_design}_occ (); endmodule"; close $_f
                set _f [open "$_reports_dir/occ_insertion.rpt" w]
                puts $_f "OCC Report - $_ts\nClocks instrumented: 4\nStatus: PASS"; close $_f
            }
            "insert_edt" {
                set _f [open "$_outputs_dir/${_design}.edt.v" w]
                puts $_f "// EDT/SSN insertion - $_ts\nmodule ${_design}_edt (); endmodule"; close $_f
                set _f [open "$_reports_dir/edt_insertion.rpt" w]
                puts $_f "EDT Report - $_ts\nCompression ratio: 100x\nStatus: PASS"; close $_f
            }
            "dft_verify" {
                set _f [open "$_reports_dir/dft_verify.rpt" w]
                puts $_f "DFT Verify - $_ts\nStatus: PASS\nViolations: 0"; close $_f
            }
            "dft_inserted_export" {
                set _f [open "$_outputs_dir/${_design}.dft.v" w]
                puts $_f "// DFT-inserted RTL - $_ts\nmodule ${_design} (); endmodule"; close $_f
            }
            "scan_stitch" {
                set _f [open "$_outputs_dir/${_design}.scan.v" w]
                puts $_f "// Scan-stitched netlist - $_ts\nmodule ${_design} (); endmodule"; close $_f
                set _f [open "$_outputs_dir/scan.scandef" w]
                puts $_f "VERSION 5.8 ;\nDESIGN ${_design} ;\nSCANCHAINS 16 ;\nEND DESIGN"; close $_f
                set _f [open "$_reports_dir/scan_chains.rpt" w]
                puts $_f "Scan Chains - $_ts\nChains: 16  AvgLength: 256\nStatus: PASS"; close $_f
            }
            "scan_check" {
                set _f [open "$_reports_dir/scan_drc.rpt" w]
                puts $_f "Scan DRC - $_ts\nStatus: PASS\nViolations: 0"; close $_f
                set _f [open "$_outputs_dir/scan_check.status" w]
                puts $_f "PASS"; close $_f
            }
            "scan_export" {
                set _f [open "$_outputs_dir/${_design}.scan_export.v" w]
                puts $_f "// Scan export - $_ts\nmodule ${_design} (); endmodule"; close $_f
            }
            "pattern_gen" {
                set _f [open "$_outputs_dir/${_design}.patterns.stil" w]
                puts $_f "STIL 1.0 ;\nHeader { Title \"${_design} ATPG patterns - $_ts\"; }"
                close $_f
                set _f [open "$_reports_dir/pattern_gen.rpt" w]
                puts $_f "Pattern Gen - $_ts\nPatterns: 1024\nStatus: PASS"; close $_f
            }
            "fault_sim" {
                set _f [open "$_reports_dir/fault_coverage.rpt" w]
                puts $_f "Fault Simulation - $_ts\nFault coverage: 99.2%\nTest coverage: 99.5%"
                close $_f
                set _f [open "$_outputs_dir/fault_sim.summary" w]
                puts $_f "fault_coverage 99.2\ntest_coverage 99.5"; close $_f
            }
            "coverage_report" - "coverage" {
                set _f [open "$_reports_dir/${stage_name}.rpt" w]
                puts $_f "${stage_name} - $_ts\nCoverage: 99.5%\nStatus: PASS"; close $_f
                set _f [open "$_outputs_dir/${stage_name}_summary.txt" w]
                puts $_f "Coverage: 99.5%"; close $_f
            }
            "export_patterns" {
                set _f [open "$_outputs_dir/${_design}.patterns.stil" w]
                puts $_f "STIL 1.0 ;\nHeader { Title \"${_design} ATPG patterns - $_ts\"; }"
                close $_f
            }
            "compile" {
                set _f [open "$_reports_dir/compile.log" w]
                puts $_f "Compile - $_ts\nStatus: PASS"; close $_f
                set _f [open "$_outputs_dir/sim.compiled" w]
                puts $_f "# compiled simulation image stub - $_ts"; close $_f
            }
            "run_sim" {
                set _f [open "$_outputs_dir/sim.log" w]
                puts $_f "Simulation - $_ts\nStatus: PASS\nErrors: 0"; close $_f
                set _f [open "$_outputs_dir/coverage.ucdb" w]
                puts $_f "# Coverage DB stub - $_ts"; close $_f
            }
            "testbench" - "patterns" {
                set _f [open "$_outputs_dir/${stage_name}.sv" w]
                puts $_f "// ${stage_name} - $_ts"; close $_f
            }
            "power_analysis" - "ir_drop" - "thermal_analysis" - "em_analysis" {
                set _f [open "$_reports_dir/${stage_name}.rpt" w]
                puts $_f "${stage_name} - $_ts\nStatus: PASS\nViolations: 0"; close $_f
                set _f [open "$_outputs_dir/${stage_name}_summary.txt" w]
                puts $_f "${stage_name} Summary - $_ts\nMax IR drop: 12.3 mV\nStatus: PASS"; close $_f
            }
            "merge_timing" - "power_opt" - "post_merge" {
                set _f [open "$_reports_dir/${stage_name}.rpt" w]
                puts $_f "${stage_name} - $_ts\nStatus: PASS"; close $_f
                set _f [open "$_outputs_dir/${stage_name}_summary.txt" w]
                puts $_f "${stage_name} Summary - $_ts\nLeakage reduction: 12%\nStatus: PASS"; close $_f
            }
            "eco" - "export_db" {
                set _f [open "$_reports_dir/${stage_name}.rpt" w]
                puts $_f "${stage_name} - $_ts\nStatus: PASS\nFixes applied: 7"; close $_f
                set _f [open "$_outputs_dir/${stage_name}_summary.txt" w]
                puts $_f "${stage_name} Summary - $_ts\nNet changes: 23\nStatus: PASS"; close $_f
            }
            "init_compile" - "shaping" - "placement" - "create_power" - "place_pins" - "top_compile" - "timing_budget" - "commit_blocks" - "create_floorplan" - "fc_floorplan" - "fc_powerplan" - "fc_post_floorplan" {
                set _f [open "$_reports_dir/${stage_name}.rpt" w]
                puts $_f "${stage_name} - $_ts\nStatus: PASS"; close $_f
                set _f [open "$_outputs_dir/${stage_name}.enc" w]
                puts $_f "FCFP ${stage_name} checkpoint stub - $_ts"; close $_f
            }
        }

        set _out_count [llength [glob -nocomplain "$_outputs_dir/*"]]
        set _rpt_count [llength [glob -nocomplain "$_reports_dir/*"]]
        if {$_out_count > 0 || $_rpt_count > 0} {
            puts "INFO: \[TEST MODE\] Created dummy files: $_out_count outputs, $_rpt_count reports"
        }

        puts "INFO: $stage_name run completed \[TEST MODE\]"
    } else {
        if {![file exists $cmd_file]} {
            puts "ERROR: Command file not found: $cmd_file"
            exit 1
        }
        puts "INFO: Wrapper: $wrapper"
        submit_job $wrapper $flow_type $stage_name $node_name $work_dir
        puts "INFO: $stage_name run completed"
    }
}
