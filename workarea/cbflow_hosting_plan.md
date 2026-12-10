# CBflow hosting plan: 10 users, 10 projects, Slurm, on-prem and AWS

Prepared 2026-12-10 by the software-architect procedure (`sa.py inventory | measure | size`, CLI fallback).
Nothing was provisioned. No repo file was edited. No CBflow run was launched.

**Number sources.** Every number carries a tag:
- `[measured]` comes from 555 `*.rusage` files (GNU `time -v` run inside the tool container, `global/bin/cbflow-oss:315-318`) or from `du` / `docker image inspect` on the dev host.
- `[repo:file:line]` is a value in repo config.
- `[model:key]` is a value in `global/config/hosting/v1.0.0/hosting_model.json`, which the owner edits.
- `[input]` is a value the user gave.
- `[ASSUMPTION]` is a value we chose. The user can change it.
- `[derived]` is arithmetic on the tagged numbers above, with the formula shown.

**No prices are given anywhere.** §9.4 lists the prices you must fill in yourself.

---

## 0. Inputs

| Input | Value | Source |
|---|---|---|
| Users | 10 | [input] |
| Projects (storage) | 10 | [input] |
| Concurrent runs at peak | **6** | [ASSUMPTION — "medium" tier, confirmed by the user] |
| GUI (DCV / VNC) users at once | **8** | [ASSUMPTION — "medium" tier, confirmed by the user] |
| Scheduler | Slurm | [input]. The sizing model has no Slurm class, so `size` ran with `--lsf yes` as the nearest model of a remote dispatcher. Slurm replaces LSF wherever the model says "LSF". |
| HA | No (primary plan). The HA delta is in §1.3. | [input: optional] |
| Target | On-prem **and** AWS | [input] |
| `cbflow run email` | Yes (a mail relay was requested) | [input] |
| Commercial EDA / FlexLM | A licence server was requested. The open-source flow needs no licence. | [input] |
| Storage growth | **0 GB / month, a placeholder** | [ASSUMPTION — `size` flags it: *ask*] |
| Full-flow passes per month | Unknown. It drives the elastic compute hours. | open question |

The single-box option is ruled out. These limits are exceeded:
- users 10 > 5 [model:single_box.max_users]
- runs 6 > 3 [model:single_box.max_concurrent_runs]
- GUI users 8 > 3 [model:single_box.max_gui_users]
- the plan needs 65 vCPU / 242 GB, above the 64 vCPU / 512 GB single-box limit [model:single_box]

---

## 1. Summary and server tables

### 1.1 Recommended topology (both targets)

The user asked for a separate web host. The code allows this only if the web host is a stateless front end. Three facts force the stateful services onto one host with local disk:
- SmartGrid (v3 store, classic tracker.db), the run dashboards, the RACE engines and every SQLite DB must share one host's local disk (§5).
- SmartGrid publish uses an AF_UNIX control socket (`global/utils/project_dashboard/lifecycle.py:114`).
- The release handler calls `cbflow run release --publish` on the host that runs the engine (`global/utils/utilities/v1.0.0/handler_common.tcl:378`).

So the roles are:
- **web + mail host** = TLS reverse proxy plus SMTP relay. It holds no state.
- **control / DB host** = the model's *service host*. It runs SmartGrid v3, the run dashboards, the RACE engines, the Slurm submit host, slurmctld, slurmdbd and every SQLite DB, all on local NVMe.

### 1.2 Server tables (no HA)

**On-prem**

| Role | n | vCPU / RAM / disk | Class | Source |
|---|---|---|---|---|
| Control / DB host (SmartGrid v3, run dashboards, RACE engines, SQLite, Slurm submit, slurmctld + slurmdbd + MariaDB) | 1 | needs 9 / 32 GB / 100 GB local NVMe RAID1 | 1U 16-thread / 64 GB | [model:service] + scheduler allowance [model:lsf.master_*] |
| Web + mail host (nginx / caddy TLS :443, Postfix relay) | 1 | 2 / 4 GB / 30 GB | VM-S | [model:small_vm] |
| DCV / VNC host | 1 | 16 / 64 GB / 116 GB | 1U 16-thread / 64 GB | 8 sessions/host [model:remote_desktop] |
| Slurm compute nodes | 3 | 16 / 64 GB / 146 GB each | 1U 16-thread / 64 GB | measured peaks × [model:margins] |
| Licence server (FlexLM) | 1 | 2 / 4 GB / 30 GB | VM-S | [model:small_vm] |
| Bastion / VPN | 1 | 2 / 4 GB / 30 GB | VM-S | [model:small_vm] |
| Shared NFS v4.1 / NAS | 1 | 629 GB usable | NAS (dual controller for HA) | measured × [model:storage] |
| Backup target | 1 | 2 / 16 GB / 1,258 GB | NAS snapshot target | 629 × 2.0 [model:storage.backup_retention_factor] |

Model total: 9 instances (plus the NAS), 81 vCPU, 316 GB RAM, 629 GB shared storage.

**AWS**

| Role | n | Type | Source |
|---|---|---|---|
| Control / DB host | 1 | m7i.4xlarge, EBS gp3 100 GB | [model:service, aws_catalog] |
| Web front end | 0 or 1 | ALB + ACM certificate (0 instances), or a t3.medium running nginx | [derived] — see the v3 TLS note in §4 |
| Mail | 0 | Amazon SES SMTP endpoint | [model] |
| DCV host | 1 | m7i.4xlarge (NICE DCV has no licence fee on EC2) | [model:remote_desktop] |
| Slurm compute | elastic 0…N | Model peak equivalent: 1 × m7i.12xlarge (48 vCPU / 192 GB). Recommended elastic node pools are in §6.5. | measured × [model] |
| Licence server | 1 | t3.medium | [model:small_vm] |
| Bastion | 1 or 0 | t3.medium, or SSM Session Manager / Client VPN | [model] |
| Shared FS | 1 | 629 GB on EFS (Elastic), or FSx for OpenZFS / NetApp ONTAP | [model:storage.aws_options] |
| Backup | 0 | AWS Backup (EFS / FSx plus EBS snapshots) | [model] |

Model total: 5 instances, 77 vCPU, 296 GB RAM, 629 GB.

### 1.3 HA delta (`--ha`)

These rows come from the model; the caveats are [derived].

| Role | On-prem | AWS | Caveat |
|---|---|---|---|
| Control / DB host | 1 → 2 | 1 → 2 | SQLite cannot be active-active. The second host is either a warm standby (restored from snapshot or `sqlite3 .backup`) or holds half the projects. Each project's `project(race,db_path)` must stay pinned to one host. |
| DCV / VNC | 1 → 2 | 1 → 2 | |
| Compute | 3 → 4 | 1 → 2 | |
| Licence | 1 → 3 | 1 → 3 | FlexLM three-server quorum |
| NFS | dual-controller NAS | EFS / FSx Multi-AZ | |

