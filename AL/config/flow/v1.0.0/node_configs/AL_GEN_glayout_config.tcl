#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# AL_GEN — Open-source tool configuration (vendor opensource, tool glayout)
# Sourced from AL_GEN_config.tcl when al_gen(tool,name) = glayout.
# Command files: AL/cmds/AL_GEN/opensource/glayout/v1.0.0/
#
# generate : the generator script (input generator) runs in the CBflow tool
#            container: python3 <script> --design <d> --out <outputs> --pdk
#            <PDK> [al_gen(oss,args)], PYTHONPATH = CBFLOW_OSS_PYTHON_ANALOG
#            (glayout + gdsfactory 7, global/utils/oss/install_analog_tools.sh).
#            The modules al_gen(oss,requires) are import-checked first — a
#            missing glayout install fails the stage with the install command.
#            Writes outputs/<d>.gds (+ outputs/<d>.spice when emitted).
# check    : the GDS holds the top cell; ports and bounding box (Magic).
# Release tag LAYOUT_GEN (not an exit): gds/<d>.gds (+ netlist/<d>.gen.spice).
# ═══════════════════════════════════════════════════════════════════════════════

array set al_gen {
    tool,vendor   "opensource"
    tool,name     "glayout"
    tool,version  "v1.0.0"
    tool,args     ""
}

array set al_gen {
    oss,tool,generate     "oss_tclsh"
    oss,tool,check        "oss_tclsh"
    oss,tool,release_data "oss_tclsh"
}

# oss,requires: Python modules the generator needs (import-checked).
# oss,args: extra generator arguments. oss,top: top cell (default the design).
array set al_gen {
    oss,requires   {glayout gdsfactory}
    oss,args       {}
    oss,top        ""
}

set al_gen(mandatory_outputs,generate1)     {generate.status}
set al_gen(mandatory_outputs,check1)        {bbox.txt layout_check.status}
set al_gen(mandatory_outputs,release_data1) {release.manifest}

set al_gen(smartgrid,milestone) "LAYOUT_GEN"
