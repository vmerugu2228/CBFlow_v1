---
name: software-architect
description: Plan how to host the CBflow application itself, on-prem servers or AWS — how many instances / servers are needed, with which role and size, for the complete application (TLS reverse proxy + SmartGrid v3 + run-dashboard daemons, RACE engines and the SQLite DBs, remote desktop / VNC / NICE DCV hosts for xterms and tool GUIs, compute / exec nodes with docker and the tool image, shared NFS / EFS / FSx storage, SMTP relay, licence server, backup, bastion / VPN), the ports and security groups, the storage layout and the hosting risks found in the code, from measured job peaks and storage plus an owner-editable sizing model. Use when the user asks how to host / deploy / install CBflow for a team, how many servers or EC2 instances it needs, what size, on-prem vs AWS, or for a hosting architecture document. Never provisions anything.
---

# Software architect — hosting CBflow (on-prem / AWS)

Plans the hosting of the CBflow application itself: roles, instance counts and sizes, ports, storage
and risks. It reads the repo (flow_registry.tcl, lsf_config.tcl, cbflow-oss, the project overlays,
.mcp.json), measures this host (`*.rusage` job peaks of the project workareas, `du`, the tool image)
and applies the sizing model `global/config/hosting/v1.0.0/hosting_model.json` (data only, owner-
editable: margins, per-role rules, AWS catalog, on-prem server classes; prices are not included).

**Delegate to the `software-architect` agent** (`.claude/agents/software-architect.md`). It works through
the `cbflow-software-architect` MCP server (`.claude/skills/software-architect/mcp/server.py`, registered
in `.mcp.json`). Pass it what is known: users, projects, concurrent runs, GUI users, target (onprem /
aws), HA, LSF, region, storage growth, email use, commercial EDA. It returns questions for anything
missing, or a ≤ 30-line plan: the instance table, per-role reasoning (every number labelled measured /
repo / input / model) and the risks with file:line.

**Approval.** Nothing is provisioned and no cloud CLI is run. The only write is `report` (the markdown
architecture doc at a path the user names): it previews first; relay the preview, get the user's
approval, then the agent calls it again with `confirm` + `reason`.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md), the
same procedure with the `scripts/sa.py` CLI.
