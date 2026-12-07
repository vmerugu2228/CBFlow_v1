#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# FP — Open-source tool configuration (OpenROAD)
# Sourced from FP_config.tcl when fp(tool,name) = openroad.
# Input: the SYNTH release (netlist + SDC + UPF) — fp(input,release_tag).
# Output: the floorplan release (<phase>_FP_v<n>: DEF + db + netlist + SDC +
# UPF) that PNR consumes — pnr(input,def_file_release_tag).
# Command files: PD/cmds/FP/opensource/openroad/v1.0.0/
# Tools run inside the CBflow tool container (global/bin/cbflow-oss).
# ═══════════════════════════════════════════════════════════════════════════════

array set fp {
    tool,vendor   "opensource"
    tool,name     "openroad"
    tool,version  "v1.0.0"
    tool,args     ""
}

# ┌─ Stage list: libraries come from the library tag; no DEF input ────────────┐
array set fp {
    stages {netlist1 sdc1 upf1 init_design1 floorplan1 powerplan1 export_data1 release_data1}
    dependencies,init_design1 {netlist1 sdc1 upf1}

    mandatory_user_inputs {
        fp(input,netlist)
        fp(input,sdc_func_file)
        fp(input,upf_file)
    }
    mandatory_input_groups {
        netlist_inputs {fp(input,netlist)}
        sdc_inputs {fp(input,sdc_release_tag) fp(input,sdc_release_dir) fp(input,sdc_func_file)}
        upf_inputs {fp(input,upf_file)}
    }
}
foreach _s {def1 library1} {
    array unset fp "*,$_s"
    array unset fp "*,$_s,*"
}
unset _s
set fp(critical_files,floorplan1) {fp(input,netlist)}

# probe1: early congestion / track estimate of the floorplan (quick global
# placement + global route, nothing saved) — off the export chain. Not in the
# default stage list: a probe run adds it in its user_config
#     lappend fp(stages) probe1
#     set fp(dependencies,probe1) {powerplan1}
#     set fp(oss,probe,enable) true
# (the floorplan skill does this per candidate run)
array set fp {
    node_types,probe1        "probe"
    stage_types,probe1       "execution"
    node_descriptions,probe1 "Early congestion probe: quick placement + global route (fp(oss,probe,enable))"
    runtime,timeout,probe1   120
    subnodes,probe1          {setup run validate finish}
    subnode_dependencies,probe1,setup    {}
    subnode_dependencies,probe1,run      {setup}
    subnode_dependencies,probe1,validate {run}
    subnode_dependencies,probe1,finish   {validate}
}
foreach _sub {setup run validate finish} { set fp(subnode_work_dirs,probe1,$_sub) "work/probe1/$_sub" }
unset _sub

# ┌─ Tool binary per stage (lsf(tool_shell,<tool>) → cbflow-oss) ──────────────┐
array set fp {
    oss,tool,init_design  "openroad"
    oss,tool,floorplan    "openroad"
    oss,tool,powerplan    "openroad"
    oss,tool,export_data  "openroad"
    oss,tool,release_data "oss_tclsh"
    oss,tool,probe        "openroad"
    oss,threads           6
}

# ┌─ Floorplan (OpenROAD) ─────────────────────────────────────────────────────┐
# oss,fp,die_area {x0 y0 x1 y1} (µm) overrides utilization-based sizing — use
# it for blocks that integrate hard macros.
# core_utilization = standard-cell utilization % (macro blocks add macro area on
# top). Default here; set per block in user_config: fp(oss,fp,core_utilization).
# oss,macro,blockage_sides {left right bottom top}: hard placement blockages
# from each child macro out to the core edge on those sides; {} = none.
# oss,pins,region: edge region for all signal IO pins (set_io_pin_constraint
# -region, e.g. top:*) — a block used as a macro keeps its pins on the side
# facing the parent's logic; "" = all edges.
# oss,macro,placement <file> overrides rtl_macro_placer: a macro placement file of
# OpenROAD "place_macro -macro_name <inst> -location {x y} -orientation <o> [-exact]"
# lines, one per macro (relative path = the block workarea dir; the floorplan writes
# the placed result with -exact to outputs/macro_placement.tcl); "row" =
# macros in one row from the core corner, oss,fp,macro_channel (um) apart —
# the std-cell / routing band kept around macros by utilization sizing.
# oss,macro,channel_buffer {<cell>/<in>/<out> <channel um>}: probe1 buffers every
# macro top / bottom-edge pin facing a row channel (gap <= channel um), the
# buffer FIXED in the channel at the macro end next to the gap; "" = off.
array set fp {
    oss,fp,die_area          ""
    oss,fp,core_utilization  45
    oss,fp,aspect_ratio      1.0
    oss,fp,core_margin       10
    oss,fp,macro_channel     60
    oss,pins,region          ""
    oss,pins,hor_layer       "met3"
    oss,pins,ver_layer       "met2"
    oss,macro,halo           10
    oss,macro,blockage_sides {}
    oss,macro,placement      ""
    oss,macro,channel_buffer ""
    oss,pins,constraints     {}
    oss,probe,enable         false
    oss,probe,density        0.6
    oss,fail_on_violations   false
}
# oss,pins,constraints {{region pin_glob ...} ...}: per-group port placement
# (each group kept together in its region, e.g. {top:100-400 a_vec*}
# {left:* host_*}); pins no group takes use oss,pins,region.
# oss,probe,enable / density: the probe1 early-congestion step and its
# global-placement target density (reports/probe.rpt).
# oss,fail_on_violations: false = power-grid connectivity failures are
# reported and the flow continues; true = the stage fails.

