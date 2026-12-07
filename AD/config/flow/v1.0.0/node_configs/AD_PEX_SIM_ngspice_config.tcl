#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# AD_PEX_SIM — Open-source tool configuration (vendor opensource, tool ngspice)
# Sourced from AD_PEX_SIM_config.tcl (ad_pex_sim(tool,name) = ngspice).
# Command files: AD/cmds/AD_PEX_SIM/opensource/ngspice/v1.0.0/
#
#   cace_setup   ad_tool.py cace-prep: a CACE project in the node's outputs —
#                cace/ (datasheet + templates + DUT symbol), xschem/ (symbol
#                only), netlist/schematic/<d>.spice = the extracted netlist, its .subckt
#                ports in the schematic netlist order (CACE
#                simulates it as is, no re-netlisting); physical checks
#                (magic_area / DRC / LVS parameters) skipped — AL owns them
#   cace_run     cace <d>.yaml -s schematic -j <jobs> --run-path <dir>
#                --no-plot --no-progress-bar --nofail (verdict from the summary)
#   cace_report  ad_tool.py cace-report: summary.md -> cace_summary.rpt,
#                <d>_cace.csv, <d>_cace_results.json; fails on a failing spec
# ═══════════════════════════════════════════════════════════════════════════════

array set ad_pex_sim {
    tool,vendor   "opensource"
    tool,name     "ngspice"
    tool,version  "v1.0.0"
    tool,args     ""
}

array set ad_pex_sim {
    oss,tool,cace_setup    "ngspice"
    oss,tool,cace_run      "ngspice"
    oss,tool,cace_report   "ngspice"
    oss,tool,release_data  "oss_tclsh"
}

# ┌─ Characterization ─────────────────────────────────────────────────────────┐
# oss,cace,jobs: parallel ngspice jobs; oss,cace,parameters: datasheet
# parameters to run ("" = all); oss,cace,skip: parameters skipped;
# oss,mc,iterations: Monte Carlo iterations override (0 = the datasheet's);
# oss,signoff,fail_on_spec: a failing / erroring spec fails cace_report.
array set ad_pex_sim {
    oss,cace,source              "rcx"
    oss,cace,jobs                4
    oss,cace,parameters          ""
    oss,cace,skip                ""
    oss,mc,iterations            0
    oss,signoff,fail_on_spec     true
}

set ad_pex_sim(required_inputs,cace_setup1)       "work/AD_PEX_SIM/pex1/pex"
set ad_pex_sim(mandatory_outputs,cace_setup1)     {cace_setup.status}
set ad_pex_sim(mandatory_outputs,cace_run1)       {cace_run.status}
set ad_pex_sim(mandatory_outputs,cace_report1)    {cace_results.json cace.csv}
set ad_pex_sim(mandatory_outputs,release_data1)   {release.manifest}

# ┌─ Release / exit checklist ─────────────────────────────────────────────────┐
# AD_PEX_SIM releases its own exit, ANALOG_SIGNOFF (after AD_SPEC_EXIT and SCHEMATIC_SIGNOFF
# in the phase exit order).
set ad_pex_sim(smartgrid,milestone) "ANALOG_SIGNOFF"
set ad_pex_sim(checklist,exit_node,ANALOG_SIGNOFF) cace_report1
set ad_pex_sim(checklist,report)                      {work/AD_PEX_SIM/cace_report1/reports/cace_summary.rpt}
set ad_pex_sim(checklist,metric,cace_failed)          {Failed\s*:\s*(\d+)}
set ad_pex_sim(checklist,metric,cace_sim_errors)      {Sim errors\s*:\s*(\d+)}
set ad_pex_sim(checklist,metric,cace_unmeasured)      {Unmeasured specs\s*:\s*(\d+)}
set ad_pex_sim(checklist,metric,cace_passed)          {Passed\s*:\s*(\d+)}
set ad_pex_sim(checklist,mandatory_files,ANALOG_SIGNOFF) {work/AD_PEX_SIM/cace_report1/reports/cace_summary.rpt
    work/AD_PEX_SIM/cace_report1/outputs/cace.csv}
