#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow RTL_CDC — waiver_apply (opensource / container tclsh)
# Waivers (<arr>(oss,waivers): rule / file / line / message, reason, owner,
# expires) applied to the findings -> violations_final.csv, waivers.rpt
# (expired / malformed / unused waivers listed).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "RTL_CDC"
set STAGE_NAME "waiver_apply"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_flow_utils.tcl"

set design_name [oss_get flow design_name]
source "$::env(CBFLOW_RTL_DIR)/utils/utilities/$::env(UTILITIES_VERSION)/oss_rtl_utils.tcl"

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

flow_proc waive {
    set _v "[cbflow_node_dir [oss_chain_node cdc_report]]/outputs/violations.csv"
    # structural completeness (cdc_complete node, when the chain has one): its uncovered
    # crossings (CDC-STRUCT rows) join the opencdc findings before the waivers
    if {![catch {oss_chain_node cdc_complete} _cc]} {
        if {[cbflow_node_bypassed $_cc]} {
            handle_warning "$_cc bypassed — CDC completeness not checked (no CDC-STRUCT rows)"
        } else {
            set _merged [oss_stage_out violations_merged.csv]
            set _out [open $_merged w]
            foreach _f [list $_v "[cbflow_node_dir $_cc]/outputs/completeness_violations.csv"] _skip {0 1} {
                set _fh [open $_f]; set _lines [split [string trimright [read $_fh] \n] \n]; close $_fh
                foreach _l [lrange $_lines $_skip end] { puts $_out $_l }
            }
            close $_out
            set _v $_merged
        }
    }
    rtl_waive $_v
}

oss_exec_all
exit
