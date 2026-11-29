# lsf-manager reference

## Data
| Run kind | Measured | Where |
|---|---|---|
| Local / container (cbflow-oss) | peak RSS, user + sys CPU, wall time, exit status of the tool and the processes it waits on | `<tool log>.rusage` next to every tool log (GNU `time -v -o`, written by `global/bin/cbflow-oss`) |
| LSF | `bjobs -o 'max_mem cpu_used run_time memlimit nalloc_slot exec_host' -json`, else `bacct -l` (MAX MEM, CPU_T) | `lsf_details` of the run's RACE DB (`race_engine._record_lsf_details`, after each job) |

**Requested** is resolved exactly as `launch_utils.tcl` sizes bsub, from the
discipline's `lsf_config.tcl`, the project overlays and the run's
`setup/user_config.tcl`, in this order (first match wins):
1. `lsf(block,<block>,<stage>,memory|cpu)`
2. `lsf(block,<block>,<stage>,queue)`
3. `lsf(block,<block>,queue)`
4. `lsf(flow_mapping,<FLOW>,<stage>)`
5. `lsf(default_queue_type)`

A tier (queue) T gives `lsf(queue_types,T,memory|cpu)`. On LSF, the
`memlimit` / slots LSF reports win. `<stage>` = the node name without its index
(route1 → route); STA scenarios count under their node (timing1).

## Metrics
| Metric | Definition |
|---|---|
| memory efficiency | Σ(peak GB × wall h) / Σ(requested GB × wall h) |
| waste | requested − used, in GB-hours |
| CPU efficiency | Σ CPU h / Σ (wall h × requested slots) |
| failed | requested GB-hours of jobs that exited non-zero |
| recommendation | ceil(peak over `flow(lsf,lookback_days)` × `flow(lsf,sizing_margin)`) GB; INCREASE when peak ≥ 90 % of the request |

Policy keys (`global/config/flow/v1.0.0/flow_registry.tcl`):
- `flow(lsf,sizing_margin)` 1.3;
- `flow(lsf,sizing_min_samples)` 2;
- `flow(lsf,lookback_days)` 90.

## Applied keys
`lsf(block,<block>,<stage>,memory) "<N>GB"` in
`PD/config/project/<P>/v1.0.0/<P>_pd_config.tcl` (via `cfgm.py set --add`).
- They are project-wide for that block, per stage.
- A run's user config can still override them (`lsf(block,…)` there wins, being
  sourced last).
- To restore the tier default, remove the key with config-manager.

## Monitoring
- **Containers:** cbflow-oss labels every container with `cbflow.kind`
  (batch | gui | interactive), `cbflow.user`, `cbflow.tool`, `cbflow.run`,
  `cbflow.node` and `cbflow.started`.
- **monitor:**
  - **Scope:** RACE `jobs` rows with status RUNNING, in the runs of the
    projects in scope.
  - **Liveness:**
    - **Local:** a labelled container for the run, a process whose command line
      carries the run path or `<run>::`, or the recorded pid (only when that
      process started no later than the job; a reused pid doesn't count).
    - **LSF:** `bjobs` STAT.
  - **CPU:** sampled once over `cpu_sample_sec` for all jobs (`ps` tree / `docker
    stats` / bjobs CPU_USED delta).
  - **Log idle:** the newest file under `work/<FLOW>/<node>/`.
- **sessions:**
  - Containers with kind gui / interactive.
  - Unlabelled containers of the tool image.
  - xterm wrappers whose RACE job ended.
  - LSF `cbflow_*` jobs.
- **Thresholds** (`flow_registry.tcl`):

  | Key | Value |
  |---|---|
  | `flow(monitor,log_stall_min)` | 60 |
  | `flow(monitor,cpu_idle_pct)` | 2 |
  | `flow(monitor,cpu_sample_sec)` | 10 |
  | `flow(monitor,runtime_factor)` | 3 |
  | `flow(monitor,session_idle_hours)` | 4 |

## Limits
- **Local measurement** covers the tool process tree inside the container, not
  the CBflow launcher or Python helpers.
- **LSF accounting** needs `bjobs` / `bacct` on the submit host. Jobs purged
  before the engine queried them have no actuals.
- **Older runs** (before the measurement) carry no data. Efficiency stats cover
  measured jobs only; the reports say how many.
