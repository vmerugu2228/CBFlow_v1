# opensky_riscv2_top M3_EXEC P1 (from P0) — from opensky_risc uc_M3_EXEC_P3.tcl
# regression of the TB_SETUP testbench (tests of the vPlan milestone M3). Copy to the workarea.
set project(name)              "opensky_riscv2"
set flow(design_name)          "opensky_riscv2_top"
set flow(test_mode)            "false"
set flow(use_lsf)              "false"
set flow(use_xterm)            "true"
set project(phase)             "P1"
set project(release,phase)     "P1"
set project(lib_config_tag)    "OPENSKY_RISCV2_T2"
set flow(type)                 "M3_EXEC"
set flow(run_name)             "p1_m3"
set m3_exec(tool,name)        "verilator"
set m3_exec(input,release_tag) "TB_SETUP_EXIT"      ;# tb/tb.f + vPlan
# SoC tests run firmware (arch suites up to ~26M cycles): longer per-simulation limit
set m3_exec(oss,sim,timeout_s)  3600
set m3_exec(runtime,timeout,compile1)  120
set m3_exec(runtime,timeout,regress1)  600
set m3_exec(oss,verilator,flags) {-Wno-fatal -Wno-lint -Wno-style --x-initial-edge}   ;# flow defaults + X->0 reset edges in 2-state Verilator (POR -> glitch-free clock mux)
