# Floorplan — reference

## FP keys (PD/config/flow/v1.0.0/node_configs/FP_openroad_config.tcl; per run in the uc)
| Key | Meaning |
|---|---|
| `fp(oss,fp,die_area)` `{x0 y0 x1 y1}` | fixed die (µm); core = die − `core_margin`. The die is fixed by default: candidates / probe rounds keep it; resizing only when the user asks (SKILL.md area rule) |
| `fp(oss,fp,core_utilization)` / `aspect_ratio` | sizing when no die is given and the user allowed sizing |
| `fp(oss,fp,core_margin)` | 10 µm (snapped: x 22 sites = 10.12, y 4 rows = 10.88) |
| `fp(oss,fp,macro_channel)` | 60 µm between macros |
| `fp(oss,macro,halo)` | 10 µm keep-out around macros (also tapcell halo) |
| `fp(oss,macro,placement)` | path of a macro placement file (`place_macro -macro_name <inst> -location {x y} -orientation <o> [-exact]` per line; relative = block workarea dir) · `row` · "" = `rtl_macro_placer -min_channel_size <halo>`. Never put coordinates in the variable (user 2026-12-07). The floorplan writes `outputs/macro_placement.tcl` (`-exact`, reproduces the placement) |
| `fp(oss,macro,blockage_sides)` | hard placement blockages from the macro to the core edge on those sides; `edge` = per macro toward each core edge within `macro_channel`, plus every macro-to-macro gap within `macro_channel` as a soft blockage (no logic, buffers allowed); edge strips hard |
| `fp(oss,pins,constraints)` | `{{region pin_glob …} …}` — each group together in its region (`top:100-400`, `left:*`) |
| `fp(oss,pins,region)` | region for pins no group took ("" = all edges) |
| `fp(oss,probe,enable)` / `density` | probe1 step (quick GPL + GRT, nothing saved) / its GPL density (0.6) |
| `project(pdn,enable)` | false = no grid (bring-up) |

## Macro placement guidelines (user, 2026-11-29 — apply to every floorplan)
1. **No logic channels.** Never leave a channel between macros that standard cells can fill;
   every strip between macros is route-only (hard placement blockage) and only as wide as
   the pins that open into it need.
2. **Macros toward the die edge**, with the strip between a macro and the edge blocked for
   cells (`fp(oss,macro,blockage_sides) edge`: per macro toward its nearby core edge, plus
   every gap between facing macros within `fp(oss,fp,macro_channel)`).
3. **Spacing only where pins are.** Facing macro edges with pins get the routing they need
   (count the pins: sky130 met3 H 0.68 / met2 V 0.46 µm tracks); edges without used pins abut
   at the halo.
4. **Pins always face the core.** The edge with most used signal pins points at the logic.
   With sky130 OpenRAM macros the orientation is limited to R0 / MX / MY / R180 (their power
   ring is vertical met4 + horizontal met3: R90 / R270 leave the PDN macro grid empty —
   PDN-0232, opensky_risc probes F / G), so pin edges face up / down: put macros in bands at
   the top / bottom edge; a second row behind the first shares one route-only channel.
   Count which ports a macro really uses (DTCM: port 0 only; ITCM: both — fetch on port 1).
5. IO pins where the logic reaches the edge (left / right of the macro bands), not behind
   macros.
6. **Soft blockage in the channels between macros** (user): global placement keeps logic
   out, repair / timing buffers may use them (long macro-pin nets need buffering there).
   `blockage_sides edge` soft-blocks each macro cluster's whole envelope (gaps **and the
   junctions where gaps meet**) and hard-blocks cluster-to-core-edge strips across the cluster
   width, to the core corner.
7. **Macros aligned in columns, no stagger** (user, 2026-11-30, opensky_risc H6 review): a
   two-deep band is columns of (outer + inner) macros directly above each other, so every
   column gap runs straight from the die edge to the core (routing channels used end to end)
   and nothing is left beside or behind a macro. Staggering a row half a pitch leaves pockets
   of logic area at the band ends next to the die edge (H6: 0.35 mm² top-right / bottom-right,
   0.11 mm² left — standard cells landed there).
8. **Die width = the band**: edge strip + columns + gaps + edge strip. Any extra width becomes
   logic area beside a band at the edge. Extra area goes to the middle logic region (height).

### Sizing a two-deep band (sky130 OpenRAM 1 KB, 74 pins port 0 bottom / 34 port 1 top)
- Orientation: inner port 0 faces the core; outer port 0 and inner port 1 face each other
  across the row channel; outer port 1 faces the die edge (keep an edge strip for it).
- Exits per band = column gaps + 2 edge strips; signals per exit ≈ (outer port 0 + inner port 1)
  × columns / exits (opensky_risc: 108 × 4 / 5 ≈ 100).
