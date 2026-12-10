#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow user_config — PV with the open-source stack (Magic DRC + Netgen LVS)
# Consumes the PNR release by tag (GDS + power-aware LVS netlist);
# publishes P0_PV_v<n> (DRC / LVS reports + verification summary).
# ═══════════════════════════════════════════════════════════════════════════════

set project(name)              "opensky"
set flow(type)                 "PV"
set flow(design_name)          "gcd"
set flow(run_name)             "p2_b1"
set flow(run_type)             "hier"
set flow(test_mode)            "false"
set flow(use_lsf)              "false"
set flow(use_xterm)            "true"

set pv(tool,name)              "magic"                ;# selects PV_magic_config.tcl
set pv(input,release_tag)      "PRO_EXIT"       ;# gds + netlist from the PNR release

set project(phase)             "P2"
set project(release,phase)     "P2"
set project(lib_config_tag)    "OSS2"
