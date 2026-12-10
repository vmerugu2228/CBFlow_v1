set project(name)              "opensky"
set flow(type)                 "RTL_LINT"
set flow(design_name)          "gcd"
set flow(run_name)             "p3_lint_ippilot"
set flow(test_mode)            "false"
set flow(use_lsf)              "false"
set flow(use_xterm)            "true"
set project(phase)             "P3"
set project(release,phase)     "P3"
set project(lib_config_tag)    "OSS2"
set rtl_lint(tool,name)        "verilator"            ;# RTL_LINT_verilator_config.tcl (open-source)
set rtl_lint(input,release_tag) "PILOT_SPEC"    ;# RTL_SPEC release: rtl/<d>.f (+ sdc / upf / spec)
set rtl_lint(oss,waivers)      "/Users/vmerugu/projects/CBflow_clone/inputs/opensky/gcd/P3_ippilot/rtl/gcd_rtl_waivers.yaml"
set project(release,tag) "PILOT_LINT"
