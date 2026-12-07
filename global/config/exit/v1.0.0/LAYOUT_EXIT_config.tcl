# ═══════════════════════════════════════════════════════════════════════════════
# LAYOUT_EXIT Milestone Configuration
# Layout Exit — analog layout DRC clean (KLayout manufacturing deck + Magic full, waivers reasoned / owned / unexpired) and LVS clean vs the schematic
# Stage: signoff1 (AL_PV flow)
# ═══════════════════════════════════════════════════════════════════════════════

set milestone_info(name)        "LAYOUT_EXIT"
set milestone_info(discipline)  "AL"
set milestone_info(flow_type)   "AL_PV"
set milestone_info(stage)       "signoff"
set milestone_info(description) "Layout Exit — analog layout DRC clean (KLayout manufacturing deck + Magic full, waivers reasoned / owned / unexpired) and LVS clean vs the schematic"
set milestone_info(stage_node)  "signoff1"
set milestone_info(report_dir)  "reports/al_pv"
set milestone_info(owner)       "vmerugu"

array set check_packs {}

array set mandatory_checks {
    "al_drc_open" {
        "id"                "ALPV_0001"
        "script"            "check_metric.tcl"
        "description"       "No open (unwaived) DRC violations, both engines"
        "criteria"          "al_drc_open <= 0"
        "min_phase_index"   "0"
        "metric_name"       "al_drc_open"
        "unit"              ""
        "operator"          "<="
        "default_threshold" "0"
    }
    "al_lvs_mismatch" {
        "id"                "ALPV_0002"
        "script"            "check_metric.tcl"
        "description"       "LVS: layout matches the schematic netlist uniquely"
        "criteria"          "al_lvs_mismatch <= 0"
        "min_phase_index"   "0"
        "metric_name"       "al_lvs_mismatch"
        "unit"              ""
        "operator"          "<="
        "default_threshold" "0"
    }
}

array set optional_checks {}

set mandatory_files [list \
    "reports/al_pv_signoff.rpt" \
    "outputs/signoff.status" \
]

array set deliverables {}
