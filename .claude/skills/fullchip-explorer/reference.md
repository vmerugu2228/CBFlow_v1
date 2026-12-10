# Full-chip explorer — reference

## Config keys read (never written; missing = reported with the file to set it in)
| Key | Use |
|---|---|
| `project(design_hierarchy)` | the top (no parent) and its children; DL2 = a child with children |
| top uc `fp(oss,fp,die_area)` | the **fixed** die of the top — required; never picked |
| top uc `fp(oss,fp,core_utilization)` | top glue logic area = top std area / util (must fit the free region) |
| child uc `fp(oss,fp,core_utilization)` | target utilization of a child (required when it has no LEF) |
| child uc `fp(oss,fp,die_area)` | a child's fixed die when it has no LEF yet |
| `fp(oss,fp,core_margin)`, `fp(oss,macro,halo)`, `fp(oss,fp,macro_channel)`, `fp(oss,pins,hor_layer|ver_layer)` | uc, else `FP_openroad_config.tcl` |
| library tag `tech(block,<b>,lef|lib,<set>|sdc)` | child size / pins, timing model per lib set, SDC budget |
| `tech(<trk>,site_width|cell_height)`, tracks file, tech LEF | site / row grid, routing layer directions + pitches |
| `tech(<stack>,pdn_strap_h)` × `project(power,rail_nets)` | rail pitch (DL2 children: y = k × pitch, R0) |
| `mmmc_scenario_sets(setup)` → `analysis_views(<v>)` | setup views: `lib_set_ref`, `rc_corner` |
| `tech(<trk>,lib,<set>,timing)` | stdcell library per view (repeater tables) |
| `tech(<trk>,buffer_cell)` | repeater `cell/in/out` |
| `tech(<stack>,layer_rc,<rc>)` | wire C (pF/µm) and R (kΩ/µm) per layer and RC corner |
| `tech(<stack>,wire_rc_signal_layer)` | the layer of the estimate (the flow's own pre-route estimate layer); `layer` overrides |
| `mmmc_config(timing_derate_late)`, `mmmc_config(max_transition)` | late derate on cell + wire delays; slew limit per stage |
| top SDC (SYNTH release `sdc/<top>.sdc`) | period, uncertainty, input / output delays, false paths |
| top STA release `reports/sta/<view>/setup.rpt`, `timing_setup_*.rpt` | path slacks for criticality |

## Formulas
- **Child size.** Hardened: LEF `SIZE` (fixed). Otherwise core = `std_area / (util/100) + Σ (w + 2·halo)(h + 2·halo)`
  over its hard macros; die = core at aspect H/W (`--aspects`) + 2 × core margin, snapped to site / row.
  Achieved utilization of a LEF child = `std / (LEF core − macros with halo)`; above target = FAIL (resize is the user's).
- **Bus weight.** `w = bits × (1 + W × crit)`, `crit = clamp(1 − slack / period, 0, 1)` from the worst STA path of the
  node pair (direct buses, else both buses of each 2-hop chain through a pass-through block); W = `timing_weight` (4).
- **Weighted wirelength.** `Σ w × route length`; route length = Manhattan gap between the facing sides when nothing is
  in the way, else the grid route (BFS around blocks, `grid` cells on the longer die side); IO = block side to die edge.
- **Channel need.** bits running along a gap / (tracks per µm in that direction × `channel_usage`); tracks per µm =
  Σ 1/pitch of the routing layers of that direction. Gap = max(halo, need); overflow cells = load > capacity.
- **Repeated route.** n equally spaced repeaters; stage delay = lib table(driver, input slew, wire C + next C_in) +
  Elmore `R(C/2 + C_next)`; far-end slew = √(s_drv² + (k·R(C/2 + C_next))²), k = ln((1−lo)/(1−hi)) from the lib's
  slew thresholds; × late derate; every slew ≤ max_transition. n searched around L / l_opt (l_opt = least delay per µm).
- **Budget (mini STA over buses).** Launch: source child's clk→out arc at its load (timing model), or the top's input
  delay, or (SDC-only child) T − output_delay. Capture: T − uncertainty − setup of the sink pin, or T − uncertainty −
  output delay (top output), or (SDC-only child) its input delay. Pass-through ports chain through the block's
  combinational arcs. Clocks ideal. slack = required − arrival; `l_max` = longest route meeting it.
- **Fix of a FAIL.** `l_max` ≥ the shortest possible route (facing pins) → move closer / re-pin; else pipeline
  (≥ ⌈delay / (T − uncertainty)⌉ register stages) or move the endpoint logic.
- **Feedthrough choice** (per connection whose L-route crosses a block): feedthrough if no channel route, or the
  channel fails timing and the feedthrough meets it, or detour / direct > `ft_ratio` (0.5) and the feedthrough meets
  timing; else channel. Ports `<port>_ft_in/_ft_out`; repeaters inside = the route model on the inside length.

- **Child budget** (fce_budget): child-driven bus wire w = the candidate route driven by the repeater (ideal start);
  child->child: source output delay = T - (arr - w + share x S), sink input delay = arr + share x S (so they meet on w);
  IO->child: input delay = arr; child->IO: output delay = T - (req - w); a port with several buses takes the largest.
  Clock = the single create_clock of the child's SDC (none / several = error). Setup only.
- **Partition decision** (fce_partition, from FCFP commit_blocks): cut = signal nets spanning > 1 part; required core =
  std / util + macros with the top's halo; keep declared unless TritonPart cuts >= cut_gain fewer nets and fits.

## Knobs (method parameters, not design values — the defaults are the skill's, confirm with the user)
`timing_weight` 4 · `source_share` 0.5 · `cut_gain` 0.2 · `channel_usage` 0.5 (floorplan reference: aim ≤ 50 % of tracks) · `ft_ratio` 0.5 ·
`grid` 120 · `aspects` 0.5,1,2 (children sized from utilization only) · `n` 4.

## Rules checked (fce_plan) — the macro rules of the floorplan skill applied to children in the top
- inside the core; ≥ halo apart (keep-outs may touch: "abut where no pins"); DL2: R0, y on the rail pitch; x on the site grid.
- at the core edge (edge strip = halo + snap); a pocket between a block and the core edge (logic beside a band) = WARN.
- gaps between facing blocks > macro_channel = logic channel WARN (the candidate's `fp(oss,fp,macro_channel)` is set
  above its widest gap so `blockage_sides edge` soft-blocks it).
- the top's glue fits the largest free rectangle; each LEF child within its target utilization.
- Rank: rules PASS > timing fails > channel overflow > detours > rule WARNs > weighted wirelength.

## Outputs (work dir `<workarea>/<top>/fce/<n>/`)
`fce_inputs.json`, `inputs.json` (floorplan-skill inputs of the top: compare / fp_check), `connectivity.json`,
`plan.json`, `macro_placement_<c>.tcl` (`place_macro -macro_name <inst> -location {x y} -orientation R0 -exact`),
`pins_<child>_<c>.tcl` / `pins_top_<c>.tcl` (the `fp(oss,pins,constraints)` values, child-local coordinates),
`feedthroughs_<c>.json`, `timing_<c>.json`, `budgets_<c>.tcl`, `partition.json` / `partition.md`, `apply_<c>/` (override files + `handoff.json`), probe run scripts / logs.
Pin globs: a bus = `<port>?[0-9]*` (matches `<port>[n]` in `lsearch -glob`); if that would also match another port,
one `<port>?<n>?` per bit.

## Limits (say them when they matter)
- Geometry is rectangles on a coarse grid; channels only between blocks; IO pins anywhere on the die edge.
- The probe run sees the children's present LEF pins; the re-pin takes effect after each child's FP rerun.
- Path criticality is per node pair (flat STA paths have no hierarchical pins); 2-hop attribution is approximate.
- Block timing models give clk→out / setup at the block boundary; clock skew between blocks is not modelled.
- Feedthrough / partition changes are proposals: block ports, RTL and `project(design_hierarchy)` are the user's.
