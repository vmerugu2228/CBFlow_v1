#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# PNR — Open-source tool configuration (OpenROAD + KLayout)
# Sourced from PNR_config.tcl when pnr(tool,name) = openroad.
# Inputs: the SYNTH release (netlist + SDC + UPF) — pnr(input,release_tag) —
# and the FP release (floorplan DEF) — pnr(input,def_file_release_tag).
# Command files: PD/cmds/PNR/opensource/openroad/v1.0.0/
# Tools run inside the CBflow tool container (global/bin/cbflow-oss).
# ═══════════════════════════════════════════════════════════════════════════════

array set pnr {
    tool,vendor   "opensource"
    tool,name     "openroad"
    tool,version  "v1.0.0"
    tool,args     ""
}

# ┌─ Stage list: floorplan DEF from the FP flow; libraries from the lib tag ──┐
array set pnr {
    stages {netlist1 sdc1 def1 upf1 init_design1 place1 cts1 cts_opt1 route1 pro1 signoff1 export_data1 release_data1}
    dependencies,init_design1 {netlist1 sdc1 def1 upf1}

    mandatory_user_inputs {
        pnr(input,netlist)
        pnr(input,sdc_func_file)
        pnr(input,def_file)
        pnr(input,upf_file)
    }
    mandatory_input_groups {
        netlist_inputs {pnr(input,netlist)}
        sdc_inputs {pnr(input,sdc_release_tag) pnr(input,sdc_release_dir) pnr(input,sdc_func_file)}
        def_inputs {pnr(input,def_file)}
        upf_inputs {pnr(input,upf_file)}
    }
}
unset -nocomplain pnr(critical_files,place1)

# ┌─ Tool binary per stage (lsf(tool_shell,<tool>) → cbflow-oss) ──────────────┐
array set pnr {
    oss,tool,init_design  "openroad"
    oss,tool,place        "openroad"
    oss,tool,cts          "openroad"
    oss,tool,cts_opt      "openroad"
    oss,tool,route        "openroad"
    oss,tool,pro          "openroad"
    oss,tool,signoff      "openroad"
    oss,tool,export_data  "oss_tclsh"
    oss,tool,release_data "oss_tclsh"
}

# ┌─ Placement (OpenROAD) — floorplan knobs live in FP_openroad_config.tcl ───┐
# Default; set per block in user_config: pnr(oss,place,density).
array set pnr {
    oss,place,density        0.55
}

# ┌─ Optimization / routing ───────────────────────────────────────────────────┐
# oss,threads: OpenROAD worker threads. Detailed-route memory grows with it —
# 6 threads route a ~140k-cell sky130 block within a 12 GB container.
# oss,cts,apply_ndr: clock non-default rule (none | root_only | half | full).
# "none": the NDR clock root left sub-minimum-area met3 via pads that the
# router did not repair (Magic met3.6) on sky130.
array set pnr {
    oss,threads              6
    oss,cts,apply_ndr        "root_only"
    oss,repair,setup_margin  0.0
    oss,repair,hold_margin   0.05
    oss,route,max_drc        0
    oss,fail_on_violations   false
}
# oss,fail_on_violations: false = detailed-route DRC above oss,route,max_drc
# and power-grid connectivity failures are reported and the flow continues;
# true = the stage fails (sign-off mode).