Model totals with HA:
- On-prem: 14 instances, 126 vCPU, 484 GB.
- AWS: 10 instances, 154 vCPU, 592 GB.

### 1.4 If it grows ×2 (20 users / 20 projects / 12 runs / 16 GUI users)

Source: `size` run with those inputs.

**On-prem (10 instances, 149 vCPU, 582 GB):**
- Control host stays 1 × 16-thread / 64 GB. It needs 13 vCPU / 42 GB / 150 GB.
- DCV / VNC grows to 2 hosts.
- Compute becomes 3 × 32-thread / 128 GB.
- NFS grows to 1,237 GB. Backup grows to 2,474 GB.

**AWS (7 instances, 145 vCPU, 562 GB):**
- Control host stays m7i.4xlarge.
- DCV grows to 2 × m7i.4xlarge.
- Compute peak becomes 2 × m7i.12xlarge.
- Storage grows to 1,237 GB.

Even at ×2 the cluster stays under 10 compute nodes [model:lsf.dedicated_master_min_nodes], so slurmctld can stay on the control host.

---

## 2. Topology

```
                Internet / corporate WAN
                        |
               VPN / bastion (SSH 22, WireGuard/OpenVPN or AWS Client VPN / SSM)
                        |
 +----------------------+-------------------------------------------------+
 | private network / VPC (one subnet per tier; SG names in brackets)      |
 |                                                                        |
 |  [sg-web] web+mail host --443--> [sg-ctl] control/DB host              |
 |    nginx/caddy TLS :443           SmartGrid v3 (30000-32499, loopback) |
 |    Postfix :587 -> relay/SES      run-dashboard daemons (9000-10799,   |
 |                                     20000-28999, loopback/proxied)     |
 |                                   RACE engines (one per run)           |
 |                                   SQLite: RACE / process / identity /  |
 |                                     tracker DBs on LOCAL NVMe          |
 |                                   Slurm: slurmctld 6817, slurmdbd 6819,|
 |                                     MariaDB 3306 (localhost only)      |
 |                                   srun/sbatch clients (submit host)    |
 |                                        |  6817/6818 + SrunPortRange    |
 |  [sg-dcv] DCV/VNC host(s)              v                               |
 |    DCV 8443 / VNC 5901+  ----->  [sg-cmp] Slurm compute nodes          |
 |    xterms + tool GUIs (X11)  <--  slurmd 6818, docker/podman + image   |
 |    Claude Code + 22 stdio MCP     (srun --x11 back to the DCV display) |
 |                                        |                               |
 |  [sg-lic] licence host  <-- 27000-27009 + vendor port (FlexLM) --+     |
 |                                                                  |     |
 |  [sg-nfs] NFS / EFS / FSx  <-- 2049 (+111 on-prem) from ctl, dcv, cmp  |
 |  backup: NAS snapshots / AWS Backup (+ sqlite3 .backup of ctl DBs)     |
 +------------------------------------------------------------------------+
```

---

## 3. Per-role sizing, reasoning and evidence

### 3.1 Control / DB host (the model's "service host")

**Memory and CPU.** The model sums the following:
- the proxy budget, 256 MB [model:service.proxy_mem_mb];
- 10 SmartGrid v3 daemons × 250 MB [model:service.smartgrid_mem_mb];
- 30 run-dashboard daemons × 150 MB. The daemon count is 10 users × 2 projects × 1.5 disciplines [model:service.projects_per_user, disciplines_per_user].
- 6 RACE engines × 400 MB [model:service.engine_mem_mb_per_run].

That is 9,656 MB, divided by 0.85 [model:margins.host_ram_usable], plus a 4 GB OS reserve, giving 16 GB and 5 vCPU. Adding the scheduler-master allowance of 4 vCPU / 16 GB [model:lsf.master_*] gives **32 GB and 9 vCPU**.

The model has no Slurm class. We use the LSF-master allowance as the budget for slurmctld + slurmdbd + MariaDB [ASSUMPTION: Slurm's footprint ≤ the model's LSF master at < 10 nodes].

**Disk.** 50 GB root plus 10 projects × 5 GB SQLite [model:service.db_disk_gb]. The largest measured race area today is 0.23 GB (`.race_area`, `PD/config/project/bumblebee/v1.0.0/bumblebee_pd_config.tcl:44`).

**Why the engines live here.** The engine runs each node as a local `tclsh <handler>` via `subprocess.Popen` (`global/utils/commands/race_engine.py:748`, `:2800`). The handler then blocks on the scheduler client (`bsub -K` / `-Is`, `global/utils/utilities/v1.0.0/launch_utils.tcl:253,297,308`). After the job, the engine writes the RACE DB, `lsf_details` and the process-DB hook on this host (`race_engine.py:2843-2846`). So 6 runs × 2 parallel jobs [model:compute.parallel_jobs_per_run] means about 12 blocked scheduler clients here. That is light.

**Why the class is larger than the need.** The chosen class (16-thread / 64 GB, m7i.4xlarge) is the smallest catalog entry ≥ 9 vCPU / 32 GB that leaves headroom for ×2 (13 vCPU / 42 GB).

### 3.2 Web + mail host

The web host terminates TLS and proxies to the control host. Its budget is 256 MB [model:service.proxy_mem_mb] plus the Postfix relay. It fits a VM-S, 2 vCPU / 4 GB [model:small_vm].

Only `cbflow run email` sends mail (`PD/utils/commands/email_cmd.py:31`, env `CBFLOW_SMTP_*` at `:55-60`). SmartGrid v3 sends none: invites are one-time links.

On AWS, use SES instead of a mail VM. For the web tier, use an ALB, or keep a t3.medium running nginx if you want the same config as on-prem.

### 3.3 DCV / VNC host

Each session gets 6 GB and 1.5 vCPU [model:remote_desktop.session_*]. Per host, that is `min((64 × 0.85 − 4) / 6, 16 / 1.5)` = **8 sessions**. 8 GUI users [ASSUMPTION] need 1 host.

What runs in a session:
- xterms. `flow(use_xterm)` defaults to true (`global/config/flow/v1.0.0/flow_registry.tcl:156`).
- tool GUIs in docker (`cbflow-oss gui`).
- Claude Code with its 22 stdio MCP servers (`.mcp.json`).

**Disk.** 116 GB = 100 GB root + the 16.7 GB image [measured].

**Product.** On-prem, TurboVNC + VirtualGL, or NICE DCV (licensed on-prem). On EC2, NICE DCV, which has no licence fee there [model:remote_desktop].

### 3.4 Compute (Slurm) nodes

**Per-run demand.** The model takes the top 2 measured stage peaks: PV/lvs at 10.13 GB and PNR/route at 8.41 GB [measured]. It multiplies by 1.3 [model:margins.job_mem], giving **24.1 GB and 8 vCPU per run**. 6 runs need **144.6 GB and 48 vCPU** [derived].

**On-prem.** A 64 GB node has 50.4 GB usable, so 3 × 16-thread / 64 GB nodes are needed.

