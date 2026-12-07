# ═══════════════════════════════════════════════════════════════════════════════
# PEX_EXIT Milestone Configuration
# PEX Exit — RC-extracted netlist of the signed-off layout, top .subckt with the schematic pins in schematic order (AD_PEX_SIM input)
# Stage: check1 (AL_PEX flow)
# ═══════════════════════════════════════════════════════════════════════════════

set milestone_info(name)        "PEX_EXIT"
set milestone_info(discipline)  "AL"
set milestone_info(flow_type)   "AL_PEX"
set milestone_info(stage)       "check"
set milestone_info(description) "PEX Exit — RC-extracted netlist of the signed-off layout, top .subckt with the schematic pins in schematic order (AD_PEX_SIM input)"
set milestone_info(stage_node)  "check1"
set milestone_info(report_dir)  "reports/al_pex"
set milestone_info(owner)       "vmerugu"

array set check_packs {}

array set mandatory_checks {
    "al_pex_pin_mismatch" {
        "id"                "ALPEX_0001"
        "script"            "check_metric.tcl"
        "description"       "Extracted top-cell pins equal the schematic pins"
        "criteria"          "al_pex_pin_mismatch <= 0"
        "min_phase_index"   "0"
        "metric_name"       "al_pex_pin_mismatch"
        "unit"              ""
        "operator"          "<="
        "default_threshold" "0"
    }
    "al_pex_capacitors" {
        "id"                "ALPEX_0002"
        "script"            "check_metric.tcl"
        "description"       "Parasitic capacitances extracted"
        "criteria"          "al_pex_capacitors >= 1"
        "min_phase_index"   "0"
        "metric_name"       "al_pex_capacitors"
        "unit"              ""
        "operator"          ">="
        "default_threshold" "1"
    }
}

array set optional_checks {}

set mandatory_files [list \
    "reports/pex.rpt" \
    "outputs/pex_check.status" \
]

array set deliverables {}
