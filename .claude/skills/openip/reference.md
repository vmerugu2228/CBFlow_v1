# openIP — reference

## ip.yaml (one family at one version; schema `ip_pool/schema/ip.schema.json`)
| Field | Meaning |
|---|---|
| family, version, category | pool id; version = upstream tag, or `0.0.0-<date>-g<sha12>` for a commit |
| upstream {url, ref, commit, fetched} | pinned 40-hex commit |
| license {spdx, files, detected_by, per_file} | detected (license-text, spdx-header); per_file = files whose header differs from the repo licence |
| filelist {incdirs, defines, files} | ordered, relative to the version dir (`rtl/...`) |
| depends [{family, version}] | version constraint e.g. `">=0.2.11 <0.3"` |
| provides [{name, top, summary, keywords, protocols, qual}] | the instantiable functions (catalog rows) |
| modules, packages | every unit the filelist defines (collision checks) |
| silicon {tier, evidence [{chip, process, year, url, note}]} | proven / gray / fpga / none |
| status | candidate / qualified / deprecated / rejected |
| qualification {date, method, functions {<name>: {top, block, params, lint, synth {area_um2, cells, fmax_mhz, fmax_scenario, setup_wns_ns}, test, cbflow_runs {<FLOW>: {run_dir, result}}, recorded}}} | written by `record` from the ippool CBflow runs |

## Recipe (`ip_pool/recipes/<family>.yaml`; schema `recipe.schema.json`)
`family, category, vendor, upstream, ref (tag | sha | latest-tag | head), tag_pattern, subdir,
license_expect, summary, language, vendor_files {include, exclude} (globs, ** allowed),
filelist {from: bender|explicit|glob, files, incdirs, defines, bender_targets, exclude},
depends, provides, silicon, maturity, generated {tool, version, config}, notes`.
Bender targets evaluated: `rtl`, `asic`, `synthesis` (+ `bender_targets`). CBflow-authored
files (smoke TBs, qual wrappers) live in `ip_pool/recipes/<family>/`.

`provides[].qual`: `top` (default the function top; a wrapper module when the IP has typedef /
struct ports), `params` (-G overrides), `wrapper` (file in recipes/<family>/), `clock` (port for
OpenSTA Fmax), `test {kind: smoke|upstream, cmd, pass}` — cmd placeholders `{filelist}` (the
closure, with +incdir / +define), `{recipes}`, `{work}`, `{ip}`; `pass` = regex on the output.

