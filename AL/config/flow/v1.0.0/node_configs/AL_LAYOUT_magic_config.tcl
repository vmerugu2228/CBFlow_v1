#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# AL_LAYOUT — Open-source tool configuration (vendor opensource, tool magic)
# Sourced from AL_LAYOUT_config.tcl when al_layout(tool,name) = magic.
# Command files: AL/cmds/AL_LAYOUT/opensource/magic/v1.0.0/
#
# stream : Magic loads the layout (.mag search path or `gds read`; an .oas is
#          converted to GDS with KLayout first), lists the top cell's ports
#          and bounding box, writes outputs/<d>.gds (`gds write`) and the Magic
#          view outputs/mag/ (the .mag files, or `writeall` of a GDS input).
# check  : the GDS holds the top cell; its ports equal the .subckt pins of the
#          schematic LVS netlist (al_layout(oss,pins,must_match)); size / area.
# Release tag LAYOUT_CHECKIN (not an exit — AL_PV signs the layout off as
# LAYOUT_EXIT): gds/<d>.gds, mag/, reports/layout_check.rpt.
# ═══════════════════════════════════════════════════════════════════════════════

array set al_layout {
    tool,vendor   "opensource"
    tool,name     "magic"
    tool,version  "v1.0.0"
    tool,args     ""
}

array set al_layout {
    oss,tool,stream       "oss_tclsh"
    oss,tool,check        "oss_tclsh"
    oss,tool,release_data "oss_tclsh"
}

# oss,top: top cell (default flow(design_name)). oss,pins,must_match: a pin
# difference between layout and schematic fails check1 (false = reported).
# oss,pins,ignore: pin names (globs) left out of the comparison (e.g. a
# layout-only substrate tap label).
array set al_layout {
    oss,top               ""
    oss,pins,must_match   true
    oss,pins,ignore       {}
}

set al_layout(mandatory_outputs,stream1)       {ports.txt bbox.txt}
set al_layout(mandatory_outputs,check1)        {layout_check.status}
set al_layout(mandatory_outputs,release_data1) {release.manifest}

set al_layout(smartgrid,milestone) "LAYOUT_CHECKIN"
