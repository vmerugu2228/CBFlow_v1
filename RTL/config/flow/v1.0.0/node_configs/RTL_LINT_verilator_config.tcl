#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# RTL_LINT — Open-source tool configuration (vendor opensource, tool verilator)
# Sourced from RTL_LINT_config.tcl when rtl_lint(tool,name) = verilator.
# Command files: RTL/cmds/RTL_LINT/opensource/verilator/v1.0.0/
#
# Lint of the RTL release (the RTL_SPEC filelist, handshake RTL_LINT,rtl):
#   compile  slang elaboration (IEEE 1800 front end — errors / warnings)
#   lint     Verilator --lint-only -Wall (SARIF) + Verible style lint
#   waivers  rtl_lint(oss,waivers) (YAML: rule / file / line / message,
#            reason, owner, expires) -> violations_final.csv
#   report   sign-off: 0 open errors (+ 0 open warnings with
#            rtl_lint(oss,signoff,fail_on_warning))
# Findings in generated RTL (rtl_lint(oss,generated_globs) — the PeakRDL
# register block) are reported with status excluded, not signed off on.
# Released as LINT_SIGNOFF: rtl/ (sources + <d>.f — the SystemVerilog SYNTH
# reads through the slang front end, handshake SYNTH,rtl) + reports.
# ═══════════════════════════════════════════════════════════════════════════════

array set rtl_lint {
    tool,vendor   "opensource"
    tool,name     "verilator"
    tool,version  "v1.0.0"
    tool,args     ""

    stages {rtl1 init1 compile1 lint1 waiver_apply1 report1 release_data1}
    dependencies,init1          {rtl1}
    dependencies,waiver_apply1  {lint1}

    mandatory_user_inputs { rtl_lint(input,rtl) }
}
array unset rtl_lint *,ruledeck1
array unset rtl_lint *,waivers1

array set rtl_lint {
    oss,tool,init          "rtlcheck"
    oss,tool,compile       "rtlcheck"
    oss,tool,lint          "verilator"
    oss,tool,waiver_apply  "rtlcheck"
    oss,tool,report        "rtlcheck"
    oss,tool,release_data  "oss_tclsh"
}

# ┌─ Rules / policy ───────────────────────────────────────────────────────────┐
# oss,top: RTL top ("" = flow(design_name)); oss,verilator,flags: extra
# Verilator lint options; oss,verible,rules: Verible --rules (e.g.
# "-line-length,+..." ; "" = defaults); oss,verible,severity: warning | info;
# oss,generated_globs: generated RTL (findings excluded from sign-off);
# oss,waivers: waiver YAML ("" = none); oss,signoff,fail_on_warning.
array set rtl_lint {
    oss,top                       ""
    oss,verilator,flags           {-Wall}
    oss,verible,rules             ""
    oss,verible,severity          warning
    oss,generated_globs           {*_regs.sv *_regs_pkg.sv}
    oss,waivers                   ""
    oss,signoff,fail_on_warning   true
}

