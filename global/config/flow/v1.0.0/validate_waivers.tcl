#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# Node validation waivers (handler_validate, production runs)
# A tool-log line that matches flow(validate,error_patterns) fails the node unless
# a waiver below matches it: then the validator reports it as WAIVED (with the
# waiver's reason) and the node passes. Every waived line still appears in
# <node>_validate.json and on the console — nothing is silently ignored.
#
# Entry fields (one Tcl dict per waiver):
#   code     tool message code, exact (e.g. PSM-0069)        — code or pattern
#   pattern  regexp on the log line                          — code or pattern
#   flows    glob(s) on the flow type (PNR, STA, *)
#   stages   glob(s) on the stage or node name (init_design, place*, *)
#   reason   why the line is not a real failure there
#   owner    who added it
#   added    date (YYYY-MM-DD)
# Keep waivers as narrow as the reason: the same code in another stage may be a
# real failure.
# ═══════════════════════════════════════════════════════════════════════════════

set flow(validate,waivers) {
    {code PSM-0069 flows PNR stages init_design owner vmerugu added 2026-11-30
     reason "init_design's report step checks power connectivity after buffer_ports has dropped the IO port buffers next to the pins unlegalized; with side IO they overlap the opposite rail (PSM-0043) until place legalizes them. The grid itself checks clean in power_check before buffer_ports. Later stages keep PSM-0069 strict."}
}
