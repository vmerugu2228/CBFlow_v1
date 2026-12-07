# =============================================================================
# Proposal estimate model (rfp2proposal skill) — DATA ONLY, owned by the chip
# lead; edits through the config-manager skill. Every factor is set by the
# owner (or measured: calibration, see below). Nothing is seeded or defaulted:
# a factor a proposal needs and that is not set stops the estimate and the
# agent asks the user.
#
# Effort (person-weeks) of a discipline
#     = sum over its drivers ( driver count * model,<DISC>,<driver>,pw_per_unit )
#       * model,node,<node>,<DISC>
#   model,<DISC>,drivers               driver names (counts come from the RFP /
#                                      user per proposal), e.g. {kgates_new
#                                      interfaces clock_domains}
#   model,<DISC>,<driver>,pw_per_unit  person-weeks per unit of the driver
#   model,<DISC>,<driver>,unit         unit text shown in the basis (e.g. kgate)
#   model,node,<node>,<DISC>           node multiplier (1.0 = reference)
#   model,weeks_per_month              calendar conversion (e.g. 4.33)
#   model,spread                       uniform   (effort spread over the months
#                                      of the phases the discipline is active in;
#                                      the only rule implemented)
#   model,<DISC>,role_mix              {role fraction role fraction …}, sums to 1
#   model,fte_step                     staffing granularity: each role's FTE per month is a
#                                      multiple of this (e.g. 0.5 — no fraction of a person below it)
#   model,fte_rounding                 up   (round each allocation up to the step; the staffed
#                                      person-months — not the model effort — are priced)
#
# Licences (seats per month of a tool)
#     = ceil( engineers of the discipline using the tool * model,seats_per_engineer,<tool> )
#       + model,regression_seats,<tool>
#
# Compute (per block in scope, per flow)
#     core-hours = kcells * model,compute,<flow>,core_hours_per_kcell * model,compute,<flow>,iterations
#     GB-hours   = kcells * model,compute,<flow>,gb_hours_per_kcell   * model,compute,<flow>,iterations
#   core_hours_per_kcell / gb_hours_per_kcell may come from our run history
#   (rfp.py calibrate) only with >= calibration,min_samples samples of the same
#   node class and tool vendor; otherwise from here, otherwise asked.
#   calibration,min_samples            minimum samples
#   calibration,node_class,<node>      node class (e.g. 130nm-class) for matching
#
# Complexity (per discipline) = sum ( driver count * model,complexity,<DISC>,<driver> )
#   model,complexity,thresholds        {low_max med_max} — score <= low_max low,
#                                      <= med_max medium, else high
# =============================================================================

set proposal(model,fte_step)        "0.5"   ;# owner rule (vmerugu 2026-12-07): resources in multiples of 0.5
set proposal(model,fte_rounding)    "up"
# set proposal(model,weeks_per_month) ""
# set proposal(model,spread)          ""
# set proposal(model,RTL,drivers)     {}
# set proposal(model,RTL,kgates_new,pw_per_unit) ""
# set proposal(model,RTL,kgates_new,unit) ""
# set proposal(model,node,sky130,RTL) ""
# set proposal(model,RTL,role_mix)    {}
# set proposal(model,seats_per_engineer,innovus) ""
# set proposal(model,regression_seats,innovus)   ""
# set proposal(model,compute,PNR,core_hours_per_kcell) ""
# set proposal(model,compute,PNR,gb_hours_per_kcell)   ""
# set proposal(model,compute,PNR,iterations)           ""
# set proposal(calibration,min_samples) ""
# set proposal(model,complexity,RTL,kgates_new) ""
# set proposal(model,complexity,thresholds) {}
