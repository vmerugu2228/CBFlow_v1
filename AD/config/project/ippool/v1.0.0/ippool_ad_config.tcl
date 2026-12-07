#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# ippool — AD overlay (Analog Design: AD_SPEC, AD_SCHEMATIC, AD_SIM, AD_PEX_SIM,
# AD_MODEL). Sourced after the global project config (overlay walk:
# <disc>/config/project/<proj>/<ver>/<proj>_<disc>_config.tcl). The AD exits
# each phase delivers are project(phase_exits,AD) in the global project config.
# ═══════════════════════════════════════════════════════════════════════════════

# Model-vs-SPICE tolerance (%) of AD_MODEL's directed checks: a model check
# that names a spec (e.g. an output frequency) passes when the model's value is
# within this tolerance of the AD_SIM CACE typ result (else of the spec typ).
# Functional models (fixed delays / periods) get a loose project tolerance.
set project(ad,model,tolerance_pct) 50
