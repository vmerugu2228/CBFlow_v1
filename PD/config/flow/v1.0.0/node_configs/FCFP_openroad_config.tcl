#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# FCFP — Open-source tool configuration (OpenROAD)
# Sourced from FCFP_config.tcl when fcfp(tool,name) = openroad.
# Hierarchical (full-chip) floorplan of a hierarchy top whose children are
# hardened blocks in the library tag (sky130 opensky: opensky_chip with
# ctrl_subsys / ai_subsys). Input: the top's SYNTH release (netlist + SDC + UPF)
# — fcfp(input,release_tag). Plan data from the fullchip-explorer skill:
# placement file, pin constraints, timing budgets.
# Command files: PD/cmds/FCFP/opensource/openroad/v1.0.0/
# Tools run inside the CBflow tool container (global/bin/cbflow-oss).
# ═══════════════════════════════════════════════════════════════════════════════

array set fcfp {
    tool,vendor   "opensource"
    tool,name     "openroad"
    tool,version  "v1.0.0"
    tool,args     ""
}
# FCFP_config.tcl lists fc / innovus; this overlay adds itself (FCFP_config.tcl unchanged)
if {[lsearch -exact $fcfp(supported_tools) openroad] < 0} { lappend fcfp(supported_tools) openroad }

# ┌─ Stage list: libraries come from the library tag; no DEF input ────────────┐
array set fcfp {
    stages {netlist1 sdc1 upf1 init_design1 commit_blocks1 init_compile1 create_floorplan1 shaping1 placement1 create_power1 place_pins1 top_compile1 timing_budget1 export_data1 release_data1}
    dependencies,init_design1 {netlist1 sdc1 upf1}

    subnode_input_types,netlist1,netlist "netlist_inputs"
    subnode_input_types,sdc1,sdc         "sdc_inputs"
    subnode_input_types,upf1,upf         "upf_inputs"

    mandatory_user_inputs {
        fcfp(input,netlist)
        fcfp(input,sdc_func_file)
        fcfp(input,upf_file)
    }
    mandatory_input_groups {
        netlist_inputs {fcfp(input,netlist)}
        sdc_inputs {fcfp(input,sdc_release_tag) fcfp(input,sdc_release_dir) fcfp(input,sdc_func_file)}
        upf_inputs {fcfp(input,upf_file)}
    }
}
foreach _s {def1 library1} {
    array unset fcfp "*,$_s"
    array unset fcfp "*,$_s,*"
}
unset _s

# probe1: early congestion + timing estimate of the full-chip floorplan (quick
# global placement + global route + estimated-parasitics timing per path group;
# nothing saved downstream) — off the export chain. Not in the default stage
# list: a candidate run adds it in its user_config
#     lappend fcfp(stages) probe1
#     set fcfp(dependencies,probe1) {place_pins1}
#     set fcfp(oss,probe,enable) true
# (fullchip-explorer does this; candidates = branches of ONE run, each with its probe)
array set fcfp {
    node_types,probe1        "probe"
    stage_types,probe1       "execution"
    node_descriptions,probe1 "Full-chip probe: quick placement + global route + timing estimate (fcfp(oss,probe,enable))"
    runtime,timeout,probe1   120
    subnodes,probe1          {setup run validate finish}
    subnode_dependencies,probe1,setup    {}
    subnode_dependencies,probe1,run      {setup}
    subnode_dependencies,probe1,validate {run}
    subnode_dependencies,probe1,finish   {validate}
}
foreach _sub {setup run validate finish} { set fcfp(subnode_work_dirs,probe1,$_sub) "work/probe1/$_sub" }
unset _sub

# ┌─ Tool binary per stage (lsf(tool_shell,<tool>) → cbflow-oss) ──────────────┐
array set fcfp {
    oss,tool,init_design      "openroad"
    oss,tool,commit_blocks    "openroad"
    oss,tool,init_compile     "openroad"
    oss,tool,create_floorplan "openroad"
    oss,tool,shaping          "openroad"
    oss,tool,placement        "openroad"
    oss,tool,create_power     "openroad"
    oss,tool,place_pins       "openroad"
    oss,tool,top_compile      "openroad"
    oss,tool,timing_budget    "openroad"
    oss,tool,export_data      "openroad"
    oss,tool,release_data     "oss_tclsh"
    oss,tool,probe            "openroad"
    oss,threads               6
}

