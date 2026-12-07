#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AL — open-source helpers (AL_GEN / AL_LAYOUT / AL_PV / AL_PEX / AL_ABSTRACT)
#
# Sourced by the AL command files of vendor opensource after oss_utils.tcl and
# oss_flow_utils.tcl. The command files run as Tcl drivers in the CBflow tool
# container (tool shell oss_tclsh) and exec Magic / KLayout / Netgen there
# (oss_exec_tool: tech(magic,rcfile), tech(netgen,setup), tech(klayout,drc))
# and python3 for AL/utils/oss/al_tool.py (checks, DRC waivers, LVS reference
# handling shared with the IP-pool hard-IP qualification) and the AL_GEN
# generators (glayout: CBFLOW_OSS_PYTHON_ANALOG).
# Config access / runners only — the Magic / KLayout / Netgen commands are
# written inline in the command files' flow_procs.
# ═══════════════════════════════════════════════════════════════════════════════

proc al_tool_script {} { return "$::env(CBFLOW_AL_DIR)/utils/oss/al_tool.py" }
proc al_py {log args} { oss_py $log [al_tool_script] {*}$args }

# Layout top cell: <arr>(oss,top), else the design.
proc al_top {} {
    set _t [oss_get_opt [oss_flow_arr] oss,top]
    return [expr {$_t ne "" ? $_t : $::design_name}]
}

# A staged input that may be absent (optional input node staged nothing):
# the file, or "" when none.
proc al_input_opt {type {pattern *}} {
    set _d "$::run_dir/work/$::FLOW_TYPE/${type}1/$type"
    set _f [lsort [lsearch -all -inline -not -regexp [glob -nocomplain -types {f l} -directory $_d $pattern] \
                       "/${type}_(detail\\.log|info\\.tcl)\$"]]
    if {![llength $_f]} { return "" }
    return [oss_input $type $pattern]
}

# Output of an upstream node of this run (by node type).
proc al_node_out {type file} { return "[cbflow_node_dir [oss_chain_node $type]]/outputs/$file" }

# Write a Magic script (list of commands + quit) and run it.
proc al_magic {name cmds} {
    set _script "$::WORK_DIR/$name.tcl"
    oss_write_file $_script "[join $cmds \n]\nquit -noprompt\n"
    oss_exec_tool magic $_script "$::REPORTS_DIR/$name.log"
}

# PASS / FAIL of a status file written by al_tool.py; FAIL raises <msg>.
proc al_gate {status msg {fail 1}} {
    set _fh [open $status]; set _s [string trim [read $_fh]]; close $_fh
    if {$_s ne "PASS"} {
        if {$fail} { error $msg }
        handle_warning "$msg — reported, flow continues"
    }
    return $_s
}

# PDK root of the active technology (tech(pdk_root)/<pdk>): the directory
# holding libs.tech / libs.ref — the parent of tech(magic,rcfile)'s libs.tech.
proc al_pdk {} {
    return [file dirname [file dirname [file dirname [oss_get tech magic,rcfile]]]]
}