- Vertical capacity met2 0.46 + met4 0.92 (PDN takes ~6 %) ≈ 3.2 tracks/µm; aim ≤ 50 % →
  gap ≈ signals / 1.6 µm, halos included (halos are route-only, not extra): 60 µm for 100.
- Row channel: horizontal met1 (rails take ~30 %) + met3 ≈ 3.5 tracks/µm; half a column's
  channel signals cross each gap line → ≈ 30–60 µm.
- Edge strip: the edge column's channel signals + its side pins, and the outer port 1
  escape along the edge: ≈ 30 µm.
- Generator used for opensky_risc: `workarea/opensky_risc_top/fp/3/aligned.py`.

### What the opensky_risc probes showed (2026-11-30, 16 × 1 KB SRAM, 0.57 mm² logic)
| Layout | Die mm² | GRT overflow | usage | WL m |
|---|---|---|---|---|
| H6 staggered two-deep bands (pockets at the band ends) | 6.59 | 18 | 15 % | 4.41 |
| J1 aligned columns, gap / channel 60 | 5.21 | 2,781 | 28 % | 4.80 |
| J2 aligned columns, gap / channel 80 | 5.45 | 2,823 | 25 % | 4.81 |
| K2 DTCM edge bands + 2 interior ITCM rows | 5.09 | 25,913 | 41 % | 6.72 |
| K1 / K1B ITCM edge bands + middle DTCM back-to-back wall | 5.10 | ~55,000 | 46 % | 7.6–7.8 |
- **Macro rows inside the core cut the logic** (K): wirelength +40–75 %, overflow ×10–20. Keep
  macros at the edges (rule 2) even when a port faces away from the logic.
- **Two-deep columns with a shared row channel** (J): the global router (FastRoute) does not
  detour a pin in the middle of a 480 µm macro edge ~240 µm sideways to a column gap; it routes
  the net across the inner macro (capacity 0) — the overflowing nets cluster at mid-edge, and
  wider gaps / channels (J2) do not help. Overflow here is detour length, not capacity.
  Remedy to try: buffers for the channel-side macro pins in the soft-blocked channel near the
  gaps (rule 6: channels are for buffering), which splits each L-shaped route into two nets
  whose boxes cover the path.
- **Hard blockages and well taps**: tapcell runs before the blockages, so rows inside a hard
  strip (an edge strip wider than the halo) carry well taps, and PNR's detailed placement then
  fails `check_placement` (DPL-0004 "Placed in rows", J1 r2g_p1c / p1d: 2,719 / 1,840 taps). The
  FP tapcells step removes the taps under every hard blockage (no cell can go there). Gap
  ends at the edge stay soft for the same reason. Channel buffers keep the PNR
  `detail_padding` between them (DPL-0011 otherwise).
- Count used ports from the netlist, not the spec: `csb1` on a tie-high / `addr1` on a
  tie-low / `dout1` without loads = port 1 unused (opensky_risc DTCM).

### Look at it, don't trust a PASS
A floorplan that passes the rules can still be wrong (H6 passed the old fp_check). Before
proposing one: run fp_check (area checks below), then open it in SmartGrid (Floorplan tab,
**blockages** + IO pins switches) or the probe's placement and look at where cells landed.

