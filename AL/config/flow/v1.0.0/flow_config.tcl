#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                  CBflow AL (Analog Layout) Flow Configuration               ║
# ║  Sourced by config_resolver.tcl when an AL flow (AL_GEN / AL_LAYOUT /       ║
# ║  AL_PV / AL_PEX / AL_ABSTRACT) is resolved. Sourced AFTER the global        ║
# ║  flow_registry.tcl — the registry provides flow(types) +                    ║
# ║  flow(discipline,*), this file provides the AL mandatory_vars and           ║
# ║  dispatches to the right node_config.                                       ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

# ── Resolve config directory ──────────────────────────────────────────────────
set script_path [info script]
if {[file type $script_path] eq "link"} {
    set script_path [file readlink $script_path]
    if {[file pathtype $script_path] ne "absolute"} {
        set script_path [file join [file dirname [info script]] $script_path]
    }
}
set config_dir [file dirname $script_path]

# ── AL-specific mandatory_vars ────────────────────────────────────────────────
# Every AL flow requires a tool selection (open-source glayout / Magic +
# KLayout + Netgen vs Cadence PCell / Virtuoso / Pegasus / Quantus / Abstract).
set flow(mandatory_vars,AL_GEN)       {default_tool}
set flow(mandatory_vars,AL_LAYOUT)    {default_tool}
set flow(mandatory_vars,AL_PV)        {default_tool}
set flow(mandatory_vars,AL_PEX)       {default_tool}
set flow(mandatory_vars,AL_ABSTRACT)  {default_tool}

# ── Flow type dispatch ────────────────────────────────────────────────────────
# CBFLOW_FLOW_TYPE is set by the launcher (bin/cbflow) or by the resolver
# preamble. In an AL flow, source the matching node_config from THIS
# discipline's tree.
if {[info exists ::env(CBFLOW_FLOW_TYPE)]} {
    set current_flow_type $::env(CBFLOW_FLOW_TYPE)
    set node_config "$config_dir/node_configs/${current_flow_type}_config.tcl"
    if {[file exists $node_config]} {
        source $node_config
    } else {
        puts stderr "WARN: AL node_config not found: $node_config"
    }
}
