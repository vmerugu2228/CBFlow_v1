#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow user_config — FP (floorplan) with the open-source stack (OpenROAD)
# Consumes the SYNTH release by tag; builds die / rows / tracks, places child
# hard macros, IO pins, well taps, power intent + power grid; publishes
# P0_FP_v<n> (DEF, db, netlist, SDC, UPF) for PNR (milestone FP_EXIT).
# ═══════════════════════════════════════════════════════════════════════════════

set project(name)              "opensky"
set flow(type)                 "FP"
set flow(design_name)          "opensky_chip"
set flow(run_name)             "p1_b1"
set flow(run_type)             "hier"
set flow(test_mode)            "false"
set flow(use_lsf)              "false"
set flow(use_xterm)            "true"

set fp(tool,name)              "openroad"             ;# selects FP_openroad_config.tcl

# Netlist + SDC + UPF from the SYNTH release (Pattern A — one knob)
set fp(input,release_tag)      "P1_SYNTH_v1"


# Floorplan (um) and fixed hard-macro spots
# P1: ai_subsys 3779.58 x 4260.90 at the bottom-left, ctrl_subsys (350.28)
# right of it 60 um apart; DL2 children on the 54.4 um rail pitch (y)
set fp(oss,fp,die_area)         {0 0 4300 4400}
set fp(oss,macro,placement)     {u_ai_subsys 40 54.4 R0 u_ctrl_subsys 3880 544 R0}

# ── Floorplan sizing (per block; overrides FP_openroad_config.tcl) ──────────
# core_utilization = standard-cell utilization %; with child macros the core is
# macro area + std-cell area / util. Set fp(oss,fp,die_area) to fix the size.
set fp(oss,fp,core_utilization) 10

# Bring-up: no power grid — ai_subsys (P1) is built without one, so its
# power pins have no shapes to hook (see project(pdn,enable))
set project(pdn,enable)         false
set project(phase)             "P1"
set project(release,phase)     "P1"
set project(lib_config_tag)    "OSS1"
