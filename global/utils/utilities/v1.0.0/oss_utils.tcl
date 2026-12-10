#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow — open-source tool helpers (vendor "opensource")
#
# Sourced by the command files under cmds/<FLOW>/opensource/<tool>/ AFTER the
# standard bootstrap (config.tcl + setup.tcl). Works inside Yosys, OpenROAD
# and OpenSTA (all Tcl 8.6) and under plain tclsh in test mode.
#
# Every lookup reads the resolved config — tech(), project(), the MMMC
# analysis_views / node assignments, and the flow array. Missing keys are
# errors; nothing here carries a default. (Config files stay data-only — the
# procs live here.)
#
# Hierarchy: a design's children are `children` of flow(design_name) in
# project(design_hierarchy). Each child is consumed from the active library
# tag (project(lib_config_tag)) after its release was integrated with
# `library-manager add --category block`: tech(blocks), tech(block,<child>,
# lef|gds|netlist|lib,<lib_set>) — see hier_block_views.
# ═══════════════════════════════════════════════════════════════════════════════

# ── Mandatory config access ──────────────────────────────────────────────────
proc oss_get {arr key} {
    upvar #0 $arr _a
    if {![info exists _a($key)] || $_a($key) eq ""} {
        error "${arr}($key) is not set — required by the opensource flow"
    }
    return $_a($key)
}

proc oss_flow_arr {} { return [string tolower $::FLOW_TYPE] }

# Active track / metal stack, and a metal-stack-scoped tech key.
proc oss_track {} { return [oss_get project track_variant] }
proc oss_stack {} { return [oss_get project metal_stack] }
proc oss_ms {key} { return [oss_get tech "[oss_stack],$key"] }
proc oss_trk {key} { return [oss_get tech "[oss_track],$key"] }

# ── MMMC: corners for a node ────────────────────────────────────────────────
# One OpenROAD/OpenSTA corner per analysis view assigned to the node in
# mmmc_node_scenarios.tcl (single-mode designs: the view IS the corner).
# mmmc_node_scenarios.tcl keys nodes by stage name (place, cts, …); accept
# the node name (place1) too.
proc oss_node_views {node} {
    set _stage [string trimright $node 0123456789]
    set _v [get_node_scenarios $node all]
    if {[llength $_v] == 0} { set _v [get_node_scenarios $_stage all] }
    if {[llength $_v] == 0} {
        error "no MMMC scenarios assigned to node '$_stage' — add it with `cbflow flow mmmc-manager set-node --node $_stage`"
    }
    return $_v
}

proc oss_view_attr {view attr} {
    global analysis_views
    if {![info exists analysis_views($view)]} {
        error "analysis view '$view' is not defined in mmmc_config.tcl"
    }
    if {![dict exists $analysis_views($view) $attr]} {
        error "analysis view '$view' has no '$attr'"
    }
    return [dict get $analysis_views($view) $attr]
}

proc oss_lib_set_files {lib_set} {
    set _k "[oss_track],lib,$lib_set,timing"
    if {![info exists ::tech($_k)] || $::tech($_k) eq ""} {
        error "tech($_k) not set — lib set '$lib_set' is missing from the active library tag"
    }
    return $::tech($_k)
}

# ── Memory macros (library tag category memory) ─────────────────────────────
# A tag without memories has an empty tech(lef,memory); its gds / cdl keys may
# then be absent (tags generated before views were bundled).
proc oss_has_memories {} {
    return [expr {[info exists ::tech(lef,memory)] && [llength $::tech(lef,memory)] > 0}]
}
# tech(<kind>,memory): lef / gds / cdl / verilog files of the memory macros
proc oss_memory_files {kind} {
    if {![oss_has_memories]} { return {} }
    if {![info exists ::tech($kind,memory)] || [llength $::tech($kind,memory)] == 0} {
        error "tech($kind,memory) empty but the library tag has memory LEFs — re-run library-manager add --category memory"
    }
    return $::tech($kind,memory)
}
# Memory macro cell names (MACRO statements of the tag's memory LEFs)
proc oss_memory_cells {} {
    set _out {}
    foreach _l [oss_memory_files lef] {
        set _fh [open $_l]; set _t [read $_fh]; close $_fh
        foreach {_ _m} [regexp -all -inline -line {^\s*MACRO\s+(\S+)} $_t] { lappend _out $_m }
    }
    return [lsort -unique $_out]
}

