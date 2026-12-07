#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AD (Analog Design) — open-source flow helpers
#
# Sourced by the vendor-opensource AD command files (AD_SPEC cace, AD_SCHEMATIC
# xschem, AD_SIM / AD_PEX_SIM ngspice, AD_MODEL iverilog) after utils.tcl,
# oss_utils.tcl and oss_flow_utils.tcl. Lookups only (paths, optional inputs,
# the CACE summary of a run, release copies of directories) — the tool commands
# stay inline in the command files' flow_procs. Nothing here carries a default:
# a missing config key is an error (oss_get).
# ═══════════════════════════════════════════════════════════════════════════════

# The AD helper script (AD/utils/oss/ad_tool.py).
proc ad_tool_py {} {
    if {![info exists ::env(CBFLOW_AD_DIR)] || $::env(CBFLOW_AD_DIR) eq ""} {
        error "CBFLOW_AD_DIR is not set — launch through bin/cbflow (global/bin/_cbflow_paths.sh exports it)"
    }
    return "$::env(CBFLOW_AD_DIR)/utils/oss/ad_tool.py"
}

# The input a flow's input node staged (file or directory), "" when the node
# staged nothing (an optional input: no key set, or no file in the release).
proc ad_optional_input {type} {
    set _d "$::run_dir/work/$::FLOW_TYPE/${type}1/$type"
    set _f [lsort [lsearch -all -inline -not -regexp [glob -nocomplain -directory $_d *] \
                       "/${type}_(detail\\.log|info\\.tcl)\$"]]
    if {[llength $_f] == 0} { return "" }
    if {[llength $_f] > 1} {
        error "input '$type': one file expected in $_d, found [join [lmap x $_f {file tail $x}] {, }]"
    }
    set _p [lindex $_f 0]
    while {[file type $_p] eq "link"} { set _p [file normalize [file join [file dirname $_p] [file readlink $_p]]] }
    return $_p
}

# A staged directory input (e.g. the xschem schematic directory).
proc ad_input_dir {type} {
    set _p [ad_optional_input $type]
    if {$_p eq "" || ![file isdirectory $_p]} {
        error "input '$type': a directory expected in $::run_dir/work/$::FLOW_TYPE/${type}1/$type (got '$_p')"
    }
    return $_p
}

# xschemrc for headless netlisting: the schematic directory's own, else the PDK's.
proc ad_xschemrc {sch_dir} {
    if {[file exists "$sch_dir/xschemrc"]} { return "$sch_dir/xschemrc" }
    set _rc [file join [oss_get tech pdk_root] [oss_get tech pdk] libs.tech xschem xschemrc]
    if {![file exists $_rc]} { error "no xschemrc in $sch_dir and none in the PDK ($_rc)" }
    return $_rc
}

# Newest CACE summary.md under a --run-path directory.
proc ad_cace_summary {runs_dir} {
    set _s [lsort -command {apply {{a b} {expr {[file mtime $a] - [file mtime $b]}}}} \
                [glob -nocomplain -directory $runs_dir */summary.md]]
    if {![llength $_s]} { error "no CACE summary.md under $runs_dir — CACE did not characterize (see the CACE log)" }
    return [lindex $_s end]
}

# Copy a directory's content into <release>/<subdir>/ (release machinery:
# real files, symlinks dereferenced; ::CBFlow::Release::copy_file per file).
proc ad_release_tree {src subdir {exclude {runs}}} {
    foreach _e [lsort [glob -nocomplain -directory $src *]] {
        set _t [file tail $_e]
        if {$_t in $exclude} continue
        if {[file isdirectory $_e]} {
            ad_release_tree $_e "$subdir/$_t" $exclude
        } else {
            ::CBFlow::Release::copy_file $_e $subdir $_t
        }
    }
}

# The release tag the current release_data node writes (after Release::init).
proc ad_release_tag {} { return $::CBFlow::Release::release_tag }