**AWS.** The model's peak equivalent is 1 × m7i.12xlarge (159 GB usable). For cost, run this as an elastic pool instead (§6.5, §9.1).

**Disk per node.** 146 GB on-prem: OS 50 + image 16.7 + docker scratch 20 per job × ~4 jobs [model:container]. The AWS m7i.12xlarge gets 306 GB.

**Caveat.** Every measured peak comes from the sky130 open-source flow on blocks the size of opensky_risc. Commercial tools on larger designs need re-measurement (`sa.py measure` or `lsfm.py stats`) before you buy hardware.

### 3.5 Licence host

FlexLM needs about 2 vCPU / 4 GB [model:small_vm]; with HA, a three-server quorum. The open-source flow needs no licences. Never co-host this with SmartGrid classic: FlexLM's default range 27000-27009 [model:ports.flexlm] lies inside the classic band 25000-27499 (`flow_registry.tcl:183-184`).

### 3.6 Bastion / VPN

A VM-S [model:small_vm]. On AWS, SSM Session Manager or Client VPN can replace it (count 0).

### 3.7 Shared storage

The model sizes storage as:

(10 projects × 40.5 GB + 14.3 GB shared) × 1.5 [model:margins.storage_headroom] + growth × 12 months [model:storage.horizon_months] = **629 GB**

- 40.5 GB per project is measured: opensky_risc workarea 35.47 + releases 5.0, by `du`. It is the largest project measured.
- 14.3 GB shared is measured: pdks 1.15, tools 7.77, CBflow code 5.36.
- Growth is 0 for now [ASSUMPTION] — please give GB / month.

The 16.7 GB tool image is **not** on the shared FS. It lives on each node's local disk (§9.1.8).

### 3.8 Backup

629 GB × 2.0 [model:storage.backup_retention_factor] = **1,258 GB**. See §10 for the SQLite rules.

---

## 4. Network, ports, security groups

| SG / host | Ingress | From | Evidence |
|---|---|---|---|
| sg-bastion | 22 (or the VPN port) | corporate IPs | |
| sg-web | 443 | VPN | — |
| sg-web | 587 / 25 | ctl, cmp (mail submit) | [model:ports.smtp] |
| sg-ctl | 22 | bastion, dcv | |
| sg-ctl | 30000-32499 (SmartGrid v3) and the run-dashboard bands | **web only** (proxy) | `flow_registry.tcl:183`, `:373-389` |
| sg-ctl | 6817 (slurmctld), 6819 (slurmdbd) | cmp, dcv | Slurm defaults (not in repo) |
| sg-ctl | SrunPortRange (set 60001-63000) | cmp | §6.4 |
| sg-dcv | 8443 (DCV) / 5901+ (VNC) | VPN | [model:ports.dcv, vnc_base] |
| sg-dcv | X11 via `srun --x11` | cmp | Tunnelled by slurmd/ssh. Allow cmp → dcv SSH. |
| sg-cmp | 6818 (slurmd) | ctl | Slurm default |
| sg-cmp | 22 | ctl, dcv | |
| sg-lic | 27000-27009 + a fixed vendor-daemon port | cmp, dcv | [model:ports.flexlm] |
| sg-nfs | 2049 (+111 on-prem) | ctl, dcv, cmp | [model:ports.nfs] |

Egress:
- Mail goes to the corporate relay or SES on 587.
- Image pulls go through an ECR VPC endpoint, avoiding Docker Hub through NAT (§9.1).
- Nothing else needs to leave the network.

**Port findings from the inventory** (all must be fixed or kept on separate hosts):

| Issue | Evidence | Fix |
|---|---|---|
| `run_gui_foreground` 30000-59999 overlaps SmartGrid v3 30000-32499 | `flow_registry.tcl:394-395` vs `v3/server.py:60` | Never run foreground run GUIs on the control host, or move the band. |
| `run_dash_project_AL` overlaps SmartGrid v2 at 28000-28999 | `flow_registry.tcl:388-389` | Disable v2 or move the band. |
| DCV 8443 sits inside the flow-dashboard-app band 8080-8999 | `flow_registry.tcl:398-399` | Keep DCV on its own host. |
| `run_gui_foreground` overlaps the Linux ephemeral range 32768-60999 | `flow_registry.tcl:394-395` | — |
| Run-dashboard user ports are `base + uid % 300` | `flow_registry.tcl:379` | Two users whose uids differ by a multiple of 300 collide; 10 users carry a 14 % chance. Allocate uids with that in mind, or switch the formula to the `md5(uid:project)` form the project daemons already use. |

**SmartGrid v3 behind a proxy.** v3 binds 127.0.0.1 by default (`flow_registry.tcl:185`). It refuses a non-loopback bind without TLS unless `--insecure-lan` is given (`v3/server.py:334`).
- With nginx on a separate web host, either give v3 its own TLS cert (proxy re-encrypts), or bind it to the private IP with `--insecure-lan` and lock sg-ctl to sg-web.
- With nginx on the control host itself, v3 can stay on loopback. This is simplest and safest. It means the "web host" becomes a TCP/TLS pass-through, or holds just mail.

Recommended: re-encrypt with an internal CA cert on v3.

---

## 5. Storage layout and identity

**Identical absolute paths on every host.** This applies to ctl, dcv and cmp:
- CBFLOW_ROOT, the workareas, the releases, lib_tag_root, the PDKs and the OSS tools must be at the same path everywhere.
- Containers mount host paths at the same path, and run with `docker run -u $(id -u):$(id -g) -w $(pwd -P)` (`global/bin/cbflow-oss:96,102`).

Suggested layout, all on the shared FS:

```
/cbflow/root            CBFLOW_ROOT (git checkout, one per flow release)
/cbflow/projects/<p>/workarea   /cbflow/projects/<p>/releases
/cbflow/eda/pdks        CBFLOW_OSS_PDK_ROOT
/cbflow/eda/tools/oss   /cbflow/eda/lib_tags
```

The following stay **off** the shared FS, on the control host's local NVMe:

```
/srv/cbflow/race/<p>     project(race,db_path): RACE DBs + <p>_process.db
/srv/cbflow/identity/cbflow_identity.db     CBFLOW_IDENTITY_DB (service account, 0700/0600)
/srv/cbflow/smartgrid    flow(smartgrid,state_dir) (tracker.db), CBFLOW_SG3_DB
```

**Same uid / gid everywhere.** Use central LDAP / FreeIPA with SSSD on every host. On AWS use AWS Managed Microsoft AD or an IPA instance with POSIX attributes. Docker's `-u uid:gid` and NFS ownership depend on this.

**Hardcoded paths that must change before hosting:**

