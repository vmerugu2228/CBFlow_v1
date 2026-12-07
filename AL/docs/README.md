# CBflow AL — Analog Layout discipline

`$CBFLOW_AL_DIR` (= `$CBFLOW_ROOT/AL`). Five flows take an analog / custom cell from a
layout (generated or hand-drawn) to a signed-off, parasitic-extracted, abstracted hard
macro the digital flows and the library tags consume.

| Flow | What it does | Open-source tool (default) | Cadence (scaffold) | Release tag |
|---|---|---|---|---|
| AL_GEN (optional) | runs a layout generator script -> `<d>.gds` | `glayout` (glayout / gdsfactory) | `pcell` (PCell / Modgen) | `LAYOUT_GEN` |
| AL_LAYOUT | layout check-in: stream to GDS, top cell, pins vs schematic, size | `magic` | `virtuoso` | `LAYOUT_CHECKIN` |
| AL_PV | DRC (2 engines, waivers) + LVS vs the AD_SCHEMATIC netlist | `magic` (KLayout + Magic + Netgen) | `pegasus` | **LAYOUT_EXIT** |
| AL_PEX | RC extraction -> `netlist/<d>.pex.spice` for AD_PEX_SIM | `magic` | `quantus` | **PEX_EXIT** |
| AL_ABSTRACT | LEF + GDS + CDL + behavioural model -> `library-manager add --category analog` | `magic` | `abstract` | **ABSTRACT_EXIT** |

Exit order per phase: `project(phase_exits,AL)` — LAYOUT_EXIT -> PEX_EXIT -> ABSTRACT_EXIT
(exit configs in `global/config/exit/v1.0.0/`, `milestone_info(discipline) "AL"`).

Hand-offs (`flow_input_handshake` in `PD/config/flow/v1.0.0/release_config.tcl`):

```
AD_SCHEMATIC netlist/<d>.lvs.spice -> AL_LAYOUT / AL_PV / AL_PEX / AL_ABSTRACT  (netlist_lvs)
AL_GEN       gds/<d>.gds           -> AL_LAYOUT (layout)
AL_LAYOUT    gds/<d>.gds           -> AL_PV     (gds)
AL_PV        gds/<d>.gds           -> AL_PEX / AL_ABSTRACT (gds, LAYOUT_EXIT)
AL_PEX       netlist/<d>.pex.spice -> AD_PEX_SIM (pex)
AD_MODEL     model/<d>.v           -> AL_ABSTRACT (model, optional)
```

Layout:

```
AL/
├── bin/cbflow-al                       discipline launcher (no AL-owned subcommands yet)
├── config/flow/v1.0.0/                 flow_config, dir_config, lsf_config, tool_launch_config
│   └── node_configs/<FLOW>_config.tcl  + <FLOW>_<tool>_config.tcl overlays
├── config/project/<p>/v1.0.0/<p>_al_config.tcl   project overlay (ippool)
├── cmds/<FLOW>/<vendor>/<tool>/v1.0.0/ subnode handlers + command files
├── utils/oss/al_tool.py                checks / DRC waivers / LVS reference prep / PEX pins
└── utils/utilities/v1.0.0/oss_al_utils.tcl
```

Open-source details: [opensource-al-guide.md](opensource-al-guide.md).