# ┌─ Optional checks: self-checking testbench sim (tbsim1), formal (formal1) ──┐
# Off the release chain and not in the default stage list — opt-in per run
# (like FP probe1). A run adds them in its user_config:
#     lappend rtl_lint(stages) tbsim1 formal1          ;# either or both
#     set rtl_lint(oss,tbsim,tb)   {<tb.sv> …}          ;# or a cocotb dir (Makefile)
#     set rtl_lint(oss,formal,sby) <top>.sby
#     set rtl_lint(oss,formal,files) {<top>_ftop.sv <top>_sva.sv}
# A FAIL fails the node; the LINT_SIGNOFF release waits on them only when the
# run says so:  set rtl_lint(dependencies,release_data1) {report1 tbsim1 formal1}
#
# tbsim1: the RTL release (rtl_sources: incl. hard-macro behavioural models) +
#   the tag's memory models (tech(verilog,memory)) + oss,tbsim,tb, compiled with
#   verilator --binary --timing --assert (top oss,tbsim,top, "" = first module
#   of the first tb file), then run. cocotb dir: make -C <dir> SIM=verilator
#   VERILOG_SOURCES=<rtl + models> TOPLEVEL=<rtl top> SIM_BUILD=<node>/sim
#   (+ oss,tbsim,make_args). PASS = exit 0, a line matching oss,tbsim,pass_regex
#   and none matching oss,tbsim,fail_regex (convention: `PASS` / `TEST PASSED`;
#   `FAIL <test> <cycle> <signal> exp=<v> got=<v>`). -> reports/tbsim.rpt
#   (Status), reports/tbsim.log, outputs/tbsim.status.
# formal1: SymbiYosys on oss,formal,sby. @FILES@ (basenames) / @FILELIST@ (paths)
#   in the .sby are replaced by the RTL (init sources.f) + oss,formal,files; the
#   blackbox stubs of memories / hard macros (init stubs.v) are read with
#   read_verilog -formal (free outputs) and read_slang gets --extern-modules.
#   PASS = "DONE (PASS". -> reports/formal.rpt (Status, counterexample trace),
#   reports/formal.log, outputs/formal.status; sby work dir <node>/formal/.
array set rtl_lint {
    dependencies,tbsim1      {init1}
    dependencies,formal1     {init1}
    stage_types,tbsim1       "execution"
    stage_types,formal1      "execution"
    node_types,tbsim1        "tbsim"
    node_types,formal1       "formal"
    node_descriptions,tbsim1  "Self-checking testbench simulation (Verilator / cocotb, rtl_lint(oss,tbsim,tb))"
    node_descriptions,formal1 "SymbiYosys formal on the RTL (rtl_lint(oss,formal,sby))"
    runtime,timeout,tbsim1   60
    runtime,timeout,formal1  120

    oss,tool,tbsim           "verilator"
    oss,tool,formal          "rtlcheck"

    oss,tbsim,tb             ""
    oss,tbsim,top            ""
    oss,tbsim,files          ""
    oss,tbsim,flags          {-Wno-fatal -Wno-lint -Wno-style}
    oss,tbsim,plusargs       ""
    oss,tbsim,make_args      ""
    oss,tbsim,pass_regex     {^\s*(\[\S+\]\s*)?(PASS\M|TEST PASSED)|TESTS=\d+ PASS=\d+ FAIL=0}
    oss,tbsim,fail_regex     {^\s*(\[\S+\]\s*)?(FAIL\M|TEST FAILED|%Error|ERROR\M)|Assertion failed|Assertion error|FAIL=[1-9]|Traceback}
    oss,formal,sby           ""
    oss,formal,files         ""
}
foreach _n {tbsim1 formal1} {
    set rtl_lint(subnodes,$_n) {setup run validate finish}
    set rtl_lint(subnode_dependencies,$_n,setup)    {}
    set rtl_lint(subnode_dependencies,$_n,run)      {setup}
    set rtl_lint(subnode_dependencies,$_n,validate) {run}
    set rtl_lint(subnode_dependencies,$_n,finish)   {validate}
    foreach _sub {setup run validate finish} { set rtl_lint(subnode_work_dirs,$_n,$_sub) "work/$_n/$_sub" }
}
unset -nocomplain _n _sub
set rtl_lint(mandatory_outputs,tbsim1)       {tbsim.status}
set rtl_lint(mandatory_outputs,formal1)      {formal.status}

set rtl_lint(required_inputs,init1)          "work/RTL_LINT/rtl1/rtl"
set rtl_lint(mandatory_outputs,init1)        {sources.f stubs.v}
set rtl_lint(mandatory_outputs,compile1)     {compile.status}
set rtl_lint(mandatory_outputs,lint1)        {violations.csv}
set rtl_lint(mandatory_outputs,waiver_apply1) {violations_final.csv}
set rtl_lint(mandatory_outputs,report1)      {signoff.status}
set rtl_lint(mandatory_outputs,release_data1) {release.manifest}

set rtl_lint(smartgrid,milestone) "LINT_SIGNOFF"
set rtl_lint(checklist,exit_node,LINT_SIGNOFF) report1
set rtl_lint(checklist,report)                       {work/RTL_LINT/report1/reports/lint_signoff.rpt}
set rtl_lint(checklist,metric,lint_open_errors)      {Open errors\s*:\s*(\d+)}
set rtl_lint(checklist,metric,lint_open_warnings)    {Open warnings\s*:\s*(\d+)}
set rtl_lint(checklist,metric,lint_expired_waivers)  {Expired\s*:\s*(\d+)}
set rtl_lint(checklist,report,lint_expired_waivers)  {work/RTL_LINT/waiver_apply1/reports/waivers.rpt}
set rtl_lint(checklist,mandatory_files,LINT_SIGNOFF) {work/RTL_LINT/report1/reports/lint_signoff.rpt
    work/RTL_LINT/waiver_apply1/outputs/violations_final.csv}
