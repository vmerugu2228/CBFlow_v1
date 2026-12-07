#!/usr/bin/env tclsh
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                    AL DIRECTORY CONFIGURATION                                ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
#
# Run-directory layout per AL flow, created by `cbflow workspace create`
# (start_run.py reads the dir_config.tcl of the flow's discipline). Every
# AL flow in flow(types) must have an entry — there is no built-in layout.
# Keep one `set directory(<FLOW>) { "<dir>" ... }` block per flow (data only).

set directory(AL_GEN) {
    "logs"
    "setup"
    "work"
    "work/AL_GEN"
}

set directory(AL_LAYOUT) {
    "logs"
    "setup"
    "work"
    "work/AL_LAYOUT"
}

set directory(AL_PV) {
    "logs"
    "setup"
    "work"
    "work/AL_PV"
}

set directory(AL_PEX) {
    "logs"
    "setup"
    "work"
    "work/AL_PEX"
}

set directory(AL_ABSTRACT) {
    "logs"
    "setup"
    "work"
    "work/AL_ABSTRACT"
}