## Qualification gates (CBflow runs in the `ippool` project — `ip_pool.py qualify` / `record`)
Code: `RTL/utils/oss/ip_pool_qual.py`. Per function: block `ipq_<family>_<function>` (a DL2
child of `ippool_top` in `project(design_hierarchy)`; a new block needs that config edit, which
`qualify` prints before stopping), run name `q_<version>`, state
`<workarea>/<block>/logs/ipq_<run>.json`, launch logs `logs/ipq_<FLOW>_<run>.log`.
Inputs (generated, `inputs/ippool/<block>/P0/`): `rtl/<block>.sv` (flat ports of `qual.top`,
parsed from the RTL header — macros / `ifdef / package constants resolved; struct or interface
ports need a `qual.wrapper`), `spec/<block>.spec.yaml` (`ips:` the function at the exact version,
`allow_candidate` for a candidate), `<block>.f` (resolve closure + qual wrapper + block wrapper),
`<block>.func.sdc` (`--period-ns`, default 10, on every clock port; IO delay `qual.io_delay_pct`;
async clock groups; reset false paths), `<block>.upf`; an existing `rtl/<block>_rtl_waivers.yaml`
is used by RTL_LINT.
1. **lint**: RTL_SPEC (rtlcheck; spec / IP integrity / RTL ports vs spec) -> RTL_LINT (verilator:
   slang compile + Verilator `-Wall` + Verible; pool-IP findings reported as excluded) — pass =
   sign-off PASS and no error-severity finding inside the IP (`ip_errors`).
2. **synth**: SYNTH (yosys, flatten, the project's synthesis scenario and dont-use list), area /
   cells from `synthesis_stat.rpt`; STA (opensta) on the SYNTH release netlist
   (`sta(oss,allow_no_spef) true`, extraction1 bypassed, `sta(oss,sta,ideal_buffering)` when the
   flow has it): Fmax = 1000 / (period - worst setup WNS) over the STA scenarios (scenario recorded;
   `qual.io_delay_pct` scales the port paths as before). No clock port: no Fmax.
3. **test**: the recipe's smoke testbench on a CBflow sim node (`TEST_GATES`); none yet ->
   `pending` (does not promote or demote the status).
Every function of a family must pass all three for `qualified`. A qualified version's `ip.yaml`
is re-recorded only with `--force` (user approval).

## Hard (analog / mixed-signal) IP — `kind: hard`, category `analog` (`ip_pool_hard.py`)
Recipe: `tech: sky130A`, `views: {gds, lef, mag, spice, cdl, verilog, lib, xschem, doc: [globs]}`
(no `vendor_files`), optional `cbflow_views: {verilog: [model.v]}` (CBflow-authored files in
`recipes/<family>/`, e.g. a behavioural model upstream lacks), `provides[].top` = the GDS cell /
`.subckt` / model module, `supplies: [{pin, volts}]`, `specs: {...}`; `qual: {skip_drc|skip_lvs:
"<reason>", drc_waive: [rule substrings], test: {cmd, pass}}` (`{pdk}` `{ip}` `{work}` `{recipes}`).
Import vendors only the views to `views/<kind>/` (GDS .gz unpacked; up to `max_file_bytes_hard`).
Gates per cell (block `ipq_<family>_<function>`, one AL_PV run with `al_pv(input,gds|netlist_lvs)`
from the views and `al_pv(oss,top)` = the cell):
1. **views** (files, no tool): GDS holds the cell, SPICE / CDL has `.subckt <cell>`, a Verilog
   model defines it; LEF size recorded when upstream has one.
2. **drc**: AL_PV KLayout `sky130A_mr.drc` **and** Magic `drc(full)`: 0 open (`qual.drc_waive`
   -> the run's waiver YAML; `qual.skip_drc` bypasses drc1 / drc_full1).
3. **lvs**: AL_PV Magic extraction vs the SPICE netlist (Netgen): "Circuits match uniquely"
   (`qual.lvs_refs` / extra SPICE files -> `al_pv(oss,lvs,extra_netlists)`; `qual.skip_lvs`
   bypasses lvs1).
4. **model**: pending node (AD_MODEL needs an AD_SCHEMATIC release); recorded `pending`.
5. **liberty** (MANDATORY, user 2026-12-08; files, no tool): a timing library holding the cell
   for **every corner** of `policy.yaml hard_ip_liberty.reference_lib` (sky130_fd_sc_hd: 16
   corners, ss / tt / ff × voltages × temperatures; noise variants skipped).
   - Provider ships the full set in `views/lib` -> `source: provider`, used as is.
   - Otherwise (none, or only some corners) the pool **generates the full set** into
     `<version>/generated/lib/<cell>__<corner>.lib` (PDK naming, e.g.
     `sky130_ef_ip__rc_osc_16M__ss_n40C_1v60.lib`; library-manager maps it to `ss_1p60v_m40c`):
     the reference library's header for that corner (units, operating conditions) + the cell
     (area from the LEF, `dont_touch` / `dont_use` / `is_macro_cell`), signal pins / buses with
     direction (Verilog model; `real` ports = analog signal pins), input capacitance and output
     max capacitance / max transition from `hard_ip_liberty.generated` (recipe override
     `provides[].qual.liberty: {pin_cap_pf: {pin: pF}, max_capacitance_pf, max_transition_ns}`).
     Supply pins (LEF `USE POWER/GROUND`, ports inside `` `ifdef USE_POWER_PINS``, inouts matching
     `supply_pin_regex`) stay in the LEF only. `source: generated`, `kind: abstract (no timing arcs)`.
   - Fails when the model has no pin directions, there is no LEF macro (area / supplies), or the
     LEF has signal pins the model does not declare (model / LEF mismatch — fix the recipe's
     `cbflow_views` model, never the vendored views).
   - Abstract models carry no arcs: the design's SDC times the IP boundary — `create_clock` on
     clock outputs (oscillator / DLL), IO-style delays or false paths on its data / control pins.
   `python3 $P liberty <family>[@ver] | --all [--dry-run] [--force]` checks / generates and records
   `qualification.functions.<f>.liberty`; `record` runs the same gate. A failing gate demotes a
   qualified version to `candidate`; writing a qualified version's `ip.yaml` needs `--force`
   (user approval). `generated/` is outside the seal (`SHA256SUMS` covers the vendored views only).
Library: `library-manager add --tag <T> --category analog --path ip_pool/analog/<f>/<v>/views`, plus
`generated/lib` (and `generated/lef` when generated) — a tag's analog category is complete only
with a lib per MMMC corner (`tech(required_views,analog)` includes `lib`; `library-manager check`).