| Where | What | Evidence |
|---|---|---|
| 7 PD project overlays | `/Users/vmerugu/...` in workarea_path, release path, race db_path, lib_root, lib_tag_root. Counts: opensky 5, opensky_riscv2 5, opensky_risc 5, ippool 5, denali 3, bumblebee 3, phoenix 1. | e.g. `PD/config/project/opensky_risc/v1.0.0/opensky_risc_pd_config.tcl:14,20,22,25,30`; phoenix already uses `/projects/...` |
| xterm binary | `lsf(xterm,command) "/opt/X11/bin/xterm"` is a macOS path | `PD/config/flow/v1.0.0/lsf_config.tcl:366`. Use `/usr/bin/xterm`. |
| xhost fallback | `/opt/X11/bin/xhost` | `global/bin/cbflow-oss:146,235`. This is a fallback only. |
| PDK root default | `$HOME/eda/pdks`, which is per user | `global/bin/cbflow-oss:51`. Set `CBFLOW_OSS_PDK_ROOT` site-wide. |
| Identity DB | `~/.cbflow/identity/cbflow_identity.db` | `flow_registry.tcl:194`. Set `CBFLOW_IDENTITY_DB`. |
| SmartGrid state | `~/.cbflow/project-dashboard` | `flow_registry.tcl:186`. Point it at a service-owned local dir. |
| Proposal root | `/Users/vmerugu/proposals` | `global/config/proposal/v1.0.0/rate_card.tcl:28` |
| LSF site values | `lsf(bsub,project) "RD"`, `queue "normal_rhel8"` | `lsf_config.tcl:359-360`. Replace with site values or Slurm (§6). |

These are config edits. Per project policy, the owner makes them, through config-manager.

---

## 6. Database: which server?

### 6.1 What exists

| DB | Location | Writers | Evidence |
|---|---|---|---|
| RACE DB, per run (13 tables) | `project(race,db_path)/.race_<run>_<user>_<hash>.db` | RACE engine (job status, `lsf_details`, logs); run dashboard (actions) | `global/utils/core/db.py:50` (WAL + 30 s busy timeout), `race_engine.py:1135`, `:1804` |
| Process DB, per project | `project(race,db_path)/<p>_process.db` (`CBFLOW_PROCESS_DB_DIR` overrides) | Engine hook `_process_status_hook`, which runs **after each job, on the engine host**; SmartGrid v3; `cbflow flow process`; the release node's `gate-consume` | `race_engine.py:1780-1792,2846`; `global/utils/core/process_db.py:4,140-162`; `release_utils.tcl:657` |
| Identity DB, site-wide | `~/.cbflow/identity/cbflow_identity.db`, 0700/0600, daily backups `flow(identity,keep_backups) 14` | SmartGrid v3, `cbflow flow access`; read by every `cbflow_can_or_error` | `flow_registry.tcl:194-195`, `global/utils/core/identity_db.py:148,667,692`, `utils.tcl:1202` |
| SmartGrid classic `tracker.db`, per project | `flow(smartgrid,state_dir)/<p>/tracker.db` = `~/.cbflow/project-dashboard/<p>/` | SmartGrid daemon, written on publish via an **AF_UNIX** control socket | `global/utils/project_dashboard/state_paths.py:111`, `daemon.py:291-316`, `lifecycle.py:114` |

The WAL warning is in the code: `db.py:25-50` notes that WAL "silently no-ops on NFS / Lustre / SMB". It only warns once.

### 6.2 Who writes the RACE DB when Slurm runs the job?

**The engine, on the submit host.** The engine `Popen`s the handler locally. The handler calls `submit_job`, which blocks on the scheduler client: `bsub -K` for batch, `bsub -Is` for xterm. Only the generated *wrapper* (the tool) runs on the compute node. When the client returns, two things happen on the submit host:
- the engine records completion, `lsf_details` and the process hook;
- `handler_validate` / `handler_publish_release` run, still inside the handler process.

**Exception: the release node.** Its command file, `release_utils.tcl`, runs under the wrapper. With the scheduler on, that means **the compute node** (`lsf(flow_mapping,SYNTH,release_data) "XS"`, `lsf_config.tcl:145`). From there it execs `access_cmd.py check`, `gate` and `gate-consume` (`utils.tcl:1202,1220`; `release_utils.tcl:243,657`). Those read the identity DB and read/write the process DB.

On a compute node those DBs are either absent, because they sit on the control host's local disk, or they would be on NFS. Both are wrong. The fixes, in order of preference:
- (a) Run `release_data` (and `export_data`) **locally** on the control host. In the stopgap shim: when `-J cbflow_*_release_data`, exec locally. In the native backend: a `flow(scheduler,local_stages)` list.
- (b) Move the gate checks from the command file into the handler.

### 6.3 Recommendation

- **One control / DB host** runs all RACE engines, SmartGrid v3 and classic, the run-dashboard daemons and the Slurm submit role. Every DB sits on its **local NVMe** (RAID1 on-prem, gp3 on AWS).
- **No separate DB server.** RDS / PostgreSQL is not supported by the code. Splitting the web host away from the DBs is possible only as a stateless proxy (§1.1).
- Users submit by SSH from their DCV desktop to the control host, or with `cbflow run` wrappers that ssh there. They never run an engine on the DCV host, because its RACE DB would then be on another host's disk.
- Set the following, all on local disk:
  - `CBFLOW_IDENTITY_DB=/srv/cbflow/identity/...`, owned by a `cbflow` service account (group-readable for the CLI access checks, or a setgid helper);
  - `flow(smartgrid,state_dir)`;
  - `project(race,db_path)` for every project.
- **Backup:**
  - nightly `sqlite3 <db> ".backup /srv/cbflow/backup/<db>.<date>"`, which is WAL-safe; never `cp` a live WAL DB;
  - plus volume snapshots (LVM / ZFS on-prem, EBS snapshots via AWS Backup);
  - shipped to the backup target / S3;
  - the existing identity daily copies (`keep_backups 14`) stay as a first line.

**When PostgreSQL is warranted.** This is a recommendation only. Migrate when any of these holds:
- a second always-on control host must be active-active (true HA);
- engines must run on more than one host;
- more than ~10 concurrent writers per project DB cause `database is locked` beyond the 30 s busy timeout.

The scope today: **34 non-test Python modules** open SQLite directly.
- global/utils/commands 5, PD/utils/commands 5, PD/ai 4
- project_dashboard 4 + v3 3 + v2 1
- core 3, dashboard 2, validation 1
- 6 skill scripts

[measured by grep]. Rough effort, at 0.5–1 engineer-day per module plus a shared DAL and migration tooling: **about 4–8 engineer-weeks** including tests [ASSUMPTION on per-module effort]. Not warranted at 10 users / 6 runs.

---

## 7. The Slurm gap and integration plan

### 7.1 What the code assumes today (LSF)

