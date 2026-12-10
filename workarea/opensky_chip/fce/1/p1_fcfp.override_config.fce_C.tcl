# fullchip-explorer candidate C (fce/1) — branch fce_C of the FCFP run
set fcfp(oss,macro,placement)  "fce/1/macro_placement_C.tcl"
set fcfp(oss,fp,macro_channel) 60.0
set fcfp(oss,pins,constraints) {{bottom:279-280 gcd_pwr_en} {bottom:280-288 host_addr?[0-9]*} {bottom:288-318 host_rdata?[0-9]*} {bottom:318-319 host_re} {bottom:319-349 host_wdata?[0-9]*} {bottom:349-350 host_we} {bottom:350-351 irq} {bottom:351-352 mac_pwr_en} {bottom:1352-1353 rst_n} {bottom:1353-1354 scan_enable_0} {bottom:1354-1355 scan_in_0}}
set fcfp(oss,pins,child_plan)  {u_ai_subsys fce/1/pins_ai_subsys_C.tcl u_ctrl_subsys fce/1/pins_ctrl_subsys_C.tcl}
set fcfp(oss,budget,file)      "fce/1/budgets_C.tcl"