# ┌─ commit_blocks: partition of the flattened top vs the declared hierarchy ──┐
# The top netlist is flattened with every child's netlist view from the library
# tag (physical-only cells dropped), partitioned by TritonPart into one part per
# declared child (balance oss,partition,balance %, seed oss,partition,seed), and
# both partitions (TritonPart / declared = the hierarchy's module boundaries) are
# measured the same way: cut nets, std / macro area per part, required core at
# the child's target utilization oss,partition,target_util (per child master,
# {<master> <util %> ...}) vs the child's LEF area. Reports partition.rpt /
# partition.json; fullchip-explorer's partition tool decides.
# oss,partition,commit: the partition downstream stages use — "declared" (the
# hardened children of project(design_hierarchy)); "tritonpart" needs the blocks
# re-hardened along the new cut (a design_hierarchy change: the user's) and is
# refused here.
array set fcfp {
    oss,partition,balance      10
    oss,partition,seed         1
    oss,partition,target_util  {}
    oss,partition,commit       "declared"
}

# ┌─ Floorplan (OpenROAD) ─────────────────────────────────────────────────────┐
# oss,fp,die_area {x0 y0 x1 y1} (um): the top's FIXED die — required (no
# utilization sizing for a full-chip top). oss,macro,placement: the
# fullchip-explorer place_macro file (-exact), relative to the block workarea.
# oss,pins,constraints / region: top IO groups (fullchip-explorer pins_top_<c>).
# oss,pins,child_plan {<inst> <pins_<child>_<c>.tcl> ...}: the child pin plan
# place_pins checks the children's LEF pins against (re-pin list; {} = no check).
array set fcfp {
    oss,fp,die_area          ""
    oss,fp,core_margin       10
    oss,fp,macro_channel     60
    oss,macro,halo           10
    oss,macro,blockage_sides {}
    oss,macro,placement      ""
    oss,pins,region          ""
    oss,pins,hor_layer       "met3"
    oss,pins,ver_layer       "met2"
    oss,pins,constraints     {}
    oss,pins,child_plan      {}
    oss,fail_on_violations   false
}

# ┌─ Placement / top compile / probe ──────────────────────────────────────────┐
array set fcfp {
    oss,place,density             0.6
    oss,max_utilization           70
    oss,route,signal_layers       "tech"
    oss,route,clock_layers        "tech"
    oss,route,layer_adjustments   {met1 0.25 met2 0.15 met3 0.15 met4 0.10 met5 0.10}
    oss,repair,slew_margin        10
    oss,repair,cap_margin         10
    oss,repair,max_wire_length    0
    oss,repair,setup_margin       0.0
    oss,repair,max_buffer_percent 20
    oss,probe,enable              false
    oss,probe,density             0.6
}
set fcfp(oss,path_groups) {
    R2R     {regs   regs}
    I2R     {inputs regs}
    R2O     {regs   outputs}
    I2O     {inputs outputs}
    CG      {any    icgs}
    MEM_IN  {any    mems}
    MEM_OUT {mems   {regs outputs}}
}
set fcfp(oss,path_groups,report_paths) 10

# ┌─ Timing budget ────────────────────────────────────────────────────────────┐
# oss,budget,file: fullchip-explorer budgets_<c>.tcl (fce_budget.py) — per child
# port setup budgets; timing_budget writes <master>.budget.sdc per child from it
# and checks it against the placed top's own timing (budget_check.rpt).
array set fcfp {
    oss,budget,file ""
}

# ┌─ Release ──────────────────────────────────────────────────────────────────┐
array set fcfp {
    oss,release,report_stages {init_design commit_blocks init_compile create_floorplan shaping placement create_power place_pins top_compile timing_budget export_data}
    smartgrid,milestone "FP_EXIT"
}