**Submission** (`launch_utils.tcl:135-370`):
- `determine_launch_mode` → `submit_job`.
- Batch: `bsub -K` sync, exit code = job exit (`:297-308`).
- xterm: `bsub -Is xterm -e wrapper`, which needs `$DISPLAY` (`:253,272-286`).
- Sizing goes to `-q -n -W hh:mm -R "rusage[mem=…] affinity[…]" -P -J -o -e -m` (`:250-270`). Tiers come from `lsf(queue_types,*)` (`lsf_config.tcl:44-95`), with per-stage mapping and per-block override (`launch_utils.tcl:189-224`).
- The interactive GUI path is a second `bsub -Is` builder (`global/utils/commands/run_cmd.py:3549-3575`).

**Accounting:** `bjobs -o … -json` / `bacct -l` → `lsf_details` (`race_engine.py:86-131,1794-1822`).
**Cancel:** `bkill` (`race_engine.py:2942-2975`, `3091-3135`).

**`job.lsf_job_id` is never assigned** — only initialised to `None` (`race_engine.py:163`). So today, even under LSF:
- `lsf_details` stays empty;
- `bkill` never fires;
- cancellation relies on killing the client process group.

The lsf-manager skill uses `bjobs` / `bacct` (`.claude/skills/lsf-manager/scripts/lsfm.py:493-575`).

**`CBFLOW_BSUB_CMD`** (`launch_utils.tcl:139,183-184`) replaces the **whole** bsub command. When it is set, no `-q/-n/-W/-R` is added. Only `-K` is inserted at index 1, and `-Is` is **not** added in xterm mode. A wrapper set through this env var therefore gets no sizing.

**`start_run.py::_preflight_launch_bins`** checks that the first word of `CBFLOW_BSUB_CMD` (or `bsub`) is on PATH (`start_run.py:509-532`).

**Dead code:** `PD/utils/utilities/v1.0.0/lsf_integration.tcl`, `lsf_monitor.tcl`, `lsf_auto_integration.tcl`, `lsf_dynamic_queues.tcl`, `lsf_optimizer.tcl` and `lsf_data_manager.tcl` are sourced by nothing (grep). Only `lsf_utils.tcl` is used, by `lsf_config.tcl` and `PD/utils/commands/lsf_cmd.py`. Ignore the dead files for Slurm.

### 7.2 What is missing for Slurm

| Need | LSF today | Slurm equivalent | Gap |
|---|---|---|---|
| Sync batch | `bsub -K` | `srun` (blocking; job exit code; SIGTERM cancels the job) or `sbatch --wait` (killing it does **not** cancel → trap + `scancel`) | translation |
| Interactive xterm | `bsub -Is xterm` | `srun --pty --x11 xterm …` (needs `PrologFlags=X11` in slurm.conf and an X11 route to the DCV display) or `salloc` + `srun` | translation + slurm.conf |
| Memory | `-R rusage[mem=64GB]` | `--mem=64G` (Slurm rejects the `GB` suffix; strip the `B`) | format |
| CPUs | `-n 8` | `--cpus-per-task=8` (`-n` means tasks in Slurm) | semantics |
| Wall time | `-W 24:00` (hh:mm) | `--time=24:00:00`. **Slurm reads `24:00` as 24 min**, so every tier would be killed early. | format — critical |
| Queue / tier | `-q normal_rhel8` | `--partition=` + `--qos=` | mapping |
| Project | `-P RD` | `--account=` | mapping |
| Affinity | `-R affinity[core(1):cpubind=socket…]` | `--cpu-bind=cores` / cgroup `TaskPlugin=task/cgroup,task/affinity` | drop / map |
| Host pin | `-m host` | `--nodelist=` | mapping |
| Logs | `-o/-e …%J` | `--output/--error …%j` | format |
| Job id | (never captured) | parse `srun`'s `SLURM_JOB_ID` (prolog or `--export`), or use `sbatch --parsable` | **new code** |
| Accounting | `bjobs -json` / `bacct` | `sacct -j <id> -o MaxRSS,TotalCPU,Elapsed,ReqMem,AllocCPUS,NodeList -P` (needs slurmdbd) | new parser |
| Cancel | `bkill` | `scancel` | new |
| Watch / stuck jobs | lsfm `bjobs` | `squeue -o`, `sacct`, `sstat` (running RSS) | lsfm port |
| Preflight | `bsub` on PATH | `srun` / `sbatch` on PATH | small |
| Container limits | LSF cgroups (if configured) | Slurm cgroup v2 **does not contain docker containers**: the docker daemon spawns them outside the job cgroup. `--mem` is unenforced and `sacct` MaxRSS sees only the client. | **use podman rootless or Apptainer** (`CBFLOW_OSS_ENGINE`, `cbflow-oss:43,50`) |

### 7.3 Option (a): stopgap bsub-compatible shim

**Files.** A site script `/cbflow/site/bin/bsub2slurm`, plus config: point `lsf(bsub,command)` (`lsf_config.tcl:358`) at it, or put a `bsub` symlink first on PATH. **Do not** use `CBFLOW_BSUB_CMD`: as shown in §7.1, it drops all sizing. Zero framework code changes.

**What the shim does:**
- parse `-K -Is -q -n -W -R -P -J -m -o -e`;
- map `-q` → partition and `-W hh:mm` → `hh:mm:00`;
- convert `rusage[mem=XGB]` → `--mem=XG` and `-n` → `--cpus-per-task`;
- `-Is` → `srun --pty --x11`; `-K` → `srun` (blocking);
- trap SIGTERM / SIGINT → `scancel $SLURM_JOB_ID`;
- run `-J cbflow_*_release_data|export_data` **locally** (§6.2);
- write `<log>.slurm_jobid` for later accounting.

The run-GUI path (`run_cmd.py:3552-3575`) uses the same command and benefits too.

**Effort:** about 2–4 engineer-days, including tests against `global/utils/commands/test_suite/stubs/bsub` and `dispatch_smoke.py` [ASSUMPTION].

**Risks:**
- `lsf_details`, the lsf-manager `jobs / stats / watch` and `bkill` stay non-functional. Measurement still works through `*.rusage`.
- Parsing bsub syntax is brittle.
- Docker cgroup escape remains unless the engine changes.
- `-R` strings with extra clauses (`extra_resource`) are dropped.

### 7.4 Option (b): native `flow(scheduler) slurm` backend (recommended for production)

**Files touched:**
1. `global/config/flow/v1.0.0/flow_registry.tcl`: add `flow(scheduler) local|lsf|slurm`; keep `use_lsf` as an alias.
2. `global/utils/utilities/v1.0.0/launch_utils.tcl`:
   - `determine_launch_mode` and `submit_job` gain a Slurm branch building `srun` / `sbatch` as a Tcl list;
   - format conversion for mem and time;
   - capture the job id into `work/<FLOW>/<node>/run/<node>.jobid`;
   - local stages.
3. A new `PD/config/flow/v1.0.0/slurm_config.tcl`, or generalize `lsf_config.tcl` into `sched(queue_types,*)`, mapping tiers → partition / qos / mem / cpu / time.
4. `global/utils/commands/race_engine.py`:
   - read the job-id file and **set `job.lsf_job_id`**, which also fixes the LSF bug;
   - `sacct` parser alongside `parse_bjobs_json` / `parse_bacct`;
   - `scancel` beside `bkill`;
   - rename the table column or keep `lsf_details` with a `scheduler` column.
