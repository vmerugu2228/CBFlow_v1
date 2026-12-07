#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow Description Arrays — flow types, run types, phases, milestones
# Used by interactive_config_manager, GUI, help commands
# Sourced from flow_config.tcl
# ═══════════════════════════════════════════════════════════════════════════════

# ── Flow Type Descriptions ──
array set flow_descriptions {
    SYNTH     "Logic synthesis and optimization"
    FP        "Floorplanning and power planning"
    PNR       "Place and route implementation"
    STA       "Final sign-off timing analysis"
    LEC       "Logic equivalence checking"
    EMIR      "Power and thermal analysis"
    PV        "Physical verification (DRC/LVS/ERC/PERC)"
    ECO       "Engineering change orders"
    CLP       "Conformal low power verification"
    POPT      "Power optimization and clock gating"
    FCFP      "Fullchip floorplanning"
    SYNTH_PNR "Unified synthesis to signoff (FC-RM aligned)"

    DFT_INSERT_PASS1 "Core DFT insertion — MBIST + BSCAN at block level (Pass 1)"
    DFT_INSERT_PASS2 "Top-level DFT insertion — TDR + DFT Signals + SRI (Pass 2)"
    DFT_INSERT_PASS3 "EDT + OCC insertion — compression + at-speed clocking (Pass 3)"
    SCAN_INSERT      "Scan chain stitching and mode definition"
    ATPG             "ATPG pattern generation (pd_phase=pre|post controls signoff)"
    GLS_FUNC         "Gate-level simulation — functional"
    GLS_SCAN_MBIST   "Gate-level simulation — scan + MBIST"

    SPEC_RAMP  "Specification ramp-up & requirement analysis"
    PLANNING   "Verification plan & strategy definition"
    TB_SETUP   "Testbench setup & sanity verification (M0)"
    M1_EXEC    "Test plan execution — Milestone 1 (0.3v RTL)"
    M2_EXEC    "Test plan execution — Milestone 2 (0.5v RTL & GLS/LP setup)"
    M3_EXEC    "Test plan execution — Milestone 3 (0.8v RTL & GLS zero-delay)"
    M4_EXEC    "Test plan execution — Milestone 4 (RTL freeze & GLS SDF)"
    ECO_EXEC   "ECO verification & re-regression"
    DV_SIGNOFF "Verification signoff & closure"

    RTL_SPEC   "Block spec (YAML / SystemRDL / XLS) -> IP-XACT, register RTL, SDC, UPF, vPlan"
    RTL_LINT   "RTL lint signoff"
    RTL_CDC    "Clock-domain-crossing signoff"
    RTL_RDC    "Reset-domain-crossing signoff"
    UPF_CHECK  "Power-intent (UPF) check against the RTL"
    AD_SPEC      "Analog block spec (pins, supplies, specs min / typ / max, PVT) -> CACE datasheet"
    AD_SCHEMATIC "Schematic -> simulation and LVS netlists, symbol vs spec pins, ERC"
    AD_SIM       "Pre-layout characterisation: PVT corners + Monte Carlo against the spec (CACE)"
    AD_PEX_SIM   "Post-layout re-simulation of the extracted netlist against the spec (CACE)"
    AD_MODEL     "Behavioural Verilog / Verilog-A model + model-vs-SPICE check for RTL / DV / PD"
    AL_GEN       "Parameterised analog layout generation (glayout / ALIGN / gdsfactory)"
    AL_LAYOUT    "Custom layout check-in (Magic / KLayout) -> GDS"
    AL_PV        "Analog physical verification: DRC (KLayout + Magic) and LVS against the schematic"
    AL_PEX       "Parasitic (RC) extraction -> netlist for post-layout simulation"
    AL_ABSTRACT  "Macro abstract (LEF) + GDS + CDL + model release for PD / library tag"
}

# ── Run Type Descriptions ──
array set run_type_descriptions {
    hier "Hierarchical node execution — each stage runs as separate node"
    flat "Merged execution — all execution nodes combined into single merged node"
}

# ── Phase Descriptions ──
array set phase_descriptions {
    P0 "Initial implementation and prototyping"
    P1 "Design refinement and optimization"
    P2 "Final implementation and sign-off"
    P3 "Production and manufacturing release"
}

# ── Milestone Descriptions ──
array set MILESTONE_DESCRIPTIONS {
    FP_EXIT    "Floorplan Exit - Design ready for placement"
    PLACE_EXIT "Placement Exit - Design ready for CTS"
    CTS_EXIT   "CTS Exit - Design ready for routing"
    PRO_EXIT   "Post Route Exit - Design ready for finishing"
    BTO        "Backend Tapeout - Design ready for manufacturing"
    MTO        "Manufacturing Tapeout - Final design release"
}
