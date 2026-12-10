# Software architect — CLI procedure (no MCP server)

Use this when the `cbflow-software-architect` MCP server is not loaded. Same workflow as the agent, with
the CLI `scripts/sa.py`. It is **read-only** except `report`, which writes the markdown file the user
names. It never provisions anything, never runs a cloud CLI and never launches a CBflow run.

`$SK` = `.claude/skills/software-architect`. Sizing model: `global/config/hosting/v1.0.0/hosting_model.json`
(data only; the owner edits it — never change it on your own).

## 0. Inputs (ask, never assume)
users · projects · concurrent runs (peak) · GUI users at the same time · target (`onprem` / `aws`) ·
HA · LSF; optional region, storage growth GB / month, `cbflow run email` use, commercial EDA (FlexLM).
`size` runs with the missing optional ones but lists them under `ASSUMED … ask: …` — ask the user
before presenting the plan as final.

## 1. Inventory
```bash
python3 $SK/scripts/sa.py inventory            # facts + storage + risks, each with file:line
python3 $SK/scripts/sa.py inventory --json     # full dict; --no-du skips the directory sizes
```
Read: the http.server daemons and port bands (`flow_registry.tcl`), bind / TLS / auth per service, the
stdio MCP servers, SMTP users (`email_cmd.py`), `flow(use_xterm)` + `$DISPLAY`, the tool image and its
size, docker uid / same-path mounts, LSF tiers, storage per path and per project, SQLite placement,
deps on this host, and the risks.

## 2. Measure
```bash
python3 $SK/scripts/sa.py measure [--root <workarea> ...] [--json]
```
Per flow × stage from `<workarea>/<block>/<run>/work/<FLOW>/<node>[/<scenario>]/run/*.rusage`:
RSS GB, wall h and CPU% as p50 / p90 / max, the LSF tier requested (`lsf_config.tcl` flow_mapping) and
request / peak. The top peaks drive the compute sizing.

## 3. Size
```bash
python3 $SK/scripts/sa.py size --users N --projects P --concurrent-runs R --gui-users G \
    --target onprem|aws [--ha] [--lsf yes|no] [--region R] [--storage-growth-gb-per-month X] \
    [--email yes|no] [--commercial-eda yes|no] [--json] [--no-scan]
```
Deterministic: same inputs + same measurements + same model → same plan. Roles:
- **single box** when users / runs / GUI users are under `single_box.*` and HA is off;
- **service host** (reverse proxy :443 → SmartGrid v3, run-dashboard daemons, RACE engines, SQLite on
  local disk; LSF master when co-located) — without LSF it becomes the **run host** carrying the docker
  jobs too (nothing in the repo dispatches a job to another host);
- **database**: none separate (SQLite on the service / run host's local disk, never NFS);
- **remote desktop** (NICE DCV on AWS, TurboVNC / DCV on-prem): sessions per host from
  `remote_desktop.session_mem_gb` / `session_vcpu`;
- **compute / exec nodes**: top `compute.parallel_jobs_per_run` measured stage peaks × `margins.job_mem`
  × concurrent runs; the type with the fewest total vCPU that fits; disk = OS + image + scratch;
- **shared file storage**: projects × measured per-project size + shared (pdks, tools, lib_tags, code)
  × headroom + growth × horizon;
- **bastion / VPN**, **SMTP relay** (optional; SES on AWS), **licence server** (only commercial EDA),
  **backup**.
`--no-scan` skips the measurements (model fallbacks only, flagged NO-MEASURE).

## 4. Report (on request, at the path the user names)
```bash
python3 $SK/scripts/sa.py report --out <path>.md <size options> [--force]
```
Topology, instance table, per-role reasoning, ports / security groups, port bands, measured storage,
job peaks, DB placement, risks. Confirm the path with the user first; `--force` only when they agreed
to overwrite.

## Never
Provision / start / stop anything, run aws / terraform / gcloud, launch CBflow runs, edit configs
(the hosting model included) or guess a number. Prices are never given.
