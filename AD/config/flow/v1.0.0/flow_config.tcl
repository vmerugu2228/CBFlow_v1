#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                      CBflow AD Flow Configuration                           ║
# ║  Analog Design: AD_SPEC / AD_SCHEMATIC / AD_SIM / AD_PEX_SIM / AD_MODEL.    ║
# ║  Sourced by config_resolver.tcl when an AD flow is resolved, AFTER the      ║
# ║  global flow_registry.tcl — the registry provides flow(types) +             ║
# ║  flow(discipline,*); this file adds the AD mandatory_vars and dispatches    ║
# ║  to the flow's node_config.                                                 ║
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

# ── AD-specific mandatory_vars ────────────────────────────────────────────────
# Every AD flow requires a tool selection (open-source CACE / xschem / ngspice /
# iverilog vs Cadence Virtuoso / Spectre / AMS Designer).
set flow(mandatory_vars,AD_SPEC)       {default_tool}
set flow(mandatory_vars,AD_SCHEMATIC)  {default_tool}
set flow(mandatory_vars,AD_SIM)        {default_tool}
set flow(mandatory_vars,AD_PEX_SIM)    {default_tool}
set flow(mandatory_vars,AD_MODEL)      {default_tool}

# ── Flow type dispatch ────────────────────────────────────────────────────────
# CBFLOW_FLOW_TYPE is set by the launcher (bin/cbflow) or by the resolver
# preamble: source the matching node_config from THIS discipline's tree.
if {[info exists ::env(CBFLOW_FLOW_TYPE)]} {
    set current_flow_type $::env(CBFLOW_FLOW_TYPE)
    set node_config "$config_dir/node_configs/${current_flow_type}_config.tcl"
    if {[file exists $node_config]} {
        source $node_config
    } else {
        puts stderr "WARN: AD node_config not found: $node_config"
    }
}
