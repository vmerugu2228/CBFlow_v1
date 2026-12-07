# Open-source Analog Design flow (AD)

Analog blocks go spec -> schematic -> pre-layout characterization -> (AL layout,
PV, PEX) -> post-layout characterization, with a behavioural model checked
beside them. Every step is a CBflow run; open-source tools run in the CBflow
tool container (`global/bin/cbflow-oss`; the AD command files are Tcl drivers
run by the container's `tclsh`, which execs `cace`, `xschem`, `ngspice`,
`iverilog` / `vvp`, `openvaf`, `python3`).

## Chain and handoffs

```
AD_SPEC  (spec YAML [+ upstream CACE datasheet / templates])  -> AD_SPEC_EXIT
   spec/<d>.analog.yaml, cace/<d>.yaml (+ cace/templates/, DUT symbol)
AD_SCHEMATIC  (xschem dir + AD_SPEC_EXIT)                     -> SCHEMATIC_SIGNOFF
   netlist/<d>.spice, netlist/<d>.lvs.spice (-> AL_PV), schematic/, spec/, cace/
AD_SIM  (SCHEMATIC_SIGNOFF of AD_SCHEMATIC)                   -> SCHEMATIC_SIGNOFF (sign-off)
   reports/<d>_cace_results.json, <d>_cace.csv, cace_summary.rpt
AD_PEX_SIM  (SCHEMATIC_SIGNOFF + AL_PEX PEX_EXIT netlist/<d>.pex.spice) -> ANALOG_SIGNOFF
AD_MODEL  (model .v + SCHEMATIC_SIGNOFF)                      -> MODEL_EXIT
   model/<d>.v (+ .va / .osdi)  -> RTL / DV / PD, AL_ABSTRACT
```
Exit order per phase: `project(phase_exits,AD)`.

## AD_SPEC — the analog spec (CBflow analog spec v1)

```yaml
block: <design>
pdk: sky130A
pins:      [{name, dir: input|output|inout, type: analog|digital|supply|ground, domain: <supply>, voltage}]
supplies:  [{name, nominal, min, max}]          # every supply / ground pin
corners:   {process: [tt, ss, ff], temperature: [-40, 25, 85], supply: {avdd: [3.0, 3.3, 3.6]},
            monte_carlo: {iterations: 10}}
cace:      {datasheet: <upstream>.yaml, templates: <dir>}   # optional, relative to the spec
specs:     [{name, description, testbench: tb_x.sch | method: magic_area, min, typ, max, unit,
             conditions: {Vavdd: 3.3}, monte_carlo: true}]
model:     {checks: [{name, set: {ena: 0}, after_ns, expect: {dout: 0}},
                     {name, set: {ena: 1}, pin: dout, kind: frequency, toggles_window_ns, toggles_min, spec: freq}]}
```
`spec_check1` (ad_tool.py spec-check): schema, pins vs supplies, PVT corners,
every spec has a limit and a measurement (testbench in the templates, a method,
or a parameter of the upstream datasheet). `gen_datasheet1` writes the CACE
datasheet (cace_format 5.2; one parameter per spec, PVT enumerations, merged
over the upstream datasheet) and reads it back with CACE (`Datasheet : VALID`).
Testbench templates are xschem `.sch` files using `CACE{name}` / `CACE[expr]`
placeholders, `.include CACE{DUT_path}`; the result is written to
`CACE{simpath}/CACE{filename}_CACE{N}.data` (CACE 2.x does not substitute
`.spice` templates). Example: `AD/docs/examples/rc_osc_500k/`.

```tcl
set flow(type) "AD_SPEC"
set ad_spec(input,spec) ".../<d>.analog.yaml"
```

## AD_SCHEMATIC — xschem

`netlist1`, in the schematic directory (`ad_schematic(input,schematic)`, holds
`<d>.sch` / `<d>.sym` / sub-cells; its `xschemrc`, else the PDK's):
```
xschem -n -s -r -x -q --rcfile <rc> --tcl "set top_is_subckt 1" -o <out> -N <d>.spice <d>.sch
xschem -n -s -r -x -q --rcfile <rc> --tcl "set top_is_subckt 1; set lvs_netlist 1" -o <out> -N <d>.lvs.spice <d>.sch
```
`erc1` (sch-check): top `.subckt` ports of both netlists and the symbol pins vs
the spec pins (name, direction from `*.PININFO`), sub-circuits IS MISSING, ports
not connected inside a sub-circuit, single-connection nets (warnings;
`ad_schematic(oss,erc,fail_on_warning)`).
```tcl
set ad_schematic(input,schematic)   ".../xschem"
set ad_schematic(input,release_tag) "AD_SPEC_EXIT"
```

## AD_SIM / AD_PEX_SIM — CACE characterization

`cace_setup1` (cace-prep) builds a CACE project: `cace/` (released datasheet +
templates), `xschem/` (DUT symbol only), `netlist/schematic/<d>.spice` = the
netlist under test (paths.verilog points at it, so CACE simulates it as is, no
re-netlisting). AD_PEX_SIM puts the extracted `.subckt` ports in the schematic
order. Physical-check parameters (magic_area / DRC / LVS) are skipped — AL owns
them. `cace_run1`:
```
cace <d>.yaml -s schematic -j <oss,cace,jobs> --run-path <out>/runs --no-plot --no-progress-bar --nofail
```
`cace_report1` parses `summary.md`: per parameter min / typ / max measured vs
limits -> `cace_summary.rpt` (Passed / Failed / Sim errors / Unmeasured specs),
`cace.csv`, `cace_results.json`; fails on a failing, erroring or unmeasured spec
(`<arr>(oss,signoff,fail_on_spec)`). Knobs: `oss,cace,jobs|parameters|skip`,
`oss,mc,iterations`.
```tcl
set ad_sim(input,release_tag)         "SCHEMATIC_SIGNOFF"
set ad_pex_sim(input,release_tag)     "SCHEMATIC_SIGNOFF"
set ad_pex_sim(input,pex_release_tag) "PEX_EXIT"
```

## AD_MODEL — behavioural model

`model_check1`: model ports vs spec pins and the schematic `.subckt` ports,
`iverilog -g2012 -s <d>` compile, `openvaf` per `ad_model(oss,veriloga)`.
`model_sim1`: directed testbench from `model.checks` (ad_tool.py model-tb),
iverilog / vvp, compared against the AD_SIM CACE results (typ of the named spec)
within `project(ad,model,tolerance_pct)` (AD project overlay).
```tcl
set ad_model(input,model)       ".../<d>.v"
set ad_model(input,release_tag) "SCHEMATIC_SIGNOFF"
```

## Test mode
`flow(test_mode) "true"`: the command files list their flow_proc steps
(nothing executed), the handlers write stub outputs / release stubs.
