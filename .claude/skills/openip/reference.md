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
| qualification {date, functions {<name>: {lint, synth {area_um2, fmax_mhz, cells}, test}}} | |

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

## Qualification gates (`ip_pool.py qualify`, tool container)
1. **lint**: `slang --top` 0 errors; `verilator --lint-only -Wall` 0 errors (warnings counted).
2. **synth**: yosys + yosys-slang `synth -flatten`, `dfflibmap` / `abc` on
   `OSS5 stdcell/lib/hd/svt_ss_1p60v_100c` (sky130 hd, slow corner, CBflow dont-use list),
   area from `stat -liberty`; OpenSTA Fmax at a 10 ns clock on `qual.clock` (in/out delay 0).
3. **test**: the function's smoke / upstream test passes.
Every function of a family must pass all three for `qualified`.

## Hard (analog / mixed-signal) IP — `kind: hard`, category `analog` (`ip_pool_hard.py`)
Recipe: `tech: sky130A`, `views: {gds, lef, mag, spice, cdl, verilog, lib, xschem, doc: [globs]}`
(no `vendor_files`), optional `cbflow_views: {verilog: [model.v]}` (CBflow-authored files in
`recipes/<family>/`, e.g. a behavioural model upstream lacks), `provides[].top` = the GDS cell /
`.subckt` / model module, `supplies: [{pin, volts}]`, `specs: {...}`; `qual: {skip_drc|skip_lvs:
"<reason>", drc_waive: [rule substrings], test: {cmd, pass}}` (`{pdk}` `{ip}` `{work}` `{recipes}`).
Import vendors only the views to `views/<kind>/` (GDS .gz unpacked; up to `max_file_bytes_hard`).
Gates per cell:
1. **views**: GDS holds the cell, SPICE / CDL has `.subckt <cell>`, a Verilog model defines it
   (LEF / Liberty optional: reported; a missing LEF is generated with Magic `lef write -hide`
   into `generated/lef/`, size recorded).
2. **drc**: KLayout `sky130A_mr.drc` (PV options) **and** Magic `drc(full)`: both 0 open.
3. **lvs**: Magic extraction vs the SPICE netlist, Netgen sky130A setup: "Circuits match uniquely"
   (reference copy normalises PDK diode `D` elements to Magic's `X` form).
4. **model**: the behavioural model compiles (iverilog -g2012, else verilator); optional test.
Library: `library-manager add --tag <T> --category analog --path ip_pool/analog/<f>/<v>/views`.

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