# ┌─ GDS stream-out ───────────────────────────────────────────────────────────┐
# oss,export,min_area_layers {gds_layer gds_datatype min_area_um2 ...}: layers
# whose undersized routing polygons are grown to the minimum at stream-out
# (sky130 met2 / met3 / met4 drawing: {69 20 0.0676 70 20 0.24 71 20 0.24}).
# Empty = off: violations are left in the layout and reported by PV DRC.
# ┌─ Design constraints + effort (every PNR command file reads these) ────────┐
# Layers: "tech" = the metal stack's tech(<stack>,min/max_routing_layer) and
# clock_routing_layer_min/max (a child block's signals stop under the PDN's
# horizontal strap; clocks are clipped to the signal max), else "met1-met4".
# Power / ground nets are the FP PDN on tech(<stack>,pdn_*) layers — PNR never
# routes them. Utilization limits are percent of the core area.
array set pnr {
    oss,max_utilization           70
    oss,route,signal_layers       "tech"
    oss,route,clock_layers        "tech"
    oss,route,layer_adjustments   {met1 0.25 met2 0.15 met3 0.15 met4 0.10 met5 0.10}
    oss,place,padding             {2 2}
    oss,place,detail_padding      {1 1}
    oss,place,isolate_outputs     ""
    oss,place,max_displacement    {500 100}
    oss,repair,slew_margin        10
    oss,repair,cap_margin         10
    oss,repair,max_wire_length    0
    oss,repair,max_buffer_percent 20
    oss,tie,separation            0
    oss,buffer_ports              "inputs outputs"
    oss,macro,channel_buffer      ""
    oss,cts,sink_clustering       {enable 1 size 30 max_diameter 100}
    oss,cts,max_wire_length       0
    oss,antenna,repair            true
    oss,antenna,iterations        5
    oss,antenna,ratio_margin      10
    oss,dont_touch,instances      {}
    oss,dont_touch,nets           {}
}
# dont_touch: instance / net name patterns no PNR optimization may size,
# buffer or remove ({} = none). dont_use: tech(<track>,dont_use_pnr) + Vts
# outside project(vt_flavors) (oss_pnr_dont_use).
# max_wire_length 0 = the tool derives it from the slew limits.
# oss,place,isolate_outputs {<cell>/<in>/<out> <min loads> <min span um>}: place buffers the
# output of every weak complex gate (3+ inputs, drive _1 / _2) driving >= min loads or a net
# spanning >= min span um with that strong buffer, before repair_timing; "" = off.
# buffer_ports: "inputs outputs" | "inputs" | "outputs" | "none".
# oss,macro,channel_buffer {<cell>/<in>/<out> <channel um>}: init_design buffers
# every macro top / bottom-edge pin facing a row channel (gap <= channel um), the
# buffer FIXED in the channel at the macro end next to the gap; "" = off.
#
# Effort: OpenROAD has no single effort switch — each level is the option set
# the command files apply (place: global_placement / improve_placement; timing:
# repair_timing + repair after global route; route: global / detailed route).
array set pnr {
    oss,effort,place              high
    oss,effort,timing             high
    oss,effort,route              medium
    oss,effort,place,low          {timing_driven 0 routability_driven 1 improve 0}
    oss,effort,place,medium       {timing_driven 1 routability_driven 1 improve 0}
    oss,effort,place,high         {timing_driven 1 routability_driven 1 improve 1}
    oss,effort,timing,low         {repair_tns 0   max_passes 5   skip_last_gasp 1 grt_repair 0}
    oss,effort,timing,medium      {repair_tns 50  max_passes 10  skip_last_gasp 0 grt_repair 1}
    oss,effort,timing,high        {repair_tns 100 max_passes 20  skip_last_gasp 0 grt_repair 1}
    oss,effort,route,low          {congestion_iterations 30  droute_end_iter 20  critical_nets_percentage 0}
    oss,effort,route,medium       {congestion_iterations 50  droute_end_iter 64  critical_nets_percentage 10}
    oss,effort,route,high         {congestion_iterations 100 droute_end_iter 100 critical_nets_percentage 20}
}
# └────────────────────────────────────────────────────────────────────────────┘

array set pnr {
    oss,export,min_area_layers {}
}
# oss,export,klayout_batch: KLayout batch command (run inside the tool
# container — export_data is an oss_tclsh stage) + the script to run.
# oss,export,layout_image,*: routed-layout PNG written next to final.gds
# (reporting only); oss,release,layout_image,*: its release dir / name
# (SmartGrid reads images/routing_layout.png).
set pnr(oss,export,klayout_batch)          {klayout -zz -r}
set pnr(oss,export,layout_image,file)       "layout.png"
set pnr(oss,export,layout_image,size)       1600
set pnr(oss,export,layout_image,background) "#ffffff"
set pnr(oss,release,layout_image,dir)       "images"
set pnr(oss,release,layout_image,file)      "routing_layout.png"

