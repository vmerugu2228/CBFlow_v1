#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow RTL_SPEC — gen_collateral (opensource / container tclsh)
# Design collateral from the spec: SDC (clocks, IO delays, load), UPF (power
# domains), the RTL filelist (register block + designer RTL), the initial
# verification plan (XLS, rtl_spec(oss,vplan,generate)), the block diagrams
# (<design>.diagram.yaml next to the spec + the port symbol, SVG), and the RTL top
# checked against the spec's ports and memories (sv2v + yosys; memories /
# child blocks from the library tag as blackboxes; spec memories instantiated
# with their macro, memory macros declared in the spec and in the tag).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "RTL_SPEC"
set STAGE_NAME "gen_collateral"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_flow_utils.tcl"

set design_name [oss_get flow design_name]
set spec_tool "$::env(CBFLOW_RTL_DIR)/utils/oss/spec_tool.py"

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

flow_proc generate {
    global design_name
    set _sc "[cbflow_node_dir [oss_chain_node spec_check]]/outputs/spec.json"
    set _rg "[cbflow_node_dir [oss_chain_node gen_regs]]/outputs/regs"
    set _regs [expr {[file isdirectory $_rg] ? [list --regs $_rg] : {}}]
    oss_py "$::REPORTS_DIR/collateral.log" $::spec_tool sdc --spec $_sc -o [oss_stage_out design.sdc]
    set _fh [open $_sc]; set _sj [read $_fh]; close $_fh
    if {[regexp {"power":\s*\{} $_sj]} {
        oss_py "$::REPORTS_DIR/collateral.log" $::spec_tool upf --spec $_sc -o [oss_stage_out design.upf]
    }
    oss_py "$::REPORTS_DIR/collateral.log" $::spec_tool filelist --spec $_sc {*}$_regs -o [oss_stage_out design.f]
    if {[is_true [oss_get rtl_spec oss,vplan,generate]]} {
        oss_py "$::REPORTS_DIR/collateral.log" $::spec_tool vplan-init --spec $_sc -o [oss_stage_out vplan.xlsx]
    }
}

# Block diagrams (RTL/utils/oss/block_diagram.py, black and white, datasheet style):
# the figures of <spec dir>/<design>.diagram.yaml when the spec has one, and the
# block symbol from the spec ports — SVG, released to images/ (shown in SmartGrid)
flow_proc diagram {
    set _sc "[cbflow_node_dir [oss_chain_node spec_check]]/outputs/spec.json"
    oss_py "$::REPORTS_DIR/diagram.log" "$::env(CBFLOW_RTL_DIR)/utils/oss/block_diagram.py" \
        --spec $_sc --out [oss_stage_out diagrams]
    handle_info "block diagrams: [lmap _f [lsort [glob -nocomplain [oss_stage_out diagrams]/*.svg]] {file tail $_f}]"
}

flow_proc check_ports {
    global design_name
    set _sc "[cbflow_node_dir [oss_chain_node spec_check]]/outputs/spec.json"
    # sources + include dirs / defines of pool IPs (oss_filelist_read)
    set _fl [oss_filelist_read [oss_stage_out design.f]]
    # hard macros' behavioural models (`// cbflow: blackbox`): interface stubs only
    set _bbox [expr {[dict exists $_fl blackbox] ? [dict get $_fl blackbox] : {}}]
    set _files [lmap _s [dict get $_fl files] { expr {$_s in $_bbox ? [continue] : $_s} }]
    set _sv2v [lmap _x [oss_fl_args $_fl yosys_verilog] {string map {-I --incdir= -D --define=} $_x}]
    set _fh [open $_sc]; set _sj [read $_fh]; close $_fh
    if {![regexp {"top":\s*"([^"]+)"} $_sj -> _top]} { error "rtl.top missing in $_sc" }
    # memories / child blocks as blackboxes (port directions), then the RTL
    set _cmds {}
    foreach _m [oss_memory_files verilog] { lappend _cmds "read_verilog -lib $_m" }
    foreach _b [hier_children $design_name] { lappend _cmds "read_verilog -lib [dict get [hier_block_views $_b] netlist]" }
    # standard cells the RTL instantiates directly (e.g. a clock-gate binding): blackboxes
    # from the track's liberty (one corner: only pin directions matter here)
    set _corner [lindex [oss_get tech corners] 0]
    foreach _l [oss_trk lib,$_corner,timing] { lappend _cmds "read_liberty -lib $_l" }
    foreach _m $_bbox {
        set _stub "$::WORK_DIR/run/[file rootname [file tail $_m]].bb.v"
        oss_model_stub $_m $_stub
        lappend _cmds "read_verilog -lib -sv $_stub"
    }
    if {[lsearch -glob $_files */ip_pool/*] >= 0} {
        # pool IPs (full SystemVerilog, e.g. time literals): the slang front end, as SYNTH
        lappend _cmds "plugin -i slang" \
            "read_slang --ignore-initial --top $_top [join [oss_fl_args $_fl yosys_slang]] [join $_files]"
    } else {
        set _v "$::WORK_DIR/run/design_sv2v.v"
        oss_run "$::REPORTS_DIR/sv2v.log" sh -c "sv2v [join $_sv2v] [join $_files] > $_v"
        lappend _cmds "read_verilog $_v"
    }
    lappend _cmds "hierarchy -top $_top" "proc" "write_json $::WORK_DIR/run/design.json"
    oss_run "$::REPORTS_DIR/ports_yosys.log" yosys -q -p [join $_cmds "; "]
    oss_py "$::REPORTS_DIR/ports.log" $::spec_tool ports --spec $_sc --json "$::WORK_DIR/run/design.json" \
        --memory-macros {*}[oss_memory_cells] --report "$::REPORTS_DIR/ports.rpt"
}

oss_exec_all
exit
