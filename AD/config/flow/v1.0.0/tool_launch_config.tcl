#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBFlow AD Tool Launch Configuration
#
# Tool shells for the AD flows (AD_SPEC, AD_SCHEMATIC, AD_SIM, AD_PEX_SIM,
# AD_MODEL). Sourced by the AD subnode handlers ($CONFIG_ROOT = AD/config)
# and by the config resolver.
# ═══════════════════════════════════════════════════════════════════════════════

# ┌─ Tool Shell Commands ────────────────────────────────────────────────────┐
# Commercial (Cadence Virtuoso schematic / Spectre / AMS Designer)
set lsf(tool_shell,virtuoso)     "virtuoso"
set lsf(tool_shell,spectre)      "spectre"
set lsf(tool_shell,ams)          "xrun"

# Open-source (vendor "opensource"): every AD command file is a Tcl driver run
# by the CBflow tool container's tclsh, which execs the tools (cace / ngspice /
# xschem / iverilog / vvp / openvaf / python3) — shell, image and tools dir
# shared with PD / DFT / RTL (global/config/flow/<ver>/oss_launch_config.tcl;
# iverilog there already). cbflow-oss runs them as tclsh drivers under their own
# tool names (container label cbflow.tool=<tool>).
set _flow_cfg_dir [file dirname [file normalize [info script]]]   ;# <root>/AD/config/flow/<ver>
source [file join [file dirname [file dirname [file dirname [file dirname $_flow_cfg_dir]]]] \
    global config flow [file tail $_flow_cfg_dir] oss_launch_config.tcl]
unset _flow_cfg_dir
foreach _ad_tool {cace xschem ngspice} {
    set lsf(tool_shell,$_ad_tool) "[lindex $lsf(tool_shell,oss_tclsh) 0] $_ad_tool"
    set lsf(tool_flags,$_ad_tool) [list "" ""]
}
unset _ad_tool

# ┌─ Tool Short Names (dashboard DAG node labels) ───────────────────────────┐
set lsf(tool_short,cace)         "CACE"
set lsf(tool_short,xschem)       "XSCH"
set lsf(tool_short,ngspice)      "NGS"
set lsf(tool_short,iverilog)     "IVL"
set lsf(tool_short,virtuoso)     "VIRT"
set lsf(tool_short,spectre)      "SPEC"
set lsf(tool_short,ams)          "AMS"

# ┌─ Wrapper Shell ──────────────────────────────────────────────────────────┐
set lsf(tool_wrapper_shell)     "/bin/csh -f"
