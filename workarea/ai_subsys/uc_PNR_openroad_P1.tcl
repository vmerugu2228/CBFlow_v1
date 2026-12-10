#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow user_config — PNR with the open-source stack (OpenROAD + KLayout)
# Consumes the SYNTH release by tag; publishes P0_PNR_v<n> (GDS, abstract
# LEF, timing models, DEF, netlists, SPEF) for PV / STA / the parent block.
# ═══════════════════════════════════════════════════════════════════════════════

set project(name)              "opensky"
set flow(type)                 "PNR"
set flow(design_name)          "ai_subsys"
set flow(run_name)             "p1_b1"
set flow(run_type)             "hier"
set flow(test_mode)            "false"
set flow(use_lsf)              "false"
set flow(use_xterm)            "true"

set pnr(tool,name)             "openroad"             ;# selects PNR_openroad_config.tcl

# Netlist + SDC + UPF from the SYNTH release (Pattern A — one knob)
set pnr(input,release_tag)     "P1_SYNTH_v1"
set pnr(input,def_file_release_tag) "FP_EXIT"


# ── Placement density (per block; overrides PNR_openroad_config.tcl) ────────
set pnr(oss,place,density)      0.20

# Bring-up: no power grid — mac_array (P1) is built without one, so its
# power pins have no shapes to hook (see project(pdn,enable))
set project(pdn,enable)         false
set project(phase)             "P1"
set project(release,phase)     "P1"
set project(lib_config_tag)    "OSS1"
