#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBFlow AL Tool Launch Configuration
#
# Tool shells for the AL flows (AL_GEN, AL_LAYOUT, AL_PV, AL_PEX,
# AL_ABSTRACT). Sourced by the AL subnode handlers ($CONFIG_ROOT = AL/config)
# and by the config resolver.
# ═══════════════════════════════════════════════════════════════════════════════

# ┌─ Tool Shell Commands ────────────────────────────────────────────────────┐
# Commercial (Cadence Virtuoso PCell / Layout, Pegasus, Quantus, Abstract
# Generator) — scaffolds
set lsf(tool_shell,pcell)     "virtuoso -nograph -replay"
set lsf(tool_shell,virtuoso)  "virtuoso -nograph -replay"
set lsf(tool_shell,pegasus)   "pegasus"
set lsf(tool_shell,quantus)   "qrc"
set lsf(tool_shell,abstract)  "abstract -nogui -replay"

# Open-source (vendor "opensource"): the command files run as Tcl drivers in
# the CBflow tool container (tool shell oss_tclsh) and exec magic / klayout /
# netgen / python3 (glayout) there — shell, image and tools dir shared with
# PD / RTL (global/config/flow/<ver>/oss_launch_config.tcl).
set _flow_cfg_dir [file dirname [file normalize [info script]]]   ;# <root>/AL/config/flow/<ver>
source [file join [file dirname [file dirname [file dirname [file dirname $_flow_cfg_dir]]]] \
    global config flow [file tail $_flow_cfg_dir] oss_launch_config.tcl]
unset _flow_cfg_dir

# ┌─ Tool Short Names (dashboard DAG node labels) ───────────────────────────┐
set lsf(tool_short,glayout)   "GLY"
set lsf(tool_short,magic)     "MAG"
set lsf(tool_short,pcell)     "PCL"
set lsf(tool_short,virtuoso)  "VLE"
set lsf(tool_short,pegasus)   "PEG"
set lsf(tool_short,quantus)   "QRC"
set lsf(tool_short,abstract)  "ABS"

# ┌─ Wrapper Shell ──────────────────────────────────────────────────────────┐
set lsf(tool_wrapper_shell)     "/bin/csh -f"