# ┌─ Exit checklist data (this tool) ─────────────────────────────────────────┐
array set fcfp {
    checklist,exit_node,FP_EXIT      export_data1
    checklist,report               "work/FCFP/${exit_node}/reports/checklist_metrics.rpt"
    checklist,mandatory_files,FP_EXIT "work/FCFP/${exit_node}/outputs/final.def work/FCFP/${exit_node}/reports/checklist_metrics.rpt"
    checklist,grep,fp_qor                        {^Setup WNS\s*:}
    checklist,metric,fp_utilization              {^Utilization\s*:\s*([0-9.]+)}
    checklist,grep,fp_design_summary             {^Design\s*:}
    checklist,metric,fp_timing_estimate          {^Setup WNS\s*:\s*(-?[0-9.]+(?:[eE][-+]?[0-9]+)?)}
    checklist,metric,macro_spacing               {^Macro spacing violations\s*:\s*(\d+)}
    checklist,metric,macro_orientation           {^Macro orientation violations\s*:\s*(\d+)}
    checklist,metric,io_placement_legality       {^IO placement violations\s*:\s*(\d+)}
    checklist,report,fp_clock_definitions        "work/FCFP/${exit_node}/reports/report_clocks.rpt"
    checklist,grep,fp_clock_definitions          {^Clocks defined\s*:\s*[1-9]}
    checklist,report,fp_constraint_check         "work/FCFP/${exit_node}/reports/check_timing.rpt"
    checklist,grep,fp_constraint_check           {^Constraint check issues\s*:\s*0\s*$}
    checklist,report,fp_floorplan_rules          "work/FCFP/${exit_node}/reports/check_floorplan_rules.rpt"
    checklist,grep,fp_floorplan_rules            {^Floorplan rule violations\s*:\s*0\s*$}
}

# ┌─ Inputs consumed per stage ─────────────────────────────────────────────────┐
set fcfp(required_inputs,init_design1)      "work/FCFP/netlist1/netlist work/FCFP/sdc1/sdc work/FCFP/upf1/upf"
set fcfp(required_inputs,commit_blocks1)    "work/FCFP/init_design1/outputs/init_design.odb"
set fcfp(required_inputs,init_compile1)     "work/FCFP/commit_blocks1/outputs/commit_blocks.odb"
set fcfp(required_inputs,create_floorplan1) "work/FCFP/init_compile1/outputs/init_compile.odb"
set fcfp(required_inputs,shaping1)          "work/FCFP/create_floorplan1/outputs/create_floorplan.odb"
set fcfp(required_inputs,placement1)        "work/FCFP/shaping1/outputs/shaping.odb"
set fcfp(required_inputs,create_power1)     "work/FCFP/placement1/outputs/placement.odb"
set fcfp(required_inputs,place_pins1)       "work/FCFP/create_power1/outputs/create_power.odb"
set fcfp(required_inputs,top_compile1)      "work/FCFP/place_pins1/outputs/place_pins.odb"
set fcfp(required_inputs,timing_budget1)    "work/FCFP/top_compile1/outputs/top_compile.odb"
set fcfp(required_inputs,export_data1)      "work/FCFP/timing_budget1/outputs/timing_budget.odb"
set fcfp(required_inputs,release_data1)     "work/FCFP/export_data1/outputs/final.def"

# ┌─ Mandatory outputs (relative to work/FCFP/<node>/outputs/) ────────────────┐
set fcfp(mandatory_outputs,init_design1)      {init_design.odb}
set fcfp(mandatory_outputs,commit_blocks1)    {commit_blocks.odb partition.json}
set fcfp(mandatory_outputs,init_compile1)     {init_compile.odb}
set fcfp(mandatory_outputs,create_floorplan1) {create_floorplan.odb create_floorplan.def}
set fcfp(mandatory_outputs,shaping1)          {shaping.odb macro_placement.tcl}
set fcfp(mandatory_outputs,placement1)        {placement.odb}
set fcfp(mandatory_outputs,create_power1)     {create_power.odb create_power.def}
set fcfp(mandatory_outputs,place_pins1)       {place_pins.odb place_pins.def}
set fcfp(mandatory_outputs,top_compile1)      {top_compile.odb}
set fcfp(mandatory_outputs,timing_budget1)    {timing_budget.odb budgets.manifest}
set fcfp(mandatory_outputs,export_data1)      {final.def final.odb final.v final.sdc}
set fcfp(mandatory_outputs,probe1)            {probe.rpt}
set fcfp(mandatory_outputs,release_data1)     {release.manifest}

# ┌─ Export for PV at floorplan ────────────────────────────────────────────────┐
set fcfp(oss,export,klayout_batch)   {klayout -zz -r}
set fcfp(oss,export,min_area_layers) {}
