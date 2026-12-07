# ═══════════════════════════════════════════════════════════════════════════════
# ABSTRACT_EXIT Milestone Configuration
# Abstract Exit — analog macro views released: LEF abstract (pins = schematic), GDS, CDL, behavioural model when available
# Stage: check1 (AL_ABSTRACT flow)
# ═══════════════════════════════════════════════════════════════════════════════

set milestone_info(name)        "ABSTRACT_EXIT"
set milestone_info(discipline)  "AL"
set milestone_info(flow_type)   "AL_ABSTRACT"
set milestone_info(stage)       "check"
set milestone_info(description) "Abstract Exit — analog macro views released: LEF abstract (pins = schematic), GDS, CDL, behavioural model when available"
set milestone_info(stage_node)  "check1"
set milestone_info(report_dir)  "reports/al_abstract"
set milestone_info(owner)       "vmerugu"

array set check_packs {}

array set mandatory_checks {
    "al_abstract_pin_mismatch" {
        "id"                "ALABS_0001"
        "script"            "check_metric.tcl"
        "description"       "LEF / model pins equal the schematic pins"
        "criteria"          "al_abstract_pin_mismatch <= 0"
        "min_phase_index"   "0"
        "metric_name"       "al_abstract_pin_mismatch"
        "unit"              ""
        "operator"          "<="
        "default_threshold" "0"
    }
}

array set optional_checks {}

set mandatory_files [list \
    "reports/abstract.rpt" \
    "outputs/abstract_check.status" \
]

array set deliverables {}