## Rules (fp_check.py)
- Macros fully in the core; origin x on the **site grid** (0.46) and y on the **row grid** (2.72) from the core origin.
- **DL2 children** (blocks with children) at y = k × rail pitch (54.4 µm = strap pitch / 2 × rail nets) and **R0** only (`oss_bridge_rails`).
- No overlaps; facing macros ≥ `macro_channel` apart; abut the core edge on the sides away from the logic.
- **Pins face the logic:** the macro side carrying most signal pins (LEF, after orientation) must point into the core with ≥ halo of room, never at the die edge. Orientation R0 / MX / MY / R180 only.
- **Blockages** on the declared sides (rows beside / under a macro would otherwise take std cells the macro's pins cannot reach).
- **Rows beside the macro:** keep a ≥ 2×halo strip next to the macro row so the rows (and global placement's core) span the macro height.
- **IO pins** on the die edge, on their group's side; ≈ 2 met2/met3 tracks per pin (1.36 µm) of edge.
- **Area checks** (raster of free rows = rows minus macros minus placement blockages, endcap
  sites trimmed):
  - `channel`: free rows inside the closing of (macros + outside the core) at `macro_channel` —
    gaps, junctions, macro-to-edge strips with no blockage;
  - `behind`: free rows whose line of sight to the main logic area's centroid crosses a macro
    (pockets beside / behind macros at the edge);
  - `island`: free-row regions not connected to the main logic area.
  H6 (staggered) → 20 channel holes (junctions) + 4 behind pockets; the checks were written
  from that review.

## sky130 hd numbers
site 0.46 × row 2.72 µm, manufacturing grid 0.005 µm. Routing (direction, pitch µm):
met1 H 0.34 · met2 V 0.46 · met3 H 0.68 · met4 V 0.92 · met5 H 3.4.
Straps: met4 V 1.6 µm / 27.14 pitch, met5 H 1.6 / 27.2. met1 rails 0.48 per row.
Signal layers per level (`oss_signal_layers`): leaf → up to met4; middle → up to met4; top → met1..met5.

## Analytic estimate (fp_estimate.py)
- std-cell wirelength ≈ k · cells · √(logic area / cells), k = 1.5 (calibrate);
- macro-pin nets: pins × (halo + band/2) across the band + pins × span/4 along it;
- supply per direction = Σ layers area / pitch × usable (met1 0.5, strap layers 1 − width/pitch, others 0.9).
**Calibration (ai_subsys P1, 841 mac_array pins):** the model's % is not the global
router's average usage (model 48 % H where GRT averaged 2.2 %), but its band sizing at the
50 % target landed at the clean edge: band 155 µm → overflow 0; minimum band 54 µm →
overflow 6834 (local, at the macro-pin edge); hand-made 500 µm → 0. Use the model to size
and rank; the probe decides; probe one candidate below the model's band to find the edge.

## Probe metrics (probe.rpt)
| Metric | Good |
|---|---|
| Total overflow | **0** (any overflow → move macros / pins / channels in the fixed die; grow only if resizing is allowed) |
| Total routing usage | ≤ ~50 % at FP (PNR adds clock, buffers, detours) |
| Per-layer usage | no single layer ≫ the others (≤ ~70 %) |
| Placement overflow | ≤ 0.1 (GPL converged) |
Results so far: gcd P2 (2 SRAMs) usage 4.2 %, overflow 26 at util 10; ai_subsys P1 band
54 µm → 7.6 %, overflow 6834; band 155 µm → 2.2 %, 0 (−7.8 % die vs hand-made); hand-made
band 500 µm → 1.1 %, 0. Low average usage with overflow = a local hotspot (macro pin edge).

## Candidate run template (one FP run, branches per candidate)
```tcl
# uc_FP_<P>_cands.tcl — copy of <workarea>/<block>/uc_FP_openroad_<P>.tcl (keeps its flow(use_xterm)), then:
set flow(run_name)               "<p>_fp_cands"
set fp(oss,macro,blockage_sides) edge              ;# shared keys only — no placement / pins here
set fp(oss,fp,die_area)          {0 0 <x1> <y1>}   ;# the fixed die (default); per candidate only if resizing is allowed
lappend fp(stages)               probe1            ;# probe1 is not a default FP stage
set fp(dependencies,probe1)      {powerplan1}
set fp(oss,probe,enable)         true
```
```tcl
# setup/override_config.tcl (trunk = candidate A) and setup/override_config.<branch>.tcl (one per
# `cbflow run create-branch --branch <branch> --from floorplan1`) — the same keys in every file:
set fp(oss,macro,placement)      fp/<n>/macro_placement_<cand>.tcl   ;# place_macro lines, one per macro
set fp(oss,pins,constraints)     {<from fp_pins.py>}
```
Hard macros with supply straps: macros side by side keep their keep-outs overlapping (gap < 2 × halo)
or far apart — a gap a little wider than 2 × halo leaves short core-strap pieces between the
keep-outs that connect to nothing (PSM-0069, opensky_riscv2 analog stack 2026-12-07). Supply pins
that strap to the die edge (`extra_supply_edge`) must sit on the macro side facing that edge
(orientation), else the strap is blocked by the macro's own geometry. Primary supply pins strap to
the nearest core strap of the other strap layer, so whether one finds a free track depends on the
macro's offset to the core grid (`pdn_strap_v` / `pdn_strap_h` pitch, e.g. 27.14 / 27.2 um on sky130):
when a placement that strapped is moved, keep its offset modulo the strap pitches (shift by whole
pitches) — a moved POR lost its vss1v8 -> VGND strap in opensky_riscv2 round 2 (2026-12-07).
With `blockage_sides edge`, `fp(oss,fp,macro_channel)` is the cluster distance: set it per candidate
above that candidate's widest macro gap / channel (else the macros stop clustering, the gaps get no
soft blockage and fp_check reports logic channels and pockets behind the macros) and below the
distance to any macro that must stay its own cluster (e.g. analog macros in the logic band).
`fp(oss,macro,open_channels) stacked` (user exception 2026-12-07, opensky_riscv2): two-deep macro
columns whose facing pins carry wide buses (TCM read data i_dout1 / d_dout0: 512 nets) congest when the
shared channel is blocked (D blocked 9568 vs open 432 overflow); open that channel for the readout cells,
keep column gaps / edge strips blocked. Only with the user's approval — it is an exception to rule 1.
The chosen candidate's keys go into the block's `uc_FP_openroad_<P>.tcl` for the real
FP run (probe off; or its override file copied into that run's setup/) — that edit, the FP_EXIT release and publishing are the user's call.