# ┌─ Release ──────────────────────────────────────────────────────────────────┐
# oss,release,report_stages: stage types whose reports/ land in the floorplan
# release under reports/<node>/.
array set fp {
    oss,release,report_stages {init_design floorplan powerplan export_data}
}

# ┌─ SmartGrid ────────────────────────────────────────────────────────────────┐
# Exit milestone an FP release fills in SmartGrid (MILESTONE_ORDER: first).
array set fp {
    smartgrid,milestone "FP_EXIT"
}

# ┌─ Exit checklist data (this tool) ─────────────────────────────────────────┐
# Read by `cbflow flow checklist` and at SmartGrid publish: which node holds
# each exit's reports and how to read each check's value from
# reports/checklist_metrics.rpt (written by oss_checklist_metrics). Check
# names, operators and thresholds stay in global/config/exit/.
array set fp {
    checklist,exit_node,FP_EXIT      export_data1
    checklist,report               "work/FP/${exit_node}/reports/checklist_metrics.rpt"
    checklist,mandatory_files,FP_EXIT "work/FP/${exit_node}/outputs/final.def work/FP/${exit_node}/reports/checklist_metrics.rpt"
    checklist,grep,fp_qor                        {^Setup WNS\s*:}
    checklist,metric,fp_utilization              {^Utilization\s*:\s*([0-9.]+)}
    checklist,grep,fp_design_summary             {^Design\s*:}
    checklist,metric,fp_timing_estimate          {^Setup WNS\s*:\s*(-?[0-9.]+(?:[eE][-+]?[0-9]+)?)}
    checklist,metric,macro_spacing               {^Macro spacing violations\s*:\s*(\d+)}
    checklist,metric,macro_orientation           {^Macro orientation violations\s*:\s*(\d+)}
    checklist,metric,io_placement_legality       {^IO placement violations\s*:\s*(\d+)}
    checklist,report,fp_clock_definitions        "work/FP/${exit_node}/reports/report_clocks.rpt"
    checklist,grep,fp_clock_definitions          {^Clocks defined\s*:\s*[1-9]}
    checklist,report,fp_constraint_check         "work/FP/${exit_node}/reports/check_timing.rpt"
    checklist,grep,fp_constraint_check           {^Constraint check issues\s*:\s*0\s*$}
    checklist,report,fp_floorplan_rules          "work/FP/${exit_node}/reports/check_floorplan_rules.rpt"
    checklist,grep,fp_floorplan_rules            {^Floorplan rule violations\s*:\s*0\s*$}
}
# report_clocks / check_timing / check_floorplan_rules.rpt, and the library
# checks' own reports (macro_channel_width: report_design.rpt, power_intent_lint:
# report_upf.rpt — read from the exit node with their library patterns) are
# written by oss_checkgrp_fp (global/utils/utilities/v1.0.0/oss_checkgrp_fp.tcl).

# ┌─ Inputs consumed per stage ─────────────────────────────────────────────────┐
set fp(required_inputs,init_design1)  "work/FP/netlist1/netlist work/FP/sdc1/sdc work/FP/upf1/upf"
set fp(required_inputs,floorplan1)    "work/FP/init_design1/outputs/init_design.odb"
set fp(required_inputs,powerplan1)    "work/FP/floorplan1/outputs/floorplan.odb"
set fp(required_inputs,export_data1)  "work/FP/powerplan1/outputs/powerplan.odb"
set fp(required_inputs,release_data1) "work/FP/export_data1/outputs/final.def"

# ┌─ Mandatory outputs (relative to work/FP/<node>/outputs/) ──────────────────┐
set fp(mandatory_outputs,init_design1)  {init_design.odb}
set fp(mandatory_outputs,floorplan1)    {floorplan.odb floorplan.def}
set fp(mandatory_outputs,powerplan1)    {powerplan.odb powerplan.def}
set fp(mandatory_outputs,export_data1)  {final.def final.odb final.v final.sdc}
set fp(mandatory_outputs,probe1)        {probe.rpt}
set fp(mandatory_outputs,release_data1) {release.manifest}

# ┌─ Export for PV at floorplan ────────────────────────────────────────────────┐
# export_data streams the floorplan DEF to GDS (oss_def2gds) and writes a
# power-aware LVS netlist; the FP release carries both for PV (FP_EXIT).
# min_area_layers: {layer datatype area_um2 ...} repair, {} = off (no routing).
set fp(oss,export,klayout_batch)   {klayout -zz -r}
set fp(oss,export,min_area_layers) {}

