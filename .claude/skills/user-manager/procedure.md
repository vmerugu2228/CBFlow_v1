# User manager (roles and access)

> **Run rule (highest priority, user 2026-12-06).** Every tool run — timing, synthesis, lint,
> CDC, simulation, floorplan, signoff, including temporary / scratch / exploratory / "quick
> result" runs — is a CBflow run in the project workarea (`<project(workarea_path)>/<block>`):
> its own `uc_<FLOW>_*.tcl` + `bin/cbflow workspace create --config …` + `bin/cbflow run all|stage`
> (`run retrace` to rerun), xterms on. Skill scripts only plan, write user configs, read reports
> and decide; they never launch a tool themselves (no `cbflow-oss exec`, no direct yosys /
> OpenROAD / OpenSTA / verilator / magic / opencdc calls). If a needed analysis has no flow or
> node yet, stop and propose adding it to the flow (cmd-manager / flow-manager, user approval).

Backend: `cbflow flow access` (roles in the site-wide **identity DB** —
`flow(identity,db)` = `~/.cbflow/identity/cbflow_identity.db`, `global/utils/core/identity_db.py`,
shared with SmartGrid v3 — else the fallback `global/config/access/roles.json`; rules in
`global/utils/core/access.py`). `bin/cbflow flow access show` prints the source in use. Helper:
`U=.claude/skills/user-manager/scripts/um.py` (executable; call it from the repo
root). Read [reference.md](reference.md) for the role matrix and rules.

### The identity DB (one identity for web and CLI)
- A CLI user is the uid login; it maps to a SmartGrid account by `users.unix_login` (`whoami` prints the
  link, e.g. `vmerugu -> varun@smartsocs.com`). A login linked to no account holds no role.
- SmartGrid roles map to CLI roles: Super Admin / CAD Manager → `cad_admin`; CAD Member → `viewer` on every
  project; Project Manager → `viewer`; Chip Lead → `chip_lead`; Project Lead → `discipline_lead.<all>`;
  Domain Lead ARCH / RTL / INT → `discipline_lead.RTL`, DV / DFT / PD / AD / AL → the same; Engineer →
  `engineer`; block owner → `block_owner.<b>`. `flow_owner.<D>`, a CLI `viewer` grant and `grant_read`
  are CLI-only memberships (`cli_memberships`). A disabled account holds no CLI role.
- `grant` / `revoke` / `enforce` write the DB: `grant` of a login with no account creates a CLI-only
  placeholder user (`<login>@cli.invalid`, invited, no password — invite them in SmartGrid to sign in);
  `revoke cad_admin` refuses the Super Admin (managed in SmartGrid). Changes are logged in the DB's audit
  table and `<identity DB dir>/CHANGELOG.jsonl`.
- Enforcement settings live in the DB (also editable on the SmartGrid Admin page by the Super Admin).
- `bin/cbflow flow access export [--output F]` writes roles.json from the DB (review / fallback copy);
  `bin/cbflow flow db status | backup` show / back up the DBs.
- Approval gates (SmartGrid requests that gate `cbflow run release`, sign-off, waivers; off / warn /
  enforce per project) are separate from roles: `bin/cbflow flow access gate --kind release --project P
  --block B --exit X` shows what a command would see.

## 0. Who is asking
Start with `bin/cbflow flow access whoami`. What the requester may change:
- **cad_admin:** every role, enforcement, and the access configuration.
- **chip_lead:** the roles of their own project (not chip_lead itself).
- **Anyone else:** read only. Prepare a request for a chip lead or cad_admin
  instead of changing anything.

## 1. Look
```bash
bin/cbflow flow access show [--project P] [--user U]
$U report [--project P]           # users x projects x roles + problems
bin/cbflow flow access check --action <action> --project P [--disc D] [--block B] --user U
bin/cbflow flow access audit [--user U] [--project P] [--decision deny|would-deny]
```
`report` flags:
- logins that don't exist on the host;
- projects without a chip lead or a discipline lead (BTO / MTO then fall to the
  chip lead);
- a single cad_admin.

Explain a denial from the audit line: the action, the roles the user has, the roles
needed, and who holds them.

## 2. Change (dry run first; apply on the requester's yes)
```bash
$U onboard  --user U --project P --role R [--disc D | --block B] --reason "…" [--apply]
$U offboard --user U [--project P] --reason "…" [--apply]      # every role the user holds
bin/cbflow flow access grant|revoke --role R --user U [--project P] [--disc D] [--block B] --reason "…"
```
- **Users:** logins only (`pwd`), or `group:<unix group>`. Never display names.
- **Roles that need a qualifier:** `discipline_lead` needs `--disc`, `block_owner`
  needs `--block`, and `flow_owner` needs `--disc`.
- **Cross-project read:** `grant_read` on project P lets a non-member read P. A
  chip lead grants it.
- **Moving someone between projects:** offboard from the old project, onboard on
  the new one.
- **Every change** is backed up (`global/config/access/backup/`) and logged
  (`global/config/access/CHANGELOG.jsonl`) with who and why.
- **The last cad_admin** can't be removed.

## 3. Enforcement rollout (cad_admin)
A project starts audit-only: denials are logged as `would-deny` and the action
proceeds.
1. `$U readiness --project P [--days 30]`: who would be blocked.
2. Fix the roles (onboard), or confirm those users should be blocked.
3. Turn it on: `bin/cbflow flow access enforce on --project P --reason "…"`. For
   framework actions (flow releases, framework configs, base library tags):
   `enforce on --framework`.
4. Watch `bin/cbflow flow access audit --decision deny --project P` the first days.

Turning it back off is `enforce off`, which is logged.

## Rules
- Never edit `roles.json` by hand or sed. Always go through `cbflow flow access`,
  which applies the permission checks, backup and log.
- Never impersonate users outside the test suite. (`CBFLOW_ACCESS_TEST` is only
  honoured with `CBFLOW_ACCESS_TEST=1`, for tests.)
- A denial is information, not an obstacle. Route the request to the role holder;
  don't work around the gate.
