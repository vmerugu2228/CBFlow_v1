#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AL_LAYOUT — stream (opensource / magic)
# Layout check-in, step 1: load the layout — a Magic .mag directory / .mag
# file (search path), a GDS (gds read) or an OASIS layout (KLayout converts it to
# GDS first) — list the top cell's ports and bounding box (outputs/ports.txt,
# bbox.txt), stream it out (outputs/<d>.gds, Magic `gds write`) and keep the
# Magic view (outputs/mag/: the .mag files, or `writeall` of a GDS input).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AL_LAYOUT"
set STAGE_NAME "stream"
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

# Load: the staged layout; an OASIS layout becomes GDS (KLayout)
flow_proc load_design {
    global design_name
    set ::al_cell [al_top]
    set ::al_src [oss_input layout]
    set ::al_mag "$::WORK_DIR/outputs/mag"
    file mkdir $::al_mag
    if {[string match -nocase *.oas $::al_src]} {
        set _gds "$::WORK_DIR/${::al_cell}_from_oas.gds"
        set _py "$::WORK_DIR/oas2gds.py"
        oss_write_file $_py "import pya\nly = pya.Layout(); ly.read('$::al_src')\nif ly.cell('$::al_cell') is None: raise SystemExit('top cell $::al_cell not in $::al_src')\nly.write('$_gds')\n"
        oss_exec_tool klayout $_py "$::REPORTS_DIR/oas2gds.log"
        set ::al_src $_gds
    }
}

# Magic: load, ports + bounding box, GDS stream-out, Magic view
flow_proc stream {
    global design_name
    set _c $::al_cell
    set _out "$::WORK_DIR/outputs"
    if {[file isdirectory $::al_src] || [string match -nocase *.mag $::al_src]} {
        set _dir [expr {[file isdirectory $::al_src] ? $::al_src : [file dirname $::al_src]}]
        if {![file exists "$_dir/$_c.mag"]} { error "layout $::al_src: no $_c.mag in $_dir (top cell: [oss_flow_arr](oss,top) or the design)" }
        set _load [list "addpath $_dir" "load $_c"]
        # the Magic view is the checked-in .mag files themselves
        foreach _m [glob -nocomplain -directory $_dir *.mag] { file copy -force $_m $::al_mag }
        set _keep {}
    } elseif {[regexp -nocase {\.(gds|gds2|gdsii|gds\.gz)$} $::al_src]} {
        set _load [list "gds read $::al_src" "load $_c"]
        set _keep [list "cd $::al_mag" "writeall force"]
    } else {
        error "layout $::al_src: expected a .mag directory, a .mag file, a GDS (.gds / .gds.gz) or an .oas"
    }
    al_magic stream [list {*}$_load \
        "select top cell" \
        "units microns" \
        "set _bb {}" \
        "catch { set _bb \[property FIXED_BBOX\] }" \
        "if {\[llength \$_bb\] != 4} { set _bb \[box values\] }" \
        "set _fh \[open $_out/bbox.txt w\]; puts \$_fh \$_bb; close \$_fh" \
        "set _ports {}" \
        "if {!\[catch {port first} _i\]} { while {\$_i >= 0} { lappend _ports \[port \$_i name\]; set _i \[port \$_i next\] } }" \
        "set _fh \[open $_out/ports.txt w\]; foreach _p \$_ports { puts \$_fh \$_p }; close \$_fh" \
        "gds write $_out/${design_name}.gds" \
        {*}$_keep]
    if {![file exists "$_out/${design_name}.gds"]} { error "Magic wrote no GDS (see $::REPORTS_DIR/stream.log)" }
    handle_info "streamed $_c -> $_out/${design_name}.gds ([llength [glob -nocomplain -directory $::al_mag *.mag]] Magic cell(s))"
}

oss_exec_all
exit
