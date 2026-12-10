# fullchip-explorer candidate B (fce/1) — branch fce_B of the FCFP run
set fcfp(oss,macro,placement)  "fce/1/macro_placement_B.tcl"
set fcfp(oss,fp,macro_channel) 60.0
set fcfp(oss,pins,constraints) {{bottom:159-167 host_addr?[0-9]*} {bottom:167-168 gcd_pwr_en} {bottom:168-198 host_rdata?[0-9]*} {bottom:198-199 host_re} {bottom:199-229 host_wdata?[0-9]*} {bottom:229-230 host_we} {bottom:230-231 irq} {bottom:231-232 mac_pwr_en} {bottom:1232-1233 rst_n} {bottom:1233-1234 scan_enable_0} {bottom:1234-1235 scan_in_0}}
set fcfp(oss,pins,child_plan)  {u_ai_subsys fce/1/pins_ai_subsys_B.tcl u_ctrl_subsys fce/1/pins_ctrl_subsys_B.tcl}
set fcfp(oss,budget,file)      "fce/1/budgets_B.tcl"