## Interface / feature -> IP (first choice first; tiers as of 2026-12)
| Need | Pool function (family) |
|---|---|
| sync FIFO / async (CDC) FIFO / arbiter | fifo_v3, cdc_fifo_gray, rr_arb_tree (common_cells, proven) |
| AXI4 crossbar / CDC / AXI-Lite→APB | axi_xbar, axi_cdc, axi_lite_to_apb (pulp_axi, proven); axi_crossbar (verilog_axi, fpga) |
| AXI-Stream FIFO / async FIFO / arbiter | axis_fifo, axis_async_fifo, axis_arb_mux (verilog_axis, fpga) |
| APB demux / CDC / registers | apb_demux, apb_cdc, apb_regs (pulp_apb, proven) |
| UART (16550-style, APB) | apb_uart (pulp_apb_uart v0.2.3+, gray); CF_UART (cf_uart, fpga); uart (verilog_uart, AXIS, fpga) |
| I2C master | CF_I2C (cf_i2c, fpga) |
| timer / PWM | CF_TMR32 (cf_tmr32, fpga); OBI timer / gpio (pulp_obi_peripherals, proven in Croc) |
| QSPI flash XIP (AHB-Lite) | EF_QSPI_XIP_CTRL (ef_qspi_xip_ctrl, fpga — only permissive XIP) |
| CLINT (mtime / msip) | clint (pulp_clint, proven) |
| RISC-V debug (DM + JTAG DTM) | dm_top, dmi_jtag (riscv_dbg, proven) |
| small RV32 core | cve2 (proven, Croc / MLEM); picorv32 (proven, archived) |
| AES-128/256, SHA-256 | aes (secworks_aes, gray); sha256 (secworks_sha256) |
| clock gate (behavioural) | tc_clk_gating (tech_cells_generic) — map to the sky130 ICG |

Phase 3 additions (planned): OpenTitan uart / gpio / spi_host / i2c / rv_timer / pwm /
aon_timer / rv_plic / usbdev / aes / hmac (proven, Earl Grey; behind a CBflow APB→TL-UL bridge),
PULP iDMA / hyperbus / clic / register_interface, Ibex, CV32E40P, SERV, VexRiscv (generated),
alexforencich verilog-i2c / -ethernet / -wishbone, ZipCPU wb2axip, wb_intercon, VeeR AHB↔AXI
bridges, CANakari, LiteEth / litesdcard (generated), EF_PSRAM_CTRL, secworks sha512 / hmac.

## Licence policy (`ip_pool/policy.yaml`)
Allowed: Apache-2.0, BSD-2-Clause, BSD-3-Clause, MIT, ISC, SHL-0.51, SHL-2.0, SHL-2.1,
CERN-OHL-P-2.0. Denied: GPL, LGPL, AGPL, CERN-OHL-S / -W, MPL, non-commercial.
Known rejects (do not import): freecores uart16550 / ethmac / i2c (LGPL / non-SPDX), PULP
apb_uart <= v0.2.1 (LGPL), EF / CF_SPI (core LGPL), ZipCPU dblclockfft / qspiflash / sdspi
(LGPL / GPL), ultraembedded USB / SPI-flash (LGPL / GPL), fpganinja/taxi (CERN-OHL-S),
RoaLogic AHB-Lite (non-commercial), EF_AES / EF_SHA256 (no licence file), NEORV32 (VHDL).
Wanted (no permissive proven option found): SD host, FFT, standalone AHB-Lite interconnect,
CAN-FD.

## Silicon evidence used (2026-12 research)
- Croc / MLEM (ETH, IHP SG13G2 130 nm, taped out 2024-11, working 2026, yosys-slang + OpenROAD):
  CVE2, riscv-dbg, common_cells, apb, OBI peripherals (uart / gpio / timer), clint —
  https://github.com/pulp-platform/croc
- Basilisk / Cheshire (ETH, IHP 130 nm, 2025, 10 chips measured, 62 MHz @ 1.2 V): axi,
  common_cells, register_interface, riscv-dbg, apb, clint, iDMA, hyperbus, OpenTitan
  peripherals — https://arxiv.org/abs/2505.10060
- OpenTitan Earl Grey (production, Nuvoton, 2025-26): Ibex, riscv-dbg (rv_dm), prim, tlul,
  OpenTitan peripherals — https://opensource.googleblog.com/2026/03/opentitan-shipping-in-production.html
- Raven (X-FAB 180 nm, 2019): PicoRV32 — https://www.eenewseurope.com/en/successful-first-silicon-of-raven-open-source-risc-v-mcu/
No individual pool IP has a cited sky130 working-silicon report (Caravel MPW results are
system-level).
