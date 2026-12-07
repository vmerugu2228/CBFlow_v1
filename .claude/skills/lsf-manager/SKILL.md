---
name: lsf-manager
description: Track and watch CBflow compute — stuck runs (orphaned / stalled / idle / overrunning RUNNING jobs) and interactive sessions left open (GUIs, tool shells, xterms, LSF -Is), every job's requested vs used memory, CPU and wall time (LSF via bjobs / bacct, local and container runs via the tool's measured peak), compute-efficiency stats per project and company-wide (memory efficiency in GB-hours, CPU efficiency, waste, compute lost to failed jobs, by project / block / flow / stage / user), right-sizing recommendations per block × flow × stage from measured peaks (reduce over-requests, raise near-OOM requests), and applying the per-block LSF sizing to the project config. Use when the user asks about LSF / compute / memory usage, stuck or hung runs, forgotten GUI / interactive sessions, queues or tiers, why a job was killed for memory, how efficient a project's or the company's compute is, or to right-size the memory of blocks or stages.
---

# LSF manager (compute tracking and right-sizing)

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

Helper: `L=.claude/skills/lsf-manager/scripts/lsfm.py` (executable; run it from the
repo root). See [reference.md](reference.md) for where the data comes from, the
metrics and the config keys.

## 1. Scope
Ask which project, or company-wide (`--all`). Filters: block, flow, `--since`.
Reading data is open to project members. Changing a project's LSF sizing is a
project-config change, which only the project's owners make (config-manager
gate).

## 2. Look
```bash
$L stats --project P [--since D] --by flow|block|stage|user     # efficiency + top waste
$L stats --all --by project                                     # company level
$L jobs  --project P [--block B] [--flow F]                     # every measured job
```
- **Lead with:** memory efficiency (GB-hours used ÷ requested), CPU efficiency,
  wasted GB-hours, and compute lost to failed jobs. Then name the top three
  groups by waste.
- **Data sources:**
  - **Local and container runs:** a measurement file `<tool log>.rusage`
    (peak memory, CPU, wall time), recorded by cbflow-oss.
  - **LSF runs:** the run's RACE database `lsf_details` (bjobs / bacct).
- **Runs older than the measurement have no data.** Say so rather than guessing.
- **A memory kill:** `jobs` shows that stage's peak against its request. Check
  the triage too: `global/utils/commands/log_triage.py --run <run>`.

## Watch — stuck runs and sessions left open
```bash
$L watch [--project P | --all]        # findings only; exit 1 when any (cron / /loop / CI)
$L monitor [--project P | --all]      # every RUNNING job with its state
$L sessions [--all]                   # open GUIs / tool shells / xterms / LSF -Is
```
The default scope is your own runs and sessions. `--project` needs read access;
`--all` is cad_admin only.

Job states (`flow(monitor,*)` thresholds):
- **ORPHAN:** RACE says RUNNING but no process of the run exists (no wrapper,
  xterm or container; the LSF job is gone). Fix: `cbflow run status`, then
  `cbflow run retrace --from <node>`.
- **STALLED:** the node's files haven't changed for `log_stall_min`. The first
  error from log_triage is shown when there is one.
- **IDLE:** under `cpu_idle_pct` of one core.
- **OVERRUN:** past `runtime_factor` × the measured median of that block × flow ×
  stage, or past the tier's runtime limit.

Session states:
- **ABANDONED?:** open at least `session_idle_hours` and idle.
- **LEFT OPEN:** an xterm whose job already ended.
- **UNKNOWN:** a tool container without CBflow labels (started before the labels
  existed, or not through cbflow-oss).

Report ORPHAN / STALLED first, then sessions. **Never stop or kill anything
yourself:** show the close command (`docker stop` / `kill` / `bkill`) and run it
only on the user's yes, and only for their own job or session. Others' go to
their owner or lead.

## 3. Recommend
```bash
$L recommend --project P [--block B] [--flow F]
```
- **Sizing:** each block × flow × stage gets its peak over the look-back window
  × the margin (`flow(lsf,*)` in flow_registry.tcl). It needs at least
  `sizing_min_samples` successful runs.
- **Actions:**
  - **`INCREASE`** (peak at least 90% of the request — out-of-memory or swap
    risk): always report it first.
  - **`reduce`:** the saving per run, in GB-hours.
  - **`keep` / `wait`:** wait means not enough runs yet.
- **Exact memory vs tier:** the exact memory (`lsf(block,<b>,<stage>,memory)`)
  is what gets applied. The smallest fitting tier is shown for reference.

## 4. Apply (owner, with the user's yes)
```bash
$L apply --project P --block B --flow F [--stage S ...] --reason "…"            # plan
$L apply --project P --block B --flow F [--stage S ...] --reason "…" --apply    # write
```
- **What it writes:** `lsf(block,<b>,<stage>,memory)` into
  `PD/config/project/<P>/v1.0.0/<P>_pd_config.tcl` through config-manager:
  ownership gate, backup, syntax and cascade check, automatic revert, change log.
  launch_utils.tcl already honours these keys for bsub.
- **Show the plan and wait for the user's approval.** Never apply a reduce to a
  stage whose last run failed.
- **After the next runs:** `$L recommend` again. A stage that is now `INCREASE`
  was cut too far; restore it the same way.

## Rules
- **Measured data only.** Never invent a peak or extrapolate from another block
  without saying so.
- **Company-level output** is aggregate (by project / flow). User breakdowns go
  only to the user's own lead / cad_admin.
- **Tier tables** (`lsf(queue_types,*)` in `<DISC>/config/flow/v1.0.0/lsf_config.tcl`)
  are framework config: suggest changes there, don't edit them (config-manager
  `--framework`, the owner's explicit go-ahead).