# ┌─ Reports / release ────────────────────────────────────────────────────────┐
# oss,qor_file_suffix: per-stage QoR metrics file reports/<stage><suffix>
# (oss_write_qor). oss,release,report_stages: stage types whose reports/
# land in the release under reports/<node>/ (only stages at or above the
# release's source stage). oss,release,source_stages: stage types an
# export / release pair releases — the nearest non-bypassed one upstream is
# the source; its exit (MILESTONE_STAGE_MAPPING) is the release milestone.
array set pnr {
    oss,qor_file_suffix       "_qor.tcl"
    oss,release,report_stages {init_design place cts cts_opt route pro signoff}
    oss,release,source_stages {place cts cts_opt route pro signoff}
}

# ┌─ SmartGrid ────────────────────────────────────────────────────────────────┐
# Exit milestone a PNR release fills in SmartGrid (MILESTONE_STAGE_MAPPING:
# BTO = after signoff). Published by `cbflow run all` when the run passes
# and the project's SmartGrid daemon is running.
array set pnr {
    smartgrid,milestone "BTO"
}

# ┌─ Exit checklist data (this tool) ─────────────────────────────────────────┐
# Read by `cbflow flow checklist` and at SmartGrid publish: which node holds
# each exit's reports and how to read each check's value from
# reports/checklist_metrics.rpt (written by oss_checklist_metrics). Check
# names, operators and thresholds stay in global/config/exit/.
array set pnr {
    checklist,exit_node,FP_EXIT      init_design1
    checklist,exit_node,PLACE_EXIT   place1
    checklist,exit_node,CTS_EXIT     cts_opt1
    checklist,exit_node,PRO_EXIT     pro1
    checklist,exit_node,BTO          signoff1
    checklist,exit_node,MTO          signoff1
    checklist,report               "work/PNR/${exit_node}/reports/checklist_metrics.rpt"
    checklist,mandatory_files,PRO_EXIT "work/PNR/${exit_node}/outputs/pro.odb work/PNR/${exit_node}/reports/checklist_metrics.rpt"
    checklist,mandatory_files,BTO      "work/PNR/${exit_node}/outputs/final.odb work/PNR/${exit_node}/outputs/final.v work/PNR/${exit_node}/outputs/final.def work/PNR/${exit_node}/outputs/final.lef work/PNR/${exit_node}/outputs/final.sdc work/PNR/${exit_node}/outputs/final.cdl work/PNR/${exit_node}/reports/checklist_metrics.rpt"
    checklist,mandatory_files,MTO      "work/PNR/${exit_node}/outputs/final.odb work/PNR/${exit_node}/outputs/final.v work/PNR/${exit_node}/outputs/final.def work/PNR/${exit_node}/outputs/final.lef work/PNR/${exit_node}/outputs/final.sdc work/PNR/${exit_node}/outputs/final.cdl work/PNR/${exit_node}/reports/checklist_metrics.rpt"
    checklist,grep,fp_qor                        {^Setup WNS\s*:}
    checklist,metric,fp_utilization              {^Utilization\s*:\s*([0-9.]+)}
    checklist,grep,fp_design_summary             {^Design\s*:}
    checklist,metric,fp_timing_estimate          {^Setup WNS\s*:\s*(-?[0-9.]+(?:[eE][-+]?[0-9]+)?)}
    checklist,metric,macro_spacing               {^Macro spacing violations\s*:\s*(\d+)}
    checklist,metric,macro_orientation           {^Macro orientation violations\s*:\s*(\d+)}
    checklist,metric,io_placement_legality       {^IO placement violations\s*:\s*(\d+)}
    checklist,grep,pro_qor                       {^Setup WNS\s*:}
    checklist,metric,pro_setup_timing            {^Setup WNS\s*:\s*(-?[0-9.]+(?:[eE][-+]?[0-9]+)?)}
    checklist,metric,pro_hold_timing             {^Hold WNS\s*:\s*(-?[0-9.]+(?:[eE][-+]?[0-9]+)?)}
    checklist,metric,pro_routing                 {^Routing opens\+shorts\s*:\s*(\d+)}
    checklist,metric,setup_wns                   {^Setup WNS\s*:\s*(-?[0-9.]+(?:[eE][-+]?[0-9]+)?)}
    checklist,metric,setup_tns                   {^Setup TNS\s*:\s*(-?[0-9.]+(?:[eE][-+]?[0-9]+)?)}
    checklist,metric,hold_wns                    {^Hold WNS\s*:\s*(-?[0-9.]+(?:[eE][-+]?[0-9]+)?)}
    checklist,metric,hold_tns                    {^Hold TNS\s*:\s*(-?[0-9.]+(?:[eE][-+]?[0-9]+)?)}
    checklist,metric,illegal_cells               {^Illegal cells\s*:\s*(\d+)}
    checklist,metric,cell_density                {^Utilization\s*:\s*([0-9.]+)}
    checklist,metric,clock_skew                  {^Clock skew ps\s*:\s*(-?[0-9.]+(?:[eE][-+]?[0-9]+)?)}
    checklist,metric,clock_insertion_delay       {^Clock insertion delay ps\s*:\s*(-?[0-9.]+(?:[eE][-+]?[0-9]+)?)}
    checklist,metric,routing_completion          {^Routing completion\s*:\s*([0-9.]+)}
    checklist,metric,opens                       {^Open nets\s*:\s*(\d+)}
    checklist,metric,shorts                      {^Shorts\s*:\s*(\d+)}
    checklist,metric,congestion_h                {^Overflow pct\s*:\s*([0-9.]+)}
    checklist,metric,congestion_v                {^Overflow pct\s*:\s*([0-9.]+)}
    checklist,metric,max_fanout_violations       {^Max fanout violations\s*:\s*(\d+)}
    checklist,metric,max_cap_violations          {^Max cap violations\s*:\s*(\d+)}
    checklist,metric,max_tran_violations         {^Max slew violations\s*:\s*(\d+)}
    checklist,metric,drc_total                   {^DRC violations\s*:\s*(\d+)}
}

