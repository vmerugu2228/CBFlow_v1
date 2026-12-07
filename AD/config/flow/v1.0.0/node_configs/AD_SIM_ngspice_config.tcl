#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# AD_SIM — Open-source tool configuration (vendor opensource, tool ngspice)
# Sourced from AD_SIM_config.tcl (ad_sim(tool,name) = ngspice).
# Command files: AD/cmds/AD_SIM/opensource/ngspice/v1.0.0/
#
#   cace_setup   ad_tool.py cace-prep: a CACE project in the node's outputs —
#                cace/ (datasheet + templates + DUT symbol), xschem/ (symbol
#                only), netlist/schematic/<d>.spice = the input netlist (CACE
#                simulates it as is, no re-netlisting); physical checks
#                (magic_area / DRC / LVS parameters) skipped — AL owns them
#   cace_run     cace <d>.yaml -s schematic -j <jobs> --run-path <dir>
#                --no-plot --no-progress-bar --nofail (verdict from the summary)
#   cace_report  ad_tool.py cace-report: summary.md -> cace_summary.rpt,
#                <d>_cace.csv, <d>_cace_results.json; fails on a failing spec
# ═══════════════════════════════════════════════════════════════════════════════

array set ad_sim {
    tool,vendor   "opensource"
    tool,name     "ngspice"
    tool,version  "v1.0.0"
    tool,args     ""
}

array set ad_sim {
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
array set ad_sim {
    oss,cace,source              "schematic"
    oss,cace,jobs                4
    oss,cace,parameters          ""
    oss,cace,skip                ""
    oss,mc,iterations            0
    oss,signoff,fail_on_spec     true
}

set ad_sim(required_inputs,cace_setup1)       "work/AD_SIM/sch1/sch"
set ad_sim(mandatory_outputs,cace_setup1)     {cace_setup.status}
set ad_sim(mandatory_outputs,cace_run1)       {cace_run.status}
set ad_sim(mandatory_outputs,cace_report1)    {cace_results.json cace.csv}
set ad_sim(mandatory_outputs,release_data1)   {release.manifest}

# ┌─ Release / exit checklist ─────────────────────────────────────────────────┐
# AD_SIM signs off the schematic release it reads: the release tag is the
# exit of ad_sim(input,release_tag) (SCHEMATIC_SIGNOFF).
set ad_sim(release,exit_from) "input,release_tag"
set ad_sim(smartgrid,milestone) "SCHEMATIC_SIGNOFF"
set ad_sim(checklist,exit_node,SCHEMATIC_SIGNOFF) cace_report1
set ad_sim(checklist,report)                      {work/AD_SIM/cace_report1/reports/cace_summary.rpt}
set ad_sim(checklist,metric,cace_failed)          {Failed\s*:\s*(\d+)}
set ad_sim(checklist,metric,cace_sim_errors)      {Sim errors\s*:\s*(\d+)}
set ad_sim(checklist,metric,cace_unmeasured)      {Unmeasured specs\s*:\s*(\d+)}
set ad_sim(checklist,metric,cace_passed)          {Passed\s*:\s*(\d+)}
set ad_sim(checklist,mandatory_files,SCHEMATIC_SIGNOFF) {work/AD_SIM/cace_report1/reports/cace_summary.rpt
    work/AD_SIM/cace_report1/outputs/cace.csv}
