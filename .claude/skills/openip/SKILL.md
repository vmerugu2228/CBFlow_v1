---
name: openip
description: Find, populate and maintain open-source IP from the CBflow IP pool (CBflow_clone/ip_pool) — permissively licensed (Apache-2.0, BSD, MIT, ISC, Solderpad, CERN-OHL-P), industry-standard digital IP (AXI / APB / AHB / Wishbone interconnect and CDC, UART / SPI / I2C / GPIO / timers / PWM / watchdog / QSPI-XIP / DMA / PLIC / CLINT, RISC-V cores and debug, Ethernet / USB / HyperRAM, AES / SHA, FIFOs) with a silicon tier per IP (proven with cited tape-outs, gray, fpga, none) and qualification results (lint, sky130 area / Fmax, smoke test). Search the pool for a function or protocol, propose IPs for a block spec (interfaces / features -> IP + glue), add the chosen IPs to the spec / filelist for spec2rtl and the spec-to-GDS chain, import a new IP from upstream (licence verified, pinned commit), qualify it, check upstream for new versions, and audit a design's IP licences (BOM). Use when the user asks for an IP, asks whether an open-source block exists, wants to reuse IP in a spec, add / update / import IP into the pool, or needs an IP licence audit.
---

# openIP — the CBflow open-source IP pool

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

**Delegate to the `openip` agent** (`.claude/agents/openip.md`). It works through the
`cbflow-openip` MCP server (`.claude/skills/openip/mcp/server.py`, registered in `.mcp.json`),
whose tools do the multi-step work and return compact results, so the conversation stays small.
Pass it the request (a function / protocol to find, a block spec to propose IPs for, an IP
to import / qualify / update, or an audit), and relay its ≤ 30-line report.

**Approval.** The agent returns "needs approval" with a preview: a change list, a snippet, or
user configs and commands. Ask the user; when they approve, resume the same agent (SendMessage) with
their words. It then calls the tool with `confirm=true, reason=<their words>`. Nothing is launched,
written or recorded without that.

Rules the agent follows (details in the agent file):
- IPs are reused, never edited (soft and hard); a change inside an IP needs the user's approval per edit.
- Only permissive licences (policy.yaml); silicon tier proven / gray only with a cited source; prefer qualified, highest tier.
- Proposed IPs for a spec are shown to the user before anything is written; a candidate needs explicit approval.
- Pool maintenance (import, qualify, record, liberty, catalog) runs only after the user approves the dry-run plan; qualification is CBflow runs in the ippool project.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