# Milestone checks (PNR_00xx of PLACE_EXIT / CTS_EXIT / PRO_EXIT / BTO / MTO).
# Their exit definitions carry no operator / threshold, so each is a grep whose
# pattern is the pass condition (found = PASS): WNS >= 0, violation counts == 0,
# report / deliverable present. Data: checklist_metrics.rpt, or
# milestone_checks.rpt (oss_checkgrp_milestone: VT mix, power, constraint
# issues, reg->reg setup, RUDY congestion, UPF), or the node's deliverables.
array set pnr {
    checklist,grep,place_legality          {^Illegal cells\s*:\s*0\s*$}
    checklist,grep,place_setup_timing      {^Setup WNS\s*:\s*\d}
    checklist,grep,place_qor               {^Setup WNS\s*:}
    checklist,grep,place_hold_timing       {^Hold WNS\s*:\s*\d}
    checklist,grep,place_qor_summary       {^Design area um2\s*:}
    checklist,grep,place_congestion        {^Congestion RUDY overflow gcells\s*:\s*0\s*$}
    checklist,report,place_congestion      "work/PNR/${exit_node}/reports/milestone_checks.rpt"
    checklist,grep,place_power             {^Total power mW\s*:\s*[0-9.]}
    checklist,report,place_power           "work/PNR/${exit_node}/reports/milestone_checks.rpt"
    checklist,grep,place_utilization       {^Utilization\s*:\s*[0-9.]}
    checklist,grep,place_vt_group          {^VT cells total\s*:\s*\d}
    checklist,report,place_vt_group        "work/PNR/${exit_node}/reports/milestone_checks.rpt"
    checklist,grep,place_constraint_check  {^DRV violations total\s*:\s*0\s*$}
    checklist,report,place_constraint_check "work/PNR/${exit_node}/reports/milestone_checks.rpt"

    checklist,grep,cts_clock_qor           {^Clock insertion delay ps\s*:\s*[0-9.]}
    checklist,grep,cts_opt_qor             {^Setup WNS\s*:}
    checklist,grep,cts_setup_timing        {^Setup WNS\s*:\s*\d}
    checklist,grep,cts_hold_timing         {^Hold WNS\s*:\s*\d}
    checklist,grep,cts_legality            {^Illegal cells\s*:\s*0\s*$}
    checklist,grep,cts_clock_timing        {^Clock path setup WNS\s*:\s*\d}
    checklist,report,cts_clock_timing      "work/PNR/${exit_node}/reports/milestone_checks.rpt"
    checklist,grep,cts_power               {^Clock power mW\s*:\s*[0-9.]}
    checklist,report,cts_power             "work/PNR/${exit_node}/reports/milestone_checks.rpt"
    checklist,grep,cts_congestion          {^Congestion RUDY overflow gcells\s*:\s*0\s*$}
    checklist,report,cts_congestion        "work/PNR/${exit_node}/reports/milestone_checks.rpt"
    checklist,grep,cts_vt_group            {^VT cells total\s*:\s*\d}
    checklist,report,cts_vt_group          "work/PNR/${exit_node}/reports/milestone_checks.rpt"
    checklist,grep,cts_constraint_check    {^Timing constraint issues\s*:\s*0\s*$}
    checklist,report,cts_constraint_check  "work/PNR/${exit_node}/reports/milestone_checks.rpt"

    checklist,grep,pro_congestion          {^Total overflow\s*:\s*0\s*$}
    checklist,grep,pro_qor_summary         {^Design area um2\s*:}
    checklist,grep,pro_legality            {^Illegal cells\s*:\s*0\s*$}
    checklist,grep,pro_signoff_drc         {^DRC violations\s*:\s*0\s*$}
    checklist,grep,pro_routes_final        {^DRC violations\s*:\s*0\s*$}
    checklist,grep,pro_power               {^Total power mW\s*:\s*[0-9.]}
    checklist,report,pro_power             "work/PNR/${exit_node}/reports/milestone_checks.rpt"
    checklist,grep,pro_vt_group            {^VT cells total\s*:\s*\d}
    checklist,report,pro_vt_group          "work/PNR/${exit_node}/reports/milestone_checks.rpt"
    checklist,grep,pro_constraint_check    {^DRV violations total\s*:\s*0\s*$}
    checklist,report,pro_constraint_check  "work/PNR/${exit_node}/reports/milestone_checks.rpt"

    checklist,grep,bto_setup_timing        {^Setup WNS\s*:\s*\d}
    checklist,grep,bto_qor                 {^Setup WNS\s*:}
    checklist,grep,bto_routing             {^Routing opens\+shorts\s*:\s*0\s*$}
    checklist,grep,bto_hold_timing         {^Hold WNS\s*:\s*\d}
    checklist,grep,bto_signoff_drc         {^DRC violations\s*:\s*0\s*$}
    checklist,grep,bto_power               {^Total power mW\s*:\s*[0-9.]}
    checklist,grep,bto_legality            {^Illegal cells\s*:\s*0\s*$}
    checklist,grep,bto_qor_summary         {^Design area um2\s*:}
    checklist,grep,bto_utilization         {^Utilization\s*:\s*[0-9.]}
    checklist,grep,bto_vt_group            {^VT cells total\s*:\s*\d}
    checklist,report,bto_vt_group          "work/PNR/${exit_node}/reports/milestone_checks.rpt"
    checklist,grep,bto_constraint_check    {^All constraint violations\s*:\s*0\s*$}
    checklist,report,bto_constraint_check  "work/PNR/${exit_node}/reports/milestone_checks.rpt"

    checklist,grep,mto_gds_complete        {(?s).}
    checklist,report,mto_gds_complete      "work/PNR/export_data1/outputs/final.gds"
    checklist,grep,mto_netlist_complete    {^\s*endmodule}
    checklist,report,mto_netlist_complete  "work/PNR/${exit_node}/outputs/final.v"
    checklist,grep,mto_def_complete        {^END DESIGN}
    checklist,report,mto_def_complete      "work/PNR/${exit_node}/outputs/final.def"
    checklist,grep,mto_lef_complete        {^END LIBRARY}
    checklist,report,mto_lef_complete      "work/PNR/${exit_node}/outputs/final.lef"
    checklist,grep,mto_upf_complete        {^UPF supply nets\s*:\s*[1-9]}
    checklist,report,mto_upf_complete      "work/PNR/${exit_node}/reports/milestone_checks.rpt"
    checklist,grep,mto_pt_netlist          {^\s*endmodule}
    checklist,report,mto_pt_netlist        "work/PNR/${exit_node}/outputs/final.v"
    checklist,grep,mto_fm_netlist          {^\s*endmodule}
    checklist,report,mto_fm_netlist        "work/PNR/${exit_node}/outputs/final.v"
    checklist,grep,mto_dc_netlist          {^\s*endmodule}
    checklist,report,mto_dc_netlist        "work/PNR/${exit_node}/outputs/final.v"
    checklist,grep,mto_lvs_netlist         {^\s*endmodule}
    checklist,report,mto_lvs_netlist       "work/PNR/${exit_node}/outputs/final.lvs.v"
    checklist,grep,mto_vclp_netlist        {^\s*endmodule}
    checklist,report,mto_vclp_netlist      "work/PNR/${exit_node}/outputs/final.lvs.v"
    checklist,grep,mto_floorplan           {^DIEAREA}
    checklist,report,mto_floorplan         "work/PNR/${exit_node}/outputs/final.def"
    checklist,grep,mto_wscript             {^\s*create_clock}
    checklist,report,mto_wscript           "work/PNR/${exit_node}/outputs/final.sdc"
    checklist,grep,mto_wscript_pt          {^\s*create_clock}
    checklist,report,mto_wscript_pt        "work/PNR/${exit_node}/outputs/final.sdc"
}

