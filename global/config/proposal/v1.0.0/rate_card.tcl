# =============================================================================
# Proposal rate card (rfp2proposal skill) — DATA ONLY, owned by finance / chip
# lead; edits through the config-manager skill (ownership gate + change log).
#
# Nothing here is defaulted anywhere: a key a proposal needs and that is not
# set stops the estimate and the agent asks the user (set it here, or give a
# one-off value for that proposal, recorded with who / when).
#
# Keys (proposal() array):
#   root                         proposals area (confidential customer data,
#                                outside git): <root>/<customer>/<rfp_id>/
#   currency                     ISO code, e.g. USD
#   price_mode                   markup | margin   (price = cost * (1 + pct)
#                                | cost / (1 - pct))
#   margin_pct                   percent
#   contingency_pct              percent of the cost build-up
#   rate,<role>,<region>         cost per person-month (currency)
#   license,<tool>,cost_per_seat_year   (currency)
#   license,<tool>,vendor        Synopsys / Cadence / Siemens / ...
#   compute,cost_per_core_hour   (currency)
#   compute,cost_per_gb_hour     (currency)
#
# Roles are the ones the estimate model's role mix names
# (estimate_model.tcl: model,<DISC>,role_mix); tools the ones a proposal's
# tool stack names (lsf(tool_shell,<tool>) names: fc pt innovus tempus …).
# =============================================================================

set proposal(root)            "/Users/vmerugu/proposals"   ;# set by vmerugu 2026-12-07
# set proposal(currency)        ""
# set proposal(price_mode)      ""
# set proposal(margin_pct)      ""
# set proposal(contingency_pct) ""
# set proposal(rate,pd_engineer,india) ""
# set proposal(license,innovus,cost_per_seat_year) ""
# set proposal(license,innovus,vendor) ""
# set proposal(compute,cost_per_core_hour) ""
# set proposal(compute,cost_per_gb_hour) ""
