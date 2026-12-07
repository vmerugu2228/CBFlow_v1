# AD — Analog Design discipline

`$CBFLOW_AD_DIR` (= `$CBFLOW_ROOT/AD`). Five flows, one array each:

| Flow | Array | Open-source tool | Cadence (scaffold) | Exit |
|---|---|---|---|---|
| AD_SPEC | `ad_spec()` | `cace` (spec check + CACE datasheet) | — | AD_SPEC_EXIT |
| AD_SCHEMATIC | `ad_schematic()` | `xschem` (sim + LVS netlists, ERC) | `virtuoso` | releases SCHEMATIC_SIGNOFF |
| AD_SIM | `ad_sim()` | `ngspice` (CACE characterization) | `spectre` | SCHEMATIC_SIGNOFF (sign-off) |
| AD_PEX_SIM | `ad_pex_sim()` | `ngspice` (CACE on AL_PEX netlist) | `spectre` | ANALOG_SIGNOFF |
| AD_MODEL | `ad_model()` | `iverilog` (+ openvaf) | `ams` | MODEL_EXIT |

Layout:
```
AD/bin/cbflow-ad                         discipline launcher (no owned subcommands yet; falls through to bin/cbflow)
AD/config/flow/v1.0.0/                   flow_config, dir_config, lsf_config, tool_launch_config, node_configs/
AD/config/project/<p>/v1.0.0/<p>_ad_config.tcl   project overlay (project(ad,*))
AD/cmds/<FLOW>/<vendor>/<tool>/v1.0.0/   subnode handlers + command files
AD/utils/oss/ad_tool.py                  helper (spec-check, datasheet, sch-check, cace-prep, cace-report, model-*)
AD/utils/utilities/v1.0.0/oss_ad_utils.tcl   Tcl lookups for the command files
AD/docs/opensource-ad-guide.md           user guide; examples/rc_osc_500k = example spec + CACE testbench
```
Exit configs: `global/config/exit/v1.0.0/{AD_SPEC_EXIT,SCHEMATIC_SIGNOFF,ANALOG_SIGNOFF,MODEL_EXIT}_config.tcl`
(`milestone_info(discipline) "AD"`). See `opensource-ad-guide.md`.