# ┌─ Runtime (minutes) — large blocks route longer than the FC defaults ───────┐
array set pnr {
    runtime,timeout,place1     240
    runtime,timeout,route1     600
    runtime,timeout,pro1       240
    runtime,timeout,signoff1   240
}

# ┌─ Inputs consumed per stage ─────────────────────────────────────────────────┐
set pnr(required_inputs,init_design1)  "work/PNR/def1/def work/PNR/sdc1/sdc work/PNR/upf1/upf"
set pnr(required_inputs,place1)        "work/PNR/init_design1/outputs/init_design.odb"
set pnr(required_inputs,cts1)          "work/PNR/place1/outputs/place.odb"
set pnr(required_inputs,cts_opt1)      "work/PNR/cts1/outputs/cts.odb"
set pnr(required_inputs,route1)        "work/PNR/cts_opt1/outputs/cts_opt.odb"
set pnr(required_inputs,pro1)          "work/PNR/route1/outputs/route.odb"
set pnr(required_inputs,signoff1)      "work/PNR/pro1/outputs/pro.odb"
# export_data1: no fixed input — its source stage is resolved at run time
# (oss_source_node; signoff unless bypassed / rewired)
set pnr(required_inputs,release_data1) "work/PNR/export_data1/outputs/final.gds"

