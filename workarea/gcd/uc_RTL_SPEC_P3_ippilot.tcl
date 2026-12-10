set project(name)              "opensky"
set flow(type)                 "RTL_SPEC"
set flow(design_name)          "gcd"
set flow(run_name)             "p3_ippilot"
set flow(test_mode)            "false"
set flow(use_lsf)              "false"
set flow(use_xterm)            "true"
set project(phase)             "P3"
set project(release,phase)     "P3"
set project(lib_config_tag)    "OSS2"
set rtl_spec(tool,name)        "rtlcheck"            ;# RTL_SPEC_rtlcheck_config.tcl (open-source)
set rtl_spec(input,spec)       "/Users/vmerugu/projects/CBflow_clone/inputs/opensky/gcd/P3_ippilot/spec/gcd.spec.yaml"
# IP-pool pilot (common_cells fifo_v3 on the response stream): separate tag
set project(release,tag) "PILOT_SPEC"
