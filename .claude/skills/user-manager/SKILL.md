---
name: user-manager
description: Manage CBflow people and roles — who holds which role on which project (cad_admin, flow_owner, chip_lead, discipline_lead, block_owner, engineer, viewer, read grants), onboarding and offboarding users, role reviews (missing leads, logins that do not exist, single points of failure), access checks ("can X release BTO on project P?"), the access audit, and the enforcement rollout per project (audit-only → enforced after a readiness check). Use when the user asks to add / remove / move a person, grant or revoke a role, see who has access, why an action was denied, review access, or turn access enforcement on.
---

# User manager (roles and access)

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

**Delegate to the `user-manager` agent** (`.claude/agents/user-manager.md`). It works through the
`cbflow-user-manager` MCP server (`.claude/skills/user-manager/mcp/server.py`, registered in
`.mcp.json`), whose tools do the multi-step work and return compact results, so the conversation stays
small. Pass it the question or change (who has access, why X was denied, onboard / offboard / move a
person, enforcement rollout) with logins, project, role and reason; relay its ≤ 30-line report.

**Approval.** The agent returns "needs approval" with a preview: the exact `cbflow flow access
grant|revoke|enforce` commands and their predicted outcome. Ask the user; when they approve, resume the
same agent (SendMessage) with their words. It then calls the tool with `confirm=true,
reason=<their words>`. No role or enforcement setting changes without that.

Rules the agent follows (details in the agent file):
- Every change goes through `cbflow flow access` (permission check, CHANGELOG). Roles live in the
  site-wide identity DB shared with SmartGrid v3 (`flow(identity,db)`, `core/identity_db.py`;
  SmartGrid roles map to CLI roles, the CLI user is the account's `unix_login`); `roles.json` is only the
  fallback without the DB and an export (`cbflow flow access export`). Neither is edited by hand or sed;
  the last cad_admin is never removed; the Super Admin is managed in SmartGrid.
- Logins only (or `group:<unix group>`), never display names; never impersonate users.
- Only cad_admin changes every role and enforcement; a chip lead changes their own project's roles;
  anyone else gets a request to route to them. A denial is information, not an obstacle.
- Enforcement goes on per project only after a readiness check.

Without the MCP server (not registered or not approved yet), follow [procedure.md](procedure.md)
(the full step-by-step procedure with the scripts) and [reference.md](reference.md).
