# Open-source Analog Layout flows (sky130A)

All tools run in the CBflow tool container (`global/bin/cbflow-oss`); every command file
is a Tcl driver (tool shell `oss_tclsh`) that writes the Magic / KLayout / Netgen commands
inline in its `flow_proc`s and runs them with `oss_exec_tool` (`tech(magic,rcfile)`,
`tech(netgen,setup)`, `tech(klayout,drc)`). Checks, DRC waivers and the LVS reference
handling live in `AL/utils/oss/al_tool.py`, which imports the IP pool's hard-IP
qualification code (`RTL/utils/oss/ip_pool_hard.py`) — an AL_PV run and a pool
qualification of the same layout give the same answer.

Every flow runs in test mode (`flow(test_mode) "true"`: steps listed, stub outputs) and in
production with `handler_validate` (`<arr>(mandatory_outputs,<node>)`, "All flow
procedures completed", tool exit status).

## AL_GEN — layout generation (optional)

```
generator1 ─ generate1 ─ check1 ─ release_data1
```

* `al_gen(input,generator)`: a Python script, called as
  `python3 <script> --design <d> --out <dir> --pdk <PDK> [al_gen(oss,args)]`
  with `PYTHONPATH=$CBFLOW_OSS_PYTHON_ANALOG` (glayout + gdsfactory 7, installed by
  `global/utils/oss/install_analog_tools.sh`; `cbflow-oss check` shows `glayout OK`).
  It must write `<dir>/<d>.gds` (top cell `al_gen(oss,top)` or `<d>`), optionally `<d>.spice`.
* `al_gen(oss,requires)` (default `glayout gdsfactory`) are import-checked first — a missing
  install fails `generate1` with the install command.
* `check1`: top cell in the GDS, ports + bounding box (Magic) -> `reports/layout_check.rpt`.
* Release `LAYOUT_GEN`: `gds/<d>.gds`, `netlist/<d>.gen.spice`, `data/<script>`.

Minimal generator:

```python
import argparse
ap = argparse.ArgumentParser(); ap.add_argument('--design'); ap.add_argument('--out'); ap.add_argument('--pdk')
a = ap.parse_args()
from glayout.pdk.sky130_mapped import sky130_mapped_pdk as pdk
from glayout.primitives.fet import nmos
c = nmos(pdk, width=2, fingers=2); c.name = a.design
c.write_gds(f'{a.out}/{a.design}.gds')
```

## AL_LAYOUT — layout check-in

```
layout1 ──────┬─ stream1 ─ check1 ─ release_data1
netlist_lvs1 ─┘──────────────┘
```

* `al_layout(input,layout)`: a Magic `.mag` directory (top `<top>.mag`), a `.mag` file, a
  `.gds` / `.gds.gz`, or an `.oas` (KLayout converts it). Generated layout:
  `al_layout(input,layout_release_tag) "LAYOUT_GEN"`.
* `al_layout(input,netlist_lvs)` / `..._release_tag "SCHEMATIC_SIGNOFF"`: the schematic's LVS netlist.
* `stream1`: Magic loads it, writes `outputs/<d>.gds` (`gds write`), `outputs/mag/`,
  `ports.txt`, `bbox.txt` (FIXED_BBOX when present).
* `check1`: top cell present; layout ports = `.subckt` pins (`al_layout(oss,pins,must_match)`,
  `oss,pins,ignore` globs); width / height / area -> `reports/layout_check.rpt`.
* Release `LAYOUT_CHECKIN`: `gds/<d>.gds`, `mag/*.mag`, `reports/`.
* Editing is interactive: `cbflow-oss gui magic <d>.mag`.

## AL_PV — DRC + LVS (LAYOUT_EXIT)

```
gds1 ─┬─ drc1 (KLayout sky130A_mr.drc) ──┬─ waiver_apply1 ─┐
      ├─ drc_full1 (Magic drc(full)) ────┘                 ├─ signoff1 ─ release_data1
netlist_lvs1 ─┴─ lvs1 (Magic extract + Netgen) ────────────┘
```

* `drc1`: `al_pv(oss,drc,klayout_options)` (default = the PV flow / pool set: feol beol
  offgrid on, floating_met / seal off, sram_exclude on), per-rule counts from the lyrdb.
* `drc_full1`: Magic `drc style al_pv(oss,drc,style)` (drc(full)), `drc listall why` per rule.
* `lvs1`: Magic `extract all` + `ext2spice lvs`; Netgen with circuit 2 = the sky130_fd_sc_*
  SPICE libraries of std cells the netlist uses without defining, then the LVS netlist with
  PDK diodes written as `D` elements normalised to subcircuit calls (`al_tool.py lvs-prep`);
  `al_pv(oss,lvs,extra_netlists)` for sub-block netlists.
* `waiver_apply1`: `al_pv(oss,waivers)` YAML —
  ```yaml
  waivers:
    - rule: "m1.2*"          # glob on the rule name
      engine: klayout        # optional: klayout | magic
      reason: "..."          # mandatory
      owner: jdoe            # mandatory
      expires: 2027-06-30    # mandatory; expired waivers do not apply
  ```
* `signoff1`: PASS = open DRC <= `al_pv(signoff,max_drc)` (0) and Netgen
  "Circuits match uniquely" (`al_pv(signoff,lvs_pass)`) -> `reports/al_pv_signoff.rpt`.
* Release `LAYOUT_EXIT`: `gds/<d>.gds` (checked), `reports/drc.rpt` (sign-off: DRC per rule
  + LVS), `reports/lvs.rpt` (Netgen), waivers / violations / per-engine counts.

## AL_PEX — parasitic extraction (PEX_EXIT)

```
gds1 ─────────┬─ extract1 ─ check1 ─ release_data1
netlist_lvs1 ─┘──────────────┘
```

* Inputs: `al_pex(input,gds_release_tag) "LAYOUT_EXIT"`, `..netlist_lvs_release_tag "SCHEMATIC_SIGNOFF"`.
* `extract1`: flatten (`al_pex(oss,pex,flatten)`), `extract all`, then for mode `rc`
  `ext2sim` + `extresist all` (`oss,pex,extresist_tolerance`), `ext2spice cthresh 0 rthresh 0`,
  extresist on, top as `.subckt`. `al_pex(oss,pex,mode) c` = capacitance only.
* `check1`: the top `.subckt` pins must equal the schematic's; rewritten in the schematic's
  order (AD_PEX_SIM instantiates positionally) -> `outputs/<d>.pex.spice`, `reports/pex.rpt`.
* Release `PEX_EXIT`: `netlist/<d>.pex.spice` (AD_PEX_SIM reads exactly this path).

## AL_ABSTRACT — macro views (ABSTRACT_EXIT)

```
gds1 / netlist_lvs1 / model1 ─ abstract1 ─ check1 ─ release_data1
```

* `model1` is optional (`al_abstract(input,model_release_tag) "MODEL_EXIT"`).
* `abstract1`: port direction / use — supplies from `al_abstract(oss,power_pins|ground_pins)`
  globs, directions from the model's `input / output / inout` — then Magic
  `lef write -hide` -> `outputs/abstract.lef`.
* `check1`: LEF MACRO = top cell, LEF pins and model ports = schematic pins.
* Release `ABSTRACT_EXIT`: `lef/<d>.lef`, `gds/<d>.gds`, `cdl/<d>.cdl` (= LVS netlist),
  `model/<d>.v`, `reports/abstract.rpt` — consumed with
  `cbflow flow library-manager add --tech <t> --tag <BASE> --category analog --path <release dir>`.
  No Liberty view is generated.

## Example user config (AL_PV)

```tcl
set project(name)                    "ippool"
set flow(type)                       "AL_PV"
set flow(design_name)                "rc_osc_500k"
set flow(test_mode)                  "false"
set al_pv(oss,top)                   "sky130_ef_ip__rc_osc_500k"
set al_pv(input,gds_release_tag)         "LAYOUT_CHECKIN"
set al_pv(input,netlist_lvs_release_tag) "SCHEMATIC_SIGNOFF"
set al_pv(oss,waivers)               ""
```

Release file names use the design (`<d>.gds`); the layout top cell and the netlist
`.subckt` use `al_<flow>(oss,top)` (default the design).
