# ═══════════════════════════════════════════════════════════════════════════════
# MODEL_EXIT Milestone Configuration
# Model Exit — behavioural model ports match the spec / schematic, model compiles, directed checks pass and agree with the CACE results
# Stage: model_sim1 (AD_MODEL flow)
# ═══════════════════════════════════════════════════════════════════════════════

set milestone_info(name)        "MODEL_EXIT"
set milestone_info(discipline)  "AD"
set milestone_info(flow_type)   "AD_MODEL"
set milestone_info(stage)       "model_sim"
set milestone_info(description) "Model Exit — behavioural model ports match the spec / schematic, model compiles, directed checks pass and agree with the CACE results"
set milestone_info(stage_node)  "model_sim1"
set milestone_info(report_dir)  "reports/ad_model"
set milestone_info(owner)       "vmerugu"

array set check_packs {}

array set mandatory_checks {
    "model_port_mismatches" {
        "id"                "MODEL_0001"
        "script"            "check_metric.tcl"
        "description"       "Model ports match the spec pins and the schematic .subckt"
        "criteria"          "model_port_mismatches <= 0"
        "min_phase_index"   "0"
        "metric_name"       "model_port_mismatches"
        "unit"              ""
        "operator"          "<="
        "default_threshold" "0"
    }
    "model_checks_failed" {
        "id"                "MODEL_0002"
        "script"            "check_metric.tcl"
        "description"       "Directed model checks pass (vs the AD_SIM CACE results within tolerance)"
        "criteria"          "model_checks_failed <= 0"
        "min_phase_index"   "0"
        "metric_name"       "model_checks_failed"
        "unit"              ""
        "operator"          "<="
        "default_threshold" "0"
    }
}

array set optional_checks {}

set mandatory_files [list "reports/model_compare.rpt"]

array set deliverables {}