5. `global/utils/commands/start_run.py`: preflight for `srun` / `sbatch` / `sacct`.
6. `global/utils/commands/run_cmd.py`: the GUI launch path (`:3549`).
7. `.claude/skills/lsf-manager/scripts/lsfm.py`: `squeue` / `sacct` / `sstat` backends for jobs / stats / watch / recommend.
8. `global/bin/cbflow-oss`: default `CBFLOW_OSS_ENGINE=podman` on Slurm nodes, and optionally pass `--memory` / `--cpus` from `SLURM_MEM_PER_NODE` / `SLURM_CPUS_PER_TASK`. This also fixes risk CONT-NOLIMIT, `cbflow-oss:48`.
9. Tests: the test_suite stubs (`stubs/srun`, `stubs/sacct`), the dispatch smoke test, and static checks.

**Effort:** about 2–3 engineer-weeks [ASSUMPTION], plus 1 week of pilot hardening.

**Risks:**
- Two code paths to test.
- X11 through `srun --x11` must be validated with DCV.
- The podman switch must be validated against the pinned image and the uid mapping (`--userns=keep-id`).

**Verdict.** Use (a) for the pilot only, if you need Slurm in days. Build (b) before production. Option (b) restores accounting, cancel, the lsf-manager skill, container memory enforcement and correct release-node placement. The release-node fix (§6.2) and the wall-time format fix are mandatory in both options.

### 7.5 Slurm controller and slurmdbd sizing

At < 10 nodes [model:lsf.dedicated_master_min_nodes], co-locate slurmctld, slurmdbd and MariaDB (localhost only) on the control host, within the 4 vCPU / 16 GB scheduler allowance [model:lsf.master_*; ASSUMPTION that Slurm ≤ LSF master]. `StateSaveLocation` and the MariaDB data dir go on local NVMe and are included in the `sqlite3 .backup` / snapshot schedule (`mysqldump --single-transaction` nightly).

Split slurmctld (+ backup controller) onto 2 small VMs when HA is required or above 10 nodes. HA needs a shared `StateSaveLocation` on NFS; this is acceptable for slurmctld, unlike SQLite.

### 7.6 Right-sized tiers from measured peaks

The current tiers over-request by a **median 30.3×** (min 7.7×) over 19 stages [measured: requested tier memory / measured max RSS]. Examples:
- STA/timing requests L 128 GB for a 0.92 GB peak (139.8×).
- PNR/route requests XL 256 GB for 8.41 GB (30.4×).
- PV/lvs requests L 128 GB for 10.13 GB (12.6×).

Proposed tiers: memory = max RSS × 1.3 [model:margins.job_mem], rounded up to a power of 2; CPU = max CPU % × 1.2 [model:margins.job_cpu]; time from max wall with headroom. All [derived]:

| Tier | `--mem` | `--cpus-per-task` | `--time` | Stages (measured max RSS / CPU % / wall h) |
|---|---|---|---|---|
| xs | 2G | 1 | 1:00:00 | all release_data / export_data (≤ 0.99 GB), RTL_SPEC / LINT / CDC / UPF (≤ 0.63), AD / AL (≤ 0.41), STA merge_reports |
| s | 2G | 4 | 4:00:00 | SYNTH/synthesis 0.67 / 156 %; FP/* incl. probe 1.36 / 345 % / 0.3 h; STA timing 0.92 / 98 %, extraction 0.66; FCFP ≤ 1.15 |
| m | 4G | 5 | 8:00:00 | PNR place 2.74 / 143 % / 1.75 h; cts 2.92; cts_opt 3.01 / 201 % / 3.07 h; TB_SETUP compile 2.96 / 366 %; M1 compile 2.97 |
| l | 8G | 5 | 8:00:00 | PNR pro 5.79 / 380 %; PNR signoff 5.81; PV drc 5.89 / 1.5 h; LEC 5.74 / 0.95 h; ECO eco 6.07 / 379 % / 2.35 h; ECO signoff 4.14 |
| xl | 16G | 6 | 24:00:00 | PNR route 8.41 / 431 % / 4.68 h; PV lvs 10.13 / 73 % / **11.85 h** (needs only 1 CPU; use `--cpus-per-task=1` per stage) |

**Partitions** are node pools, not tiers:
- `batch` (all compute);
- `long` (on-demand only on AWS; jobs > 4 h: route, lvs, cts_opt);
- `interactive` (srun --pty xterms / GUIs, small MaxTime, e.g. 8 h);
- QOS limits per user (e.g. MaxTRESPerUser) to share fairly.

Apply per block with the lsf-manager `recommend` / `apply` once the native backend writes `lsf(block,<b>,<stage>,memory)`, and keep commercial-tool stages on their measured values once they exist.

**Effect.** At these sizes the peak of 6 runs × 2 jobs at l/xl is 12 × 16 GB = 192 GB worst case [derived]. The model's mixed estimate of 144.6 GB holds when the jobs are a mix. Compare the old tiers: the same 12 jobs at L/XL would reserve 1.5–3 TB, which is why the over-request matters for any scheduler.

---

## 8. Measured job profile (drives compute and cost)

Top peaks [measured]:

| Stage | Max RSS | Max wall | Max CPU |
|---|---|---|---|
| PV/lvs | 10.13 GB | 11.85 h | 73 % |
| PNR/route | 8.41 GB | 4.68 h | 431 % |
| ECO/eco | 6.07 GB | 2.35 h | 379 % |
| PV/drc | 5.89 GB | 1.5 h | — |
| PNR/signoff | 5.81 GB | — | — |
| PNR/pro | 5.79 GB | — | 380 % |
| LEC/compare | 5.74 GB | 0.95 h | — |
| PNR/cts_opt | 3.01 GB | 3.07 h | — |

**One full PD pass of one block** is one each of these 17 stages, at p90:
- SYNTH synthesis
- FP init / floorplan / powerplan / probe
- PNR init / place / cts / cts_opt / route / pro / signoff
- STA extraction / timing
- PV drc / lvs
- LEC

Totals [derived, from `measure --json`]:
- **25.6 job-wall-hours**
- **45 core-hours**
- **194 GB-hours**

STA counts one scenario. Multiply by passes per month for the elastic compute hours (§9.2).

---

## 9. Cost control

### 9.1 AWS

1. **Scale compute to zero with Slurm power saving.** Use AWS ParallelCluster (Slurm built in, dynamic nodes, `SuspendTime` / `ResumeTimeout`), or AWS PCS (managed slurmctld). With PCS, the controller moves off the control host and you pay for the managed controller instead.
   - Only the control, DCV and licence hosts are always on.
   - Compute nodes exist only while jobs run.
   - Set `ScaledownIdletime` short, e.g. 5–10 min [ASSUMPTION].
2. **Spot vs on-demand.**
   - Spot fits the xs / s / m tiers. They are short (≤ 3.1 h measured) and retryable: the engine re-runs a node on `cbflow run retrace`.
   - On-demand fits `long` jobs. PV/lvs runs 11.85 h, PNR/route 4.68 h, PNR/cts_opt 3.07 h. A spot interruption loses the whole job, because there is no checkpointing.
   - Configure ParallelCluster queues `spot` (capacity type SPOT, several instance types for diversity) and `od`.
   - Mark failed-by-interruption jobs for automatic requeue: `--requeue` in the native backend.
3. **Derived node types** from the hosting-model catalog (usable = RAM × 0.85 − 4):
   - `spot`: m7i.xlarge (4 vCPU / 16 GB → 9.6 GB usable). Holds one m-tier job or two s/xs jobs.
   - `od`: m7i.2xlarge (8 vCPU / 32 GB → 23.2 GB usable). Holds one xl job plus one xs/s job.
   - MaxCount per queue: 12, which is 6 runs × 2 jobs [input × model:compute.parallel_jobs_per_run].
   - Diversify spot with m7i / c7i / r7i equivalents.
4. **Savings Plans / Reserved Instances** apply only to the always-on roles: control m7i.4xlarge, licence t3.medium, bastion if kept, and DCV if it runs 24×7. Use a Compute Savings Plan rather than standard RIs so the commitment survives an instance-family change. Elastic compute stays on-demand or spot.
5. **Graviton (arm64).** The local image pulled on the dev host is `arm64` [measured: `docker image inspect` → `arm64`, 16.7 GB]. So the pinned `hpretl/iic-osic-tools` is published multi-arch, and the open-source flow *could* run on Graviton (m7g / c7g / r7g).
   - Verify with `docker manifest inspect` for linux/arm64 vs amd64 parity (same tool versions) before relying on it.
   - Graviton is **not usable for commercial EDA** (x86 only) or for FlexLM vendor daemons.
   - The hosting model's catalog has no Graviton entries, so the owner would have to add them.
6. **Storage.**
   - EFS Elastic with lifecycle to EFS-IA after N days [ASSUMPTION: 30] fits releases, which are written once and rarely read.
   - Workareas are metadata-heavy (many small files from PNR / STA reports). If EFS latency hurts, use FSx for OpenZFS, which is cheaper per IOPS for small files, or FSx for NetApp ONTAP with tiering to its capacity pool.
   - Lustre is unnecessary at 629 GB.
   - Run `cbflow flow release cleanup --apply` on a schedule. It keeps current, published, library-tag sources and consumed versions (`flow(release,cleanup,*)`).
7. **gp3 sizing.** gp3 decouples IOPS from size.
   - Control host: 100 GB at baseline 3,000 IOPS, plenty for SQLite.
   - Compute root: 146 GB / 306 GB per the model; docker scratch is 20 GB/job [model:container]. Prefer instance-store NVMe (m7i**d** / c7i**d** / r7i**d**) for scratch when available.
   - Delete-on-termination for compute volumes.
8. **Tool image, 16.7 GB [measured].**
   - Bake it into the ParallelCluster custom AMI (or an EBS snapshot attached at boot). Each elastic node otherwise pulls 16.7 GB per boot, which adds minutes and NAT / transfer cost.
   - Mirror it to ECR with a VPC interface / gateway endpoint so pulls avoid the NAT gateway and Docker Hub rate limits.
   - Re-bake when the pinned digest changes (`cbflow-oss:48`).
9. **NICE DCV** has no licence fee on EC2 [model].
   - Schedule the DCV host off outside working hours with EventBridge Scheduler / Instance Scheduler, e.g. 12 h × 22 days ≈ **264 h / month instead of 730** [ASSUMPTION].
   - Watch for xterms holding jobs open. `srun --pty` keeps the compute node alive; the lsf-manager `watch` reports forgotten sessions (after its Slurm port).
10. **Egress.** Users view pixels (DCV) and HTML (SmartGrid); GDS / releases stay in AWS. Egress is small unless releases are downloaded. Keep tape-out deliveries to one S3 export.
11. **Mail:** SES, no instance.
12. **Bastion:** SSM Session Manager, no instance.

### 9.2 Instance-hours per month (AWS)

730 h = 24 × 365 / 12.

| Role | Type | Mode | h / month |
|---|---|---|---|
| Control / DB (+ slurmctld / dbd) | m7i.4xlarge | always on | 730 |
| Web front end | ALB, or t3.medium | always on | 730 (ALB: hours + LCU) |
| DCV | m7i.4xlarge | scheduled | 264 [ASSUMPTION], or 730 |
| Licence | t3.medium | always on | 730 |
| Bastion | t3.medium | always on, or 0 with SSM | 730 / 0 |
| Compute | m7i.xlarge spot + m7i.2xlarge od | elastic | ≈ passes / month × 25.6 node-h (one job per node), plus boot / idle ≈ jobs × (ResumeTimeout + ScaledownIdletime) [derived] |
| Shared FS | EFS / FSx | always on | 629 GB-month (+ IA share) |
| Backup | AWS Backup | — | 1,258 GB-month |

**Illustration only:** at 4 full passes per project per month [ASSUMPTION] → 40 passes × 25.6 ≈ **1,024 compute node-hours / month**, split by tier at about 70 % od (route / lvs / cts_opt hours) and 30 % spot [derived from §8 wall hours].

### 9.3 On-prem

**Consolidation on a hypervisor.** These can share one or two hypervisors (VMs):
- the web + mail proxy;
- the bastion;
- the licence server;
- the backup orchestrator;
- optionally slurmdbd + MariaDB.

**Keep these off shared hypervisors:**
- **Compute nodes.** Users in the docker group are effectively root (`cbflow-oss:43`); keep them single-purpose and bare-metal.
- **The DCV host.** It needs a GPU / VirtualGL for KLayout and OpenROAD GUIs; GPU passthrough is possible.
- **The control / DB host.** It can be a VM only with local NVMe (no vSAN / NFS-backed datastore) because of SQLite.
- Never put FlexLM on the SmartGrid host (port clash).

**Power.** Switch idle compute nodes off with Slurm power saving (`SuspendProgram` via IPMI / Redfish) out of hours. The DCV host can follow a schedule too.

**HA priority:**
1. NFS (dual controller): every run depends on it.
2. The control / DB host: warm standby plus snapshots.
3. The licence server: three-server quorum only if commercial tools are mission-critical.

DCV and compute are N+1 capacity, not HA.

### 9.4 Prices you must fill in

The tool gives **none**.
- **AWS:** per-hour rates for m7i.4xlarge, m7i.2xlarge, m7i.xlarge (on-demand and spot), t3.medium; ALB hour + LCU; EFS Standard / IA GB-month and Elastic throughput, or FSx OpenZFS / ONTAP capacity + throughput; EBS gp3 GB-month and snapshots; AWS Backup GB-month; ECR storage; NAT gateway hour and GB; SES per 1,000 mails; data-transfer-out per GB; Savings Plan rates; PCS controller hour (if used); Client VPN endpoint hour (if used).
- **On-prem:** server quotes per class (16-thread / 64 GB × 5, 32-thread / 128 GB if ×2), NAS (≥ 629 GB usable, dual controller for HA), backup target (≥ 1,258 GB), hypervisor licences, power and cooling per kW, rack space, NICE DCV on-prem licences (or TurboVNC, free), commercial EDA licences, FlexLM, OS subscriptions, LDAP / IPA.

---

## 10. HA, backup, DR

**SQLite.**
- Nightly `sqlite3 .backup` of every RACE / process / identity / tracker DB, and of MariaDB (slurmdbd), on the control host.
- Plus volume snapshots every 4 h [ASSUMPTION]. Copy off-host (backup NAS / S3 with versioning and Object Lock).
- The identity DB keeps its own 14 daily copies (`flow_registry.tcl:195`).

**Shared FS.**
- NAS snapshots (hourly / daily / weekly) or AWS Backup for EFS / FSx.
- Retention factor 2.0 [model].
- Releases are critical, because they are tape-out data. Replicate them cross-site or cross-region.

**DR (AWS).**
- Restore the control host from an AMI plus the EBS snapshot, and the FS from a backup.
- Infrastructure as code (ParallelCluster config / Terraform) kept in git.
- RPO = snapshot interval; RTO = restore time. Both are open questions for the user.

**Failover of the control host.** Engines in flight die with the host. Runs are resumed with `cbflow run retrace` / `run all` from the restored DB. Note: `workspace create` archives a stale DB, so do not recreate runs.

---

## 11. Security risks found in the code, with fixes

| Risk | Evidence | Fix |
|---|---|---|
| **No auth** on the run-dashboard daemons, per-run dashboard, flow dashboard app, and SmartGrid classic / v2 (high). Anyone who reaches the port acts with the owner's rights; on a shared host, loopback is reachable by every local user. | `global/utils/dashboard/daemon.py:176`, `race_dashboard.py:3069`, `dashboard/app.py:272`, `project_dashboard/daemon.py:185` | Expose only SmartGrid v3 through the proxy. Reach run dashboards only via the proxy with auth (`auth_request` to v3 / SSO), or via per-user SSH tunnels. Disable v2. Users must not have shell access on the control host beyond `cbflow` (use a restricted wrapper), or run the daemons in per-user network namespaces. |
| **docker group ≈ root** on every exec / DCV host (high) | `cbflow-oss:43` | Use rootless podman (`CBFLOW_OSS_ENGINE=podman`) or Apptainer. This also fixes the Slurm cgroup escape. |
| **No container limits** (medium) | `cbflow-oss:48` | Pass `--memory` / `--cpus` from Slurm env; use podman under the Slurm cgroup. |
| **Identity DB in a personal home** (high) | `flow_registry.tcl:194` | Set `CBFLOW_IDENTITY_DB` on local disk, owned by a service account. |
| **SQLite on NFS** (high) | `db.py:25,50` | Local disk only (§6). |
| **Release node runs gate / access checks on the compute node** (high, new finding) | `release_utils.tcl:243,657`, `utils.tcl:1202,1220` | Run release / export nodes locally (§6.2). |
| **`lsf_job_id` never captured**, so no accounting / cancel (medium, new finding) | `race_engine.py:163,1798,2942` | Capture the job id (§7.4). |
| **`CBFLOW_BSUB_CMD` drops all sizing** (medium, new finding) | `launch_utils.tcl:183-184` | Do not use it for Slurm; fix in (b). |
| **Same uid / paths required** (high) | `cbflow-oss:96,102` | LDAP / SSSD; identical mounts. |
| **Hardcoded `/Users/...` paths** (high) | §5 | Site paths via config-manager. |
| **Port-band overlaps** and uid-modulo collisions (medium) | §4 | Separate hosts or move the bands. |
| **v3 `--insecure-lan`** (medium) | `v3/server.py:334` | TLS to the backend; never bind v3 to a routed IP without TLS. |
| **Super-admin setup link** goes to a log under the starting user's home (low) | CLAUDE.md, v3 | Start v3 as the service account; protect `~svc/.cbflow/project-dashboard/<p>/v3.log`. |

---

## 12. Phased rollout

1. **Phase 0: prep (1–2 weeks).**
   - LDAP / SSSD; identical mount points.
   - The owner moves the 7 overlays' paths to `/cbflow/...`, plus the xterm path, `CBFLOW_OSS_PDK_ROOT`, `CBFLOW_IDENTITY_DB`, `flow(smartgrid,state_dir)` and `project(race,db_path)`.
   - Decide podman vs docker.
   - Bake the image into an AMI / local registry.
2. **Phase 1: pilot (2–4 weeks).**
   - 1 control host, 1 DCV host, 1–2 compute nodes (on AWS: a ParallelCluster with `spot` + `od` queues, max 2–4 nodes), NFS / EFS, bastion.
   - Slurm via the **shim (option a)**, including the release-node-local rule and the time / mem conversions.
   - 1–2 projects (opensky_risc as the reference) and 2–3 users.
   - Validate: `srun --x11` xterms on DCV, `*.rusage` sizes vs tiers, publish / approval gates, backups and a restore drill.
3. **Phase 2: native backend (2–3 weeks, in parallel).**
   - `flow(scheduler) slurm`, sacct accounting, scancel, lsfm port, podman, right-sized tiers (§7.6).
   - Then cut a flow release with flow-manager.
4. **Phase 3: production.**
   - All 10 projects and 10 users; licence server and commercial tools; TLS proxy with SSO in front of the run dashboards.
   - Scheduled DCV; Savings Plan for the always-on hosts.
   - HA delta if required.
5. **Phase 4: optimise.**
   - Monthly lsf-manager right-sizing from `sacct`.
   - Release cleanup.
   - Re-run `sa.py size` with real growth and pass counts.

---

## 13. Open questions for the user

1. Storage growth in GB / month. This drives NFS and backup; it is 0 today.
2. Full-flow passes per project per month. This drives the elastic compute hours and the Savings Plan decision.
3. Confirm the medium assumptions: 6 concurrent runs and 8 GUI users.
4. Which commercial EDA tools and how many seats? This drives FlexLM HA and the compute re-measurement; commercial tools also rule out Graviton.
5. AWS region, and whether AWS PCS (managed controller) or ParallelCluster is preferred.
6. RPO / RTO targets, and whether HA is required now or later.
7. Is there an existing corporate SMTP relay, LDAP / AD and VPN to reuse?
8. Should users get a shell on the control host? This decides the run-dashboard auth approach.
9. Docker vs rootless podman / Apptainer on Slurm nodes (security and cgroup enforcement).
10. Stopgap shim first, or go straight to the native Slurm backend?