# ┌─ Mandatory outputs (relative to work/PNR/<node>/outputs/) ────────────┐
set pnr(mandatory_outputs,init_design1)  {init_design.odb}
set pnr(mandatory_outputs,place1)        {place.odb}
set pnr(mandatory_outputs,cts1)          {cts.odb}
set pnr(mandatory_outputs,cts_opt1)      {cts_opt.odb}
set pnr(mandatory_outputs,route1)        {route.odb}
set pnr(mandatory_outputs,pro1)          {pro.odb}
set pnr(mandatory_outputs,signoff1)      {final.odb final.def final.v final.lvs.v final.lef final.sdc}
set pnr(mandatory_outputs,export_data1)  {final.gds}
set pnr(mandatory_outputs,release_data1) {release.manifest}

# ┌─ Path groups (timing by group: report + WNS / TNS per corner) ─────────────┐
# NAME {from to} — from / to: a token or a token list (union): regs (flops /
# latches that are not memories or clock gates), inputs, outputs, mems (memory
# macros), icgs (tech(<track>,icg_cells) + icg_scan_cell), any. Mandatory set
# (user 2026-12-07): every timed path lands in exactly one group; a group with
# nothing in the design is N/A; endpoints no group claims are reported as
# ungrouped. Reports per group (+ the full setup / hold report) and the table
# <prefix>_path_groups.rpt; summaries show every group.
# report_paths: paths per <stage>_<setup|hold>_<group>_<corner>.rpt.
set pnr(oss,path_groups) {
    R2R     {regs   regs}
    I2R     {inputs regs}
    R2O     {regs   outputs}
    I2O     {inputs outputs}
    CG      {any    icgs}
    MEM_IN  {any    mems}
    MEM_OUT {mems   {regs outputs}}
}
set pnr(oss,path_groups,report_paths) 10
