#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# AL_ABSTRACT — Open-source tool configuration (vendor opensource, tool magic)
# Sourced from AL_ABSTRACT_config.tcl when al_abstract(tool,name) = magic.
# Command files: AL/cmds/AL_ABSTRACT/opensource/magic/v1.0.0/
#
# abstract : Magic reads the GDS, sets each port's direction / use — supplies
#            from al_abstract(oss,power_pins|ground_pins) (globs), directions
#            from the AD_MODEL model's input / output / inout declarations when
#            a model is staged — and writes the LEF abstract with
#            `lef write -hide` (pins + obstruction covering the cell).
# check    : LEF MACRO = the top cell, LEF pins = schematic pins, model module
#            = the top cell with the schematic's pins (when staged); size.
# Release ABSTRACT_EXIT: lef/<d>.lef, gds/<d>.gds, cdl/<d>.cdl (= the LVS
# netlist), model/<d>.v (when AD_MODEL released one), reports/abstract.rpt —
# `library-manager add --category analog --path <release dir>` consumes it.
# No Liberty (timing) view is generated.
# ═══════════════════════════════════════════════════════════════════════════════

array set al_abstract {
    tool,vendor   "opensource"
    tool,name     "magic"
    tool,version  "v1.0.0"
    tool,args     ""
}

array set al_abstract {
    oss,tool,abstract     "oss_tclsh"
    oss,tool,check        "oss_tclsh"
    oss,tool,release_data "oss_tclsh"
}

# oss,top: top cell (default flow(design_name)). oss,power_pins / ground_pins:
# port-name globs marked USE POWER / GROUND (direction INOUT).
# oss,pins,must_match: a LEF / model pin difference from the schematic fails
# check1 (false = reported).
array set al_abstract {
    oss,top               ""
    oss,power_pins        {*vdd* *VDD* *vcc* *VCC* VPWR VPB}
    oss,ground_pins       {*vss* *VSS* *gnd* *GND* VGND VNB}
    oss,pins,must_match   true
}

set al_abstract(mandatory_outputs,abstract1)     {abstract.lef}
set al_abstract(mandatory_outputs,check1)        {abstract_check.status}
set al_abstract(mandatory_outputs,release_data1) {release.manifest}

set al_abstract(smartgrid,milestone)                 "ABSTRACT_EXIT"
set al_abstract(checklist,exit_node,ABSTRACT_EXIT)   check1
set al_abstract(checklist,report)                    {work/AL_ABSTRACT/check1/reports/abstract.rpt}
set al_abstract(checklist,metric,al_abstract_pin_mismatch) {Pin mismatches\s*:\s*(\d+)}
set al_abstract(checklist,metric,al_abstract_model)        {Model present\s*:\s*(\d+)}
set al_abstract(checklist,mandatory_files,ABSTRACT_EXIT) {work/AL_ABSTRACT/check1/reports/abstract.rpt
    work/AL_ABSTRACT/abstract1/outputs/abstract.lef}
