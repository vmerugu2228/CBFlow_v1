set project(name)              "opensky"
set flow(type)                 "RTL_SPEC"
set flow(design_name)          "gcd"
set flow(run_name)             "p3_ipreg"
set flow(test_mode)            "false"
set flow(use_lsf)              "false"
set flow(use_xterm)            "true"
set project(phase)             "P3"
set project(release,phase)     "P3"
set project(lib_config_tag)    "OSS2"
set rtl_spec(tool,name)        "rtlcheck"            ;# RTL_SPEC_rtlcheck_config.tcl (open-source)
set rtl_spec(input,spec)       "/Users/vmerugu/projects/CBflow_clone/inputs/opensky/gcd/P3/spec/gcd.spec.yaml"
# regression of the IP-pool filelist changes: separate tag, existing releases untouched
set project(release,tag) "SPEC_IPREG"
