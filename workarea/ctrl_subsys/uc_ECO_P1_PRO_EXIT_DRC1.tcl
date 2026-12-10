# DRC repair (drc-fix): 7x m3.6 (met3 min area) in the PV run of PRO_EXIT —
# router via pads below 0.24 um2; fixed at stream-out, no re-route
set project(name)              "opensky"
set flow(type)                 "ECO"
set flow(design_name)          "ctrl_subsys"
set flow(run_name)             "p1_drc1"
set flow(run_type)             "hier"
set flow(test_mode)            "false"
set flow(use_lsf)              "false"
set flow(use_xterm)            "false"
set project(phase)             "P1"
set project(release,phase)     "P1"
set project(lib_config_tag)    "OSS1"
set eco(tool,name)             "openroad"
set eco(input,release_tag)     "PRO_EXIT"
set eco(oss,mode)              "drc"
set eco(oss,route,scope)       "none"
set eco(oss,export,min_area_layers) {70 20 0.24}
set project(release,tag)       "PRO_EXIT_ECO1"
