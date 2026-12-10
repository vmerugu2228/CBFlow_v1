#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow user_config — FCFP (full-chip floorplan) with the open-source stack (OpenROAD)
# Top opensky_chip (DL1) with the hardened DL2 children ctrl_subsys / ai_subsys
# from the project library tag. Consumes the SYNTH release by tag and the
# fullchip-explorer plan in fce/1/ (candidate A on the trunk; other candidates
# are branches of this run with setup/override_config.fce_<c>.tcl).
# ═══════════════════════════════════════════════════════════════════════════════

set project(name)              "opensky"
set flow(type)                 "FCFP"
set flow(design_name)          "opensky_chip"
set flow(run_name)             "p1_fcfp"
set flow(run_type)             "hier"
set flow(test_mode)            "false"
set flow(use_lsf)              "false"
set flow(use_xterm)            "true"

set fcfp(tool,name)            "openroad"             ;# selects FCFP_openroad_config.tcl

# Netlist + SDC + UPF from the SYNTH release (Pattern A — one knob)
set fcfp(input,release_tag)    "P1_SYNTH_v1"

set project(phase)             "P1"
set project(release,phase)     "P1"
set project(lib_config_tag)    "OSS1"                 ;# as the P1 FP / PNR runs + the fce plan (OPENSKY_T1 carries the P3 gcd, not the one P1 ctrl_subsys holds)
# Bring-up as the P1 FP / PNR runs: ai_subsys (P1) has no power grid
set project(pdn,enable)        false

# ── Fixed die (the P1 FP die) ────────────────────────────────────────────────
set fcfp(oss,fp,die_area)      {0 0 4300 4400}

# ── commit_blocks: partition check — the children's target utilization
# (fp(oss,fp,core_utilization) of their own uc_FP_openroad_P1.tcl)
set fcfp(oss,partition,target_util) {ai_subsys 10 ctrl_subsys 10}
set fcfp(oss,partition,commit)      "declared"

# ── fullchip-explorer candidate A (fce/1): placement file, top IO, child pin
# plan, budgets
set fcfp(oss,macro,placement)  "fce/1/macro_placement_A.tcl"
set fcfp(oss,fp,macro_channel) 60
set fcfp(oss,pins,constraints) {{bottom:3066-3067 rst_n} {bottom:3067-3068 scan_enable_0} {bottom:3068-3069 scan_in_0} {bottom:4069-4070 gcd_pwr_en} {bottom:4070-4078 host_addr?[0-9]*} {bottom:4078-4108 host_rdata?[0-9]*} {bottom:4108-4109 host_re} {bottom:4109-4139 host_wdata?[0-9]*} {bottom:4139-4140 host_we} {bottom:4140-4141 irq} {bottom:4141-4142 mac_pwr_en}}
set fcfp(oss,pins,child_plan)  {u_ai_subsys fce/1/pins_ai_subsys_A.tcl u_ctrl_subsys fce/1/pins_ctrl_subsys_A.tcl}
set fcfp(oss,budget,file)      "fce/1/budgets_A.tcl"

# ── Candidate probe (congestion / timing per candidate branch)
lappend fcfp(stages)           probe1
set fcfp(dependencies,probe1)  {place_pins1}
set fcfp(oss,probe,enable)     true