# ── Hard macros (library tag categories memory / analog / ip / io) ──────────
# Every category's macros are read, placed, merged into the GDS, black-boxed
# in LVS / LEC and carried by the deliverables the way the memory macros are.
# Memory keeps its own keys (tech(memory,power_pins|ground_pins|lib_set_map));
# the other categories connect their supply pins through a per-cell map
#   tech(<cat>,pin_map,<cell>) {<pin> <class> ...}
# class power / ground = the design's primary supplies (UPF scope domain),
# any other class (e.g. power_3v3) = a net of project(pdn,extra_supplies).
# A category without macros has an empty tech(lef,<cat>) (or none at all):
# a memory-only tag gives exactly the memory lists.
proc oss_hard_macro_categories {} { return {memory analog ip io} }
proc oss_hard_macro_has {cat} {
    return [expr {[info exists ::tech(lef,$cat)] && [llength $::tech(lef,$cat)] > 0}]
}
# tech(<kind>,<cat>) over the categories that have macros (memory first);
# cats "" = every category
proc oss_hard_macro_files {kind {cats ""}} {
    if {$cats eq ""} { set cats [oss_hard_macro_categories] }
    set _out {}
    foreach _c $cats {
        if {$_c eq "memory"} { lappend _out {*}[oss_memory_files $kind]; continue }
        if {![oss_hard_macro_has $_c]} continue
        if {![info exists ::tech($kind,$_c)] || [llength $::tech($kind,$_c)] == 0} {
            error "tech($kind,$_c) empty but the library tag has $_c LEFs — re-run library-manager add --category $_c"
        }
        lappend _out {*}$::tech($kind,$_c)
    }
    return $_out
}
# Macro cell names of a category (MACRO statements of its LEFs)
proc oss_hard_macro_cells {cat} {
    if {$cat eq "memory"} { return [oss_memory_cells] }
    set _out {}
    foreach _l [oss_hard_macro_files lef $cat] {
        set _fh [open $_l]; set _t [read $_fh]; close $_fh
        foreach {_ _m} [regexp -all -inline -line {^\s*MACRO\s+(\S+)} $_t] { lappend _out $_m }
    }
    return [lsort -unique $_out]
}
# Category of a hard-macro master: the category whose LEFs declare it; a
# master no category declares (e.g. listed only in tech(<track>,lef)) is a
# memory macro, as before the categories were generalised.
proc oss_hard_macro_cat {cell} {
    global oss_hm_cat
    if {![info exists oss_hm_cat]} {
        set oss_hm_cat [dict create]
        foreach _c [lreverse [oss_hard_macro_categories]] {
            foreach _m [oss_hard_macro_cells $_c] { dict set oss_hm_cat $_m $_c }
        }
    }
    return [expr {[dict exists $oss_hm_cat $cell] ? [dict get $oss_hm_cat $cell] : "memory"}]
}
# Hard-macro instances of the loaded design (block masters that are not
# hierarchy children) of the given categories ("" = every category — the
# same set oss_memory_insts returns).
proc oss_hard_macro_insts {blocks {cats ""}} {
    set _out {}
    foreach _i [oss_memory_insts $blocks] {
        if {$cats eq "" || [oss_hard_macro_cat [[[[ord::get_db_block] findInst $_i] getMaster] getName]] in $cats} {
            lappend _out $_i
        }
    }
    return $_out
}
# Timing libs of the non-memory categories for a lib set: a category with
# tech(<cat>,lib_set_map) {<lib set> <corner> ...} reads tech(lib,<corner>,
# timing,<cat>); a category without one has no liberty — its macros are
# black boxes for OpenSTA / OpenROAD (no timing arcs through them).
proc oss_hard_macro_libs {lib_set} {
    set _out {}
    foreach _c [oss_hard_macro_categories] {
        if {$_c eq "memory" || ![oss_hard_macro_has $_c] || ![info exists ::tech($_c,lib_set_map)]} continue
        set _map $::tech($_c,lib_set_map)
        if {![dict exists $_map $lib_set]} { error "tech($_c,lib_set_map) has no entry for lib set '$lib_set'" }
        set _k "lib,[dict get $_map $lib_set],timing,$_c"
        if {![info exists ::tech($_k)] || [llength $::tech($_k)] == 0} { error "tech($_k) empty (tech($_c,lib_set_map): $lib_set)" }
        lappend _out {*}$::tech($_k)
    }
    return $_out
}
# Non-memory categories with macros but no timing model (black boxes)
proc oss_hard_macro_untimed {} {
    set _out {}
    foreach _c [oss_hard_macro_categories] {
        if {$_c ne "memory" && [oss_hard_macro_has $_c] && ![info exists ::tech($_c,lib_set_map)]} { lappend _out $_c }
    }
    return $_out
}
# project(pdn,extra_supplies) {<net> <class> ...}: supplies beyond the scope
# domain's primary pair that only hard-macro pins use (e.g. VDDA power_3v3
# VSSA ground_3v3). Optional: absent or {} = none.
proc oss_extra_supplies {} {
    if {![info exists ::project(pdn,extra_supplies)]} { return {} }
    set _d $::project(pdn,extra_supplies)
    if {[llength $_d] % 2} { error "project(pdn,extra_supplies) must be {<net> <class> ...}, got '$_d'" }
    foreach {_n _c} $_d {
        if {![regexp {^(power|ground)(_\w+)?$} $_c] || $_c in {power ground}} {
            error "project(pdn,extra_supplies): class '$_c' of $_n must be power_<tag> or ground_<tag> (power / ground are the primary supplies)"
        }
    }
    return $_d
}
# Supply-pin connections of every non-memory hard-macro instance:
# {inst cell pin net POWER|GROUND ...} from tech(<cat>,pin_map,<cell>).
# Errors: an instantiated cell without a pin map, a LEF POWER / GROUND pin
# the map leaves out, a class no supply carries.
proc oss_hm_connections {blocks vdd vss} {
    set _extra [oss_extra_supplies]
    set _out {}
    foreach _i [oss_hard_macro_insts $blocks {analog ip io}] {
        set _inst [[ord::get_db_block] findInst $_i]
        set _m [$_inst getMaster]
        set _cell [$_m getName]
        set _cat [oss_hard_macro_cat $_cell]
        set _k "$_cat,pin_map,$_cell"
        if {![info exists ::tech($_k)]} {
            error "hard macro $_i ($_cell, category $_cat): no supply pin map tech($_k) {<pin> <class> ...} in the tech config"
        }
        set _map $::tech($_k)
        foreach _mt [$_m getMTerms] {
            if {[$_mt getSigType] in {POWER GROUND} && ![dict exists $_map [$_mt getName]]} {
                error "tech($_k) does not map the $_cell supply pin [$_mt getName] (LEF USE [$_mt getSigType])"
            }
        }
        foreach {_p _cls} $_map {
            if {[$_m findMTerm $_p] eq "NULL"} { error "tech($_k): $_cell has no pin '$_p'" }
            switch -- $_cls {
                power   { set _n $vdd; set _t POWER }
                ground  { set _n $vss; set _t GROUND }
                default {
                    set _n ""
                    foreach {_en _ec} $_extra { if {$_ec eq $_cls} { set _n $_en } }
                    if {$_n eq ""} {
                        error "$_i ($_cell) pin $_p is class '$_cls' (tech($_k)) but no net of project(pdn,extra_supplies) {$_extra} carries it — add e.g. {VDDA power_3v3 VSSA ground_3v3}"
                    }
                    set _t [expr {[string match power* $_cls] ? "POWER" : "GROUND"}]
                }
            }
            lappend _out $_i $_cell $_p $_n $_t
        }
    }
    return $_out
}
# Global connections for those pins (before the generic std-cell rules: the
# first matching rule wins). A pin the netlist tied to a logical wire (RTL
# supply wires reach the macro as ordinary nets) is taken off it first, so the
# supply rule is what connects it. Returns {inst pin net ...} for the report.
proc oss_hm_global_connect {blocks vdd vss} {
    set _blk [ord::get_db_block]
    set _done {}
    foreach {_i _cell _p _n _t} [oss_hm_connections $blocks $vdd $vss] {
        set _net [$_blk findNet $_n]
        if {$_net eq "NULL"} {
            set _net [odb::dbNet_create $_blk $_n]
            handle_info "Hard-macro supply net $_n created"
        }
        if {![$_net isSpecial]} { $_net setSpecial }
        $_net setSigType $_t
        set _it [[$_blk findInst $_i] findITerm $_p]
        set _old [$_it getNet]
        if {$_old ne "NULL" && [$_old getName] ne $_n} {
            $_it disconnect
            handle_info "  $_i/$_p: off logical net [$_old getName] (supply pin -> $_n)"
        }
        add_global_connection -net $_n -inst_pattern "^[string map {. \\. [ \\[ ] \\]} $_i]\$" -pin_pattern "^${_p}\$" [expr {$_t eq "POWER" ? "-power" : "-ground"}]
        lappend _done $_i $_p $_n
    }
    return $_done
}
# Black-box stubs of the non-memory hard macros for Yosys (LEC), written to
# <out>: each cell's ports from its behavioural model (tech(verilog,<cat>);
# ANSI or non-ANSI declarations, `ifdef'd ports included). Its supply pins
# (tech(<cat>,pin_map,<cell>)) are declared outputs: the gate netlist leaves
# POWER / GROUND pins off and the RTL ties them to plain wires, so a supply pin
# must never become a compare point — as a black-box output it only drives
# its own wire. Returns <out>, or "" when the tag has no such macros.
proc oss_hard_macro_lec_stubs {out} {
    set _cats [lsearch -all -inline -not -exact [oss_hard_macro_categories] memory]
    set _cells {}
    foreach _c $_cats { foreach _m [oss_hard_macro_cells $_c] { lappend _cells $_m $_c } }
    if {![llength $_cells]} { return "" }
    set _fh [open $out w]
    puts $_fh "// hard-macro black boxes for LEC (oss_hard_macro_lec_stubs) — supply pins as outputs"
    foreach {_cell _cat} $_cells {
        set _src ""
        foreach _f [oss_hard_macro_files verilog $_cat] {
            set _h [open $_f]; set _t [read $_h]; close $_h
            regsub -all {//[^\n]*} $_t "" _t
            regsub -all {/\*.*?\*/} $_t "" _t
            regsub -all {`[^\n]*} $_t "" _t
            regsub -all {\mfunction\M.*?\mendfunction\M} $_t ";" _t
            regsub -all {\mtask\M.*?\mendtask\M} $_t ";" _t
            if {[regexp -indices "\\mmodule\[ \t\n\]+$_cell\\M" $_t _ix]} {
                set _e [string first endmodule $_t [lindex $_ix 1]]
                if {$_e < 0} { set _e [string length $_t] }
                set _src [string range $_t [expr {[lindex $_ix 1] + 1}] [expr {$_e - 1}]]
                break
            }
        }
        if {$_src eq ""} { close $_fh; error "hard macro $_cell: no 'module $_cell' in tech(verilog,$_cat) — LEC needs its interface" }
        set _map [expr {[info exists ::tech($_cat,pin_map,$_cell)] ? $::tech($_cat,pin_map,$_cell) : {}}]
        set _ports {}
        set _dir ""; set _rng ""
        foreach _tok [regexp -all -inline {[^,;()]+|[,;()]} $_src] {
            if {$_tok eq ";"} { set _dir ""; continue }
            if {$_tok in {, ( )}} continue
            set _t [string trim $_tok]
            if {$_t eq ""} continue
            if {[regexp {^(input|output|inout)\M\s*(.*)$} $_t -> _d _rest]} {
                set _dir $_d; set _rng ""
                regexp {\[[^\]]*\]} $_rest _rng
                regsub -all {\[[^\]]*\]} $_rest " " _rest
                set _n [lindex [regexp -all -inline {\w+} $_rest] end]
            } elseif {$_dir ne "" && [regexp {^\w+$} $_t]} {
                set _n $_t
            } else {
                set _dir ""; continue
            }
            if {$_n eq "" || [dict exists $_ports $_n]} continue
            dict set _ports $_n [list [expr {[dict exists $_map $_n] ? "output" : $_dir}] $_rng]
        }
        if {![dict size $_ports]} { close $_fh; error "hard macro $_cell: no ports parsed from its model (tech(verilog,$_cat))" }
        puts $_fh "(* blackbox *)\nmodule $_cell ([join [dict keys $_ports] {, }]);"
        dict for {_n _v} $_ports { puts $_fh "  [lindex $_v 0] [lindex $_v 1] $_n;" }
        puts $_fh "endmodule"
    }
    close $_fh
    return $out
}
# OpenRCX extraction of one RC corner (after define_process_corner): the
# corner's deck tech(rcx,<rc>,openrcx), then its scaling
# tech(rcx,<rc>,openrcx_adjust) {res <f> cc <f> gndc <f>} when declared.
proc oss_rcx_extract {rc} {
    extract_parasitics -ext_model_file [oss_get tech rcx,$rc,openrcx]
    if {[info exists ::tech(rcx,$rc,openrcx_adjust)] && $::tech(rcx,$rc,openrcx_adjust) ne ""} {
        set _a $::tech(rcx,$rc,openrcx_adjust)
        adjust_rc -res_factor [dict get $_a res] -cc_factor [dict get $_a cc] -gndc_factor [dict get $_a gndc]
        handle_info "RC corner $rc: adjust_rc res [dict get $_a res] cc [dict get $_a cc] gndc [dict get $_a gndc]"
    }
}
# Sanity of a written SPEF: a routed design has coupling capacitance — none,
# or every coupling cap 0, means the deck gave no capacitance (deck / OpenRCX
# mismatch): an error, not a silently optimistic timing signoff.
proc oss_spef_check {spef rc} {
    set _fh [open $spef]
    set _in 0; set _cc 0; set _nz 0
    while {[gets $_fh _l] >= 0} {
        if {[string match {\*CAP*} $_l]} { set _in 1; continue }
        if {[string match {\*RES*} $_l] || [string match {\*END*} $_l]} { set _in 0; continue }
        if {$_in && [llength $_l] == 4} {
            incr _cc
            if {[lindex $_l 3] != 0} { incr _nz; break }
        }
    }
    close $_fh
    if {$_cc == 0 || $_nz == 0} {
        error "SPEF $rc ($spef): no coupling capacitance ($_cc coupling entries, all 0) — the extraction deck tech(rcx,$rc,openrcx) gave no capacitance"
    }
}
# Memory timing libs for a standard-cell lib set (tech(memory,lib_set_map))
proc oss_memory_libs {lib_set} {
    if {![oss_has_memories]} { return {} }
    set _map [oss_get tech memory,lib_set_map]
    if {![dict exists $_map $lib_set]} {
        error "tech(memory,lib_set_map) has no entry for lib set '$lib_set'"
    }
    set _c [dict get $_map $lib_set]
    if {![info exists ::tech(lib,$_c,timing,memory)] || [llength $::tech(lib,$_c,timing,memory)] == 0} {
        error "tech(lib,$_c,timing,memory) empty (tech(memory,lib_set_map): $lib_set -> $_c)"
    }
    return $::tech(lib,$_c,timing,memory)
}
# Memory macro instances of the loaded design (hard blocks that are not
# hierarchy children)
proc oss_memory_insts {blocks} {
    set _child {}
    foreach _b $blocks { lappend _child {*}[oss_block_insts $_b] }
    set _out {}
    foreach _i [[ord::get_db_block] getInsts] {
        if {[[$_i getMaster] isBlock] && [$_i getName] ni $_child} { lappend _out [$_i getName] }
    }
    return $_out
}

# Lib sets used by a node (unique, in view order).
proc oss_node_lib_sets {node} {
    set _out {}
    foreach _v [oss_node_views $node] {
        set _ls [oss_view_attr $_v lib_set_ref]
        if {[lsearch -exact $_out $_ls] < 0} { lappend _out $_ls }
    }
    return $_out
}

# ── Physical views (OpenROAD) ───────────────────────────────────────────────
# Cell LEFs: the track's, then the hard macros' (memory, analog, ip, io) —
# each file once (a library tag's combined tech(<track>,lef) may already list
# the macros).
proc oss_cell_lefs {} {
    set _out {}
    foreach _l [concat [oss_trk lef] [oss_hard_macro_files lef]] {
        if {[lsearch -exact $_out $_l] < 0} { lappend _out $_l }
    }
    return $_out
}
proc oss_read_lefs {{blocks {}}} {
    read_lef [oss_ms "[oss_track],lef_tech"]
    foreach _l [oss_cell_lefs] { read_lef $_l }
    foreach _b $blocks { read_lef [dict get [hier_block_views $_b] lef] }
}

# define_corners + read_liberty for every view of the node; child timing
# models are read per corner from the child's lib for that view's lib set.
proc oss_read_corners {node {blocks {}}} {
    set _views [oss_node_views $node]
    define_corners {*}$_views
    foreach _v $_views {
        set _ls [oss_view_attr $_v lib_set_ref]
        foreach _lib [oss_lib_set_files $_ls] { read_liberty -corner $_v $_lib }
        foreach _lib [oss_memory_libs $_ls] { read_liberty -corner $_v $_lib }
        foreach _lib [oss_hard_macro_libs $_ls] { read_liberty -corner $_v $_lib }
        foreach _b $blocks {
            read_liberty -corner $_v [hier_block_lib [hier_block_views $_b] $_b $_ls]
        }
    }
    set _bb [oss_hard_macro_untimed]
    if {[llength $_bb]} {
        handle_info "hard macros without liberty (categories $_bb): black boxes — no timing arcs through them"
    }
    return $_views
}

# Placement-stage wire RC from the metal stack's representative layers.
proc oss_set_wire_rc {} {
    set_wire_rc -signal -layer [oss_ms wire_rc_signal_layer]
    set_wire_rc -clock  -layer [oss_ms wire_rc_clock_layer]
}

proc oss_make_tracks {} {
    set _f [oss_ms tracks_file]
    set _fh [open $_f]
    set _trk [dict create]
    foreach _line [split [read $_fh] "\n"] {
        if {[llength $_line] == 4} {
            dict set _trk [lindex $_line 0] [lindex $_line 1] [lrange $_line 2 3]
        }
    }
    close $_fh
    foreach _l [oss_ms metal_layers] {
        if {![dict exists $_trk $_l X] || ![dict exists $_trk $_l Y]} {
            error "tracks file $_f has no X/Y entry for layer $_l"
        }
        lassign [dict get $_trk $_l X] _xo _xp
        lassign [dict get $_trk $_l Y] _yo _yp
        make_tracks $_l -x_offset $_xo -x_pitch $_xp -y_offset $_yo -y_pitch $_yp
    }
}

# Power grid by hierarchy position (design_hierarchy parent/children).
# Rails: met1 follow-pins of the design's primary supplies (UPF scope domain).
#   leaf with a parent (DL3)  vertical straps (primary nets), extended to the
#                             die edge                          pins: vertical
#   middle (DL2)              vertical straps (primary) + horizontal straps
#                             cycling project(power,rail_nets) edge to edge;
#                             via-only macro grid on each DL3 child's pins
#                                                               pins: horizontal
#   top (DL1)                 same horizontal cycle; DL2 children are reached
#                             by oss_bridge_rails (straps over their same-net
#                             pins, ring ties for the switched rails)
#                                                               pins: horizontal
#   standalone                vertical + horizontal straps      pins: horizontal
# A child's switched rail reaches it as a secondary power net of the core
# domain. The horizontal cycle is identical in every block, so DL2 macros
# placed on the cycle pitch (oss_rail_pitch) line up with the DL1 straps.
proc oss_rail_pitch {} {
    lassign [oss_ms pdn_strap_h] _l _w _pitch _off
    return [expr {($_pitch / 2.0) * [llength [oss_get project power,rail_nets]]}]
}

proc oss_pdn {design blocks} {
    global oss_upf
    set _parent [dict get [dict get [oss_get project design_hierarchy] $design] parent]
    set _td  $oss_upf(top_domain)
    set _vdd $oss_upf(power,$_td)
    set _vss $oss_upf(ground,$_td)
    set _rail [oss_ms pdn_rail_layer]
    lassign [oss_ms pdn_strap_v] _lv _wv _pv _ov
    lassign [oss_ms pdn_strap_h] _lh _wh _ph _oh
    set _leaf   [expr {[llength $blocks] == 0}]
    set _pos [expr {$_parent ne "" ? ($_leaf ? "leaf" : "middle") : ($_leaf ? "standalone" : "top")}]
    # A leaf with memory macros: their power pins sit on the vertical-strap
    # layer inside the macro, so the leaf draws its own horizontal straps
    # (primary supplies) over them and exports those to the parent instead.
    set _mems [oss_memory_insts $blocks]
    if {$_pos eq "leaf" && [llength $_mems] > 0} { set _pos leaf_mem }

    set _hnets [list $_vdd $_vss]
    set _hpitch $_ph
    set _created {}
    if {$_pos in {middle top}} {
        set _hnets [oss_get project power,rail_nets]
        set _hpitch [oss_rail_pitch]
        foreach _n $_hnets {
            if {[[ord::get_db_block] findNet $_n] eq "NULL"} {
                set _net [odb::dbNet_create [ord::get_db_block] $_n]
                $_net setSpecial
                $_net setSigType [expr {$_n eq $_vss ? "GROUND" : "POWER"}]
                lappend _created $_n
                handle_info "PDN: feedthrough rail $_n created"
            }
        }
    }
    set _secondary [lsearch -all -inline -not -regexp $_hnets "^($_vdd|$_vss)\$"]
    if {[llength $_secondary] > 0} {
        set_voltage_domain -power $_vdd -ground $_vss -secondary_power $_secondary
    } else {
        set_voltage_domain -power $_vdd -ground $_vss
    }

    set _pins [dict get {leaf {v} leaf_mem {h} middle {h} top {h} standalone {h}} $_pos]
    set _pins [string map [list v $_lv h $_lh] $_pins]
    if {$_pins ne ""} {
        define_pdn_grid -name stdcell -pins $_pins
    } else {
        define_pdn_grid -name stdcell
    }
    add_pdn_stripe -layer $_rail -width [oss_ms pdn_rail_width] -followpins -nets [list $_vdd $_vss]
    set _vext [expr {$_pos eq "leaf" ? "-extend_to_boundary" : ""}]
    add_pdn_stripe -layer $_lv -width $_wv -pitch $_pv -offset $_ov -nets [list $_vdd $_vss] {*}$_vext
    add_pdn_connect -layers [list $_rail $_lv]
    if {$_pos ne "leaf"} {
        set _hext [expr {$_pos in {middle leaf_mem} ? "-extend_to_boundary" : ""}]
        add_pdn_stripe -layer $_lh -width $_wh -pitch $_hpitch -offset $_oh -nets $_hnets {*}$_hext
        add_pdn_connect -layers [list $_lv $_lh]
    }
    # Leaf children (vertical pins): via-only macro grid onto their pins.
    # Children with horizontal pins (DL2): rail bridge after pdngen.
    set _bridge {}
    set _halo [oss_get [oss_flow_arr] oss,macro,halo]
    foreach _b $blocks {
        if {[llength [hier_children $_b]] > 0} { lappend _bridge {*}[oss_block_insts $_b]; continue }
        foreach _inst [oss_block_insts $_b] {
            define_pdn_grid -macro -instances $_inst -name "macro_$_inst" -halo [list $_halo $_halo $_halo $_halo]
            add_pdn_connect -grid "macro_$_inst" -layers [list $_lv $_lh]
        }
    }
    # Memory macros: via-only grid from the horizontal straps onto their pins
    # (the other hard-macro categories get dedicated straps after pdngen:
    # oss_pdn_hard_macros)
    foreach _inst [oss_hard_macro_insts $blocks memory] {
        define_pdn_grid -macro -instances $_inst -name "mem_$_inst" -halo [list $_halo $_halo $_halo $_halo]
        add_pdn_connect -grid "mem_$_inst" -layers [list $_lv $_lh]
    }
    set _nmem [llength [oss_hard_macro_insts $blocks memory]]
    if {$_nmem > 0} { handle_info "PDN: $_nmem memory macro(s) hooked from $_lh" }
    pdngen
    # A feedthrough rail nothing in this block connects to gets no shapes from
    # pdngen; drop it (and its shapeless terminal) instead of exporting an
    # unplaced pin. The parent's rail bridge routes around this block.
    foreach _n $_created {
        set _net [[ord::get_db_block] findNet $_n]
        if {$_net eq "NULL" || [llength [$_net getSWires]] > 0} continue
        foreach _bt [$_net getBTerms] { odb::dbBTerm_destroy $_bt }
        odb::dbNet_destroy $_net
        set _hnets [lsearch -all -inline -not -exact $_hnets $_n]
        handle_info "PDN: feedthrough rail $_n has no shapes in this block — removed"
    }
    if {[llength $_bridge] > 0} { oss_bridge_rails [list $_vdd $_vss] $_bridge }
    return [list position $_pos pins $_pins rails $_hnets]
}

# Rail bridge (top / middle blocks whose children export horizontal-strap
# pins, i.e. DL2 macros): pdngen keeps its straps a spacing away from every
# macro and prunes rails no standard cell uses. Draw the full rail cycle on
# the horizontal-strap layer edge to edge instead: every slot k carries
# rail_nets[k mod n] at y = core_y0 + offset + k * (pitch/2). Over a DL2 macro
# placed on oss_rail_pitch the strap lands exactly on the macro's same-net
# pin; where the macro has no pin of that net at that y (rails pruned inside
# it) the strap is cut around the macro instead. pdngen's own straps are
# overlapped by identical same-net shapes. Each strap that reaches the die
# edge gets a pin there (the block's supply ports / the chip's supplies).
proc oss_bridge_rails {primary macros} {
    set _blk [ord::get_db_block]
    set _tech [ord::get_db_tech]
    set _dbu [$_tech getDbUnitsPerMicron]
    lassign [oss_ms pdn_strap_h] _ln _w _pitch _off
    set _layer [$_tech findLayer $_ln]
    set _nets [oss_get project power,rail_nets]
    set _n [llength $_nets]
    set _step [expr {round($_pitch / 2.0 * $_dbu)}]
    set _hw [expr {round($_w * $_dbu / 2.0)}]
    set _core [$_blk getCoreArea]
    set _die  [$_blk getDieArea]
    set _x0 [$_die xMin]; set _x1 [$_die xMax]
    set _pinlen [expr {round(2.0 * $_dbu)}]
    set _gap [expr {round(2.0 * $_dbu)}]

    # Same-layer power pins of each DL2 macro: pin(<inst>,<net>,<y>) = 1
    set _boxes {}
    foreach _inst $macros {
        set _i [$_blk findInst $_inst]
        if {[$_i getOrient] ne "R0"} { error "rail bridge supports R0 macros only ($_inst is [$_i getOrient])" }
        lassign [$_i getLocation] _ix _iy
        set _bb [$_i getBBox]
        lappend _boxes [list $_inst [$_bb xMin] [$_bb yMin] [$_bb xMax] [$_bb yMax]]
        foreach _it [$_i getITerms] {
            set _nt [$_it getNet]
            if {$_nt eq "NULL" || [$_nt getSigType] ni {POWER GROUND}} continue
            foreach _mp [[$_it getMTerm] getMPins] {
                foreach _g [$_mp getGeometry] {
                    if {[$_g getTechLayer] ne $_layer} continue
                    set _pin($_inst,[$_nt getName],[expr {$_iy + ([$_g yMin] + [$_g yMax]) / 2}]) 1
                }
            }
        }
    }

    set _k 0
    set _cnt 0
    for {set _y [expr {[$_core yMin] + round($_off * $_dbu)}]} {$_y + $_hw <= [$_core yMax]} {incr _y $_step} {
        set _netname [lindex $_nets [expr {$_k % $_n}]]
        incr _k
        set _net [$_blk findNet $_netname]
        if {$_net eq "NULL"} continue
        # Segments of [die x0, die x1] minus the macros this strap may not cross.
        set _segs [list [list $_x0 $_x1]]
        foreach _b $_boxes {
            lassign $_b _inst _bx0 _by0 _bx1 _by1
            if {$_y + $_hw <= $_by0 || $_y - $_hw >= $_by1} continue
            if {[info exists _pin($_inst,$_netname,$_y)]} continue
            set _new {}
            foreach _sg $_segs {
                lassign $_sg _a _b2
                if {$_b2 <= $_bx0 - $_gap || $_a >= $_bx1 + $_gap} { lappend _new $_sg; continue }
                if {$_a < $_bx0 - $_gap} { lappend _new [list $_a [expr {$_bx0 - $_gap}]] }
                if {$_b2 > $_bx1 + $_gap} { lappend _new [list [expr {$_bx1 + $_gap}] $_b2] }
            }
            set _segs $_new
        }
        set _sw [odb::dbSWire_create $_net "ROUTED"]
        foreach _sg $_segs {
            odb::dbSBox_create $_sw $_layer [lindex $_sg 0] [expr {$_y - $_hw}] [lindex $_sg 1] [expr {$_y + $_hw}] "STRIPE"
        }
        set _bt [$_blk findBTerm $_netname]
        if {$_bt eq "NULL"} {
            set _bt [odb::dbBTerm_create $_net $_netname]
            $_bt setSigType [$_net getSigType]
            $_bt setIoType INOUT
            $_bt setSpecial
        }
        foreach _sg $_segs {
            lassign $_sg _a _b2
            if {$_a == $_x0} {
                set _bp [odb::dbBPin_create $_bt]; $_bp setPlacementStatus FIRM
                odb::dbBox_create $_bp $_layer $_x0 [expr {$_y - $_hw}] [expr {$_x0 + $_pinlen}] [expr {$_y + $_hw}]
            }
            if {$_b2 == $_x1} {
                set _bp [odb::dbBPin_create $_bt]; $_bp setPlacementStatus FIRM
                odb::dbBox_create $_bp $_layer [expr {$_x1 - $_pinlen}] [expr {$_y - $_hw}] $_x1 [expr {$_y + $_hw}]
            }
        }
        lappend _ys($_netname) $_y
        incr _cnt
    }
    handle_info "PDN: rail bridge — $_cnt full-width $_ln straps cycling {$_nets}"

    # Rails pdngen does not mesh (the switched ones, which no standard cell of
    # this block uses) get tied together like a ring: one vertical strap per
    # rail in the left and right die margins, with a via onto each of that
    # rail's own horizontal straps only.
    lassign [oss_ms pdn_strap_v] _lvn _wv
    set _lv [$_tech findLayer $_lvn]
    set _via ""
    foreach _v [$_tech getVias] {
        if {[$_v getBottomLayer] eq $_lv && [$_v getTopLayer] eq $_layer} { set _via $_v; break }
    }
    if {$_via eq ""} { error "no $_lvn -> $_ln via in the tech LEF" }
    set _hv [expr {round($_wv * $_dbu / 2.0)}]
    set _pitchv [expr {round(($_wv + 1.4) * $_dbu)}]
    set _i 0
    foreach _netname $_nets {
        if {$_netname in $primary || ![info exists _ys($_netname)]} continue
        set _net [$_blk findNet $_netname]
        set _ylo [expr {[lindex $_ys($_netname) 0] - $_hw}]
        set _yhi [expr {[lindex $_ys($_netname) end] + $_hw}]
        set _off [expr {round(1.0 * $_dbu) + $_hv + $_i * $_pitchv}]
        incr _i
        foreach _xc [list [expr {$_x0 + $_off}] [expr {$_x1 - $_off}]] {
            if {($_xc + $_hv > [$_core xMin] && $_xc - $_hv < [$_core xMax])} {
                error "die margin too small for the rail ties ($_netname) — increase oss,fp,core_margin"
            }
            set _sw [odb::dbSWire_create $_net "ROUTED"]
            odb::dbSBox_create $_sw $_lv [expr {$_xc - $_hv}] $_ylo [expr {$_xc + $_hv}] $_yhi "RING"
            foreach _y $_ys($_netname) { odb::dbSBox_create $_sw $_via $_xc $_y "RING" }
        }
    }
    if {$_i > 0} { handle_info "PDN: rail ties on $_lvn for $_i switched rail(s)" }
}

# ── Non-memory hard macros (analog / ip / io): keep-out + supply straps ────
# Runs after pdngen (oss_fp_power). Memory macros keep their pdngen macro grid.
#  1. Keep-out = macro bbox + <flow>(oss,macro,halo): every special-net shape
#     pdngen drew inside it is removed (straps cut — slivers narrower than the
#     strap dropped —, vias inside removed). The macro's own geometry stays.
#  2. Every supply pin of tech(<cat>,pin_map,<cell>) gets a dedicated strap:
#     a stub on the pin's layer from the pin across the macro edge to the
#     middle of the halo (a side whose corridor is clear of the macro's own
#     obstructions / other pins on that layer), a via stack there, then a
#     strap on the PDN strap layer of that direction (left / right:
#     pdn_strap_h, bottom / top: pdn_strap_v; the strap's width):
#       primary supply (class power / ground): to the nearest same-net core
#         strap of the other strap layer beyond the keep-out, via onto it;
#       extra supply (project(pdn,extra_supplies)): to the die edge
#         <flow>(oss,pdn,extra_supply_edge) left|right|bottom|top|nearest
#         (nearest = the die edge nearest the macro), with a block pin there
#         — the supply's top-level port (special net, LVS port).
#     The strap takes the free track nearest the pin (other nets' special
#     shapes / IO pins on that layer + spacing; never across another macro's
#     keep-out), joined to the stub by a jog on the other strap layer inside
#     the halo when it is off the pin's span. One strap per pin (a pin's LEF
#     PORTs are connected inside the macro); single-cut vias.
#  Report: reports/hard_macro_power.rpt.
proc oss_rect_overlap {a b} {
    lassign $a ax0 ay0 ax1 ay1
    lassign $b bx0 by0 bx1 by1
    return [expr {$ax0 < $bx1 && $bx0 < $ax1 && $ay0 < $by1 && $by0 < $ay1}]
}
proc oss_rect_bloat {r d} {
    lassign $r x0 y0 x1 y1
    return [list [expr {$x0 - $d}] [expr {$y0 - $d}] [expr {$x1 + $d}] [expr {$y1 + $d}]]
}
# a minus b: up to four rectangles (left / right full height, bottom / top between)
proc oss_rect_subtract {a b} {
    if {![oss_rect_overlap $a $b]} { return [list $a] }
    lassign $a ax0 ay0 ax1 ay1
    lassign $b bx0 by0 bx1 by1
    set _out {}
    if {$ax0 < $bx0} { lappend _out [list $ax0 $ay0 $bx0 $ay1] }
    if {$ax1 > $bx1} { lappend _out [list $bx1 $ay0 $ax1 $ay1] }
    set _mx0 [expr {max($ax0, $bx0)}]; set _mx1 [expr {min($ax1, $bx1)}]
    if {$ay0 < $by0} { lappend _out [list $_mx0 $ay0 $_mx1 $by0] }
    if {$ay1 > $by1} { lappend _out [list $_mx0 $by1 $_mx1 $ay1] }
    return $_out
}
# Master rectangle -> placed rectangle (R0 / MX / MY / R180)
proc oss_hm_xform {inst r} {
    set _bb [$inst getBBox]
    set _m [$inst getMaster]
    set W [$_m getWidth]; set H [$_m getHeight]
    lassign $r a b c d
    set x0 [$_bb xMin]; set y0 [$_bb yMin]
    switch -- [$inst getOrient] {
        R0   { return [list [expr {$x0+$a}] [expr {$y0+$b}] [expr {$x0+$c}] [expr {$y0+$d}]] }
        MX   { return [list [expr {$x0+$a}] [expr {$y0+$H-$d}] [expr {$x0+$c}] [expr {$y0+$H-$b}]] }
        MY   { return [list [expr {$x0+$W-$c}] [expr {$y0+$b}] [expr {$x0+$W-$a}] [expr {$y0+$d}]] }
        R180 { return [list [expr {$x0+$W-$c}] [expr {$y0+$H-$d}] [expr {$x0+$W-$a}] [expr {$y0+$H-$b}]] }
        default { error "hard macro [$inst getName]: orientation [$inst getOrient] not supported by the supply straps (R0 MX MY R180)" }
    }
}
# Single-cut via stack between two routing layers at (x, y) on swire sw
proc oss_hm_via_stack {sw la lb x y} {
    global oss_hm_vias
    set _tech [ord::get_db_tech]
    set _a [[$_tech findLayer $la] getRoutingLevel]
    set _b [[$_tech findLayer $lb] getRoutingLevel]
    set _out {}
    for {set _l [expr {min($_a, $_b)}]} {$_l < max($_a, $_b)} {incr _l} {
        if {![info exists oss_hm_vias($_l)]} {
            set _bot [$_tech findRoutingLayer $_l]; set _top [$_tech findRoutingLayer [expr {$_l + 1}]]
            foreach _v [$_tech getVias] {
                if {[$_v getBottomLayer] eq $_bot && [$_v getTopLayer] eq $_top} { set oss_hm_vias($_l) $_v; break }
            }
            if {![info exists oss_hm_vias($_l)]} { error "no [$_bot getName] -> [$_top getName] via in the tech LEF" }
        }
        lappend _out [odb::dbSBox_create $sw $oss_hm_vias($_l) $x $y "STRIPE"]
    }
    return $_out
}
proc oss_pdn_hard_macros {blocks} {
    global oss_upf
    set _insts [oss_hard_macro_insts $blocks {analog ip io}]
    if {[llength $_insts] == 0} return
    set _blk  [ord::get_db_block]
    set _tech [ord::get_db_tech]
    set _dbu  [$_tech getDbUnitsPerMicron]
    set _arr  [oss_flow_arr]
    set _td   $oss_upf(top_domain)
    set _vdd  $oss_upf(power,$_td)
    set _vss  $oss_upf(ground,$_td)
    set _halo [expr {round([oss_get $_arr oss,macro,halo] * $_dbu)}]
    lassign [oss_ms pdn_strap_v] _lvn _wv _pv
    lassign [oss_ms pdn_strap_h] _lhn _wh _ph
    set _wv [expr {round($_wv * $_dbu)}]; set _wh [expr {round($_wh * $_dbu)}]
    set _sp($_lvn) [[$_tech findLayer $_lvn] getSpacing]
    set _sp($_lhn) [[$_tech findLayer $_lhn] getSpacing]
    set _wmax [expr {max($_wv, $_wh)}]
    set _smax [expr {max($_sp($_lvn), $_sp($_lhn))}]
    set _h2 [expr {$_halo / 2}]
    if {$_h2 < $_wmax / 2 + $_smax || $_halo - $_h2 < $_wmax / 2 + $_smax} {
        error "${_arr}(oss,macro,halo) [oss_get $_arr oss,macro,halo] um too small for the hard-macro supply straps (needs >= [expr {($_wmax + 2 * $_smax) / double($_dbu)}] um)"
    }
    set _die [$_blk getDieArea]
    set _D [list [$_die xMin] [$_die yMin] [$_die xMax] [$_die yMax]]
    set _extra [oss_extra_supplies]
    set _edge ""
    if {[llength $_extra]} {
        set _edge [oss_fp_opt oss,pdn,extra_supply_edge]
        if {$_edge ni {left right bottom top nearest}} {
            error "${_arr}(oss,pdn,extra_supply_edge) must be left|right|bottom|top|nearest with project(pdn,extra_supplies) {$_extra}, got '$_edge'"
        }
    }

    # 1. keep-outs; clear pdngen's shapes inside the non-memory ones
    set _ko [dict create]
    foreach _i [$_blk getInsts] {
        if {![[$_i getMaster] isBlock]} continue
        set _b [$_i getBBox]
        dict set _ko [$_i getName] [oss_rect_bloat [list [$_b xMin] [$_b yMin] [$_b xMax] [$_b yMax]] $_halo]
    }
    set _clr [lmap _i $_insts {dict get $_ko $_i}]
    set _ncut 0
    foreach _n [$_blk getNets] {
        if {![$_n isSpecial]} continue
        foreach _sw [$_n getSWires] {
            foreach _sb [$_sw getWires] {
                set _r [list [$_sb xMin] [$_sb yMin] [$_sb xMax] [$_sb yMax]]
                # vias: also within a strap width of the keep-out (a strap
                # straddling its edge is dropped as a sliver; its vias with it)
                # (pdngen's via-stack fill — DRCFILL pads — goes the same way)
                if {[$_sb isVia] || [$_sb getWireShapeType] ni {STRIPE FOLLOWPIN RING}} {
                    foreach _k $_clr {
                        if {[oss_rect_overlap $_r [oss_rect_bloat $_k $_wmax]]} { odb::dbSBox_destroy $_sb; incr _ncut; break }
                    }
                    continue
                }
                set _hit [lmap _k $_clr {expr {[oss_rect_overlap $_r $_k] ? $_k : [continue]}}]
                if {![llength $_hit]} continue
                incr _ncut
                set _layer [$_sb getTechLayer]
                set _type  [$_sb getWireShapeType]
                set _w [expr {min([lindex $_r 2] - [lindex $_r 0], [lindex $_r 3] - [lindex $_r 1])}]
                set _pieces [list $_r]
                foreach _k $_hit {
                    set _np {}
                    foreach _p $_pieces { lappend _np {*}[oss_rect_subtract $_p $_k] }
                    set _pieces $_np
                }
                odb::dbSBox_destroy $_sb
                foreach _p $_pieces {
                    lassign $_p _x0 _y0 _x1 _y1
                    if {min($_x1 - $_x0, $_y1 - $_y0) < $_w} continue
                    odb::dbSBox_create $_sw $_layer $_x0 $_y0 $_x1 $_y1 $_type
                }
            }
        }
    }
    # pdngen's block pins are whole strap shapes (-pins): clip them the same way
    foreach _bt [$_blk getBTerms] {
        if {[$_bt getSigType] ni {POWER GROUND}} continue
        foreach _bp [$_bt getBPins] {
            set _boxes {}; set _hitp 0
            foreach _bx [$_bp getBoxes] {
                set _r [list [$_bx xMin] [$_bx yMin] [$_bx xMax] [$_bx yMax]]
                set _w [expr {min([lindex $_r 2] - [lindex $_r 0], [lindex $_r 3] - [lindex $_r 1])}]
                set _pieces [list $_r]
                foreach _k $_clr {
                    if {![oss_rect_overlap $_r $_k]} continue
                    set _hitp 1
                    set _np {}
                    foreach _p $_pieces { lappend _np {*}[oss_rect_subtract $_p $_k] }
                    set _pieces $_np
                }
                foreach _p $_pieces {
                    if {min([lindex $_p 2] - [lindex $_p 0], [lindex $_p 3] - [lindex $_p 1]) >= $_w} { lappend _boxes [list [$_bx getTechLayer] {*}$_p] }
                }
            }
            if {!$_hitp} continue
            set _st [$_bp getPlacementStatus]
            odb::dbBPin_destroy $_bp
            incr _ncut
            if {![llength $_boxes]} continue
            set _nbp [odb::dbBPin_create $_bt]
            $_nbp setPlacementStatus $_st
            foreach _b $_boxes { odb::dbBox_create $_nbp {*}$_b }
        }
    }
    handle_info "Hard macros: [llength $_insts] keep-out(s) cleared of the core grid ($_ncut shape(s) / pin(s) cut or removed)"

    # 2. occupancy per layer: {net kind x0 y0 x1 y1} (kind wire | via | pin)
    array set _occ {}
    foreach _n [$_blk getNets] {
        if {![$_n isSpecial]} continue
        set _nm [$_n getName]
        foreach _sw [$_n getSWires] {
            foreach _sb [$_sw getWires] {
                set _r [list [$_sb xMin] [$_sb yMin] [$_sb xMax] [$_sb yMax]]
                if {[$_sb isVia]} {
                    set _v [$_sb getTechVia]
                    if {$_v eq "NULL"} { set _v [$_sb getBlockVia] }
                    foreach _l [list [$_v getBottomLayer] [$_v getTopLayer]] { lappend _occ([$_l getName]) [list $_nm via {*}$_r] }
                } else {
                    lappend _occ([[$_sb getTechLayer] getName]) [list $_nm wire {*}$_r]
                }
            }
        }
    }
    foreach _bt [$_blk getBTerms] {
        set _nm [[$_bt getNet] getName]
        foreach _bp [$_bt getBPins] {
            foreach _bx [$_bp getBoxes] {
                lappend _occ([[$_bx getTechLayer] getName]) [list $_nm pin [$_bx xMin] [$_bx yMin] [$_bx xMax] [$_bx yMax]]
            }
        }
    }

    set _rpt {}
    set _npins 0
    set _edge_straps [dict create]
    # extra supplies first: they run to the die edge and have one escape side
    set _conns {}; set _late {}
    foreach {_iname _cell _pin _net _type} [oss_hm_connections $blocks $_vdd $_vss] {
        if {$_net in [dict keys $_extra]} { lappend _conns $_iname $_cell $_pin $_net $_type } else { lappend _late $_iname $_cell $_pin $_net $_type }
    }
    foreach {_iname _cell _pin _net _type} [concat $_conns $_late] {
        set _inst [$_blk findInst $_iname]
        set _m    [$_inst getMaster]
        set _bb   [$_inst getBBox]
        set _B    [list [$_bb xMin] [$_bb yMin] [$_bb xMax] [$_bb yMax]]
        set _K    [dict get $_ko $_iname]
        set _isx  [expr {[lsearch -exact [dict keys $_extra] $_net] >= 0}]
        # pin shapes and the macro's other geometry, placed, per layer
        set _shapes {}
        array unset _mobs
        foreach _mt [$_m getMTerms] {
            foreach _mp [$_mt getMPins] {
                foreach _g [$_mp getGeometry] {
                    if {[$_g getTechLayer] eq "NULL"} continue
                    set _r [oss_hm_xform $_inst [list [$_g xMin] [$_g yMin] [$_g xMax] [$_g yMax]]]
                    set _ln [[$_g getTechLayer] getName]
                    if {[$_mt getName] eq $_pin} { lappend _shapes [list $_ln $_r] } else { lappend _mobs($_ln) $_r }
                }
            }
        }
        foreach _o [$_m getObstructions] {
            if {[$_o getTechLayer] eq "NULL"} continue
            lappend _mobs([[$_o getTechLayer] getName]) [oss_hm_xform $_inst [list [$_o xMin] [$_o yMin] [$_o xMax] [$_o yMax]]]
        }
        # candidate escapes {dist shape side}
        set _cands {}
        foreach _s $_shapes {
            lassign [lindex $_s 1] _rx0 _ry0 _rx1 _ry1
            lassign $_B _bx0 _by0 _bx1 _by1
            foreach _side {left right bottom top} _d [list [expr {$_rx0 - $_bx0}] [expr {$_bx1 - $_rx1}] [expr {$_ry0 - $_by0}] [expr {$_by1 - $_ry1}]] {
                if {$_isx} {
                    set _want $_edge
                    if {$_want eq "nearest"} {
                        lassign $_D _dx0 _dy0 _dx1 _dy1
                        set _dd [list left [expr {$_bx0 - $_dx0}] right [expr {$_dx1 - $_bx1}] bottom [expr {$_by0 - $_dy0}] top [expr {$_dy1 - $_by1}]]
                        set _want [lindex [lsort -stride 2 -index 1 -integer $_dd] 0]
                    }
                    if {$_side ne $_want} continue
                }
                lappend _cands [list [expr {max($_d, 0)}] $_s $_side]
            }
        }
        set _done 0
        set _why {}
        foreach _c [lsort -integer -index 0 $_cands] {
            lassign $_c _ _s _side
            lassign $_s _lp _r
            lassign $_r _rx0 _ry0 _rx1 _ry1
            lassign $_B _bx0 _by0 _bx1 _by1
            set _hor [expr {$_side in {left right}}]
            set _lr [expr {$_hor ? $_lhn : $_lvn}]          ;# strap layer
            set _lj [expr {$_hor ? $_lvn : $_lhn}]          ;# jog / target layer
            set _w  [expr {$_hor ? $_wh : $_wv}]
            set _wj [expr {$_hor ? $_wv : $_wh}]
            set _lpl [$_tech findLayer $_lp]
            set _spl [$_lpl getSpacing]
            set _minw [$_lpl getWidth]
            # stack point P (middle of the halo) and the stub on the pin layer
            switch $_side {
                left   { set _px [expr {$_bx0 - $_h2}]; set _stub [list [expr {$_px - $_wmax / 2}] $_ry0 $_rx1 $_ry1]; set _ext [list [expr {$_px - $_wmax / 2}] $_ry0 $_rx0 $_ry1] }
                right  { set _px [expr {$_bx1 + $_h2}]; set _stub [list $_rx0 $_ry0 [expr {$_px + $_wmax / 2}] $_ry1]; set _ext [list $_rx1 $_ry0 [expr {$_px + $_wmax / 2}] $_ry1] }
                bottom { set _py [expr {$_by0 - $_h2}]; set _stub [list $_rx0 [expr {$_py - $_wmax / 2}] $_rx1 $_ry1]; set _ext [list $_rx0 [expr {$_py - $_wmax / 2}] $_rx1 $_ry0] }
                top    { set _py [expr {$_by1 + $_h2}]; set _stub [list $_rx0 $_ry0 $_rx1 [expr {$_py + $_wmax / 2}]]; set _ext [list $_rx0 $_ry1 $_rx1 [expr {$_py + $_wmax / 2}]] }
            }
            # pin narrower than the layer's width across the escape: widen the stub
            if {$_hor && $_ry1 - $_ry0 < $_minw} {
                set _g [expr {($_minw - ($_ry1 - $_ry0) + 1) / 2}]
                lset _stub 1 [expr {$_ry0 - $_g}]; lset _stub 3 [expr {$_ry1 + $_g}]; lset _ext 1 [lindex $_stub 1]; lset _ext 3 [lindex $_stub 3]
            } elseif {!$_hor && $_rx1 - $_rx0 < $_minw} {
                set _g [expr {($_minw - ($_rx1 - $_rx0) + 1) / 2}]
                lset _stub 0 [expr {$_rx0 - $_g}]; lset _stub 2 [expr {$_rx1 + $_g}]; lset _ext 0 [lindex $_stub 0]; lset _ext 2 [lindex $_stub 2]
            }
            # corridor clear of the macro's own geometry on the pin layer
            set _blocked 0
            if {[info exists _mobs($_lp)]} {
                # geometry crossing the corridor blocks it; geometry only within
                # spacing of it blocks unless it already sits next to the pin
                # itself (the macro's own surroundings of the pin)
                set _eb [oss_rect_bloat $_ext $_spl]
                set _pb [oss_rect_bloat $_r $_spl]
                foreach _o $_mobs($_lp) {
                    if {[oss_rect_overlap $_ext $_o] || ([oss_rect_overlap $_eb $_o] && ![oss_rect_overlap $_pb $_o])} { set _blocked 1; break }
                }
            }
            if {$_blocked} { lappend _why "$_side on $_lp: corridor blocked by the macro's own geometry"; continue }
            set _clash 0
            if {[info exists _occ($_lp)]} {
                set _sb2 [oss_rect_bloat $_stub $_spl]
                foreach _o $_occ($_lp) { if {[lindex $_o 0] ne $_net && [oss_rect_overlap $_sb2 [lrange $_o 2 5]]} { set _clash 1; break } }
            }
            if {$_clash} { lappend _why "$_side on $_lp: stub clashes with another net's strap"; continue }
            # strap span along the route axis: P -> die edge (extra supply) or
            # P -> keep-out edge + 3 strap pitches (primary supply; the target
            # is searched there)
            set _pt [expr {round(($_hor ? $_pv : $_ph) * $_dbu)}]
            lassign $_D _dx0 _dy0 _dx1 _dy1
            lassign $_K _kx0 _ky0 _kx1 _ky1
            switch $_side {
                left   { set _a0 [expr {$_isx ? $_dx0 : max($_dx0, $_kx0 - 3 * $_pt)}]; set _a1 [expr {$_px + $_wj / 2}] }
                right  { set _a0 [expr {$_px - $_wj / 2}]; set _a1 [expr {$_isx ? $_dx1 : min($_dx1, $_kx1 + 3 * $_pt)}] }
                bottom { set _a0 [expr {$_isx ? $_dy0 : max($_dy0, $_ky0 - 3 * $_pt)}]; set _a1 [expr {$_py + $_wj / 2}] }
                top    { set _a0 [expr {$_py - $_wj / 2}]; set _a1 [expr {$_isx ? $_dy1 : min($_dy1, $_ky1 + 3 * $_pt)}] }
            }
            # obstacles of the strap within that span: {band lo, band hi, along lo, along hi}
            # — other nets' shapes on the strap layer (+ spacing), other macros' keep-outs
            set _obst {}
            set _s_lr $_sp($_lr)
            if {[info exists _occ($_lr)]} {
                foreach _o $_occ($_lr) {
                    if {[lindex $_o 0] eq $_net} continue
                    lassign [lrange $_o 2 5] _ox0 _oy0 _ox1 _oy1
                    if {$_hor} {
                        if {$_ox1 + $_s_lr <= $_a0 || $_ox0 - $_s_lr >= $_a1} continue
                        lappend _obst [list [expr {$_oy0 - $_s_lr - $_w / 2}] [expr {$_oy1 + $_s_lr + $_w / 2}] [expr {$_ox0 - $_s_lr}] [expr {$_ox1 + $_s_lr}]]
                    } else {
                        if {$_oy1 + $_s_lr <= $_a0 || $_oy0 - $_s_lr >= $_a1} continue
                        lappend _obst [list [expr {$_ox0 - $_s_lr - $_w / 2}] [expr {$_ox1 + $_s_lr + $_w / 2}] [expr {$_oy0 - $_s_lr}] [expr {$_oy1 + $_s_lr}]]
                    }
                }
            }
            dict for {_on _ok} $_ko {
                if {$_on eq $_iname} continue
                lassign $_ok _ox0 _oy0 _ox1 _oy1
                if {$_hor} {
                    if {$_ox1 <= $_a0 || $_ox0 >= $_a1} continue
                    lappend _obst [list [expr {$_oy0 - $_w / 2}] [expr {$_oy1 + $_w / 2}] $_ox0 $_ox1]
                } else {
                    if {$_oy1 <= $_a0 || $_oy0 >= $_a1} continue
                    lappend _obst [list [expr {$_ox0 - $_w / 2}] [expr {$_ox1 + $_w / 2}] $_oy0 $_oy1]
                }
            }
            # same-net core straps of the jog layer beyond the keep-out, in the span
            set _tc {}
            if {!$_isx && [info exists _occ($_lj)]} {
                foreach _o $_occ($_lj) {
                    if {[lindex $_o 0] ne $_net || [lindex $_o 1] ne "wire"} continue
                    lassign [lrange $_o 2 5] _ox0 _oy0 _ox1 _oy1
                    switch $_side {
                        left   { if {$_ox1 > $_kx0 || $_ox0 < $_a0} continue; set _dist [expr {$_kx0 - $_ox1}] }
                        right  { if {$_ox0 < $_kx1 || $_ox1 > $_a1} continue; set _dist [expr {$_ox0 - $_kx1}] }
                        bottom { if {$_oy1 > $_ky0 || $_oy0 < $_a0} continue; set _dist [expr {$_ky0 - $_oy1}] }
                        top    { if {$_oy0 < $_ky1 || $_oy1 > $_a1} continue; set _dist [expr {$_oy0 - $_ky1}] }
                    }
                    lappend _tc [list $_dist $_ox0 $_oy0 $_ox1 $_oy1]
                }
                set _tc [lsort -integer -index 0 $_tc]
            }
            # via-stack pads on every layer the stack crosses: other nets' shapes
            set _lvl_p [$_lpl getRoutingLevel]
            set _lvl_r [[$_tech findLayer $_lr] getRoutingLevel]
            set _lvl_j [[$_tech findLayer $_lj] getRoutingLevel]
            set _padocc {}
            for {set _l [expr {min($_lvl_p, $_lvl_r, $_lvl_j)}]} {$_l <= max($_lvl_p, $_lvl_r, $_lvl_j)} {incr _l} {
                set _ll [$_tech findRoutingLayer $_l]
                set _ln [$_ll getName]
                if {![info exists _occ($_ln)]} continue
                # pad half-size (<= half the strap width) + this layer's spacing
                set _ph2 [expr {$_wmax / 2 + [$_ll getSpacing]}]
                # stack points lie inside this keep-out: only shapes there matter
                foreach _o $_occ($_ln) {
                    if {[lindex $_o 0] ne $_net && [oss_rect_overlap [lrange $_o 2 5] [oss_rect_bloat $_K $_ph2]]} { lappend _padocc [list $_ph2 {*}[lrange $_o 2 5]] }
                }
            }
            # band centres: inside this keep-out (the jog stays in the halo),
            # nearest the pin centre first, in steps of 10 manufacturing grids
            set _mg [expr {max(1, round([oss_get tech manufacturing_grid] * $_dbu))}]
            set _step [expr {10 * $_mg}]
            if {$_hor} {
                set _c0 [expr {($_ry0 + $_ry1) / 2}]; set _lo [expr {$_ky0 + $_w / 2 + $_s_lr}]; set _hi [expr {$_ky1 - $_w / 2 - $_s_lr}]
                set _in0 [lindex $_stub 1]; set _in1 [lindex $_stub 3]; set _pp $_px
            } else {
                set _c0 [expr {($_rx0 + $_rx1) / 2}]; set _lo [expr {$_kx0 + $_w / 2 + $_s_lr}]; set _hi [expr {$_kx1 - $_w / 2 - $_s_lr}]
                set _in0 [lindex $_stub 0]; set _in1 [lindex $_stub 2]; set _pp $_py
            }
            set _cm [expr {($_in0 + $_in1) / 2}]
            set _c0 [expr {($_c0 / $_mg) * $_mg}]
            set _found ""
            set _nblk 0; set _ntgt 0; set _npad 0; set _njog 0; set _blk1 ""
            for {set _k 0} {$_k <= ($_hi - $_lo) / $_step + 1 && $_found eq ""} {incr _k} {
                foreach _c [lsort -unique [list [expr {$_c0 + $_k * $_step}] [expr {$_c0 - $_k * $_step}]]] {
                    if {$_c < $_lo || $_c > $_hi} continue
                    # target: nearest same-net core strap of the jog layer crossing the band
                    set _tgt ""
                    if {!$_isx} {
                        foreach _t $_tc {
                            lassign [lrange $_t 1 4] _ox0 _oy0 _ox1 _oy1
                            if {$_hor ? ($_oy0 <= $_c - $_w / 2 && $_oy1 >= $_c + $_w / 2) : ($_ox0 <= $_c - $_w / 2 && $_ox1 >= $_c + $_w / 2)} {
                                set _tgt [lrange $_t 1 4]; break
                            }
                        }
                        if {$_tgt eq ""} { incr _ntgt; continue }
                    }
                    # exact span of the strap: P -> the target's far side / the die edge
                    switch $_side {
                        left   { set _r0 [expr {$_isx ? $_dx0 : [lindex $_tgt 0]}]; set _r1 [expr {$_px + $_wj / 2}] }
                        right  { set _r0 [expr {$_px - $_wj / 2}]; set _r1 [expr {$_isx ? $_dx1 : [lindex $_tgt 2]}] }
                        bottom { set _r0 [expr {$_isx ? $_dy0 : [lindex $_tgt 1]}]; set _r1 [expr {$_py + $_wj / 2}] }
                        top    { set _r0 [expr {$_py - $_wj / 2}]; set _r1 [expr {$_isx ? $_dy1 : [lindex $_tgt 3]}] }
                    }
                    set _free 1
                    foreach _o $_obst {
                        lassign $_o _bl0 _bl1 _al0 _al1
                        if {$_c > $_bl0 && $_c < $_bl1 && $_al1 > $_r0 && $_al0 < $_r1} { set _free 0; if {$_blk1 eq ""} { set _blk1 [list $_c {*}$_o] }; break }
                    }
                    if {!$_free} { incr _nblk; continue }
                    # jog (on the jog layer, in the halo) unless the band sits on the
                    # stub: inside its span, or centred on a stub narrower than the band
                    if {$_in1 - $_in0 >= $_w} {
                        set _jog [expr {$_c - $_w / 2 < $_in0 || $_c + $_w / 2 > $_in1}]
                    } else {
                        set _jog [expr {abs($_c - $_cm) > $_mg}]
                    }
                    # stack points: (P, stub centre) and, with a jog, (P, band)
                    set _pts [list $_c]
                    if {$_jog} { lappend _pts $_cm }
                    set _pc 0
                    foreach _q $_pts {
                        set _qx [expr {$_hor ? $_pp : $_q}]; set _qy [expr {$_hor ? $_q : $_pp}]
                        foreach _o $_padocc {
                            set _h [lindex $_o 0]
                            if {[oss_rect_overlap [list [expr {$_qx - $_h}] [expr {$_qy - $_h}] [expr {$_qx + $_h}] [expr {$_qy + $_h}]] [lrange $_o 1 4]]} { set _pc 1; break }
                        }
                        if {$_pc} break
                    }
                    if {$_pc} { incr _npad; continue }
                    if {$_jog && [info exists _occ($_lj)]} {
                        if {$_hor} {
                            set _jr [list [expr {$_px - $_wj / 2}] [expr {min($_cm, $_c) - $_wj / 2}] [expr {$_px + $_wj / 2}] [expr {max($_cm, $_c) + $_wj / 2}]]
                        } else {
                            set _jr [list [expr {min($_cm, $_c) - $_wj / 2}] [expr {$_py - $_wj / 2}] [expr {max($_cm, $_c) + $_wj / 2}] [expr {$_py + $_wj / 2}]]
                        }
                        set _jb [oss_rect_bloat $_jr $_sp($_lj)]
                        set _jc 0
                        foreach _o $_occ($_lj) { if {[lindex $_o 0] ne $_net && [oss_rect_overlap $_jb [lrange $_o 2 5]]} { set _jc 1; break } }
                        if {$_jc} { incr _njog; continue }
                    }
                    set _found [list $_c $_tgt $_jog]
                    break
                }
            }
            if {$_found eq ""} {
                lappend _why [format "%s: no free %s track to %s (band centres %.2f..%.2f: %d blocked on %s%s, %d no target, %d via-pad clash, %d jog clash)" \
                    $_side $_lr [expr {$_isx ? "the die edge" : "a $_net strap"}] [expr {$_lo / double($_dbu)}] [expr {$_hi / double($_dbu)}] \
                    $_nblk $_lr [expr {$_blk1 eq "" ? "" : " e.g. c [lindex $_blk1 0] by {[lrange $_blk1 1 end]}"}] $_ntgt $_npad $_njog]
                continue
            }
            lassign $_found _c _tgt _jog

            # ── build: stub, stack, (jog), strap, target via / edge pin
            set _nobj [$_blk findNet $_net]
            set _sw [odb::dbSWire_create $_nobj "ROUTED"]
            set _new {}
            odb::dbSBox_create $_sw $_lpl {*}$_stub "STRIPE"
            lappend _new [list $_lp wire {*}$_stub]
            set _cm [expr {$_hor ? ([lindex $_stub 1] + [lindex $_stub 3]) / 2 : ([lindex $_stub 0] + [lindex $_stub 2]) / 2}]
            if {$_jog} {
                if {$_hor} { set _sx $_px; set _sy $_cm; set _bx $_px; set _by $_c } else { set _sx $_cm; set _sy $_py; set _bx $_c; set _by $_py }
                set _vs [oss_hm_via_stack $_sw $_lp $_lj $_sx $_sy]
                if {$_hor} {
                    set _jr [list [expr {$_px - $_wj / 2}] [expr {min($_cm, $_c) - $_wj / 2}] [expr {$_px + $_wj / 2}] [expr {max($_cm, $_c) + $_wj / 2}]]
                } else {
                    set _jr [list [expr {min($_cm, $_c) - $_wj / 2}] [expr {$_py - $_wj / 2}] [expr {max($_cm, $_c) + $_wj / 2}] [expr {$_py + $_wj / 2}]]
                }
                odb::dbSBox_create $_sw [$_tech findLayer $_lj] {*}$_jr "STRIPE"
                lappend _new [list $_lj wire {*}$_jr]
                lappend _vs {*}[oss_hm_via_stack $_sw $_lj $_lr $_bx $_by]
            } else {
                if {$_hor} { set _bx $_px; set _by $_c } else { set _bx $_c; set _by $_py }
                set _vs [oss_hm_via_stack $_sw $_lp $_lr $_bx $_by]
            }
            foreach _v $_vs {
                set _vv [$_v getTechVia]
                foreach _l [list [$_vv getBottomLayer] [$_vv getTopLayer]] { lappend _new [list [$_l getName] via [$_v xMin] [$_v yMin] [$_v xMax] [$_v yMax]] }
            }
            # strap: from P to the target strap's far side / the die edge
            if {$_isx} {
                set _end [dict get {left 0 right 2 bottom 1 top 3} $_side]
                set _end [lindex $_D $_end]
            } else {
                set _end [dict get [list left [lindex $_tgt 0] right [lindex $_tgt 2] bottom [lindex $_tgt 1] top [lindex $_tgt 3]] $_side]
            }
            if {$_hor} {
                set _sr [list [expr {min($_end, $_px - $_wj / 2)}] [expr {$_c - $_w / 2}] [expr {max($_end, $_px + $_wj / 2)}] [expr {$_c + $_w / 2}]]
            } else {
                set _sr [list [expr {$_c - $_w / 2}] [expr {min($_end, $_py - $_wj / 2)}] [expr {$_c + $_w / 2}] [expr {max($_end, $_py + $_wj / 2)}]]
            }
            odb::dbSBox_create $_sw [$_tech findLayer $_lr] {*}$_sr "STRIPE"
            lappend _new [list $_lr wire {*}$_sr]
            if {$_isx} {
                set _bt [$_blk findBTerm $_net]
                if {$_bt eq "NULL"} {
                    set _bt [odb::dbBTerm_create $_nobj $_net]
                    $_bt setSigType $_type
                    $_bt setIoType INOUT
                    $_bt setSpecial
                }
                set _pl [expr {round(2.0 * $_dbu)}]
                lassign $_sr _sx0 _sy0 _sx1 _sy1
                switch $_side {
                    left   { set _pr [list $_sx0 $_sy0 [expr {$_sx0 + $_pl}] $_sy1] }
                    right  { set _pr [list [expr {$_sx1 - $_pl}] $_sy0 $_sx1 $_sy1] }
                    bottom { set _pr [list $_sx0 $_sy0 $_sx1 [expr {$_sy0 + $_pl}]] }
                    top    { set _pr [list $_sx0 [expr {$_sy1 - $_pl}] $_sx1 $_sy1] }
                }
                set _bp [odb::dbBPin_create $_bt]
                $_bp setPlacementStatus FIRM
                odb::dbBox_create $_bp [$_tech findLayer $_lr] {*}$_pr
                dict lappend _edge_straps $_net [list $_side $_sr]
                lappend _new [list $_lr pin {*}$_pr]
                set _to [format "die %s edge pin %s (%.2f %.2f %.2f %.2f)" $_side $_net {*}[lmap _v $_pr {expr {$_v / double($_dbu)}}]]
            } else {
                if {$_hor} { set _tx [expr {([lindex $_tgt 0] + [lindex $_tgt 2]) / 2}]; set _ty $_c } else { set _tx $_c; set _ty [expr {([lindex $_tgt 1] + [lindex $_tgt 3]) / 2}] }
                foreach _v [oss_hm_via_stack $_sw $_lr $_lj $_tx $_ty] {
                    lappend _new [list $_lr via [$_v xMin] [$_v yMin] [$_v xMax] [$_v yMax]]
                }
                set _to [format "%s strap %s (%.2f %.2f %.2f %.2f)" $_net $_lj {*}[lmap _v $_tgt {expr {$_v / double($_dbu)}}]]
            }
            foreach _e $_new { lappend _occ([lindex $_e 0]) [linsert [lrange $_e 1 end] 0 $_net] }
            lappend _rpt [format "%-18s %-26s %-7s -> %-6s %-6s pin %-5s %s strap %s (%.2f %.2f %.2f %.2f)%s -> %s" \
                $_iname $_cell $_pin $_net $_side $_lp [expr {$_jog ? "jog $_lj," : ""}] $_lr \
                {*}[lmap _v $_sr {expr {$_v / double($_dbu)}}] "" $_to]
            incr _npins
            set _done 1
            break
        }
        if {!$_done} {
            error "hard macro $_iname ($_cell): no strap for supply pin $_pin -> $_net — [join $_why {; }] (move / re-orient the macro, widen ${_arr}(oss,macro,halo)[expr {$_isx ? ", or ${_arr}(oss,pdn,extra_supply_edge)" : ""}])"
        }
    }
    # Edge tie per extra supply: its straps reach the die edge one per pin;
    # a tie on the other strap layer in the die margin joins them (one
    # network, any of its pins a source), vias onto each strap.
    set _ties {}
    set _k 0
    dict for {_net _sl} $_edge_straps {
        if {[llength $_sl] < 2} { incr _k; continue }
        set _side [lindex $_sl 0 0]
        set _hor [expr {$_side in {left right}}]
        set _lt [expr {$_hor ? $_lvn : $_lhn}]
        set _lr [expr {$_hor ? $_lhn : $_lvn}]
        set _wt [expr {$_hor ? $_wv : $_wh}]
        set _st $_sp($_lt)
        set _off [expr {round(2.0 * $_dbu) + $_smax + $_wt / 2 + $_k * ($_wt + 2 * $_st)}]
        lassign $_D _dx0 _dy0 _dx1 _dy1
        set _xc [dict get [list left [expr {$_dx0 + $_off}] right [expr {$_dx1 - $_off}] bottom [expr {$_dy0 + $_off}] top [expr {$_dy1 - $_off}]] $_side]
        set _lo ""; set _hi ""
        foreach _e $_sl {
            lassign [lindex $_e 1] _x0 _y0 _x1 _y1
            set _a [expr {$_hor ? $_y0 : $_x0}]; set _b [expr {$_hor ? $_y1 : $_x1}]
            if {$_lo eq "" || $_a < $_lo} { set _lo $_a }
            if {$_hi eq "" || $_b > $_hi} { set _hi $_b }
        }
        set _tr [expr {$_hor ? [list [expr {$_xc - $_wt / 2}] $_lo [expr {$_xc + $_wt / 2}] $_hi] : [list $_lo [expr {$_xc - $_wt / 2}] $_hi [expr {$_xc + $_wt / 2}]]}]
        set _core [$_blk getCoreArea]
        if {[oss_rect_overlap $_tr [list [$_core xMin] [$_core yMin] [$_core xMax] [$_core yMax]]]} {
            error "extra supply $_net: no room for its edge tie in the die margin — increase ${_arr}(oss,fp,core_margin)"
        }
        if {[info exists _occ($_lt)]} {
            set _tb [oss_rect_bloat $_tr $_st]
            foreach _o $_occ($_lt) {
                if {[lindex $_o 0] ne $_net && [oss_rect_overlap $_tb [lrange $_o 2 5]]} { error "extra supply $_net: its edge tie on $_lt clashes with [lindex $_o 0] at {[lrange $_o 2 5]}" }
            }
        }
        set _sw [odb::dbSWire_create [$_blk findNet $_net] "ROUTED"]
        odb::dbSBox_create $_sw [$_tech findLayer $_lt] {*}$_tr "STRIPE"
        lappend _occ($_lt) [list $_net wire {*}$_tr]
        foreach _e $_sl {
            lassign [lindex $_e 1] _x0 _y0 _x1 _y1
            if {$_hor} { oss_hm_via_stack $_sw $_lt $_lr $_xc [expr {($_y0 + $_y1) / 2}] } else { oss_hm_via_stack $_sw $_lt $_lr [expr {($_x0 + $_x1) / 2}] $_xc }
        }
        lappend _ties [format "edge tie %s %s (%.2f %.2f %.2f %.2f), %d strap(s)" $_net $_lt {*}[lmap _v $_tr {expr {$_v / double($_dbu)}}] [llength $_sl]]
        incr _k
    }
    set _fh [open "$::REPORTS_DIR/hard_macro_power.rpt" w]
    puts $_fh "Hard-macro supply straps (tech(<cat>,pin_map,<cell>); extra supplies project(pdn,extra_supplies) {$_extra}, edge [expr {$_edge eq "" ? "-" : $_edge}])"
    puts $_fh "keep-out = bbox + halo [oss_get $_arr oss,macro,halo] um: $_ncut core-grid shape(s) cut / removed"
    puts $_fh "instance           cell                       pin        net    side   escape / strap / target"
    foreach _l $_rpt { puts $_fh $_l }
    foreach _l $_ties { puts $_fh $_l }
    foreach _i $_insts {
        set _ii [$_blk findInst $_i]; set _b [$_ii getBBox]
        puts $_fh [format "placed %-18s %-26s %s (%.2f %.2f %.2f %.2f)" $_i [[$_ii getMaster] getName] [$_ii getOrient] \
            [expr {[$_b xMin] / double($_dbu)}] [expr {[$_b yMin] / double($_dbu)}] [expr {[$_b xMax] / double($_dbu)}] [expr {[$_b yMax] / double($_dbu)}]]
    }
    close $_fh
    handle_info "Hard macros: $_npins supply pin(s) strapped on [llength $_insts] macro(s) — $::REPORTS_DIR/hard_macro_power.rpt"
}

# Instance names of a child block's master in the linked design.
proc oss_block_insts {block} {
    set _out {}
    foreach _i [[ord::get_db_block] getInsts] {
        if {[[$_i getMaster] getName] eq $block} { lappend _out [$_i getName] }
    }
    if {[llength $_out] == 0} { error "child block '$block' has no instance in [oss_get flow design_name]" }
    return $_out
}

# project(pdn,enable): false builds no power grid (supply nets stay logical
# only) — for bring-up of signal routing; power checks are skipped.
proc oss_pdn_enabled {} {
    return [is_true [oss_get project pdn,enable]]
}

# Vt flavours: project(vt_flavors) must be a subset of the tech's
# tech(vt_variants_available); cells of the other Vts become dont_use.
proc oss_vt_dont_use {} {
    set _avail [oss_get tech vt_variants_available]
    set _use   [oss_get project vt_flavors]
    foreach _v $_use {
        if {$_v ni $_avail} { error "project(vt_flavors): '$_v' not in tech(vt_variants_available) {$_avail}" }
    }
    set _out {}
    foreach _v $_avail {
        if {$_v ni $_use} { lappend _out [oss_get tech vt_pattern,$_v] }
    }
    return $_out
}

# pv(oss,pv,mode): flat = full layout / whole-hierarchy LVS; hier = child
# blocks as abstracts (emptied for DRC, black boxes for LVS)
proc pv_mode {} {
    set _m [oss_get pv oss,pv,mode]
    if {$_m ni {flat hier}} { error "pv(oss,pv,mode) must be flat or hier, got '$_m'" }
    return $_m
}

# PNR dont_use: tech(<track>,dont_use_pnr) + cells of Vts outside
# project(vt_flavors).
proc oss_pnr_dont_use {} {
    return [concat [oss_trk dont_use_pnr] [oss_vt_dont_use]]
}

# Per-net check that every supply is one connected network.
proc oss_check_power {} {
    global oss_upf
    if {![oss_pdn_enabled]} { handle_info "PDN off (project(pdn,enable)) — power grid check skipped"; return }
    set _bad {}
    foreach _n [lsort -unique [concat $oss_upf(nets) [oss_get project power,rail_nets] [dict keys [oss_extra_supplies]]]] {
        set _net [[ord::get_db_block] findNet $_n]
        if {$_net eq "NULL"} continue
        if {[llength [$_net getITerms]] == 0} { continue }    ;# feedthrough rail
        if {[catch {check_power_grid -net $_n} _e]} { lappend _bad $_n }
    }
    if {[llength $_bad] > 0} {
        set _msg "power grid not connected for: $_bad (see the PSM warnings above)"
        if {[is_true [oss_get [oss_flow_arr] oss,fail_on_violations]]} { error $_msg }
        handle_warning "$_msg — reported, flow continues"
        return
    }
    handle_info "Power grid connectivity OK"
}

# Routing layer range: a block with a parent leaves the parent the layer(s)
# its power pins don't use — leaf blocks route up to the vertical-strap
# layer, middle blocks stop below the horizontal straps.
proc oss_signal_layers {design blocks} {
    set _parent [dict get [dict get [oss_get project design_hierarchy] $design] parent]
    set _min [oss_get tech min_routing_layer]
    if {$_parent eq ""} { return [list $_min [oss_get tech max_routing_layer]] }
    lassign [oss_ms pdn_strap_v] _lv
    if {[llength $blocks] == 0} { return [list $_min $_lv] }
    lassign [oss_ms pdn_strap_h] _lh
    set _layers [oss_ms metal_layers]
    return [list $_min [lindex $_layers [expr {[lsearch -exact $_layers $_lh] - 1}]]]
}

# The design's SDC: staged by the flow's sdc1 input stage (PNR/STA take it
# from the SYNTH release: <design>.sdc; source RTL flows: <design>.<mode>.sdc).
proc oss_sdc_file {} {
    set _d [oss_get flow design_name]
    set _f [lindex [glob -nocomplain "$::SDC_DIR/${_d}.sdc" "$::SDC_DIR/${_d}.*.sdc" "$::SDC_DIR/*.sdc"] 0]
    if {$_f eq ""} { error "no SDC staged in $::SDC_DIR (<flow>(input,sdc_func_file) / release_tag)" }
    return $_f
}

# Reload a stage's starting point: previous database + timing views + SDC.
# Design-rule limits from overrides: <flow>(oss,drv,max_fanout), when set
# (the run's setup/override_config.tcl), becomes a design max-fanout
# constraint — repair_design buffers to it and the stage metrics count
# against it. Unset = no fanout constraint (the SDC / library limits only).
proc oss_drv_limits {} {
    set _k "[oss_flow_arr](oss,drv,max_fanout)"
    if {[info exists ::$_k] && [set ::$_k] ne ""} {
        set_max_fanout [set ::$_k] [current_design]
        handle_info "max fanout [set ::$_k] ($_k)"
    }
}

# OCV derate from the project's MMMC config (mmmc_config(timing_derate_early|late),
# e.g. 0.95 / 1.05 = 5 %) on cell and net delays. Not stored in the database:
# every session that times the design calls it after read_sdc. No default.
proc oss_apply_derate {} {
    foreach _k {early late} {
        if {![info exists ::mmmc_config(timing_derate_$_k)]} {
            error "mmmc_config(timing_derate_$_k) is not set — project mmmc_config.tcl"
        }
    }
    set_timing_derate -early $::mmmc_config(timing_derate_early)
    set_timing_derate -late  $::mmmc_config(timing_derate_late)
    handle_info "OCV derate early $::mmmc_config(timing_derate_early) late $::mmmc_config(timing_derate_late)"
}

# sdc 1 (default, released command files): read the SDC + DRV limits here.
# sdc 0: the command file's read_constraints flow_proc does it (SDC + derate).
proc oss_load_stage {prev_node {sdc 1}} {
    global design_name blocks
    set_thread_count [oss_get [oss_flow_arr] oss,threads]
    # Liberty BEFORE the database: OpenSTA binds liberty cells to the LEF
    # masters when the block is loaded (CTS/repair need the physical masters).
    oss_read_corners $::NODE_NAME $blocks
    read_db [oss_prev_odb $prev_node]
    if {$sdc} {
        read_sdc [oss_sdc_file]
        oss_drv_limits
        set_dont_use [oss_pnr_dont_use]
    }
    oss_set_wire_rc
}

# ── Floorplan steps (FP flow; PNR init_design when no FP DEF is given) ───────
# Knobs come from the running flow's array (fp(oss,…) / pnr(oss,…)).
proc oss_fp_opt {key} {
    upvar #0 [oss_flow_arr] _a
    return [expr {[info exists _a($key)] ? $_a($key) : ""}]
}

# Netlist + SDC: the synthesized netlist linked against LEF / liberty views.
proc oss_fp_load_netlist {design blocks {sdc 1}} {
    set_thread_count [oss_get [oss_flow_arr] oss,threads]
    oss_read_lefs $blocks
    oss_read_corners $::NODE_NAME $blocks
    read_verilog [lindex [glob -nocomplain "$::NETLIST_DIR/${design}.v" "$::NETLIST_DIR/*.v"] 0]
    link_design $design
    if {$sdc} {
        read_sdc [oss_sdc_file]
        set_dont_use [oss_pnr_dont_use]
    }
}

# Die / core (oss,fp,die_area wins over utilization sizing), rows, tracks.
# Utilization sizing: oss,fp,core_utilization is the STANDARD-CELL
# utilization. Without hard macros OpenROAD sizes the core directly; with
# hard macros the core is macro area (incl. halo) + std-cell area / util,
# wide enough for the macros side by side (sum of widths + halos) and as tall
# as the tallest — so a parent block is not inflated by its children's area
# and its children fit in one row from the core corner.
proc oss_fp_floorplan {} {
    set _arr  [oss_flow_arr]
    set _site [oss_trk site]
    set _m    [oss_get $_arr oss,fp,core_margin]
    set _die  [oss_fp_opt oss,fp,die_area]
    if {$_die ne ""} {
        lassign $_die _x0 _y0 _x1 _y1
        initialize_floorplan -site $_site -die_area $_die \
            -core_area [list [expr {$_x0 + $_m}] [expr {$_y0 + $_m}] [expr {$_x1 - $_m}] [expr {$_y1 - $_m}]]
        oss_make_tracks
        return
    }
    set _util [oss_get $_arr oss,fp,core_utilization]
    set _ar   [oss_get $_arr oss,fp,aspect_ratio]
    set _halo [oss_get $_arr oss,macro,halo]
    set _chan [oss_get $_arr oss,fp,macro_channel]
    set _dbu  [[ord::get_db_tech] getDbUnitsPerMicron]
    set _std 0.0; set _mac 0.0; set _mw 0.0; set _mh 0.0; set _sumw 0.0
    foreach _i [[ord::get_db_block] getInsts] {
        set _ms [$_i getMaster]
        set _w [expr {[$_ms getWidth] / double($_dbu)}]
        set _h [expr {[$_ms getHeight] / double($_dbu)}]
        if {[$_ms isBlock]} {
            set _mac [expr {$_mac + ($_w + 2*$_halo) * ($_h + 2*$_halo)}]
            set _mw [expr {max($_mw, $_w + 2*$_halo)}]
            set _sumw [expr {$_sumw + $_w + 2*$_halo}]
            set _mh [expr {max($_mh, $_h + 2*$_halo)}]
        } else {
            set _std [expr {$_std + $_w * $_h}]
        }
    }
    if {$_mac == 0.0} {
        initialize_floorplan -site $_site -utilization $_util \
            -aspect_ratio $_ar -core_space $_m
    } else {
        # macro_channel: std-cell / routing band kept around and between macros
        set _nmac [llength [lsearch -all -inline [lmap _i [[ord::get_db_block] getInsts] {expr {[[$_i getMaster] isBlock]}}] 1]]
        set _area [expr {$_mac + $_std / ($_util / 100.0)}]
        set _cw [expr {max($_area / sqrt($_area * $_ar), $_sumw + ($_nmac + 1) * $_chan)}]
        set _ch [expr {max($_area / $_cw, $_mh + 2 * $_chan)}]
        handle_info [format "Floorplan: std-cell %.0f um^2 @ %s%% + macros %.0f um^2 -> core %.1f x %.1f um" \
                         $_std $_util $_mac $_cw $_ch]
        initialize_floorplan -site $_site \
            -die_area  [list 0 0 [expr {$_cw + 2*$_m}] [expr {$_ch + 2*$_m}]] \
            -core_area [list $_m $_m [expr {$_cw + $_m}] [expr {$_ch + $_m}]]
    }
    oss_make_tracks
}

# oss,macro,placement as a flat {inst x y orient flags ...} list (flags: "" or
# -exact / -allow_overlap). The value is a macro placement file (user
# 2026-12-07: hundreds of macros do not belong in a config value): a Tcl file
# of OpenROAD place_macro commands, one per macro —
#   place_macro -macro_name <inst> -location {<x> <y>} -orientation <R0|MX|MY|R180> [-exact]
# Without -exact place_macro snaps the macro so its pins sit on tracks; the
# floorplan writes the placed result with -exact to outputs/macro_placement.tcl,
# so a placed floorplan is reusable as is. Relative paths resolve against the
# block's workarea dir (the run dir's parent). The file is parsed, not sourced:
# any other command is an error. A value that is not one path is the legacy
# inline {inst x y orient ...} list.
proc oss_macro_placement {value} {
    if {[llength $value] != 1} {
        return [concat {*}[lmap {_i _x _y _o} $value { list $_i $_x $_y $_o {} }]]
    }
    set _f [lindex $value 0]
    if {[file pathtype $_f] ne "absolute"} {
        set _f [file normalize [file join [file dirname $::env(CBFLOW_RUN_DIR)] $_f]]
    }
    if {![file isfile $_f]} {
        error "oss,macro,placement: macro placement file $_f not found"
    }
    set _fh [open $_f]; set _txt [read $_fh]; close $_fh
    set _out {}; set _n 0
    foreach _line [split $_txt "\n"] {
        incr _n
        set _line [string trim $_line]
        if {$_line eq "" || [string index $_line 0] eq "#"} continue
        if {[lindex $_line 0] ne "place_macro"} {
            error "$_f:$_n: expected 'place_macro -macro_name <inst> -location {x y} -orientation <o> \[-exact\]', got: $_line"
        }
        set _o [dict create]; set _flags {}
        set _args [lrange $_line 1 end]
        for {set _k 0} {$_k < [llength $_args]} {incr _k} {
            set _a [lindex $_args $_k]
            if {$_a in {-exact -allow_overlap}} { lappend _flags $_a; continue }
            if {$_a ni {-macro_name -location -orientation} || $_k + 1 >= [llength $_args]} {
                error "$_f:$_n: unexpected place_macro argument '$_a'"
            }
            dict set _o $_a [lindex $_args [incr _k]]
        }
        foreach _k {-macro_name -location -orientation} {
            if {![dict exists $_o $_k]} { error "$_f:$_n: place_macro without $_k" }
        }
        set _loc [dict get $_o -location]
        if {[llength $_loc] != 2 || ![string is double -strict [lindex $_loc 0]] || ![string is double -strict [lindex $_loc 1]]} {
            error "$_f:$_n: -location must be {x y} in um, got {$_loc}"
        }
        lappend _out [dict get $_o -macro_name] {*}$_loc [dict get $_o -orientation] $_flags
    }
    if {[llength $_out] == 0} { error "oss,macro,placement: $_f places no macro" }
    catch { handle_info "Macro placement file: $_f ([expr {[llength $_out] / 5}] macros)" }
    return $_out
}

# Write the hard-macro placement as place_macro commands (oss_macro_placement format).
proc oss_write_macro_placement {file} {
    set _dbu [[ord::get_db_tech] getDbUnitsPerMicron]
    set _fh [open $file w]
    # no clock format: the container's Tcl has no timezone data
    puts $_fh "# [oss_get flow design_name] hard-macro placement (CBflow FP $::env(CBFLOW_RUN_DIR))"
    foreach _i [[ord::get_db_block] getInsts] {
        if {![[$_i getMaster] isBlock]} continue
        # place_macro -location = the bounding box's lower-left corner, exact in dbu
        set _bb [$_i getBBox]
        set _xy [lmap _v [list [$_bb xMin] [$_bb yMin]] {
            string trimright [string trimright [format %.6f [expr {$_v / double($_dbu)}]] 0] .
        }]
        puts $_fh "place_macro -macro_name [$_i getName] -location {$_xy} -orientation [$_i getOrient] -exact"
    }
    close $_fh
}

# Child hard blocks: oss,macro,placement file / explicit list, row, or
# rtl_macro_placer; DL2 children snapped to the rail pitch. The final
# placement goes to outputs/macro_placement.tcl. Report: oss_fp_macro_report.
proc oss_fp_place_macros {blocks} {
    # every hard macro: child blocks and memory macros
    if {[llength $blocks] == 0 && [llength [oss_memory_insts $blocks]] == 0} return
    set _halo [oss_get [oss_flow_arr] oss,macro,halo]
    set _pl   [oss_fp_opt oss,macro,placement]
    if {$_pl eq "row"} {
        # One row from the core corner, macro_channel apart (see oss_fp_floorplan)
        set _chan [oss_get [oss_flow_arr] oss,fp,macro_channel]
        set _dbu  [[ord::get_db_tech] getDbUnitsPerMicron]
        set _core [[ord::get_db_block] getCoreArea]
        set _x [expr {[$_core xMin] / double($_dbu) + $_chan}]
        set _y [expr {[$_core yMin] / double($_dbu) + $_chan}]
        foreach _i [[ord::get_db_block] getInsts] {
            if {![[$_i getMaster] isBlock]} continue
            place_macro -macro_name [$_i getName] -location [list $_x $_y] -orientation R0
            set _x [expr {$_x + [[$_i getMaster] getWidth] / double($_dbu) + $_chan}]
        }
    } elseif {$_pl ne ""} {
        foreach {_inst _x _y _o _flags} [oss_macro_placement $_pl] {
            if {[[ord::get_db_block] findInst $_inst] eq "NULL"} {
                error "oss,macro,placement: no instance $_inst in the design"
            }
            place_macro -macro_name $_inst -location [list $_x $_y] -orientation $_o {*}$_flags
        }
    } else {
        # min channel between macros = the halo (the -halo_width/-halo_height
        # flags are deprecated: MPL-0074)
        rtl_macro_placer -min_channel_size $_halo
    }
    # Children that export horizontal-strap pins (DL2) must sit on the rail
    # cycle pitch so their straps abut ours with the same net order.
    set _pitch [oss_rail_pitch]
    set _dbu [[ord::get_db_tech] getDbUnitsPerMicron]
    foreach _b $blocks {
        if {[llength [hier_children $_b]] == 0} continue
        foreach _inst [oss_block_insts $_b] {
            set _i [[ord::get_db_block] findInst $_inst]
            set _x [expr {[lindex [$_i getLocation] 0] / double($_dbu)}]
            set _y [expr {[lindex [$_i getLocation] 1] / double($_dbu)}]
            set _ys [expr {round($_y / $_pitch) * $_pitch}]
            if {abs($_ys - $_y) > 1e-6} {
                handle_info "  $_inst y $_y -> $_ys (rail pitch $_pitch)"
                place_macro -macro_name $_inst -location [list $_x $_ys] -orientation [$_i getOrient]
            }
        }
    }
    oss_write_macro_placement [oss_stage_out macro_placement.tcl]
}

# <flow>(oss,macro,blockage_sides) {left right bottom top}: hard placement
# blockages from each child macro out to the core edge on those sides (side
# strips run from the core bottom to the macro top + halo), so standard cells
# sit only where the floorplan leaves room — e.g. above a macro in the bottom
# corner. Runs after tapcell: each region is clipped to the rows that remain,
# leaving the endcap sites at every row end outside it (detailed placement
# rejects fixed cells under a blockage). Written to the DEF (BLOCKAGES).
#   edge (alone): macros within oss,fp,macro_channel of each other (in x and y)
#   form a cluster; a SOFT blockage over the cluster's envelope (every gap
#   between its macros and every junction where gaps meet: global placement
#   keeps logic out, repair / timing buffers may still go there) and a hard
#   blockage from each macro of the cluster to each core edge the cluster sits
#   within oss,fp,macro_channel of (no cells between macros and the die edge;
#   well taps under hard blockages removed). Same rule as the v1.0.0 command file.
#   <flow>(oss,macro,open_channels) {stacked} (optional, edge only): the channel
#   between two vertically stacked macros of a cluster (overlapping in x, gap <=
#   macro_channel) gets no soft blockage — cells (e.g. the macros' readout logic next
#   to pins that face each other) may go there; column gaps, junctions and the edge
#   strips stay blocked. "" (unset) blocks every gap.
proc oss_rect_minus_holes {rect holes} {
    # rect minus every hole (oss_rect_subtract per hole) -> list of rects
    set _out [list $rect]
    foreach _h $holes {
        set _nx {}
        foreach _r $_out { lappend _nx {*}[oss_rect_subtract $_r $_h] }
        set _out $_nx
    }
    return $_out
}
proc oss_fp_macro_blockages {} {
    set _arr [oss_flow_arr]
    if {![info exists ::${_arr}(oss,macro,blockage_sides)]} { error "${_arr}(oss,macro,blockage_sides) is not set" }
    set _sides [set ::${_arr}(oss,macro,blockage_sides)]
    if {[llength $_sides] > 0} {
        foreach _s $_sides {
            if {$_s ni {left right bottom top edge}} { error "${_arr}(oss,macro,blockage_sides): unknown side '$_s' (left right bottom top, or edge)" }
        }
        if {"edge" in $_sides && [llength $_sides] > 1} { error "${_arr}(oss,macro,blockage_sides): edge is used alone" }
        set _blk  [ord::get_db_block]
        set _dbu  [[ord::get_db_tech] getDbUnitsPerMicron]
        set _halo [expr {round([oss_get $_arr oss,macro,halo] * $_dbu)}]
        set _c    [$_blk getCoreArea]
        lassign [list [$_c xMin] [$_c yMin] [$_c xMax] [$_c yMax]] _cx0 _cy0 _cx1 _cy1
        set _ecm  [[ord::get_db] findMaster [oss_trk endcap]]
        if {$_ecm eq "NULL"} { error "endcap master [oss_trk endcap] not in the LEFs" }
        set _ecw  [$_ecm getWidth]
        set _macros {}
        foreach _i [$_blk getInsts] {
            if {[[$_i getMaster] isBlock]} { lappend _macros $_i }
        }
        # regions: {label side x0 y0 x1 y1}; holes: open stacked channels (edge only)
        set _regions {}
        set _holes {}
        if {$_sides eq "edge"} {
            set _ch [expr {round([oss_get $_arr oss,fp,macro_channel] * $_dbu)}]
            # Clusters: macros whose boxes are within macro_channel in x and y (gap
            # neighbours and diagonal neighbours across a junction) belong together
            set _nm [llength $_macros]
            for {set _p 0} {$_p < $_nm} {incr _p} { set _cl($_p) $_p }
            for {set _p 0} {$_p < $_nm} {incr _p} {
                set _A [[lindex $_macros $_p] getBBox]
                for {set _q [expr {$_p + 1}]} {$_q < $_nm} {incr _q} {
                    set _B [[lindex $_macros $_q] getBBox]
                    set _gx [expr {max([$_B xMin] - [$_A xMax], [$_A xMin] - [$_B xMax])}]
                    set _gy [expr {max([$_B yMin] - [$_A yMax], [$_A yMin] - [$_B yMax])}]
                    if {$_gx <= $_ch && $_gy <= $_ch} {
                        set _ra $_cl($_p); while {$_cl($_ra) != $_ra} { set _ra $_cl($_ra) }
                        set _rb $_cl($_q); while {$_cl($_rb) != $_rb} { set _rb $_cl($_rb) }
                        set _cl($_rb) $_ra
                    }
                }
            }
            # open stacked channels: x-overlapping macro pairs, vertical gap <= macro_channel
            set _open [oss_fp_opt oss,macro,open_channels]
            foreach _o $_open {
                if {$_o ni {stacked}} { error "${_arr}(oss,macro,open_channels): unknown '$_o' (stacked)" }
            }
            if {"stacked" in $_open} {
                for {set _p 0} {$_p < $_nm} {incr _p} {
                    set _A [[lindex $_macros $_p] getBBox]
                    for {set _q [expr {$_p + 1}]} {$_q < $_nm} {incr _q} {
                        set _B [[lindex $_macros $_q] getBBox]
                        set _ox0 [expr {max([$_A xMin], [$_B xMin])}]; set _ox1 [expr {min([$_A xMax], [$_B xMax])}]
                        if {$_ox1 <= $_ox0} continue
                        if {[$_B yMin] >= [$_A yMax]} { set _hy0 [$_A yMax]; set _hy1 [$_B yMin] } \
                        elseif {[$_A yMin] >= [$_B yMax]} { set _hy0 [$_B yMax]; set _hy1 [$_A yMin] } else continue
                        if {$_hy1 - $_hy0 > $_ch || $_hy1 <= $_hy0} continue
                        # only facing neighbours: no third macro inside the channel
                        set _between 0
                        foreach _k $_macros {
                            if {$_k eq [lindex $_macros $_p] || $_k eq [lindex $_macros $_q]} continue
                            set _K [$_k getBBox]
                            if {[$_K xMax] > $_ox0 && [$_K xMin] < $_ox1 && [$_K yMax] > $_hy0 && [$_K yMin] < $_hy1} { set _between 1; break }
                        }
                        if {$_between} continue
                        lappend _holes [list $_ox0 $_hy0 $_ox1 $_hy1]
                        handle_info [format "  open channel %s / %s (%.2f %.2f %.2f %.2f): no soft blockage" \
                            [[lindex $_macros $_p] getName] [[lindex $_macros $_q] getName] \
                            [expr {$_ox0 / double($_dbu)}] [expr {$_hy0 / double($_dbu)}] [expr {$_ox1 / double($_dbu)}] [expr {$_hy1 / double($_dbu)}]]
                    }
                }
            }
            set _cbox [dict create]
            set _cnam [dict create]
            for {set _p 0} {$_p < $_nm} {incr _p} {
                set _r $_p; while {$_cl($_r) != $_r} { set _r $_cl($_r) }
                set _b [[lindex $_macros $_p] getBBox]
                set _bb [list [$_b xMin] [$_b yMin] [$_b xMax] [$_b yMax]]
                if {[dict exists $_cbox $_r]} {
                    lassign [dict get $_cbox $_r] _a0 _b0 _a1 _b1
                    set _bb [list [expr {min($_a0, [lindex $_bb 0])}] [expr {min($_b0, [lindex $_bb 1])}] \
                                  [expr {max($_a1, [lindex $_bb 2])}] [expr {max($_b1, [lindex $_bb 3])}]]
                }
                dict set _cbox $_r $_bb
                dict lappend _cnam $_r [[lindex $_macros $_p] getName]
            }
            dict for {_r _bb} $_cbox {
                lassign $_bb _x0 _y0 _x1 _y1
                set _ns [dict get $_cnam $_r]
                set _n [expr {[llength $_ns] == 1 ? [lindex $_ns 0] : "[lindex $_ns 0]+[expr {[llength $_ns] - 1}]"}]
                set _nl [expr {$_x0 - $_cx0 <= $_ch}]; set _nr [expr {$_cx1 - $_x1 <= $_ch}]
                set _nb [expr {$_y0 - $_cy0 <= $_ch}]; set _nt [expr {$_cy1 - $_y1 <= $_ch}]
                # every free row inside the cluster envelope — gaps between macros, the
                # junctions where gaps meet, and the gap ends / corners out to each core edge
                # the cluster sits within macro_channel of — soft (buffers only, no logic).
                # Soft, not hard: those rows carry well taps, and detailed placement rejects
                # fixed cells under a hard blockage.
                if {[llength $_ns] > 1} {
                    lappend _regions $_n gap [expr {$_nl ? $_cx0 : $_x0}] [expr {$_nb ? $_cy0 : $_y0}] \
                                             [expr {$_nr ? $_cx1 : $_x1}] [expr {$_nt ? $_cy1 : $_y1}]
                }
                # hard from each macro of the cluster to each core edge the cluster sits within
                # macro_channel of, over the macro's own span (no cells between macro and edge)
                foreach _i $_macros {
                    if {[$_i getName] ni $_ns} continue
                    set _b [$_i getBBox]
                    lassign [list [$_b xMin] [$_b yMin] [$_b xMax] [$_b yMax]] _mx0 _my0 _mx1 _my1
                    set _mn [$_i getName]
                    if {$_nl && $_mx0 - $_cx0 <= $_ch} { lappend _regions $_mn left   $_cx0 $_my0 $_mx0 $_my1 }
                    if {$_nr && $_cx1 - $_mx1 <= $_ch} { lappend _regions $_mn right  $_mx1 $_my0 $_cx1 $_my1 }
                    if {$_nb && $_my0 - $_cy0 <= $_ch} { lappend _regions $_mn bottom $_mx0 $_cy0 $_mx1 $_my0 }
                    if {$_nt && $_cy1 - $_my1 <= $_ch} { lappend _regions $_mn top    $_mx0 $_my1 $_mx1 $_cy1 }
                }
            }
        } else {
            foreach _i $_macros {
                set _b [$_i getBBox]
                lassign [list [$_b xMin] [$_b yMin] [$_b xMax] [$_b yMax]] _x0 _y0 _x1 _y1
                foreach _s $_sides {
                    switch $_s {
                        left   { lappend _regions [$_i getName] $_s $_cx0 $_cy0 $_x0 [expr {$_y1 + $_halo}] }
                        right  { lappend _regions [$_i getName] $_s $_x1 $_cy0 $_cx1 [expr {$_y1 + $_halo}] }
                        bottom { lappend _regions [$_i getName] $_s $_x0 $_cy0 $_x1 $_y0 }
                        top    { lappend _regions [$_i getName] $_s $_x0 $_y1 $_x1 $_cy1 }
                    }
                }
            }
        }
        foreach {_lab _s _a _bb _cc _d} $_regions {
            set _a [expr {max($_a, $_cx0)}]; set _bb [expr {max($_bb, $_cy0)}]
            set _cc [expr {min($_cc, $_cx1)}]; set _d [expr {min($_d, $_cy1)}]
            if {$_cc <= $_a || $_d <= $_bb} continue
            # rows inside the region, minus their endcap sites; rows with the
            # same x span merge into one blockage
            set _spans [dict create]
            foreach _r [$_blk getRows] {
                set _rb [$_r getBBox]
                if {[$_rb yMax] <= $_bb || [$_rb yMin] >= $_d} continue
                set _sx0 [expr {max($_a, [$_rb xMin] + $_ecw)}]
                set _sx1 [expr {min($_cc, [$_rb xMax] - $_ecw)}]
                if {$_sx1 <= $_sx0} continue
                set _k "$_sx0 $_sx1"
                if {[dict exists $_spans $_k]} {
                    lassign [dict get $_spans $_k] _ya _yb
                    dict set _spans $_k [list [expr {min($_ya, [$_rb yMin])}] [expr {max($_yb, [$_rb yMax])}]]
                } else {
                    dict set _spans $_k [list [$_rb yMin] [$_rb yMax]]
                }
            }
            if {[dict size $_spans] == 0} {
                handle_info "  $_lab $_s: no rows in the region — no blockage"
                continue
            }
            set _rects {}
            dict for {_k _y} $_spans {
                lassign $_k _sx0 _sx1
                lassign $_y _sy0 _sy1
                if {$_s eq "gap"} {
                    set _rects [concat $_rects [oss_rect_minus_holes [list $_sx0 $_sy0 $_sx1 $_sy1] $_holes]]
                } else {
                    lappend _rects [list $_sx0 $_sy0 $_sx1 $_sy1]
                }
            }
            foreach _rc $_rects {
                lassign $_rc _sx0 _sy0 _sx1 _sy1
                set _bk [odb::dbBlockage_create $_blk $_sx0 $_sy0 $_sx1 $_sy1]
                # channels between macros: soft (buffers only); everything else hard
                if {$_s eq "gap"} { $_bk setSoft }
                # no cell can go under a hard blockage, so its well taps serve nothing — and
                # detailed placement rejects fixed cells there (DPL-0004): remove them
                if {$_s ne "gap"} {
                    set _nt 0
                    foreach _i [$_blk getInsts] {
                        if {[[$_i getMaster] getName] ne [oss_trk well_tap]} continue
                        set _ib [$_i getBBox]
                        if {[$_ib xMin] >= $_sx0 && [$_ib xMax] <= $_sx1 && [$_ib yMin] >= $_sy0 && [$_ib yMax] <= $_sy1} {
                            odb::dbInst_destroy $_i; incr _nt
                        }
                    }
                    if {$_nt} { handle_info "  $_lab $_s: $_nt well taps under the blockage removed" }
                }
                handle_info [format "  placement blockage %s %-6s %s (%.2f %.2f %.2f %.2f)" $_lab $_s \
                    [expr {$_s eq "gap" ? "soft" : "hard"}] \
                    [expr {$_sx0 / double($_dbu)}] [expr {$_sy0 / double($_dbu)}] [expr {$_sx1 / double($_dbu)}] [expr {$_sy1 / double($_dbu)}]]
            }
        }
    }
}

# place_macros.rpt: every child hard-block instance with its origin,
# orientation and bounding box (nothing to report without child blocks).
proc oss_fp_macro_report {blocks} {
    set _rows {}
    foreach _b $blocks { foreach _inst [oss_block_insts $_b] { lappend _rows $_inst $_b } }
    foreach _inst [oss_memory_insts $blocks] {
        lappend _rows $_inst [[[[ord::get_db_block] findInst $_inst] getMaster] getName]
    }
    if {[llength $_rows] == 0} return
    set _dbu [[ord::get_db_tech] getDbUnitsPerMicron]
    set _fh [open "$::REPORTS_DIR/place_macros.rpt" w]
    foreach {_inst _b} $_rows {
        set _i [[ord::get_db_block] findInst $_inst]
        set _bb [$_i getBBox]
        puts $_fh [format "%-20s %-14s origin (%.3f, %.3f) %s  bbox (%.3f %.3f %.3f %.3f)" $_inst $_b \
            [expr {[lindex [$_i getLocation] 0] / double($_dbu)}] [expr {[lindex [$_i getLocation] 1] / double($_dbu)}] \
            [$_i getOrient] [expr {[$_bb xMin] / double($_dbu)}] [expr {[$_bb yMin] / double($_dbu)}] \
            [expr {[$_bb xMax] / double($_dbu)}] [expr {[$_bb yMax] / double($_dbu)}]]
    }
    close $_fh
}

# IO pins + well taps / endcaps. Report: oss_fp_io_report.
proc oss_fp_pins_taps {} {
    oss_fp_pins
    set _halo [oss_get [oss_flow_arr] oss,macro,halo]
    tapcell -distance [oss_trk well_tap_distance] \
            -tapcell_master [oss_trk well_tap] -endcap_master [oss_trk endcap] \
            -halo_width_x $_halo -halo_width_y $_halo
    oss_fp_macro_blockages           ;# after tapcell: clipped to the remaining rows
}

# IO pins: <flow>(oss,pins,constraints) groups + oss,pins,region (place_pins).
proc oss_fp_pins {} {
    set _arr [oss_flow_arr]
    # <flow>(oss,pins,constraints): per-group port placement — a list of
    # {region pin_glob ...} (region as set_io_pin_constraint: top:*,
    # left:100-400 …); each group's pins stay together (-group) in its region.
    # A glob matching no signal pin is an error.
    # <flow>(oss,pins,region): region for every signal pin no group took
    # (e.g. top:* — a macro's pins facing its parent's logic); "" = all edges
    if {![info exists ::${_arr}(oss,pins,region)]} { error "${_arr}(oss,pins,region) is not set" }
    set _rg [set ::${_arr}(oss,pins,region)]
    set _sig {}
    foreach _bt [[ord::get_db_block] getBTerms] {
        if {[$_bt getSigType] ni {POWER GROUND}} { lappend _sig [$_bt getName] }
    }
    set _taken {}
    foreach _grp [oss_fp_opt oss,pins,constraints] {
        set _reg [lindex $_grp 0]
        set _names {}
        foreach _g [lrange $_grp 1 end] {
            set _m [lsearch -all -inline -glob $_sig $_g]
            if {![llength $_m]} { error "${_arr}(oss,pins,constraints): '$_g' matches no signal pin" }
            foreach _n $_m { if {$_n ni $_taken && $_n ni $_names} { lappend _names $_n } }
        }
        if {![llength $_names]} continue
        set_io_pin_constraint -pin_names $_names -region $_reg -group
        lappend _taken {*}$_names
        handle_info "IO pins: [llength $_names] pins grouped on $_reg ([join [lrange $_grp 1 end] { }])"
    }
    set _rest [lmap _n $_sig { expr {$_n in $_taken ? [continue] : $_n} }]
    if {$_rg ne "" && [llength $_rest]} {
        set_io_pin_constraint -pin_names $_rest -region $_rg
        handle_info "IO pins: [llength $_rest] signal pins on $_rg"
    }
    place_pins -hor_layers [oss_get $_arr oss,pins,hor_layer] \
               -ver_layers [oss_get $_arr oss,pins,ver_layer]
}

# io_placement.rpt: every placed IO pin with its direction, layer, location.
proc oss_fp_io_report {} {
    set _dbu [[ord::get_db_tech] getDbUnitsPerMicron]
    set _fh [open "$::REPORTS_DIR/io_placement.rpt" w]
    foreach _bt [[ord::get_db_block] getBTerms] {
        foreach _p [$_bt getBPins] {
            set _boxes [$_p getBoxes]
            if {[llength $_boxes] == 0} continue
            set _bb [$_p getBBox]
            set _l [[[lindex $_boxes 0] getTechLayer] getName]
            puts $_fh [format "%-32s %-6s %-5s (%.3f, %.3f)" [$_bt getName] [$_bt getIoType] $_l \
                [expr {[$_bb xMin] / double($_dbu)}] [expr {[$_bb yMin] / double($_dbu)}]]
        }
    }
    close $_fh
}

# Power intent (UPF supplies / global connections) + hierarchical power grid.
proc oss_fp_power {design blocks} {
    oss_apply_upf $design
    if {![oss_pdn_enabled]} {
        handle_info "PDN off (project(pdn,enable)) — supplies connected logically, no power grid"
        return
    }
    set _p [oss_pdn $design $blocks]
    handle_info "PDN: [dict get $_p position] pins=[dict get $_p pins] rails=[dict get $_p rails]"
    oss_pdn_hard_macros $blocks
    oss_check_power
}

# ── Node graph (branches) ────────────────────────────────────────────────────
# Command files are shared by every node of a stage type: main-trunk place1
# and branch nodes (place2, route2_fix, …) created with add-node /
# create-branch. The node being run comes from the launch wrapper
# (CBFLOW_NODE_NAME); its upstream from setup/runtime_flow_config.tcl for
# branch nodes, else the flow's dependencies,<node>.
# Thin aliases of the shared cbflow_* node-graph helpers (utils.tcl).
proc oss_node_name {stage} { return [cbflow_node_name] }
proc oss_load_runtime_nodes {} { cbflow_load_runtime_nodes }
proc oss_node_deps {node} { return [cbflow_node_deps $node] }
proc oss_node_type {node} { return [cbflow_node_type $node] }
proc oss_upstream_node {} { return [cbflow_upstream_node] }
proc oss_chain_node {type} { return [cbflow_chain_node $type] }
proc oss_source_node {types} { return [cbflow_source_node $types] }

# Stage artefacts use design-independent names so node configs can declare
# mandatory_outputs as data: every stage writes outputs/<stage>.<ext>, the
# signoff/export stages write outputs/final.<ext>; release renames to
# <design>.<ext>.
proc oss_node_output {node file} {
    set _f "$::DIRS(run)/work/$::FLOW_TYPE/$node/outputs/$file"
    if {![file exists $_f]} {
        if {[cbflow_node_bypassed $node]} {
            error "upstream artefact not found: $_f ($node was bypassed and writes no outputs)"
        }
        error "upstream artefact not found: $_f (did $node complete?)"
    }
    return $_f
}

# Physical deliverables of a loaded design, as OpenROAD command lines (so
# signoff evals them in its own session and export_data runs them in an
# OpenROAD it starts on another stage's database): DEF, logical netlist,
# power-aware LVS netlist (no physical-only cells — fillers / well taps hold
# no devices), abstract LEF, CDL (standard-cell + memory + child-block
# masters), database. outdir/final.<ext>.
# (+ final.scandef when the database holds scan chains — read from the
# SYNTH scandef by PNR init_design with project(dft,enable))
proc oss_deliverable_cmds {outdir blocks} {
    set _cdl [list [oss_trk cdl_stdcell] {*}[oss_hard_macro_files cdl]]
    foreach _b $blocks { lappend _cdl [oss_get tech block,$_b,cdl] }
    return [list \
        [list write_def $outdir/final.def] \
        [list write_verilog $outdir/final.v] \
        [list write_verilog -include_pwr_gnd -remove_cells [concat [oss_trk fillers] [oss_trk well_tap]] $outdir/final.lvs.v] \
        [list write_abstract_lef -bloat_occupied_layers $outdir/final.lef] \
        [list write_cdl -masters $_cdl $outdir/final.cdl] \
        [list write_db $outdir/final.odb] \
        [list source [file join $::env(FLOW_DIR) global utils utilities $::env(UTILITIES_VERSION) oss_scandef.tcl]] \
        "if {\[llength \[\[\[ord::get_db_block\] getDft\] getScanChains\]\]} { oss_write_scandef $outdir/final.scandef [oss_get project dft,max_chain_length] }"]
}

# Views KLayout merges into a block's GDS: tech + track LEFs, standard-cell
# GDS, memory macros, every child block's LEF / GDS -> {lefs gds}.
proc oss_export_views {blocks} {
    set _lefs [list [oss_ms "[oss_track],lef_tech"] {*}[oss_cell_lefs]]
    set _gds [list [oss_trk gds_stdcell]]
    lappend _gds  {*}[oss_hard_macro_files gds]
    foreach _b $blocks {
        set _v [hier_block_views $_b]
        lappend _lefs [dict get $_v lef]
        lappend _gds  [dict get $_v gds]
    }
    return [list $_lefs $_gds]
}

# DEF -> GDS recipe (a KLayout Python script at _py): the DEF over the LEFs,
# every macro filled from its GDS, min-area repair per
# <arr>(oss,export,min_area_layers). Shared by the PNR and ECO export steps.
proc oss_def2gds_script {_py design_name _def _lefs _gds _out arr} {
    upvar #0 $arr _fa
    set _fh [open $_py w]
    puts $_fh "import pya, sys"
    puts $_fh "opts = pya.LoadLayoutOptions()"
    puts $_fh "cfg = opts.lefdef_config"
    puts $_fh "cfg.map_file = '[oss_get tech klayout,def_layer_map]'"
    puts $_fh "cfg.lef_files = \[[join [lmap _l $_lefs {format "'%s'" $_l}] {, }]\]"
    # 2 = never draw LEF geometry: every macro (std cell or child block) is an
    # empty cell filled from its GDS. (1 draws LEF geometry — child-block OBS
    # blankets shorted the child for LVS.)
    puts $_fh "cfg.macro_resolution_mode = 2"
    puts $_fh "cfg.read_lef_with_def = False"
    puts $_fh "ly = pya.Layout()"
    puts $_fh "ly.read('$_def', opts)"
    foreach _g $_gds { puts $_fh "ly.read('$_g')" }
    puts $_fh "top = ly.cell('$design_name')"
    puts $_fh "out = pya.Layout(); out.dbu = ly.dbu"
    puts $_fh "out.create_cell('$design_name').copy_tree(top)"
    puts $_fh "empty = sorted(c.name for c in out.each_cell() if c.is_empty() and c.name != '$design_name')"
    puts $_fh "if empty:"
    puts $_fh "    print('ERROR: cells without GDS geometry: ' + ' '.join(empty)); sys.exit(1)"
    # Min-area repair: the detailed router leaves via-pair pads (M2M3+M3M4
    # 0.23 um apart) below the layer AREA rule on sky130 while reporting them
    # clean. Grow each undersized top-level polygon along its long axis to
    # the minimum, on the manufacturing grid. PV DRC/LVS verify the result.
    puts $_fh "import math"
    puts $_fh "fixes = \[\]"
    # Empty list = repair off (violations stay in the layout, PV reports them).
    if {![info exists _fa(oss,export,min_area_layers)]} { error "${arr}(oss,export,min_area_layers) is not set" }
    # Layout units: out.dbu (um per DBU, from the DEF); patches snap to
    # tech(manufacturing_grid) (um).
    if {[llength $_fa(oss,export,min_area_layers)]} {
        puts $_fh "dbu = out.dbu; grid = int(round([oss_get tech manufacturing_grid] / dbu))"
    }
    foreach {_gl _gd _amin} $_fa(oss,export,min_area_layers) {
        puts $_fh "li = out.layer($_gl, $_gd); amin = int(round($_amin / (dbu * dbu)))"
        puts $_fh "allm = pya.Region(out.top_cell().begin_shapes_rec(li)).merged()"
        puts $_fh "for p in allm.each():"
        puts $_fh "    if p.area() >= amin: continue"
        puts $_fh "    b = p.bbox(); w, h = b.width(), b.height()"
        puts $_fh "    if w >= h:"
        puts $_fh "        need = int(math.ceil((amin / h - w) / 2.0 / grid)) * grid + grid"
        puts $_fh "        nb = pya.Box(b.left - need, b.bottom, b.right + need, b.top)"
        puts $_fh "    else:"
        puts $_fh "        need = int(math.ceil((amin / w - h) / 2.0 / grid)) * grid + grid"
        puts $_fh "        nb = pya.Box(b.left, b.bottom - need, b.right, b.top + need)"
        puts $_fh "    out.top_cell().shapes(li).insert(nb)"
        puts $_fh "    fixes.append('$_gl/$_gd %.4f um2 at (%.3f,%.3f) -> %.4f um2' % (p.area()*dbu*dbu, b.left*dbu, b.bottom*dbu, nb.area()*dbu*dbu))"
    }
    puts $_fh "open('$::REPORTS_DIR/export_min_area_fixes.rpt', 'w').write('min-area patches (GDS only, not in DEF): %d\\n' % len(fixes) + '\\n'.join(fixes) + '\\n')"
    puts $_fh "print('min-area patches: %d' % len(fixes))"
    puts $_fh "out.write('$_out')"
    puts $_fh "print('GDS written: $_out cells=%d' % out.cells())"
    close $_fh
}

# Load a finished node's design for reporting / interactive work: its
# database (outputs/<stage>.odb, else final.odb, else any .odb), timing views,
# SDC; propagated clocks from CTS on; the pro SPEF from pro on, else
# placement-estimated parasitics. Used by checks_openroad.tcl
# (cbflow-oss-checks) and the OpenROAD interactive session.
# Node whose MMMC views a node times on: its own; FP nodes use the FP run's
# init_design node's (the FP stages read them the same way)
proc oss_view_node {node} {
    return [expr {$::FLOW_TYPE eq "FP" ? [cbflow_chain_node init_design] : $node}]
}

proc oss_load_node {node blocks {sdc 1}} {
    set _st [cbflow_node_type $node]
    set_thread_count [oss_get [oss_flow_arr] oss,threads]
    set _vn [oss_view_node $node]
    oss_read_corners $_vn $blocks
    set _out "[cbflow_node_dir $node]/outputs"
    set _odb [lindex [glob -nocomplain "$_out/$_st.odb" "$_out/final.odb" "$_out/*.odb"] 0]
    if {$_odb eq ""} { error "no database in $_out — did $node complete?" }
    read_db $_odb
    if {$sdc} {
        read_sdc [oss_sdc_file]
        oss_stage_clocks $node
    }
    set _pro ""
    if {$_st eq "pro"} { set _pro $node } elseif {$_st eq "signoff"} { set _pro [lindex [cbflow_node_deps $node] 0] }
    if {$_pro ne ""} {
        foreach _v [oss_node_views $_vn] {
            set _s "[cbflow_node_dir $_pro]/outputs/final_[oss_view_attr $_v rc_corner].spef"
            if {[file exists $_s]} { read_spef -corner $_v $_s }
        }
    } else {
        oss_set_wire_rc
        catch { estimate_parasitics -placement }
    }
    return $_odb
}

# Routing layer range "min-max" for kind signal | clock from
# <flow>(oss,route,<kind>_layers): "tech" = the metal stack (a child block's
# signals stop under the PDN's horizontal strap — oss_signal_layers; clocks
# within tech clock_routing_layer_min/max, clipped to the signal range), or an
# explicit "met1-met4".
proc oss_layer_range {kind} {
    global design_name blocks
    set _v [oss_get [oss_flow_arr] oss,route,${kind}_layers]
    set _layers [oss_ms metal_layers]
    if {$_v ne "tech"} {
        lassign [split $_v -] _a _b
        foreach _l [list $_a $_b] {
            if {[lsearch -exact $_layers $_l] < 0} { error "[oss_flow_arr](oss,route,${kind}_layers) $_v: $_l is not in [join $_layers]" }
        }
        return $_v
    }
    lassign [oss_signal_layers $design_name $blocks] _min _max
    if {$kind eq "signal"} { return ${_min}-${_max} }
    set _cmin [oss_ms clock_routing_layer_min]
    set _cmax [oss_ms clock_routing_layer_max]
    if {[lsearch -exact $_layers $_cmax] > [lsearch -exact $_layers $_max]} { set _cmax $_max }
    if {[lsearch -exact $_layers $_cmin] > [lsearch -exact $_layers $_cmax]} { set _cmin $_cmax }
    return ${_cmin}-${_cmax}
}

# Effort preset for kind place | timing | route: the option dict of the
# level <flow>(oss,effort,<kind>) selects (config data, no defaults).
proc oss_effort {kind} {
    set _arr [oss_flow_arr]
    set _lvl [oss_get $_arr oss,effort,$kind]
    if {$_lvl ni {low medium high}} { error "${_arr}(oss,effort,$kind) must be low | medium | high, got '$_lvl'" }
    set _d [oss_get $_arr oss,effort,$kind,$_lvl]
    handle_info "effort $kind $_lvl: $_d"
    return $_d
}

# "-flag" when the effort dict / config value is true, else nothing ({*} it).
proc oss_flag {cond flag} { return [expr {[is_true $cond] ? [list $flag] : {}}] }

# "-opt value" unless value is 0 (= let the tool derive it), else nothing.
proc oss_opt_nz {opt value} { return [expr {$value == 0 ? {} : [list $opt $value]}] }

# Standard-cell utilization (percent) over the core area hard macros leave
# (the checklist's "Utilization", oss_checklist_metrics).
proc oss_std_utilization {} {
    set _blk [ord::get_db_block]
    set _dbu [$_blk getDbUnitsPerMicron]
    set _std 0.0; set _macro 0.0
    foreach _i [$_blk getInsts] {
        set _m [$_i getMaster]
        set _ar [expr {[$_m getWidth] * double([$_m getHeight]) / ($_dbu * $_dbu)}]
        if {[$_m isBlock]} { set _macro [expr {$_macro + $_ar}] } elseif {![$_m isFiller]} { set _std [expr {$_std + $_ar}] }
    }
    set _c [$_blk getCoreArea]
    set _core [expr {([$_c xMax] - [$_c xMin]) * double([$_c yMax] - [$_c yMin]) / ($_dbu * $_dbu)}]
    return [expr {100.0 * $_std / ($_core - $_macro)}]
}

# Placement utilization vs <flow>(oss,max_utilization) (percent): over the
# limit is a violation (error with oss,fail_on_violations, else a warning).
proc oss_check_utilization {} {
    set _arr [oss_flow_arr]
    set _max [oss_get $_arr oss,max_utilization]
    set _u [format %.1f [oss_std_utilization]]
    handle_info "standard-cell utilization ${_u}% (max ${_max}%)"
    if {$_u > $_max} {
        set _msg "utilization ${_u}% exceeds ${_arr}(oss,max_utilization) ${_max}%"
        if {[is_true [oss_get $_arr oss,fail_on_violations]]} { error $_msg }
        handle_warning "$_msg — reported, flow continues"
    }
}

# Don't-touch: <flow>(oss,dont_touch,instances|nets) name patterns ({} = none;
# the key must exist). A pattern that matches nothing is an error.
proc oss_dont_touch {} {
    set _arr [oss_flow_arr]
    foreach {_k _get} {instances get_cells nets get_nets} {
        if {![info exists ::${_arr}(oss,dont_touch,$_k)]} { error "${_arr}(oss,dont_touch,$_k) is not set — required by the opensource flow ({} = none)" }
        foreach _p [set ::${_arr}(oss,dont_touch,$_k)] {
            set _o [$_get -quiet $_p]
            if {[llength $_o] == 0} { error "${_arr}(oss,dont_touch,$_k): '$_p' matches nothing" }
            set_dont_touch $_o
            handle_info "dont_touch $_k $_p ([llength $_o])"
        }
    }
}

# Path groups <flow>(oss,path_groups) {NAME {from to} ...}. from / to are a
# token or a token list (union):
#   regs     sequential cells that are not memory macros or clock gates
#   inputs   input ports           outputs  output ports
#   mems     memory-macro instances (library tag memory category)
#   icgs     integrated clock gates (tech(<track>,icg_cells) + the master of
#            tech(<track>,icg_scan_cell))
#   any      no restriction on that side
# (all_registers / all_inputs / all_outputs: the raw tool sets.) With the
# default set R2R I2R R2O I2O CG MEM_IN MEM_OUT every timed path is in exactly
# one group (oss_group_timing reports what no group claims as ungrouped).
proc oss_path_group_objs {tok} {
    global oss_pg_cache
    if {[info exists oss_pg_cache($tok)]} { return $oss_pg_cache($tok) }
    switch -- $tok {
        inputs - all_inputs   { set _o [all_inputs] }
        outputs - all_outputs { set _o [all_outputs] }
        all_registers         { set _o [all_registers] }
        mems {
            set _o {}
            foreach _m [oss_memory_cells] { lappend _o {*}[get_cells -hierarchical -quiet -filter "ref_name == $_m"] }
        }
        icgs {
            set _o {}
            set _ms [concat [oss_trk icg_cells] [lindex [split [oss_trk icg_scan_cell] /] 0]]
            foreach _m [lsort -unique $_ms] { lappend _o {*}[get_cells -hierarchical -quiet -filter "ref_name == $_m"] }
        }
        regs {
            set _skip [dict create]
            foreach _c [concat [oss_path_group_objs mems] [oss_path_group_objs icgs]] { dict set _skip [get_full_name $_c] 1 }
            set _o {}
            foreach _c [all_registers] { if {![dict exists $_skip [get_full_name $_c]]} { lappend _o $_c } }
        }
        default { error "path group token '$tok' unknown (regs inputs outputs mems icgs any)" }
    }
    set oss_pg_cache($tok) $_o
    return $_o
}
# Define <flow>(oss,path_groups) in the loaded design (fresh endpoint sets;
# defining a group again is harmless). Returns the groups defined — a group
# whose from / to matches nothing in the design is left out.
proc oss_define_path_groups {} {
    unset -nocomplain ::oss_pg_cache
    set _defined {}
    foreach {_g _ft} [oss_get [oss_flow_arr] oss,path_groups] {
        set _a [oss_path_group_args {*}$_ft]
        if {[llength $_a] == 0} continue
        catch {group_path -name $_g {*}$_a}
        lappend _defined $_g
    }
    return $_defined
}
# group_path arguments of a group's {from to}; {} when a side matches nothing
# in this design (the group is then not defined — an empty -from / -to would
# mean "everything").
proc oss_path_group_args {from to} {
    set _args {}
    foreach {_opt _toks} [list -from $from -to $to] {
        if {$_toks eq "any"} continue
        set _o {}
        foreach _tk $_toks { lappend _o {*}[oss_path_group_objs $_tk] }
        if {[llength $_o] == 0} { return {} }
        lappend _args $_opt $_o
    }
    return $_args
}

# Low-power cell placement: every isolation / level-shifter instance
# (tech(<track>,isolation|level_shifter) masters) is moved next to the
# power-domain boundary pin it serves — the hard-macro pins (another domain's
# block) and ports on its signal nets — before legalization; the detailed
# placement that follows snaps it to the nearest legal site. Report:
# <reports>/lp_placement.rpt. No LP cells: nothing to do.
proc oss_place_lp_cells {} {
    set _blk [ord::get_db_block]
    set _dbu [$_blk getDbUnitsPerMicron]
    set _masters [concat [oss_trk isolation] [oss_trk level_shifter]]
    set L [list "Low-power cell placement (isolation / level shifters next to the domain boundary pin)"]
    set _n 0; set _skip 0
    foreach _i [$_blk getInsts] {
        set _m [[$_i getMaster] getName]
        if {$_m ni $_masters} continue
        set _xs {}; set _ys {}; set _what {}
        foreach _it [$_i getITerms] {
            set _net [$_it getNet]
            if {$_net eq "NULL" || [$_net getSigType] in {POWER GROUND}} continue
            foreach _o [$_net getITerms] {
                if {[$_o getInst] eq $_i || ![[[$_o getInst] getMaster] isBlock]} continue
                lassign [$_o getAvgXY] _ok _x _y
                if {$_ok} { lappend _xs $_x; lappend _ys $_y; lappend _what "[[$_o getInst] getName]/[[$_o getMTerm] getName]" }
            }
            foreach _bt [$_net getBTerms] {
                lassign [$_bt getFirstPinLocation] _ok _x _y
                if {$_ok} { lappend _xs $_x; lappend _ys $_y; lappend _what "port [$_bt getName]" }
            }
        }
        if {![llength $_xs]} { incr _skip; lappend L "  [$_i getName] ($_m): no boundary pin on its nets — left to the placer"; continue }
        set _x [expr {([tcl::mathop::+ {*}$_xs] / [llength $_xs]) / double($_dbu)}]
        set _y [expr {([tcl::mathop::+ {*}$_ys] / [llength $_ys]) / double($_dbu)}]
        lassign [$_i getLocation] _ox _oy
        set _d [expr {(abs($_ox / double($_dbu) - $_x) + abs($_oy / double($_dbu) - $_y))}]
        place_inst -name [$_i getName] -location [list $_x $_y] -status PLACED
        lappend L [format "  %s (%s) -> %.1f %.1f um near %s (moved %.1f um)" [$_i getName] $_m $_x $_y [join [lsort -unique $_what] {, }] $_d]
        incr _n
    }
    lappend L "Placed: $_n   no boundary pin: $_skip"
    set _fh [open "$::REPORTS_DIR/lp_placement.rpt" w]; puts $_fh [join $L \n]; close $_fh
    handle_info "low-power cells: $_n placed at their domain boundary pins, $_skip left to the placer (lp_placement.rpt)"
}

# Propagated clocks once the clock tree exists (cts and later stages).
proc oss_stage_clocks {node} {
    if {[cbflow_node_type $node] in {cts cts_opt route pro signoff}} { set_propagated_clock [all_clocks] }
}

# Database written by an upstream node: <node>/outputs/<stage type>.odb.
proc oss_prev_odb {prev_node} {
    return [oss_node_output $prev_node "[oss_node_type $prev_node].odb"]
}

proc oss_stage_out {file} {
    file mkdir "$::WORK_DIR/outputs"
    return "$::WORK_DIR/outputs/$file"
}

# The per-corner option of an OpenSTA command: newer builds call corners
# "scenes" (-scene), older builds -corner.
proc oss_corner_opt {cmd} {
    if {![catch {info body $cmd} _b] && [string match "*-scene*" $_b]} { return "-scene" }
    return "-corner"
}

# Write any command's output to a report file (OpenSTA redirection — works
# for OpenROAD commands that have no `>` / -out_file support).
proc oss_report {file args} {
    sta::redirect_file_begin $file
    set _rc [catch {uplevel 1 $args} _err]
    sta::redirect_file_end
    if {$_rc} { error $_err }
}

# Worst setup/hold slack across the node's corners, written to a metrics file
# the validate step and dashboards can read.
# Path-group timing: <flow>(oss,path_groups) (tokens: oss_path_group_objs).
# For every view (corner; {} = the single loaded corner) x setup/hold x group:
# report <prefix>_<setup|hold>_<group>[_<view>].rpt (<flow>(oss,path_groups,
# report_paths) paths), the table <prefix>_path_groups.rpt (WNS / TNS / NVP /
# endpoints per view x check x group + the endpoints no group claims) and
# return "# scenario:"-ready lines "<Setup|Hold> <group> <WNS|TNS|NVP> : value"
# per view as {view lines ...}. A group that matches nothing in the design is
# N/A.
# Number of violating paths (endpoints with negative slack), max = setup,
# min = hold; args e.g. -corner <view>. (sta::endpoint_violation_count
# crashes this OpenROAD build.)
proc oss_nvp {min_max args} {
    return [llength [find_timing_paths -path_delay $min_max -slack_max 0 \
                         -group_path_count 1000000 -endpoint_path_count 1 {*}$args]]
}

proc oss_group_timing {views prefix} {
    set _arr [oss_flow_arr]
    set _groups [oss_get $_arr oss,path_groups]
    set _np [oss_get $_arr oss,path_groups,report_paths]
    # fresh endpoint sets (CTS may have cloned clock gates since read_constraints)
    set _defined [oss_define_path_groups]
    set _copt [oss_corner_opt find_timing_paths]
    set _out {}
    set T [list "Path-group timing ([oss_flow_arr](oss,path_groups): [join [dict keys $_groups] { }]; every timed path is in one group)" \
                "Per group: [file tail $prefix]_<setup|hold>_<group>\[_<view>\].rpt (worst $_np paths); full reports: the stage setup / hold reports" "" \
                [format "%-36s %-5s %-9s %10s %12s %7s %9s" view check group WNS TNS NVP endpoints]]
    foreach _v [expr {[llength $views] ? $views : [list {}]}] {
        set _cor [expr {$_v eq "" ? {} : [list $_copt $_v]}]
        set _L {}
        foreach {_chk _mm} {Setup max Hold min} {
            set _sum 0
            foreach {_g _ft} $_groups {
                if {$_g ni $_defined} {
                    lappend _L "$_chk $_g WNS : N/A" "$_chk $_g TNS : N/A" "$_chk $_g NVP : N/A"
                    lappend T [format "%-36s %-5s %-9s %10s %12s %7s %9s" [expr {$_v eq "" ? "-" : $_v}] $_chk $_g N/A N/A N/A "none in design"]
                    continue
                }
                set _ends [find_timing_paths -path_group $_g -path_delay $_mm {*}$_cor \
                               -group_path_count 1000000 -endpoint_path_count 1 -sort_by_slack]
                set _w ""; set _t 0.0; set _nv 0
                foreach _pe $_ends {
                    set _sl [get_property $_pe slack]
                    if {$_w eq "" || $_sl < $_w} { set _w $_sl }
                    if {$_sl < 0} { set _t [expr {$_t + $_sl}]; incr _nv }
                }
                incr _sum [llength $_ends]
                # (not an expr ternary: expr would turn "15.310" back into 15.31)
                if {$_w eq ""} { set _ws N/A; set _ts N/A; set _nv N/A } else { set _ws [cbflow_fmt_slack $_w]; set _ts [cbflow_fmt_slack $_t] }
                lappend _L "$_chk $_g WNS : $_ws" "$_chk $_g TNS : $_ts" "$_chk $_g NVP : $_nv"
                lappend T [format "%-36s %-5s %-9s %10s %12s %7s %9s" [expr {$_v eq "" ? "-" : $_v}] $_chk $_g $_ws $_ts $_nv [llength $_ends]]
                set _rpt "${prefix}_[string tolower $_chk]_${_g}[expr {$_v eq "" ? "" : "_$_v"}].rpt"
                oss_report $_rpt report_checks -path_group $_g -path_delay $_mm {*}$_cor \
                    -group_path_count $_np -format full_clock_expanded
            }
            # endpoints no group claims (async / unclocked / child-block pins …)
            set _all [llength [find_timing_paths -path_delay $_mm {*}$_cor -group_path_count 1000000 -endpoint_path_count 1]]
            set _ug [expr {$_all - $_sum}]
            lappend _L "$_chk ungrouped endpoints : $_ug"
            lappend T [format "%-36s %-5s %-9s %10s %12s %7s %9s" [expr {$_v eq "" ? "-" : $_v}] $_chk (ungrouped) - - - $_ug]
        }
        lappend _out $_v $_L
    }
    set _fh [open "${prefix}_path_groups.rpt" w]; puts $_fh [join $T \n]; close $_fh
    return $_out
}

# DEF -> GDS with KLayout (inside the tool container): the design's DEF over
# the tech + track LEFs, every macro filled from its GDS (std cells, child
# blocks). min_area {layer datatype area_um2 ...}: grow undersized polygons
# to the layer AREA rule ({} = off). Errors when a cell has no GDS geometry.
proc oss_def2gds {def out min_area klayout_cmd} {
    global blocks
    set _design [oss_get flow design_name]
    set _lefs [list [oss_ms "[oss_track],lef_tech"] {*}[oss_cell_lefs]]
    set _gds [list [oss_trk gds_stdcell]]
    lappend _gds  {*}[oss_hard_macro_files gds]
    foreach _b $blocks {
        set _v [hier_block_views $_b]
        lappend _lefs [dict get $_v lef]
        lappend _gds  [dict get $_v gds]
    }
    set _py "$::WORK_DIR/def2gds.py"
    set _fh [open $_py w]
    puts $_fh "import pya, sys, math"
    puts $_fh "opts = pya.LoadLayoutOptions()"
    puts $_fh "cfg = opts.lefdef_config"
    puts $_fh "cfg.map_file = '[oss_get tech klayout,def_layer_map]'"
    puts $_fh "cfg.lef_files = \[[join [lmap _l $_lefs {format "'%s'" $_l}] {, }]\]"
    puts $_fh "cfg.macro_resolution_mode = 2"      ;# macros only from their GDS
    puts $_fh "cfg.read_lef_with_def = False"
    puts $_fh "ly = pya.Layout()"
    puts $_fh "ly.read('$def', opts)"
    foreach _g $_gds { puts $_fh "ly.read('$_g')" }
    puts $_fh "top = ly.cell('$_design')"
    puts $_fh "out = pya.Layout(); out.dbu = ly.dbu"
    puts $_fh "out.create_cell('$_design').copy_tree(top)"
    puts $_fh "empty = sorted(c.name for c in out.each_cell() if c.is_empty() and c.name != '$_design')"
    puts $_fh "if empty:"
    puts $_fh "    print('ERROR: cells without GDS geometry: ' + ' '.join(empty)); sys.exit(1)"
    puts $_fh "fixes = \[\]"
    if {[llength $min_area]} {
        puts $_fh "dbu = out.dbu; grid = int(round([oss_get tech manufacturing_grid] / dbu))"
    }
    foreach {_gl _gd _amin} $min_area {
        puts $_fh "li = out.layer($_gl, $_gd); amin = int(round($_amin / (dbu * dbu)))"
        puts $_fh "for p in pya.Region(out.top_cell().begin_shapes_rec(li)).merged().each():"
        puts $_fh "    if p.area() >= amin: continue"
        puts $_fh "    b = p.bbox(); w, h = b.width(), b.height()"
        puts $_fh "    if w >= h:"
        puts $_fh "        need = int(math.ceil((amin / h - w) / 2.0 / grid)) * grid + grid"
        puts $_fh "        nb = pya.Box(b.left - need, b.bottom, b.right + need, b.top)"
        puts $_fh "    else:"
        puts $_fh "        need = int(math.ceil((amin / w - h) / 2.0 / grid)) * grid + grid"
        puts $_fh "        nb = pya.Box(b.left, b.bottom - need, b.right, b.top + need)"
        puts $_fh "    out.top_cell().shapes(li).insert(nb)"
        puts $_fh "    fixes.append('$_gl/$_gd %.4f um2 at (%.3f,%.3f) -> %.4f um2' % (p.area()*dbu*dbu, b.left*dbu, b.bottom*dbu, nb.area()*dbu*dbu))"
    }
    puts $_fh "open('$::REPORTS_DIR/export_min_area_fixes.rpt', 'w').write('min-area patches (GDS only, not in DEF): %d\\n' % len(fixes) + '\\n'.join(fixes) + '\\n')"
    puts $_fh "out.write('$out')"
    puts $_fh "print('GDS written: $out cells=%d' % out.cells())"
    close $_fh
    if {[is_true $::flow(test_mode)]} {
        puts "  TEST_CMD: $klayout_cmd $_py"
        return
    }
    set _log "$::REPORTS_DIR/export_klayout.log"
    if {[catch {exec {*}$klayout_cmd $_py >& $_log} _err]} {
        error "KLayout DEF->GDS failed (see $_log): $_err"
    }
    handle_info [exec tail -1 $_log]
}

proc oss_write_qor {tag} {
    set _f "$::REPORTS_DIR/${tag}_qor.tcl"
    set _fh [open $_f w]
    puts $_fh "set qor(stage) \"$tag\""
    puts $_fh "set qor(wns_setup) [sta::worst_slack -max]"
    puts $_fh "set qor(wns_hold) [sta::worst_slack -min]"
    puts $_fh "set qor(tns_setup) [sta::total_negative_slack -max]"
    puts $_fh "set qor(instances) [llength [[ord::get_db_block] getInsts]]"
    close $_fh
    # full reports: the worst paths of every path group, labelled by group
    oss_define_path_groups
    oss_report "$::REPORTS_DIR/${tag}_setup.rpt" report_checks -path_delay max -group_path_count 5
    oss_report "$::REPORTS_DIR/${tag}_hold.rpt" report_checks -path_delay min -group_path_count 5
    oss_report "$::REPORTS_DIR/${tag}_area.rpt" report_design_area
    puts "QOR $tag: wns_setup=[sta::worst_slack -max] wns_hold=[sta::worst_slack -min] instances=[llength [[ord::get_db_block] getInsts]]"
    oss_checklist_safe $tag
    if {[catch {oss_timing_snapshot} _e]} { handle_warning "timing snapshot not written: $_e" }
}

# reports/timing_snapshot.json — worst setup (max) and hold (min) paths per
# endpoint clock with the instances along each path (DBU locations), the
# shape SmartGrid's timing debugger reads (tracker_db.set_timing).
proc oss_timing_snapshot {{n 10}} {
    set _blk [ord::get_db_block]
    set _dbu [[ord::get_db_tech] getDbUnitsPerMicron]
    set groups [dict create]
    set idx 0
    foreach _type {max min} {
        foreach _pe [find_timing_paths -path_delay $_type -group_path_count $n -sort_by_slack] {
            set _slack [get_property $_pe slack]
            if {![string is double -strict $_slack] || abs($_slack) > 1e20} continue
            set _clk [get_property $_pe endpoint_clock]
            set _cname [expr {$_clk eq "" ? "unclocked" : [get_full_name $_clk]}]
            set _insts {}; set _seen {}; set _arr 0.0
            foreach _pt [get_property $_pe points] {
                set _pin [get_full_name [get_property $_pt pin]]
                set _a [get_property $_pt arrival]
                if {[string is double -strict $_a]} { set _arr $_a }
                set _iname [expr {[string first / $_pin] >= 0 ? [string range $_pin 0 [expr {[string last / $_pin] - 1}]] : $_pin}]
                if {$_iname in $_seen} continue
                lappend _seen $_iname
                set _i [$_blk findInst $_iname]
                if {$_i ne "NULL" && $_i ne ""} {
                    lassign [$_i getLocation] _x _y
                } else {
                    set _bt [$_blk findBTerm $_iname]
                    set _x 0; set _y 0
                    if {$_bt ne "NULL" && $_bt ne ""} {
                        foreach _bp [$_bt getBPins] { set _bb [$_bp getBBox]; set _x [$_bb xMin]; set _y [$_bb yMin] }
                    }
                }
                lappend _insts [format {{"name":"%s","x":%d,"y":%d}} [string map {\" \\\"} $_iname] $_x $_y]
            }
            set _req [expr {$_type eq "max" ? $_arr + $_slack : $_arr - $_slack}]
            incr idx
            set _start [string map {\" \\\"} [get_full_name [get_property $_pe startpoint]]]
            set _end   [string map {\" \\\"} [get_full_name [get_property $_pe endpoint]]]
            dict lappend groups $_cname [format {{"index":%d,"type":"%s","slack":%s,"arrival":%s,"required":%s,"start":"%s","end":"%s","instances":[%s]}} \
                $idx $_type $_slack $_arr $_req $_start $_end [join $_insts ,]]
        }
    }
    set _g {}
    dict for {_c _paths} $groups {
        lappend _g [format {{"name":"%s","paths":[%s]}} $_c [join $_paths ,]]
    }
    set _fh [open "$::REPORTS_DIR/timing_snapshot.json" w]
    puts $_fh [format {{"units":%d,"clock_groups":[%s]}} $_dbu [join $_g ,]]
    close $_fh
}

# Checklist data is reporting, never a reason to fail a stage.
proc oss_checklist_safe {tag} {
    if {[catch {oss_checklist_metrics $tag} _e]} {
        handle_warning "checklist metrics ($tag) not written: $_e"
    }
    # checklist library reports (oss_checks.tcl / oss_checkgrp_*.tcl)
    if {[catch {oss_checks_run $tag} _e]} {
        handle_warning "checklist library reports ($tag) not written: $_e"
    }
}

# Exit-checklist data for this node: reports/checklist_metrics.rpt, one
# "Key : value" line per metric. The tool's checklist map (FP/PNR
# _openroad_config.tcl  <flow>(checklist,*)) points each exit check at a line.
# Metrics this stage cannot measure are left out (the check reads NA).
#   tag: fp | init_design | place | cts | cts_opt | route | pro | signoff
proc oss_checklist_metrics {tag} {
    set _blk [ord::get_db_block]
    set _dbu [[ord::get_db_tech] getDbUnitsPerMicron]
    # "# category: <c>" lines group the metrics for SmartGrid (publish reads
    # this file as metrics.rpt); checklist patterns match the "Key : value" lines.
    set L [list "# category: design" "Design : [$_blk getName]" "Stage : $tag" \
               "Instances : [llength [$_blk getInsts]]"]

    # Area / utilization (report_design_area)
    set _tmp "$::REPORTS_DIR/.checklist_area.tmp"
    if {![catch {oss_report $_tmp report_design_area}]} {
        set _fh [open $_tmp]; set _t [read $_fh]; close $_fh; file delete $_tmp
        if {[regexp {Design area\s+([\d.]+)\s+\S*\^2\s+([\d.]+)% utilization} $_t -> _a _u]} {
            lappend L "Design area um2 : $_a" "Design utilization incl macros : $_u"
        }
    }
    # Standard-cell utilization over the core area not taken by hard macros
    set _std 0.0; set _macro 0.0
    foreach _i [$_blk getInsts] {
        set _m [$_i getMaster]
        set _ar [expr {[$_m getWidth] * double([$_m getHeight]) / ($_dbu * $_dbu)}]
        if {[$_m isBlock]} { set _macro [expr {$_macro + $_ar}] } elseif {![$_m isFiller]} { set _std [expr {$_std + $_ar}] }
    }
    set _c [$_blk getCoreArea]
    set _core [expr {([$_c xMax] - [$_c xMin]) * double([$_c yMax] - [$_c yMin]) / ($_dbu * $_dbu)}]
    if {$_core > $_macro} {
        lappend L "Utilization : [format %.1f [expr {100.0 * $_std / ($_core - $_macro)}]]"
    }

    # Timing (library time units)
    lappend L "# category: timing"
    foreach {_k _c} {"Setup WNS" {sta::worst_slack -max} "Setup TNS" {sta::total_negative_slack -max}
                     "Hold WNS" {sta::worst_slack -min} "Hold TNS" {sta::total_negative_slack -min}} {
        # |slack| ~1e30+ = no constrained path: not measurable, leave it out
        if {![catch {eval $_c} _v] && [string is double -strict $_v] && abs($_v) < 1e20} {
            lappend L "$_k : [cbflow_fmt_slack $_v]"
        }
    }
    if {$tag ni {fp init_design}} {
        foreach {_k _mm} {"Setup NVP" max "Hold NVP" min} {
            if {![catch {oss_nvp $_mm} _v]} { lappend L "$_k : $_v" }
        }
    }
    # Design-rule (electrical) violations
    foreach {_k _c} {"Max slew violations" sta::max_slew_violation_count
                     "Max cap violations" sta::max_capacitance_violation_count
                     "Max fanout violations" sta::max_fanout_violation_count} {
        if {$tag ni {fp init_design} && ![catch {$_c} _v] && [string is integer -strict $_v]} {
            lappend L "$_k : $_v"
        }
    }

    # Hard macros: overlaps, orientation, placement status
    set _boxes {}; set _orient 0; set _unpl 0
    foreach _i [$_blk getInsts] {
        if {![[$_i getMaster] isBlock]} continue
        if {[$_i getPlacementStatus] in {NONE UNPLACED}} { incr _unpl; continue }
        if {[$_i getOrient] ni {R0 R180 MX MY}} { incr _orient }
        set _b [$_i getBBox]
        lappend _boxes [list [$_b xMin] [$_b yMin] [$_b xMax] [$_b yMax]]
    }
    set _ovl 0
    for {set i 0} {$i < [llength $_boxes]} {incr i} {
        lassign [lindex $_boxes $i] ax0 ay0 ax1 ay1
        for {set j [expr {$i + 1}]} {$j < [llength $_boxes]} {incr j} {
            lassign [lindex $_boxes $j] bx0 by0 bx1 by1
            if {$ax0 < $bx1 && $bx0 < $ax1 && $ay0 < $by1 && $by0 < $ay1} { incr _ovl }
        }
    }
    lappend L "# category: placement" "Hard macros : [expr {[llength $_boxes] + $_unpl}]" \
              "Macro spacing violations : [expr {$_ovl + $_unpl}]" \
              "Macro orientation violations : $_orient"

    # IO pins without a placed pin shape
    set _io 0
    foreach _bt [$_blk getBTerms] {
        set _placed 0
        foreach _bp [$_bt getBPins] {
            if {[$_bp getPlacementStatus] ni {NONE UNPLACED}} { set _placed 1 }
        }
        if {!$_placed} { incr _io }
    }
    lappend L "IO pins : [llength [$_blk getBTerms]]" "IO placement violations : $_io"

    # Placement legality (placed stages)
    if {$tag ni {fp init_design}} {
        set _tmp "$::REPORTS_DIR/.checklist_dpl.tmp"
        set _rc [catch {oss_report $_tmp check_placement -verbose}]
        set _n 0
        if {[file exists $_tmp]} {
            set _fh [open $_tmp]; set _t [read $_fh]; close $_fh; file delete $_tmp
            foreach {_ _c} [regexp -all -inline {(\d+)\s+[A-Za-z ]*violations?} $_t] { incr _n $_c }
        }
        if {!$_rc} { lappend L "Illegal cells : 0" } elseif {$_n > 0} { lappend L "Illegal cells : $_n" }
    }

    # Clock tree (post-CTS): skew and latency from report_clock_skew (ps)
    if {$tag in {cts cts_opt route pro signoff}} {
        set _tmp "$::REPORTS_DIR/clock_skew.rpt"
        if {![catch {oss_report $_tmp report_clock_skew -setup}]} {
            set _fh [open $_tmp]; set _t [read $_fh]; close $_fh
            # Clock tree skew = source latency + target latency (the report's
            # "setup skew" also adds clock uncertainty); insertion delay =
            # source latency. Worst over the clocks reported.
            set _skew ""; set _lat ""
            foreach _ln [split $_t \n] {
                if {[regexp -- {^\s*(-?[\d.]+)\s+source latency} $_ln -> _src]} { set _s $_src }
                if {[regexp -- {^\s*(-?[\d.]+)\s+target latency} $_ln -> _tgt] && [info exists _s]} {
                    set _k [expr {abs($_s + $_tgt)}]
                    if {$_skew eq "" || $_k > $_skew} { set _skew $_k }
                    if {$_lat eq "" || $_s > $_lat} { set _lat $_s }
                }
            }
            if {$_skew ne ""} {
                lappend L "# category: clock" \
                          "Clock skew ps : [format %.1f [expr {$_skew * 1000}]]" \
                          "Clock insertion delay ps : [format %.1f [expr {$_lat * 1000}]]"
            }
        }
    }

    # Routing (routed stages): unrouted signal nets, detailed-route DRC,
    # global-route overflow from the route node's reports
    if {$tag in {route pro signoff}} {
        set _sig 0; set _open 0
        foreach _n [$_blk getNets] {
            if {[$_n getSigType] in {POWER GROUND}} continue
            if {[llength [$_n getITerms]] + [llength [$_n getBTerms]] < 2} continue
            incr _sig
            if {[$_n getWire] eq "NULL"} { incr _open }
        }
        set _pct [expr {$_sig ? 100.0 * ($_sig - $_open) / $_sig : 100.0}]
        lappend L "# category: routing" "Routable nets : $_sig" "Open nets : $_open" \
                  "Routing completion : [format %.2f $_pct]"
        set _rdir [expr {$tag eq "route" ? $::REPORTS_DIR
                         : "$::run_dir/work/$::FLOW_TYPE/[oss_chain_node route]/reports"}]
        if {[file exists "$_rdir/route_drc.rpt"]} {
            set _fh [open "$_rdir/route_drc.rpt"]; set _t [read $_fh]; close $_fh
            lappend L "DRC violations : [regexp -all -nocase {violation type} $_t]" \
                      "Shorts : [regexp -all -nocase {violation type:\s*short} $_t]"
            lappend L "Routing opens+shorts : [expr {$_open + [regexp -all -nocase {violation type:\s*short} $_t]}]"
        }
        if {[file exists "$_rdir/route_grt.rpt"]} {
            set _fh [open "$_rdir/route_grt.rpt"]; set _t [read $_fh]; close $_fh
            # "Total  <resource> <demand> <usage>%  <maxH> / <maxV> / <total overflow>"
            if {[regexp -line {^Total\s+(\d+)\s+(\d+)\s+([\d.]+)%\s+(\d+)\s*/\s*(\d+)\s*/\s*(\d+)\s*$} $_t -> _res _dem _use _h _v _tot]} {
                lappend L "Routing resource usage pct : $_use" "Horizontal overflow : $_h" \
                          "Vertical overflow : $_v" "Total overflow : $_tot" \
                          "Overflow pct : [format %.3f [expr {$_res ? 100.0 * $_tot / $_res : 0.0}]]"
            }
        }
    }

    # Per corner (the node's views) x path group: setup / hold WNS + TNS —
    # '# scenario:' sections at the end (first-match checklist patterns keep
    # reading the design-level lines above)
    if {$tag ni {fp init_design}} {
        lappend L "# category: scenario"
        foreach {_v _gl} [oss_group_timing [oss_node_views $::NODE_NAME] "$::REPORTS_DIR/$tag"] {
            lappend L "# scenario: $_v" {*}$_gl
        }
    }

    set _fh [open "$::REPORTS_DIR/checklist_metrics.rpt" w]
    puts $_fh [join $L \n]
    close $_fh
}

# ── Hierarchy ───────────────────────────────────────────────────────────────
proc hier_children {design} {
    set _h [oss_get project design_hierarchy]
    if {![dict exists $_h $design]} {
        error "design '$design' is not in project(design_hierarchy) (valid: [dict keys $_h])"
    }
    set _spec [dict get $_h $design]
    return [expr {[dict exists $_spec children] ? [dict get $_spec children] : {}}]
}

proc hier_level {design} {
    set _spec [dict get [oss_get project design_hierarchy] $design]
    return [dict get $_spec level]
}

# Views of a child block from the active library tag. Children reach their
# parent only through the tag: release the child, then integrate it with
#   cbflow flow library-manager add --tech <tech> --tag <tag> --category block \
#       --path <release,path>/<phase>/<child>/<release_tag>
# which writes tech(block,<child>,...) into the tag's blocks_config.tcl.
proc hier_block_views {child} {
    set _hint "integrate it: cbflow flow library-manager add --tag [oss_get project lib_config_tag] --category block --path <release dir of $child>"
    if {![info exists ::tech(blocks)] || [lsearch -exact $::tech(blocks) $child] < 0} {
        error "child block '$child' is not in library tag [oss_get project lib_config_tag] — $_hint"
    }
    set _v [dict create release [oss_get tech block,$child,release]]
    foreach _k {lef gds netlist} {
        set _f [oss_get tech block,$child,$_k]
        if {![file exists $_f]} { error "child block '$child': $_k view missing in the tag: $_f — $_hint" }
        dict set _v $_k $_f
    }
    return $_v
}

proc hier_block_lib {views child lib_set} {
    set _k "block,$child,lib,$lib_set"
    if {![info exists ::tech($_k)]} {
        error "child block '$child' has no timing model for lib set '$lib_set' (has: [oss_get tech block,$child,lib_sets]) — re-release $child with $lib_set in its signoff1 scenarios, then re-run library-manager add"
    }
    return $::tech($_k)
}

# ── Power intent (UPF) ───────────────────────────────────────────────────────
# OpenROAD's read_upf implements a subset of IEEE 1801 (domains, isolation,
# interface cells, level shifters, switches, domain area/voltage) but not the
# supply network or power states. The design UPF stays standard 1801; this
# evaluates it in a safe child interpreter and splits it:
#   - read_upf subset           → written to <work>/<design>.openroad.upf
#   - supply network            → ::oss_upf(...) → global connections + PDN
#   - power states / PST        → recorded only (no open-source consumer)
#   - load_upf -scope <inst>    → a hard-macro child implemented its own UPF
# Everything not forwarded is listed in reports/upf_subset.rpt.
proc oss_upf_parse {upf_file} {
    global oss_upf
    array unset oss_upf
    set oss_upf(domains) {}
    set oss_upf(nets) {}
    set oss_upf(ports) {}
    set oss_upf(conn) {}           ;# {net inst pin ...}
    set oss_upf(forward) {}
    set oss_upf(skipped) {}
    set _i [interp create -safe]
    set _fwd {create_power_domain set_isolation use_interface_cell set_level_shifter
              create_power_switch map_power_switch set_domain_area set_domain_voltage create_logic_port}
    foreach _c $_fwd {
        interp alias $_i $_c {} oss_upf_record forward $_c
    }
    foreach _c {create_supply_port create_supply_net connect_supply_net set_domain_supply_net} {
        interp alias $_i $_c {} oss_upf_record supply $_c
    }
    foreach _c {upf_version set_scope add_port_state create_pst add_pst_state add_power_state
                create_supply_set associate_supply_set set_retention set_retention_control
                set_isolation_control set_design_attributes} {
        interp alias $_i $_c {} oss_upf_record skip $_c
    }
    interp alias $_i load_upf {} oss_upf_record skip load_upf
    # [info script]/[file …] used by load_upf paths: harmless stubs in the safe interp
    interp alias $_i info {} oss_upf_info $upf_file
    interp alias $_i file {} oss_upf_file
    set _fh [open $upf_file]; set _txt [read $_fh]; close $_fh
    if {[catch {interp eval $_i $_txt} _err]} {
        interp delete $_i
        error "UPF $upf_file: $_err"
    }
    interp delete $_i
}
proc oss_upf_info {upf args} { if {[lindex $args 0] eq "script"} { return $upf }; return "" }
proc oss_upf_file {args} { return [::file {*}$args] }

proc oss_upf_record {kind cmd args} {
    global oss_upf
    switch -- $kind {
        forward {
            set _fargs $args
            # OpenROAD names the scope domain with -elements {.}, not -include_scope.
            if {$cmd eq "create_power_domain"} {
                set _k [lsearch -exact $_fargs -include_scope]
                if {$_k >= 0} { set _fargs [lreplace $_fargs $_k $_k -elements {.}] }
            }
            lappend oss_upf(forward) [linsert $_fargs 0 $cmd]
        }
        skip    { lappend oss_upf(skipped) [linsert $args 0 $cmd] }
        supply {
            switch -- $cmd {
                create_supply_port { lappend oss_upf(ports) [lindex $args 0] }
                create_supply_net  { lappend oss_upf(nets)  [lindex $args 0] }
                connect_supply_net {
                    set _net [lindex $args 0]
                    set _ports [lindex $args [expr {[lsearch -exact $args -ports] + 1}]]
                    foreach _p $_ports {
                        if {[string first / $_p] > 0} {
                            lappend oss_upf(conn) $_net [file dirname $_p] [file tail $_p]
                        }
                    }
                }
                set_domain_supply_net {
                    set _d [lindex $args 0]
                    set oss_upf(power,$_d)  [lindex $args [expr {[lsearch -exact $args -primary_power_net] + 1}]]
                    set oss_upf(ground,$_d) [lindex $args [expr {[lsearch -exact $args -primary_ground_net] + 1}]]
                }
            }
        }
    }
    if {$cmd eq "create_power_domain"} {
        set _d [lindex $args 0]
        lappend oss_upf(domains) $_d
        if {[lsearch -exact $args -include_scope] >= 0} { set oss_upf(top_domain) $_d }
        set _e [lsearch -exact $args -elements]
        set oss_upf(elements,$_d) [expr {$_e >= 0 ? [lindex $args [expr {$_e + 1}]] : {}}]
    }
}

# Keep only the options the running OpenROAD accepts for a UPF command: its
# Tcl wrapper declares them via `sta::parse_key_args … keys {…} flags {…}`.
# Outside OpenROAD (test mode) the command is returned unchanged.
proc oss_upf_fit {cmd} {
    global oss_upf
    set _name [lindex $cmd 0]
    if {[catch {info body $_name} _body] ||
        ![regexp {keys\s+\{([^\}]*)\}\s+flags\s+\{([^\}]*)\}} $_body -> _keys _flags]} {
        return $cmd
    }
    set _out [list $_name]
    set _rest [lrange $cmd 1 end]
    for {set _i 0} {$_i < [llength $_rest]} {incr _i} {
        set _a [lindex $_rest $_i]
        if {[string index $_a 0] ne "-"} { lappend _out $_a; continue }
        if {$_a in $_keys} {
            lappend _out $_a [lindex $_rest [incr _i]]
        } elseif {$_a in $_flags} {
            lappend _out $_a
        } else {
            set _next [lindex $_rest [expr {$_i + 1}]]
            if {$_next ne "" && [string index $_next 0] ne "-"} { incr _i } else { set _next "" }
            lappend oss_upf(dropped_opts) "$_name $_a $_next"
        }
    }
    return $_out
}

# Load the staged UPF: forward the subset to read_upf, connect supplies.
# Standard cells take the scope domain's primary supplies; every
# connect_supply_net <net> -ports {<inst>/<pin>} becomes a global connection
# (hard-macro supply pins).
proc oss_apply_upf {design} {
    global oss_upf
    set _upf [lindex [glob -nocomplain "$::UPF_DIR/${design}.upf" "$::UPF_DIR/*.upf"] 0]
    if {$_upf eq ""} { error "no UPF staged in $::UPF_DIR (synth_pnr(input,upf_file))" }
    oss_upf_parse $_upf
    if {![info exists oss_upf(top_domain)]} { error "UPF $_upf: no create_power_domain -include_scope" }
    set _td $oss_upf(top_domain)
    set _vdd $oss_upf(power,$_td)
    set _vss $oss_upf(ground,$_td)

    set _sub "$::WORK_DIR/${design}.openroad.upf"
    set _fh [open $_sub w]
    puts $_fh "# OpenROAD read_upf subset of $_upf (generated by oss_apply_upf)"
    set oss_upf(dropped_opts) {}
    foreach _c $oss_upf(forward) { puts $_fh [oss_upf_fit $_c] }
    close $_fh
    read_upf -file $_sub

    # Instance-specific rules (hard-macro supply pins) FIRST: OpenROAD applies
    # the first matching rule, so the generic std-cell rules must not shadow
    # e.g. u_gcd/VPWR -> VPWR_GCD.
    set _grounds {}
    foreach _k [array names oss_upf ground,*] { lappend _grounds $oss_upf($_k) }
    foreach {_net _inst _pin} $oss_upf(conn) {
        set _kind [expr {[lsearch -exact $_grounds $_net] >= 0 ? "-ground" : "-power"}]
        add_global_connection -net $_net -inst_pattern "^[string map {[ \\[ ] \\]} $_inst]\$" -pin_pattern "^${_pin}\$" $_kind
    }
    # Non-memory hard macros (analog / ip / io): per-cell supply pin maps
    set _hm [oss_hm_global_connect [hier_children $design] $_vdd $_vss]
    foreach _p [oss_trk power_pins]  { add_global_connection -net $_vdd -pin_pattern "^${_p}\$" -power }
    foreach _p [oss_trk ground_pins] { add_global_connection -net $_vss -pin_pattern "^${_p}\$" -ground }
    if {[oss_has_memories]} {
        foreach _p [oss_get tech memory,power_pins]  { add_global_connection -net $_vdd -pin_pattern "^${_p}\$" -power }
        foreach _p [oss_get tech memory,ground_pins] { add_global_connection -net $_vss -pin_pattern "^${_p}\$" -ground }
    }
    global_connect

    set _fh [open "$::REPORTS_DIR/upf_subset.rpt" w]
    puts $_fh "UPF: $_upf"
    puts $_fh "Scope domain: $_td  primary $_vdd / $_vss"
    puts $_fh "Domains: $oss_upf(domains)"
    puts $_fh "Supply nets: $oss_upf(nets)   supply ports: $oss_upf(ports)"
    puts $_fh "\nForwarded to OpenROAD read_upf ([llength $oss_upf(forward)]):"
    foreach _c $oss_upf(forward) { puts $_fh "  $_c" }
    puts $_fh "\nOptions this OpenROAD build does not accept (dropped):"
    foreach _d $oss_upf(dropped_opts) { puts $_fh "  $_d" }
    puts $_fh "\nSupply connections → add_global_connection:"
    foreach {_net _inst _pin} $oss_upf(conn) { puts $_fh "  $_inst/$_pin -> $_net" }
    if {[llength $_hm]} {
        puts $_fh "\nHard-macro supply pins (tech(<cat>,pin_map,<cell>), project(pdn,extra_supplies)):"
        foreach {_inst _pin _net} $_hm { puts $_fh "  $_inst/$_pin -> $_net" }
    }
    puts $_fh "\nNot implemented by OpenROAD — documented intent only ([llength $oss_upf(skipped)]):"
    foreach _c $oss_upf(skipped) { puts $_fh "  $_c" }
    close $_fh
    handle_info "UPF applied: domains=$oss_upf(domains) forwarded=[llength $oss_upf(forward)] skipped=[llength $oss_upf(skipped)]"
}

# Every block below a design (children, grandchildren, …), depth-first.
proc hier_descendants {design} {
    set _out {}
    foreach _c [hier_children $design] {
        lappend _out $_c
        foreach _d [hier_descendants $_c] { if {$_d ni $_out} { lappend _out $_d } }
    }
    return $_out
}

# Run a tool inside the container from a Tcl driver stage (oss_tclsh) and
# fail with the log tail when it exits non-zero. Test mode prints the call.
proc oss_exec_tool {tool script log {extra {}}} {
    global flow
    if {[info exists flow(test_mode)] && [is_true $flow(test_mode)]} {
        puts "  TEST_CMD: $tool $script $extra (log $log)"
        return 0
    }
    switch -- $tool {
        magic   { set _cmd [list magic -dnull -noconsole -rcfile [oss_get tech magic,rcfile] $script] }
        netgen  { set _cmd [list netgen -batch source $script] }
        klayout { set _cmd [list klayout -b -r $script {*}$extra] }   ;# batch ruby/DRC script
        openroad { set _cmd [list openroad -exit -no_init $script] }
        default { error "oss_exec_tool: unknown tool $tool" }
    }
    if {[catch {exec {*}$_cmd >& $log} _err]} {
        set _tail ""
        catch { set _tail [exec tail -20 $log] }
        error "$tool failed (see $log): $_err\n$_tail"
    }
    return 0
}

# Checklist library reports (oss_checks_run, oss_check_line)
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_checks.tcl"

# ── RTL filelists with include directories / defines (CBflow IP pool) ──
# One entry per line: a source path, +incdir+<d>[+<d>], +define+<K>[=<V>], -I<d>, -D<K>[=<V>],
# comments # / //; `// cbflow: blackbox <path>` = <path> (also listed) is a hard macro's behavioural model:
# simulation reads it, synthesis reads only its interface; the comment `// cbflow: single_unit` = one compilation unit (slang /
# yosys-slang --single-unit; other tools ignore it). A plain filelist (paths only) reads as before.
# oss_filelist_read <f> -> dict {files {...} incdirs {...} defines {K V ...}}
proc oss_filelist_read {f} {
    set _fh [open $f]; set _t [read $_fh]; close $_fh
    set _base [file dirname [file normalize $f]]
    set _files {}; set _inc {}; set _def [dict create]; set _su 0; set _bb {}
    foreach _l [split $_t \n] {
        set _l [string trim $_l]
        if {[regexp {^//\s*cbflow:\s*single_unit\s*$} $_l]} { set _su 1; continue }
        if {[regexp {^//\s*cbflow:\s*blackbox\s+(\S+)\s*$} $_l -> _p]} { lappend _bb [file join $_base $_p]; continue }
        if {$_l eq "" || [string match "#*" $_l] || [string match "//*" $_l]} continue
        foreach _tok [regexp -all -inline {\S+} $_l] {
            if {[string match "+incdir+*" $_tok]} {
                foreach _d [lrange [split $_tok +] 2 end] {
                    if {$_d ne ""} { lappend _inc [file join $_base $_d] }
                }
            } elseif {[string match "+define+*" $_tok]} {
                foreach _kv [lrange [split $_tok +] 2 end] {
                    if {$_kv eq ""} continue
                    set _i [string first = $_kv]
                    if {$_i < 0} { dict set _def $_kv "" } else {
                        dict set _def [string range $_kv 0 [expr {$_i - 1}]] [string range $_kv [expr {$_i + 1}] end]
                    }
                }
            } elseif {[string match "-I*" $_tok]} {
                lappend _inc [file join $_base [string range $_tok 2 end]]
            } elseif {[string match "-D*" $_tok]} {
                set _kv [string range $_tok 2 end]; set _i [string first = $_kv]
                if {$_i < 0} { dict set _def $_kv "" } else {
                    dict set _def [string range $_kv 0 [expr {$_i - 1}]] [string range $_kv [expr {$_i + 1}] end]
                }
            } elseif {![string match "-*" $_tok] && ![string match "+*" $_tok]} {
                lappend _files [file join $_base $_tok]
            }
        }
    }
    return [dict create files $_files incdirs $_inc defines $_def single_unit $_su blackbox $_bb]
}

proc oss_filelist_write {f fl} {
    set _lines {}
    if {[dict exists $fl single_unit] && [dict get $fl single_unit]} { lappend _lines "// cbflow: single_unit" }
    if {[dict exists $fl blackbox]} { foreach _b [dict get $fl blackbox] { lappend _lines "// cbflow: blackbox $_b" } }
    if {[llength [dict get $fl incdirs]]} { lappend _lines "+incdir+[join [dict get $fl incdirs] +]" }
    dict for {_k _v} [dict get $fl defines] { lappend _lines [expr {$_v eq "" ? "+define+$_k" : "+define+$_k=$_v"}] }
    oss_write_file $f "[join [concat $_lines [dict get $fl files]] \n]\n"
}

# Front-end arguments for the include directories and defines of a filelist dict:
# tool = slang | yosys_slang | yosys_verilog | verilator
proc oss_fl_args {fl tool} {
    set _out {}
    if {[dict exists $fl single_unit] && [dict get $fl single_unit] && $tool in {slang yosys_slang}} {
        lappend _out --single-unit
    }
    foreach _d [dict get $fl incdirs] {
        switch -- $tool {
            slang - yosys_slang { lappend _out -I $_d }
            default             { lappend _out "-I$_d" }
        }
    }
    dict for {_k _v} [dict get $fl defines] {
        set _kv [expr {$_v eq "" ? $_k : "$_k=$_v"}]
        switch -- $tool {
            slang - yosys_slang { lappend _out -D $_kv }
            verilator           { lappend _out "+define+$_kv" }
            default             { lappend _out "-D$_kv" }
        }
    }
    return $_out
}

# Released path (under <release>/rtl/) of a source: pool IP files keep their tree as
# ip/<family>/<version>/... (no file-name collisions), other sources stay flat by name.
proc oss_release_rtl_relpath {f} {
    if {[regexp {/ip_pool/[^/]+/([^/]+)/([^/]+)/(.+)$} $f -> _fam _ver _rest]} { return "ip/$_fam/$_ver/$_rest" }
    if {[regexp {/rtl/(ip/[^/]+/[^/]+/.+)$} $f -> _rel]} { return $_rel }
    return [file tail $f]
}

# Copy the sources of a filelist dict into the release (rtl/...) and write <out_f> at the
# released paths; pool IPs also bring their licence files (ip/<family>/<version>/LICENSE*).
# oss_model_stub <model.v> <stub> — the ANSI header of every module of a behavioural model
# (a hard macro: analog / layout IP, `// cbflow: blackbox` in a filelist) as an empty
# (* blackbox *) module: comments stripped, parameters and ports kept, the body dropped.
proc oss_model_stub {model stub} {
    set _fh [open $model]; set _t [read $_fh]; close $_fh
    regsub -all {/\*.*?\*/} $_t { } _t
    regsub -all {//[^\n]*} $_t {} _t
    set _out {}
    foreach {_ _hdr} [regexp -all -inline {(module\s+\w+\s*(?:#\s*\([^;]*?\))?\s*\([^;]*?\)\s*;)} $_t] {
        lappend _out "(* blackbox *) $_hdr\nendmodule"
    }
    if {![llength $_out]} { error "oss_model_stub: no ANSI module header in $model" }
    set _fh [open $stub w]; puts $_fh [join $_out \n]; close $_fh
}

proc oss_release_rtl {fl rel_dir out_f} {
    set _rel_files {}; set _done [dict create]
    # black-boxed hard macro models are released and listed as sources (simulation reads
    # them; synthesis / lint / CDC see the blackbox marker and use stubs) even when the
    # input source list left them out
    set _bbox [expr {[dict exists $fl blackbox] ? [dict get $fl blackbox] : {}}]
    foreach _f [concat [dict get $fl files] [lmap _b $_bbox { expr {$_b in [dict get $fl files] ? [continue] : $_b} }]] {
        set _r [oss_release_rtl_relpath $_f]
        ::CBFlow::Release::copy_file $_f "rtl/[file dirname $_r]" [file tail $_r]
        lappend _rel_files "$rel_dir/rtl/$_r"
        if {[regexp {^(.*/ip_pool/[^/]+/[^/]+/[^/]+)/} $_f -> _ipdir] && ![dict exists $_done $_ipdir]} {
            dict set _done $_ipdir 1
            regexp {^ip/[^/]+/[^/]+} $_r _ipr
            foreach _lic [glob -nocomplain -directory $_ipdir LICENSE* LICENCE* COPYING* NOTICE*] {
                ::CBFlow::Release::copy_file $_lic "rtl/$_ipr" [file tail $_lic]
            }
        }
    }
    # pool include directories: every file under them (headers are not in the file list)
    foreach _d [dict get $fl incdirs] {
        if {![regexp {/ip_pool/|/rtl/ip/} $_d] || ![file isdirectory $_d]} continue
        set _stack [list $_d]
        while {[llength $_stack]} {
            set _cur [lindex $_stack 0]; set _stack [lrange $_stack 1 end]
            foreach _e [glob -nocomplain -directory $_cur *] {
                if {[file isdirectory $_e]} { lappend _stack $_e; continue }
                set _r [oss_release_rtl_relpath $_e]
                ::CBFlow::Release::copy_file $_e "rtl/[file dirname $_r]" [file tail $_r]
            }
        }
    }
    set _rel_inc [lmap _d [dict get $fl incdirs] {
        expr {[regexp {/ip_pool/} $_d] || [regexp {/rtl/ip/} $_d] ? "$rel_dir/rtl/[oss_release_rtl_relpath $_d]" : $_d}
    }]
    set _rel_bb [lmap _b [expr {[dict exists $fl blackbox] ? [dict get $fl blackbox] : {}}] {
        string cat "$rel_dir/rtl/" [oss_release_rtl_relpath $_b]
    }]
    oss_filelist_write $out_f [dict create files $_rel_files incdirs $_rel_inc defines [dict get $fl defines] \
        single_unit [expr {[dict exists $fl single_unit] && [dict get $fl single_unit]}] blackbox $_rel_bb]
}
