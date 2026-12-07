#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# AD_MODEL — Open-source tool configuration (vendor opensource, tool iverilog)
# Sourced from AD_MODEL_config.tcl (ad_model(tool,name) = iverilog).
# Command files: AD/cmds/AD_MODEL/opensource/iverilog/v1.0.0/
#
#   model_check  ad_tool.py model-ports; iverilog -g2012 compile of the model;
#                openvaf on every ad_model(oss,veriloga) file
#   model_sim    ad_tool.py model-tb (directed testbench from the spec's
#                model.checks) -> iverilog / vvp -> ad_tool.py model-compare
#                (vs the AD_SIM CACE results, project(ad,model,tolerance_pct))
# ═══════════════════════════════════════════════════════════════════════════════

array set ad_model {
    tool,vendor   "opensource"
    tool,name     "iverilog"
    tool,version  "v1.0.0"
    tool,args     ""
}

array set ad_model {
    oss,tool,model_check   "iverilog"
    oss,tool,model_sim     "iverilog"
    oss,tool,release_data  "oss_tclsh"
}

# oss,iverilog,flags: iverilog options; oss,veriloga: Verilog-A models compiled
# with openvaf and released beside the Verilog model ("" = none).
array set ad_model {
    oss,iverilog,flags   {-g2012}
    oss,veriloga         ""
}

set ad_model(required_inputs,model_check1)     "work/AD_MODEL/model1/model"
set ad_model(mandatory_outputs,model_check1)   {model_check.status}
set ad_model(mandatory_outputs,model_sim1)     {model_sim.status}
set ad_model(mandatory_outputs,release_data1)  {release.manifest}

set ad_model(smartgrid,milestone) "MODEL_EXIT"
set ad_model(checklist,exit_node,MODEL_EXIT) model_sim1
set ad_model(checklist,report)                        {work/AD_MODEL/model_sim1/reports/model_compare.rpt}
set ad_model(checklist,metric,model_port_mismatches)  {Mismatches\s*:\s*(\d+)}
set ad_model(checklist,report,model_port_mismatches)  {work/AD_MODEL/model_check1/reports/model_ports.rpt}
set ad_model(checklist,metric,model_checks_failed)    {Failed\s*:\s*(\d+)}
set ad_model(checklist,metric,model_checks)           {Checks\s*:\s*(\d+)}
set ad_model(checklist,mandatory_files,MODEL_EXIT) {work/AD_MODEL/model_check1/reports/model_ports.rpt
    work/AD_MODEL/model_sim1/reports/model_compare.rpt}
