# ═══════════════════════════════════════════════════════════════════════════════
# ANALOG_SIGNOFF Milestone Configuration
# Analog Sign-off — CACE characterization of the extracted (R-C) netlist: every spec measured and within its limits over the PVT corners / Monte Carlo
# Stage: cace_report1 (AD_PEX_SIM flow)
# ═══════════════════════════════════════════════════════════════════════════════

set milestone_info(name)        "ANALOG_SIGNOFF"
set milestone_info(discipline)  "AD"
set milestone_info(flow_type)   "AD_PEX_SIM"
set milestone_info(stage)       "cace_report"
set milestone_info(description) "Analog Sign-off — CACE characterization of the extracted (R-C) netlist: every spec measured and within its limits over the PVT corners / Monte Carlo"
set milestone_info(stage_node)  "cace_report1"
set milestone_info(report_dir)  "reports/ad_pex_sim"
set milestone_info(owner)       "vmerugu"

array set check_packs {}

array set mandatory_checks {
    "cace_failed" {
        "id"                "ANASO_0001"
        "script"            "check_metric.tcl"
        "description"       "No post-layout spec result outside its limits (CACE)"
        "criteria"          "cace_failed <= 0"
        "min_phase_index"   "0"
        "metric_name"       "cace_failed"
        "unit"              ""
        "operator"          "<="
        "default_threshold" "0"
    }
    "cace_sim_errors" {
        "id"                "ANASO_0002"
        "script"            "check_metric.tcl"
        "description"       "No post-layout simulation errors (CACE)"
        "criteria"          "cace_sim_errors <= 0"
        "min_phase_index"   "0"
        "metric_name"       "cace_sim_errors"
        "unit"              ""
        "operator"          "<="
        "default_threshold" "0"
    }
    "cace_unmeasured" {
        "id"                "ANASO_0003"
        "script"            "check_metric.tcl"
        "description"       "Every spec of the analog spec has a post-layout CACE result"
        "criteria"          "cace_unmeasured <= 0"
        "min_phase_index"   "0"
        "metric_name"       "cace_unmeasured"
        "unit"              ""
        "operator"          "<="
        "default_threshold" "0"
    }
}

array set optional_checks {}

set mandatory_files [list "reports/cace_summary.rpt" "outputs/cace.csv"]

array set deliverables {}
