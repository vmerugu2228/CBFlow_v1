# opensky_riscv2_top M1_EXEC P1 (from P0) — from opensky_risc uc_M1_EXEC_P3.tcl
# regression of the TB_SETUP testbench (tests of the vPlan milestone M1). Copy to the workarea.
set project(name)              "opensky_riscv2"
set flow(design_name)          "opensky_riscv2_top"
set flow(test_mode)            "false"
set flow(use_lsf)              "false"
set flow(use_xterm)            "true"
set project(phase)             "P1"
set project(release,phase)     "P1"
set project(lib_config_tag)    "OPENSKY_RISCV2_T2"
set flow(type)                 "M1_EXEC"
set flow(run_name)             "p1_m1"
set m1_exec(tool,name)        "verilator"
set m1_exec(input,release_tag) "TB_SETUP_EXIT"      ;# tb/tb.f + vPlan
# SoC tests run firmware (arch suites up to ~26M cycles): longer per-simulation limit
set m1_exec(oss,sim,timeout_s)  3600
set m1_exec(runtime,timeout,compile1)  120
set m1_exec(runtime,timeout,regress1)  600
set m1_exec(oss,verilator,flags) {-Wno-fatal -Wno-lint -Wno-style --x-initial-edge}   ;# flow defaults + X->0 reset edges in 2-state Verilator (POR -> glitch-free clock mux)
