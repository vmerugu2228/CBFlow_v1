set project(name)              "opensky"
set flow(type)                 "FP"
set flow(design_name)          "ai_subsys"
set flow(run_name)             "p1_fphand"
set flow(run_type)             "hier"
set flow(test_mode)            "false"
set flow(use_lsf)              "false"
set flow(use_xterm)            "false"
set fp(tool,name)              "openroad"             ;# selects FP_openroad_config.tcl
set fp(input,release_tag)      "P1_SYNTH_v1"
set fp(oss,pins,region)         top:*
set fp(oss,fp,core_utilization) 10
set project(pdn,enable)         false
set project(phase)             "P1"
set project(release,phase)     "P1"
set project(lib_config_tag)    "OSS1"
set fp(oss,probe,enable)        true
# hand-made floorplan (uc_FP_openroad_P1.tcl), for comparison
set fp(oss,fp,die_area)         {0 0 3779.58 4260.90}
set fp(oss,macro,placement)     {u_mac_array 10.12 10.88 R0}
set fp(oss,macro,blockage_sides) {left right bottom}
