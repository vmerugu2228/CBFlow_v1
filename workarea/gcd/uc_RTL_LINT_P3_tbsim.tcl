set project(name)              "opensky"
set flow(type)                 "RTL_LINT"
set flow(design_name)          "gcd"
set flow(run_name)             "p3_lint_tbsim"
set flow(test_mode)            "false"
set flow(use_lsf)              "false"
set flow(use_xterm)            "true"
set project(phase)             "P3"
set project(release,phase)     "P3"
set project(lib_config_tag)    "OSS2"
set rtl_lint(tool,name)        "verilator"            ;# RTL_LINT_verilator_config.tcl (open-source)
set rtl_lint(input,release_tag) "SPEC_EXIT"    ;# RTL_SPEC release: rtl/<d>.f (+ sdc / upf / spec)
set rtl_lint(oss,waivers)      "/Users/vmerugu/projects/CBflow_clone/inputs/opensky/gcd/P3/rtl/gcd_rtl_waivers.yaml"
set project(release,tag)       "LINT_TBSIM"           ;# test run: not the LINT_SIGNOFF tag
# optional checks (RTL_LINT_verilator_config.tcl): self-checking TB sim + SymbiYosys formal
lappend rtl_lint(stages)       tbsim1 formal1
set rtl_lint(oss,tbsim,tb)     "/Users/vmerugu/projects/CBflow_clone/inputs/opensky/gcd/P3/tb/gcd_smoke_tb.sv"
set rtl_lint(oss,tbsim,files)  "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/spec2rtl/gcd_sva.sv"
set rtl_lint(oss,formal,sby)   "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/spec2rtl/gcd.sby"
set rtl_lint(oss,formal,files) {/Users/vmerugu/projects/CBflow_clone/workarea/gcd/spec2rtl/gcd_sva.sv
                                /Users/vmerugu/projects/CBflow_clone/workarea/gcd/spec2rtl/gcd_ftop.sv}
