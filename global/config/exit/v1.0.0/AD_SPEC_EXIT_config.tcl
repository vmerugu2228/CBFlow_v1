# ═══════════════════════════════════════════════════════════════════════════════
# AD_SPEC_EXIT Milestone Configuration
# Analog Spec Exit — analog spec clean (pins vs supplies, PVT corners, every spec limited + measured); CACE datasheet generated and read by CACE
# Stage: gen_datasheet1 (AD_SPEC flow)
# ═══════════════════════════════════════════════════════════════════════════════

set milestone_info(name)        "AD_SPEC_EXIT"
set milestone_info(discipline)  "AD"
set milestone_info(flow_type)   "AD_SPEC"
set milestone_info(stage)       "gen_datasheet"
set milestone_info(description) "Analog Spec Exit — analog spec clean (pins vs supplies, PVT corners, every spec limited + measured); CACE datasheet generated and read by CACE"
set milestone_info(stage_node)  "gen_datasheet1"
set milestone_info(report_dir)  "reports/ad_spec"
set milestone_info(owner)       "vmerugu"

array set check_packs {}

array set mandatory_checks {
    "ad_spec_errors" {
        "id"                "ADSPEC_0001"
        "script"            "check_metric.tcl"
        "description"       "Analog spec has no schema / consistency errors"
        "criteria"          "ad_spec_errors <= 0"
        "min_phase_index"   "0"
        "metric_name"       "ad_spec_errors"
        "unit"              ""
        "operator"          "<="
        "default_threshold" "0"
    }
    "datasheet_errors" {
        "id"                "ADSPEC_0002"
        "script"            "check_metric.tcl"
        "description"       "CACE datasheet written with no errors (every testbench template present)"
        "criteria"          "datasheet_errors <= 0"
        "min_phase_index"   "0"
        "metric_name"       "datasheet_errors"
        "unit"              ""
        "operator"          "<="
        "default_threshold" "0"
    }
    "cace_datasheet_valid" {
        "id"                "ADSPEC_0003"
        "script"            "check_grep.tcl"
        "description"       "CACE datasheet read back by CACE"
        "criteria"          "Datasheet VALID"
        "min_phase_index"   "0"
        "report_file"       "reports/ad_spec/datasheet.rpt"
        "grep_pattern"      "Datasheet\\s*:\\s*VALID"
        "grep_pass_if"      "found"
    }
}

array set optional_checks {}

set mandatory_files [list "outputs/spec.json" "outputs/datasheet.status"]

array set deliverables {}
