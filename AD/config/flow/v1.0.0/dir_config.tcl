#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                    AD DIRECTORY CONFIGURATION                                ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
#
# Run-directory layout per AD flow, created by `cbflow workspace create`
# (start_run.py reads the dir_config.tcl of the flow's discipline). Every
# AD flow in flow(types) must have an entry — there is no built-in layout.
# Keep one `set directory(<FLOW>) { "<dir>" ... }` block per flow (data only).

set directory(AD_SPEC) {
    "logs"
    "setup"
    "work"
    "work/AD_SPEC"
}

set directory(AD_SCHEMATIC) {
    "logs"
    "setup"
    "work"
    "work/AD_SCHEMATIC"
}

set directory(AD_SIM) {
    "logs"
    "setup"
    "work"
    "work/AD_SIM"
}

set directory(AD_PEX_SIM) {
    "logs"
    "setup"
    "work"
    "work/AD_PEX_SIM"
}

set directory(AD_MODEL) {
    "logs"
    "setup"
    "work"
    "work/AD_MODEL"
}
