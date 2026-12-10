# fullchip-explorer candidate D (fce/1) — branch fce_D of the FCFP run
set fcfp(oss,macro,placement)  "fce/1/macro_placement_D.tcl"
set fcfp(oss,fp,macro_channel) 60.0
set fcfp(oss,pins,constraints) {{bottom:2946-2947 rst_n} {bottom:2947-2948 scan_enable_0} {bottom:2948-2949 scan_in_0} {bottom:3949-3950 gcd_pwr_en} {bottom:3950-3958 host_addr?[0-9]*} {bottom:3958-3988 host_rdata?[0-9]*} {bottom:3988-3989 host_re} {bottom:3989-4019 host_wdata?[0-9]*} {bottom:4019-4020 host_we} {bottom:4020-4021 irq} {bottom:4021-4022 mac_pwr_en}}
set fcfp(oss,pins,child_plan)  {u_ai_subsys fce/1/pins_ai_subsys_D.tcl u_ctrl_subsys fce/1/pins_ctrl_subsys_D.tcl}
set fcfp(oss,budget,file)      "fce/1/budgets_D.tcl"
