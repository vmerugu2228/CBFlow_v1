# opensky_riscv2_top TB_SETUP P1 (from P0) — from opensky_risc uc_TB_SETUP_P3.tcl
# UVM testbench from the spec (RTL_SPEC SPEC_EXIT) on the lint-clean RTL (LINT_SIGNOFF); the
# user-owned files (tests, SoC env, tb top) come from tb/uvm. Copy to the workarea:
#   /Users/vmerugu/projects/opensky_riscv2/workarea/opensky_riscv2_top/
set project(name)              "opensky_riscv2"
set flow(design_name)          "opensky_riscv2_top"
set flow(test_mode)            "false"
set flow(use_lsf)              "false"
set flow(use_xterm)            "true"
set project(phase)             "P1"
set project(release,phase)     "P1"
set project(lib_config_tag)    "OPENSKY_RISCV2_T2"
set flow(type)                 "TB_SETUP"
set flow(run_name)             "p1_tb"
set tb_setup(tool,name)        "verilator"           ;# TB_SETUP_verilator_config.tcl (open-source UVM)
set tb_setup(input,release_tag)     "SPEC_EXIT"      ;# spec, vPlan
set tb_setup(input,rtl_release_tag) "LINT_SIGNOFF"   ;# RTL filelist
set tb_setup(oss,tb_dir)       "/Users/vmerugu/projects/CBflow_clone/inputs/opensky_riscv2/opensky_riscv2_top/P1/tb/uvm"
# SoC tests run firmware: the sanity test (directed/dir_csr) needs the images of
# tb/sw/soc/build_soc.py in dv/sw_p1 (tb/run_dv.sh builds them first)
set tb_setup(oss,sim,timeout_s) 3600
set tb_setup(runtime,timeout,compile1) 120
set tb_setup(oss,verilator,flags) {-Wno-fatal -Wno-lint -Wno-style --x-initial-edge}   ;# flow defaults + X->0 reset edges in 2-state Verilator (POR -> glitch-free clock mux)
