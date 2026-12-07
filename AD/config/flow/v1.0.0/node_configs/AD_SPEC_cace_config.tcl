#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# AD_SPEC — Open-source tool configuration (vendor opensource, tool cace)
# Sourced from AD_SPEC_config.tcl (ad_spec(tool,name) = cace).
# Command files: AD/cmds/AD_SPEC/opensource/cace/v1.0.0/
# Helper: AD/utils/oss/ad_tool.py (spec-check, datasheet — CACE's reader
# validates the datasheet inside the CBflow tool container).
# ═══════════════════════════════════════════════════════════════════════════════

array set ad_spec {
    tool,vendor   "opensource"
    tool,name     "cace"
    tool,version  "v1.0.0"
    tool,args     ""
}

# ┌─ Tool binary per stage (lsf(tool_shell,<tool>) → cbflow-oss) ──────────────┐
array set ad_spec {
    oss,tool,spec_check      "cace"
    oss,tool,gen_datasheet   "cace"
    oss,tool,release_data    "oss_tclsh"
}

# ┌─ Inputs / mandatory outputs (relative to work/AD_SPEC/<node>/outputs/) ────┐
set ad_spec(required_inputs,spec_check1)       "work/AD_SPEC/spec1/spec"
set ad_spec(mandatory_outputs,spec_check1)     {spec.json}
set ad_spec(mandatory_outputs,gen_datasheet1)  {datasheet.status}
set ad_spec(mandatory_outputs,release_data1)   {release.manifest}

# ┌─ Release / exit checklist ─────────────────────────────────────────────────┐
set ad_spec(smartgrid,milestone) "AD_SPEC_EXIT"
set ad_spec(checklist,exit_node,AD_SPEC_EXIT) gen_datasheet1
set ad_spec(checklist,report)                          {work/AD_SPEC/spec_check1/reports/spec_check.rpt}
set ad_spec(checklist,metric,ad_spec_errors)           {Errors\s*:\s*(\d+)}
set ad_spec(checklist,report,ad_spec_errors)           {work/AD_SPEC/spec_check1/reports/spec_check.rpt}
set ad_spec(checklist,metric,ad_spec_count)            {Specs\s*:\s*(\d+)}
set ad_spec(checklist,report,ad_spec_count)            {work/AD_SPEC/spec_check1/reports/spec_check.rpt}
set ad_spec(checklist,grep,cace_datasheet_valid)       {Datasheet\s*:\s*VALID}
set ad_spec(checklist,report,cace_datasheet_valid)     {work/AD_SPEC/gen_datasheet1/reports/datasheet.rpt}
set ad_spec(checklist,metric,datasheet_errors)         {Errors\s*:\s*(\d+)}
set ad_spec(checklist,report,datasheet_errors)         {work/AD_SPEC/gen_datasheet1/reports/datasheet.rpt}
set ad_spec(checklist,mandatory_files,AD_SPEC_EXIT) {work/AD_SPEC/spec_check1/outputs/spec.json
    work/AD_SPEC/gen_datasheet1/outputs/datasheet.status}
