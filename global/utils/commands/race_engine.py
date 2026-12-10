#!/usr/bin/env python3
"""
RACE — Python-native DAG executor replacing GNU Make.

Features:
  - DAG built from node_configs (stages, subnodes, dependencies)
  - SQLite status tracking (job history, runtime, exit codes, LSF job IDs)
  - Smart retrace (invalidate + downstream propagation)
  - Parallel-ready dispatch (independent subnodes)
  - 4 launch modes: local, xterm, LSF batch, LSF+xterm
  - Error halt with structured reporting
  - SQLite-only status tracking (no .stamps files)

Usage:
  engine = RaceEngine(run_dir, flow_type, env_vars)
  engine.initialize()
  engine.execute('all')                     # Run complete flow
  engine.execute('place1')                  # Run single stage
  engine.retrace(from_stage='cts1')         # Smart retrace
  engine.status()                           # Query status
"""

import os
import re
import sys
import json
import time
import socket
import sqlite3
import subprocess
import signal
import threading
from pathlib import Path
from datetime import datetime
from typing import Optional

import logging

# Sole entry point for cascade-resolved config. No regex parsing of *_config.tcl
# allowed in this module — every key the engine reads goes through require() /
# optional(), and missing required keys error with the contributing source files
# named.
import cbflow_config as _cfg
import config_validator as _cfg_validator
logger = logging.getLogger('cbflow.engine')


# _sqlite_connect lives in core/db.py — one implementation, imported
# from both engine + dashboard. Pre-fix the two sides each carried a
# 45-line mirror that drifted silently when either was tuned (log
# level, PRAGMA set, retry policy). Keep the local name as a thin
# alias so existing call sites don't need touching.
try:
    from core.db import sqlite_connect as _sqlite_connect
except ImportError:
    # Development import — PD/utils may not be on sys.path yet.
    import os as _os_db, sys as _sys_db
    _utils_dir_db = _os_db.path.dirname(_os_db.path.dirname(_os_db.path.abspath(__file__)))
    if _utils_dir_db not in _sys_db.path:
        _sys_db.path.insert(0, _utils_dir_db)
    from core.db import sqlite_connect as _sqlite_connect


# ═══════════════════════════════════════════════════════════════════════════════
# DAG NODE
# ═══════════════════════════════════════════════════════════════════════════════


# ── LSF accounting (lsf-manager data) ───────────────────────────────────────
_LSF_UNIT_MB = {'K': 1 / 1024, 'KB': 1 / 1024, 'M': 1, 'MB': 1, 'G': 1024, 'GB': 1024, 'T': 1024 * 1024, 'TB': 1024 * 1024}


def _lsf_mem_mb(v):
    """'3.2 Gbytes' / '512 Mbytes' / '1.5G' / '2048' (MB) -> MB, or None."""
    m = re.match(r'\s*([\d.]+)\s*([KMGT]?B?)(?:ytes)?', str(v or ''), re.I)
    if not m:
        return None
    return round(float(m.group(1)) * _LSF_UNIT_MB.get(m.group(2).upper() or 'MB', 1), 1)


def _lsf_seconds(v):
    m = re.match(r'\s*([\d.]+)', str(v or ''))
    return float(m.group(1)) if m else None


def parse_bjobs_json(text):
    """bjobs -o '...' -json output -> accounting dict ({} when unusable)."""
    try:
        rec = (json.loads(text).get('RECORDS') or [{}])[0]
    except (ValueError, AttributeError):
        return {}
    out = {'mem_peak_mb': _lsf_mem_mb(rec.get('MAX_MEM')), 'cpu_time_sec': _lsf_seconds(rec.get('CPU_USED')),
           'walltime_sec': _lsf_seconds(rec.get('RUN_TIME')), 'requested_mem_mb': _lsf_mem_mb(rec.get('MEMLIMIT')),
           'exec_host': (rec.get('EXEC_HOST') or '').split(':')[0] or None}
    try:
        out['requested_cpu'] = int(rec.get('NALLOC_SLOT') or 0) or None
    except ValueError:
        out['requested_cpu'] = None
    return {k: v for k, v in out.items() if v is not None}


def parse_bacct(text):
    """bacct -l <id> output -> accounting dict (MAX MEM, CPU_T, run time)."""
    out = {}
    m = re.search(r'MAX MEM:\s*([\d.]+\s*\w+)', text)
    if m:
        out['mem_peak_mb'] = _lsf_mem_mb(m.group(1))
    m = re.search(r'^\s*CPU_T\s+WAIT\s+TURNAROUND.*\n\s*([\d.]+)\s+[\d.]+\s+[\d.]+', text, re.M)
    if m:
        out['cpu_time_sec'] = float(m.group(1))
    m = re.search(r'Completed <\w+>.*?(?:run time|RUN_TIME)[^\d]*([\d.]+)', text, re.S)
    if m:
        out['walltime_sec'] = float(m.group(1))
    return out


def lsf_job_accounting(job_id):
    """Accounting of a finished LSF job ({} without LSF / record)."""
    import shutil
    if not job_id or not shutil.which('bjobs'):
        return {}
    try:
        r = subprocess.run(['bjobs', '-o', 'max_mem cpu_used run_time memlimit nalloc_slot exec_host', '-json', str(job_id)],
                           capture_output=True, text=True, timeout=20)
        acct = parse_bjobs_json(r.stdout) if r.returncode == 0 else {}
        if 'mem_peak_mb' not in acct and shutil.which('bacct'):
            r = subprocess.run(['bacct', '-l', str(job_id)], capture_output=True, text=True, timeout=30)
            acct.update({k: v for k, v in parse_bacct(r.stdout).items() if k not in acct})
        return acct
    except (OSError, subprocess.SubprocessError):
        return {}

class Job:
    """A single executable unit — corresponds to a subnode handler invocation."""

    READY = 'READY'
    PENDING = 'PENDING'
    RUNNING = 'RUNNING'
    DONE = 'DONE'
    FAIL = 'FAIL'
    INVALIDATED = 'INVALIDATED'
    BYPASSED = 'BYPASSED'
    FORCE_VALIDATED = 'FORCE_VALIDATED'
    # BYPASSED_BY_DECISION: a stage was NOT selected by its decision-node
    # ancestor's outcome. Distinct from user-triggered BYPASSED so retrace
    # can treat the two differently (user bypass stays; decision bypass
    # re-evaluates when the decision ancestor is retraced).
    BYPASSED_BY_DECISION = 'BYPASSED_BY_DECISION'

    def __init__(self, name: str, stage: str, subnode: str, command: str,
                 job_type: str = 'subnode', resource_tier: str = 'S'):
        self.name = name              # e.g., "synthesis1_run"
        self.stage = stage            # e.g., "synthesis1"
        self.subnode = subnode        # e.g., "run"
        self.command = command        # tclsh handler.tcl subnode pwd stage
        self.job_type = job_type      # 'subnode' or 'stage' (sentinel)
        self.resource_tier = resource_tier
        self.deps = []                # list of Job names this depends on
        self.status = Job.READY
        self.start_time = None
        self.end_time = None
        self.exit_code = None
        self.lsf_job_id = None
        self.pid = None

    # Shared definition — core.db.COMPLETED_STATES (also used by the
    # status / list-nodes displays).
    from core.db import COMPLETED_STATES

    @property
    def is_completed(self):
        return self.status in Job.COMPLETED_STATES

    def is_ready(self, completed_jobs: set) -> bool:
        """True if all dependencies are satisfied.

        Any status in COMPLETED_STATES counts as satisfied for downstream
        readiness — including BYPASSED_BY_DECISION — so a chain downstream
        of a decision's non-taken branch unblocks naturally without
        rewriting the DAG at runtime.
        """
        if self.status not in (Job.READY, Job.INVALIDATED):
            return False
        return all(dep in completed_jobs for dep in self.deps)


# ═══════════════════════════════════════════════════════════════════════════════
# DAG BUILDER
# ═══════════════════════════════════════════════════════════════════════════════

class DagBuilder:
    """Builds job DAG from node_config.tcl files."""

    def __init__(self, run_dir: str, flow_type: str, env_vars: dict):
        self.run_dir = run_dir
        self.flow_type = flow_type
        self.env_vars = env_vars

    def build(self) -> tuple:
        """Returns (jobs_dict, stage_order) where jobs_dict maps name→Job.

        Merges two sources:
          1. Base stages from node_config.tcl (flow-level, never changes)
          2. Custom nodes from $run_dir/setup/runtime_flow_config.tcl (run-level)
        """
        cfg = self._resolve_config()
        if not cfg:
            return {}, []
        self._resolved_cfg = cfg  # stored for _resolve_dynamic_subnodes

        # Fail fast on missing cascade-required keys. These have documented
        # defaults in flow_config.tcl and may be overridden in user_config.tcl
        # — if a deploy commented them out or the cascade didn't run, the
        # engine refuses to start instead of guessing.
        for required in ('flow(use_lsf)', 'flow(use_xterm)', 'flow(test_mode)',
                         'flow(dispatcher)'):
            _cfg.require(cfg, required)

        # Pre-flight validation of the flow(mandatory_vars,*) contract declared
        # in flow_config.tcl. Runs before DAG assembly, before any work/
        # directory is created — a broken cascade fails here with every missing
        # key named at once (not one-by-one as require() would).
        _cfg_validator.assert_mandatory_vars(cfg, self.flow_type)

        stages = _cfg.require_list(cfg, 'stages')

        stage_deps = {}
        subnodes = {}
        for stage in stages:
            stage_deps[stage] = cfg.get(f'dependencies,{stage}', '').split()
            subs_str = cfg.get(f'subnodes,{stage}', '')
            if subs_str:
                subs = subs_str.split()
                if subs == ['dynamic']:
                    subs = self._resolve_dynamic_subnodes(stage)
                subnodes[stage] = subs

        # Store node_types and tool_info from resolved config
        self._node_types = {}
        self._stage_types = {}
        for stage in stages:
            nt = cfg.get(f'node_types,{stage}', '')
            if nt:
                self._node_types[stage] = nt
            st = cfg.get(f'stage_types,{stage}', '')
            if st:
                self._stage_types[stage] = st

        # ── Decision stages ──────────────────────────────────────────────────
        # A stage with `stage_types,<s> == "decision"` declares an outcome set
        # and a per-outcome next-stage list. At DAG build time the next-stage
        # edges are STILL present in `dependencies,*` — they must be, because
        # the DAG is static. The runtime hook (_resolve_decision in the
        # executor) decides WHICH downstream chain stays active and marks the
        # others BYPASSED_BY_DECISION.
        self._decision_outcomes = {}   # stage → [outcome keys]
        self._decision_next = {}       # stage → {outcome: [next_stages]}
        self._decision_source = {}     # stage → 'file' | 'exit_code' | 'metric'
        self._decision_default = {}    # stage → fallback outcome if source missing
        for stage in stages:
            if self._stage_types.get(stage) != 'decision':
                continue
            outcomes_raw = cfg.get(f'decision_outcomes,{stage}', '').strip()
            if not outcomes_raw:
                raise _cfg.ConfigError(
                    f'decision_outcomes,{stage}', cfg)
            outcomes = outcomes_raw.split()
            self._decision_outcomes[stage] = outcomes
            next_map = {}
            for oc in outcomes:
                next_map[oc] = cfg.get(f'decision_next,{stage},{oc}', '').split()
            self._decision_next[stage] = next_map
            self._decision_source[stage] = cfg.get(
                f'decision_source,{stage}', 'file')
            self._decision_default[stage] = cfg.get(
                f'decision_default,{stage}', outcomes[0] if outcomes else '')

        self._tool_info = {
            'vendor': cfg.get('tool,vendor', ''),
            'name': cfg.get('tool,name', ''),
            'version': cfg.get('tool,version', ''),
        }
        # Re-resolve vendor when user overrode tool,name (vendor may be stale from default tool)
        default_tool = cfg.get('default_tool', '')
        if (self._tool_info['name'] and default_tool
                and self._tool_info['name'] != default_tool):
            import re as _re
            # Per-discipline configs live under the discipline root
            # (flow(discipline_dir,<flow(discipline,<FLOW>)>)).
            from core import registry
            flow_dir = registry.discipline_dir(registry.flow_discipline(self.flow_type))
            cfg_ver = self.env_vars.get('FLOW_CONFIG_VERSION') or \
                registry.config_version('FLOW_CONFIG_VERSION')
            tool_cfg = os.path.join(flow_dir, 'config', 'flow', cfg_ver,
                                    'node_configs', '{}_{}_config.tcl'.format(
                                        self.flow_type, self._tool_info['name']))
            if os.path.isfile(tool_cfg):
                with open(tool_cfg, 'r') as _tcf:
                    for _line in _tcf:
                        _m = _re.search(r'tool,vendor["\s]+["\s]*([^"}\s]+)', _line)
                        if _m:
                            self._tool_info['vendor'] = _m.group(1)
                            logger.info("Auto-resolved vendor from %s: %s",
                                       os.path.basename(tool_cfg), self._tool_info['vendor'])
                            break

        if not self._tool_info['vendor'] or not self._tool_info['name']:
            logger.error("tool,vendor and tool,name must be set in config — "
                         "no defaults. Check flow_config.tcl or user_config.tcl.")
            raise ValueError("Missing required config: tool,vendor and tool,name")

        resource_map = self._parse_resource_map(cfg, stages)
        default_tier = self._default_tier(cfg)

        # Merge custom nodes from run-level runtime config
        custom_nodes, custom_deps = self._load_runtime_custom_nodes()
        self._custom_node_types = {}  # custom node name → base handler name
        for name, info in custom_nodes.items():
            if name not in stages:
                dep = info.get('dependency', '')
                if dep and dep in stages:
                    idx = stages.index(dep) + 1
                    stages.insert(idx, name)
                else:
                    stages.append(name)
                stage_deps[name] = dep.split() if dep else []
                # Tier resolution for custom nodes:
                #   1. runtime_flow_config explicit resource_tier
                #   2. base-stage flow_mapping (via node type — e.g. custom
                #      "place2" inherits from PNR place tier)
                #   3. site default_queue_type
                # Prevents silent tier drift where a custom node gets 'M' even
                # though its base stage is mapped to L/XL.
                base_type = info.get('type', '')
                base_stage_tier = None
                if base_type:
                    type_base = re.sub(r'\d+$', '', base_type)
                    for existing_stage in stages:
                        if existing_stage != name and existing_stage.rstrip('0123456789') == type_base:
                            base_stage_tier = resource_map.get(existing_stage)
                            if base_stage_tier:
                                break
                resource_map[name] = (info.get('resource_tier')
                                      or base_stage_tier
                                      or default_tier)

                # Resolve subnodes: find base node type, inherit its subnodes
                node_type = info.get('type', '')
                type_base = re.sub(r'\d+$', '', node_type) if node_type else ''
                if node_type:
                    self._custom_node_types[name] = type_base

                # Derive dynamic types from config (stages with subnodes = {dynamic})
                dynamic_types = set()
                for k, v in cfg.items():
                    if k.startswith('subnodes,') and v.strip() == 'dynamic':
                        # Extract stage base type (e.g., timing1 → timing)
                        stage_name = k.split(',')[1]
                        # No more rstrip-the-digits guess — if a dynamic stage
                        # made it here, the runtime_flow_config must have
                        # declared its type explicitly. Resolver sources that
                        # file; missing means truly unset, which is a bug.
                        stage_type = _cfg.require(cfg, f'stages,{stage_name},type')
                        dynamic_types.add(stage_type)
                if type_base in dynamic_types:
                    # Always resolve independently — each node gets its own scenarios
                    subnodes[name] = self._resolve_dynamic_subnodes(name)
                else:
                    # Non-dynamic: inherit subnodes from base node of same type
                    base_subs = None
                    for existing in stages:
                        if existing != name and existing.rstrip('0123456789') == type_base:
                            base_subs = subnodes.get(existing)
                            break
                    # `subs_str` was previously only assigned in the else
                    # branch, so falling through the base_subs branch hit
                    # a NameError on the `if subs_str:` below → engine
                    # init crashed for every add-node call whose base
                    # stage already had resolved subnodes. Initialize
                    # here so both branches leave the flag well-defined.
                    subs_str = ''
                    if base_subs:
                        subnodes[name] = list(base_subs)
                    else:
                        # No base node found — read from resolved config
                        subs_str = cfg.get(f'subnodes,{name}', '')
                    if subs_str:
                        subs = subs_str.split()
                        if subs == ['dynamic']:
                            subnodes[name] = self._resolve_dynamic_subnodes(name)
                        else:
                            subnodes[name] = subs
                    elif not base_subs and cfg.get(f'stage_types,{name}', ''):
                        # No base node and no <flow>(subnodes,<name>): a
                        # node declared with a stage type needs its subnode
                        # list in config — no guessed standard pattern.
                        raise _cfg.ConfigError(f'subnodes,{name}', cfg)
                    # else: leaf custom node — no subnodes

                logger.info(f"Custom node: {name} (type={node_type}, dep={dep}, subs={subnodes.get(name, [])})")

        # Parse subnode-level dependencies from resolved config
        sub_deps = {}
        for stage in stages:
            for sn in subnodes.get(stage, []):
                dep_key = f'subnode_dependencies,{stage},{sn}'
                if dep_key in cfg and cfg[dep_key]:
                    sub_deps[f'{stage}_{sn}'] = [f'{stage}_{d}' for d in cfg[dep_key].split()]

        # Auto-generate parallel deps for dynamic subnodes (MMMC scenarios)
        # Pattern: setup has no deps, each scenario depends on setup,
        #          validate depends on all scenarios, finish depends on validate
        _STANDARD_SUBS = {'setup', 'run', 'validate', 'finish'}
        for stage in stages:
            stage_subs = subnodes.get(stage, [])
            scenarios = [s for s in stage_subs if s not in _STANDARD_SUBS]
            if scenarios and 'setup' in stage_subs and 'validate' in stage_subs:
                # Check if this stage already has subnode_deps defined
                has_deps = any(f'{stage}_{sn}' in sub_deps for sn in stage_subs)
                if not has_deps:
                    sub_deps[f'{stage}_setup'] = []
                    for sc in scenarios:
                        sub_deps[f'{stage}_{sc}'] = [f'{stage}_setup']
                    sub_deps[f'{stage}_validate'] = [f'{stage}_{sc}' for sc in scenarios]
                    sub_deps[f'{stage}_finish'] = [f'{stage}_validate']

        jobs = {}
        stage_order = stages

        for stage in stages:
            stage_subnodes = subnodes.get(stage, [])
            stage_dep_jobs = stage_deps.get(stage, [])

            # Leaf node — no subnodes, stage executes directly
            if not stage_subnodes:
                # Extract the input type from stage name (rtl1 → rtl)
                input_type = stage.rstrip('0123456789')
                cmd = self._build_command(stage, input_type)
                # Honor site default_queue_type; hardcoded 'S' would mask a
                # site's chosen default (e.g. 'L' for compute-heavy shops).
                tier = resource_map.get(stage, default_tier)
                job = Job(stage, stage, input_type, cmd,
                          job_type='stage', resource_tier=tier)
                for dep_stage in stage_dep_jobs:
                    job.deps.append(dep_stage)
                jobs[stage] = job
                continue

            # Stage with subnodes — standard processing
            prev_subnode_name = None
            has_subnode_deps = any(f'{stage}_{sn}' in sub_deps for sn in stage_subnodes)

            for subnode in stage_subnodes:
                job_name = f'{stage}_{subnode}'
                cmd = self._build_command(stage, subnode)
                # Same default_tier logic as leaf branch — do not hardcode 'M',
                # honor lsf(default_queue_type) from the cascade.
                tier = resource_map.get(stage, default_tier)

                job = Job(job_name, stage, subnode, cmd,
                          job_type='subnode', resource_tier=tier)

                if has_subnode_deps and job_name in sub_deps:
                    for dep in sub_deps[job_name]:
                        job.deps.append(dep)
                    if not job.deps:
                        for dep_stage in stage_dep_jobs:
                            job.deps.append(dep_stage)
                else:
                    if prev_subnode_name is None:
                        for dep_stage in stage_dep_jobs:
                            job.deps.append(dep_stage)
                    else:
                        job.deps.append(prev_subnode_name)

                jobs[job_name] = job
                prev_subnode_name = job_name

            # Stage sentinel job (marks stage complete in DB)
            sentinel = Job(stage, stage, '_sentinel', '',
                           job_type='stage', resource_tier='S')
            if has_subnode_deps:
                for sn in stage_subnodes:
                    sentinel.deps.append(f'{stage}_{sn}')
            elif prev_subnode_name:
                sentinel.deps.append(prev_subnode_name)
            jobs[stage] = sentinel

        return jobs, stage_order

    def _resolve_config(self) -> dict:
        """Run the cascade resolver and return the resolved key→value dict.

        The resolver enforces a schema version; an unfamiliar version is a hard
        error (Tcl/Python out of sync). The result is cached per-process by
        cbflow_config, keyed on (flow_type, run_dir) with mtime invalidation
        on user_config.tcl / runtime_flow_config.tcl.
        """
        return _cfg.load_resolved_config(self.flow_type, self.run_dir,
                                         env=self.env_vars)

    def _resolve_dynamic_subnodes(self, stage: str) -> list:
        """Resolve dynamic subnodes for per-scenario/per-corner stages.

        Uses resolved config from _resolve_config() — no regex on file text.
        The fan-out kind is declared per stage by
        `<flow>(subnodes,<stage>,dynamic_kind)`:
          rc_corner → per-RC-corner (from rc_corner_list)
          scenario  → per-MMMC-scenario (override / user_config / scenario set)
        """
        cfg = self._resolved_cfg
        kind = self._dynamic_kind(stage)

        # ── dynamic per RC corner ──
        if kind == 'rc_corner':
            # From resolved config (rc_corner_list set by mmmc_config via [lsort [array names rc_corners]])
            rc_list = cfg.get('rc_corner_list', '')
            if rc_list:
                corners = rc_list.split()
                return ['setup'] + corners + ['validate', 'finish']
            logger.error(f"No rc_corner_list found for dynamic rc_corner stage {stage}")
            return []

        # ── dynamic per MMMC scenario ──
        flow_array = self.flow_type.lower()
        scenarios = []

        def _add(value):
            for s in (value or '').split():
                if s not in scenarios:
                    scenarios.append(s)

        # Priority 1: Per-node override — setup/override_config.<stage>.tcl.
        # Evaluated by Tcl (preview_user_config), not regex-scanned. The
        # analysis roles match the resolver's mmmc_node emission (setup, hold).
        override_file = os.path.join(self.run_dir, 'setup', f'override_config.{stage}.tcl')
        if os.path.exists(override_file):
            ovr = _cfg.preview_user_config(override_file)
            for role in ('setup', 'hold'):
                _add(ovr.get(f'{flow_array}(mmmc,{role}_scenarios)'))

        # Priority 2: Generic scenarios from the cascade (user_config) —
        # sta(mmmc,setup_scenarios) / sta(mmmc,hold_scenarios)
        if not scenarios:
            for role in ('setup', 'hold'):
                _add(cfg.get(f'mmmc,{role}_scenarios'))

        # Priority 3: scenario set from node config (required)
        if not scenarios:
            scenario_set = _cfg.require(cfg, 'mmmc,scenario_set')
            set_scenarios = cfg.get(f'mmmc_scenario_set,{scenario_set}', '')
            if set_scenarios:
                scenarios = set_scenarios.split()

        if scenarios:
            return ['setup'] + scenarios + ['validate', 'finish']

        logger.error(f"No MMMC scenarios resolved for dynamic stage {stage}")
        return []

    _DYNAMIC_KINDS = ('rc_corner', 'scenario')

    def _dynamic_kind(self, stage: str) -> str:
        """`<flow>(subnodes,<stage>,dynamic_kind)` for a {dynamic} stage. A
        custom node (add-node) inherits the kind of the configured stage of
        its node type. Raises ConfigError when undeclared."""
        cfg = self._resolved_cfg
        key = f'subnodes,{stage},dynamic_kind'
        kind = cfg.get(key, '')
        if not kind:
            type_base = getattr(self, '_custom_node_types', {}).get(stage)
            if type_base:
                for k, v in cfg.items():
                    if (k.startswith('subnodes,') and k.endswith(',dynamic_kind')
                            and re.sub(r'\d+$', '', k.split(',')[1]) == type_base):
                        kind = v
                        break
        if not kind:
            raise _cfg.ConfigError(key, cfg)
        if kind not in self._DYNAMIC_KINDS:
            raise ValueError(f"{self.flow_type.lower()}({key}) = {kind!r} — "
                             f"expected one of {', '.join(self._DYNAMIC_KINDS)}")
        return kind

    def _load_runtime_custom_nodes(self) -> tuple:
        """Load custom nodes added by `cbflow run add-node` / `create-branch`.

        Source of truth is `setup/runtime_flow_config.tcl`. The resolver
        sources it, so every custom node appears in the resolved cfg as
        flow-array entries `stages,<name>,type|dependencies|branch_key`.
        No regex pass on the raw file — the cascade does it.

        Returns: (custom_nodes_dict, custom_deps_dict)
        """
        custom_nodes = {}
        custom_deps = {}
        cfg = getattr(self, '_resolved_cfg', None) or self._resolve_config()

        # Recognized per-custom-node config keys. `resource_tier` was
        # missing here — the tier cascade in _build_resource_map declares
        # step 1 = "explicit runtime_flow_config resource_tier", but the
        # loader never surfaced the key, so step 1 was dead code and any
        # `cbflow run add-node --node place2 --resource-tier XL` silently
        # fell through to base-stage inheritance or default_tier.
        _NODE_KEYS = ('type', 'dependencies', 'branch_key', 'resource_tier')

        names = set()
        for key in cfg:
            # stages,<name>,<attr>
            if key.startswith('stages,') and ',' in key[len('stages,'):]:
                rest = key[len('stages,'):]
                comma = rest.find(',')
                if comma > 0 and rest[comma + 1:] in _NODE_KEYS:
                    names.add(rest[:comma])

        for name in names:
            node_type = _cfg.optional(cfg, f'stages,{name},type') or ''
            dep       = _cfg.optional(cfg, f'stages,{name},dependencies') or ''
            branch    = _cfg.optional(cfg, f'stages,{name},branch_key') or ''
            tier      = _cfg.optional(cfg, f'stages,{name},resource_tier') or ''
            custom_nodes[name] = {
                'type': node_type,
                'dependency': dep,
                'branch_key': branch,
                'resource_tier': tier,
            }
            custom_deps[name] = dep.split() if dep else []

        return custom_nodes, custom_deps

    def _parse_subnode_dependencies(self, config: str, stages: list, subnodes: dict) -> dict:
        """Parse subnode_dependencies from config for parallel subnode support."""
        sub_deps = {}
        for stage in stages:
            for subnode in subnodes.get(stage, []):
                key = f'subnode_dependencies,{stage},{subnode}'
                m = re.search(rf'{re.escape(key)}\s+\{{([^}}]*)\}}', config)
                if m:
                    dep_list = m.group(1).split()
                    sub_deps[f'{stage}_{subnode}'] = [f'{stage}_{d}' for d in dep_list]
        return sub_deps

    def _parse_resource_map(self, cfg: dict, stages: list) -> dict:
        """Map stages to resource tiers via lsf(flow_mapping,<flow>,<stage>)
        keys emitted by the resolver from tool_launch_config.tcl.

        Stages not listed in tool_launch_config legitimately have no per-stage
        tier (a global lsf default applies at submit time) — `optional()`
        returning None is fine here, not a fallback for a missing required key.
        """
        resource_map = {}
        flow_lower = self.flow_type.lower()
        for stage in stages:
            stage_base = stage.rstrip('0123456789')
            tier = _cfg.optional(cfg, f'lsf(flow_mapping,{flow_lower},{stage_base})')
            if tier:
                resource_map[stage] = tier
        return resource_map

    def _default_tier(self, cfg: dict) -> str:
        """Site-wide default LSF tier used when a stage has no explicit
        flow_mapping. Resolves lsf(default_queue_type) from the cascade
        (lsf_config.tcl) — required whenever the flow's config tree ships
        an LSF config; no built-in tier. A discipline with no lsf(*) config
        at all (DFT/DV/RTL today) gets None: the tier is unknown and is
        recorded as NULL — the LSF submit path (launch_utils) errors if a
        queue is actually needed.
        Centralized so subnode / leaf / custom-node seeding all agree."""
        if not any(k.startswith('lsf(') for k in cfg):
            return None
        return _cfg.require(cfg, 'lsf(default_queue_type)')

    def _build_command(self, stage: str, subnode: str) -> str:
        """Build the tclsh handler invocation command.
        Tool info and node_types set by _resolve_config() in build().

        Handler lookup is discipline-aware: the current flow's discipline
        (from flow(discipline,<FLOW>) in flow_config.tcl) picks the right
        root deterministically, instead of scanning every discipline and
        taking first-hit. This prevents a name collision between two
        disciplines' handlers from silently picking the wrong tree.

        Fallback order (only if the discipline-specific root doesn't have
        the handler, or the discipline map has no entry for this flow):
          1. $CBFLOW_CORE_DIR (PD tree — historical default)
          2. any other CBFLOW_<X>_DIR sibling tree

        Note: FLOW_DIR = umbrella root after the cbflow_global utils-refactor
        — too shallow to host cmds/ directly; use CBFLOW_CORE_DIR for PD.
        """
        flow_dir = self.env_vars.get('CBFLOW_CORE_DIR', '') or \
                   self.env_vars.get('FLOW_DIR', '')

        tool_vendor = self._tool_info['vendor']
        tool_name = self._tool_info['name']
        tool_version = self._tool_info['version']

        # For custom nodes (e.g., synthesis2_xyz), use the stored base type
        custom_types = getattr(self, '_custom_node_types', {})
        handler_base = custom_types.get(stage) or self._node_types.get(stage, stage.rstrip('0123456789'))
        handler_rel = os.path.join('cmds', self.flow_type,
                                   tool_vendor, tool_name, tool_version,
                                   f'{handler_base}_subnode_handler.tcl')

        # Look up the discipline that owns this flow, and try its root FIRST.
        # This is the deterministic case — DFT_INSERT should search DFT/, not
        # any-tree-that-happens-to-have-a-matching-handler.
        _framework_roots = {
            'CBFLOW_CORE_DIR', 'CBFLOW_ROOT', 'CBFLOW_GLOBAL_DIR',
        }
        _env_pool = dict(os.environ)
        _env_pool.update(self.env_vars or {})

        # The flow's discipline must be declared in flow_registry.tcl
        # (flow(discipline,<FLOW>)) — get_flow_discipline raises otherwise;
        # there is no PD default.
        from tcl_config_parser import get_flow_discipline
        from core import registry
        discipline = get_flow_discipline(self.flow_type).upper()
        preferred_root = _env_pool.get(registry.discipline_env_var(discipline), '')

        roots = []
        if preferred_root:
            roots.append(preferred_root)
        # Then PD (flow_dir) as fallback if it wasn't already preferred
        if flow_dir and flow_dir not in roots:
            roots.append(flow_dir)
        # Then any other sibling discipline roots (safety net for
        # cross-discipline handler reuse during migration).
        for name, val in _env_pool.items():
            if not (name.startswith('CBFLOW_') and name.endswith('_DIR')):
                continue
            if name in _framework_roots:
                continue
            if val and val not in roots:
                roots.append(val)

        handler = ''
        for root in roots:
            cand = os.path.join(root, handler_rel)
            if os.path.exists(cand):
                handler = cand
                break
        if not handler:
            # Fall back so the engine reports a useful error rather than ''.
            handler = os.path.join(flow_dir, handler_rel)

        return f'tclsh "{handler}" {subnode} "{self.run_dir}" {stage}'


# ═══════════════════════════════════════════════════════════════════════════════
# STATUS DATABASE
# ═══════════════════════════════════════════════════════════════════════════════

class StatusDB:
    """SQLite database for job status tracking.

    DB is stored in the RACE area: $project(race,db_path)/$project/$domain/$flow/<run>_<user>_<uid>.db
    Example: /proj/phoenix/race_db/phoenix/PD/SYNTH_PNR/P0_run_SYNTH_PNR_test1_vmerugu_a3f2b1.db

    A pointer file (.race_db_pointer) in the run_dir stores the absolute path
    to the DB in the race area — used by dashboard and other tools to locate it.

    UID is a 6-char hex derived from run_dir absolute path — unique per run,
    deterministic (same run_dir always produces same UID).

    Falls back to local $run_dir/.race_<name>.db only if race area not configured.
    """

    # Pointer file stored in run_dir that contains absolute path to DB
    DB_POINTER_FILE = '.race_db_pointer'

    def __init__(self, run_dir: str, project_name: str = '', domain: str = 'PD',
                 flow_type: str = '', run_name: str = '', user: str = '',
                 db_base_path: str = ''):
        import hashlib
        self.run_dir = run_dir
        # Generate deterministic 6-char UID from run_dir absolute path
        uid = hashlib.md5(os.path.abspath(run_dir).encode()).hexdigest()[:6]
        user = user or os.environ.get('USER', 'unknown')
        db_filename = self.db_filename(run_dir, user)

        # Priority 1: Check existing pointer file (for reconnect/resume)
        pointer_path = os.path.join(run_dir, self.DB_POINTER_FILE)
        if os.path.exists(pointer_path):
            try:
                with open(pointer_path) as f:
                    stored_path = f.read().strip()
                if stored_path and os.path.exists(stored_path):
                    self.db_path = stored_path
                    self._init_db()
                    return
            except (OSError, IOError):
                pass

        # Priority 2: Race area (from project config — mandatory per
        # _resolve_db_path, so a missing db_base_path here means someone
        # bypassed the resolver. Fall back to local DB only in that case;
        # normal engine startup will always pass a validated path).
        if db_base_path:
            db_dir = os.path.join(db_base_path, project_name, domain, flow_type)
            try:
                os.makedirs(db_dir, exist_ok=True)
            except OSError as e:
                raise RuntimeError(
                    f"Cannot create race DB directory '{db_dir}': {e}. "
                    f"Check that project(race,db_path)='{db_base_path}' is "
                    f"writable by user '{os.environ.get('USER', '?')}'.")
            self.db_path = os.path.join(db_dir, db_filename)
            # Write pointer file in run_dir for other tools to find the DB
            self._write_pointer(pointer_path, self.db_path)
        else:
            # Legacy fallback (dashboard/tools that construct StatusDB
            # directly without going through the engine's resolver).
            self.db_path = os.path.join(run_dir, f'.race_{db_filename}')

        # Backward compat: if old DB exists locally, use it (avoid losing state)
        old_path = os.path.join(run_dir, f'.race_{run_name}_{uid}.db') if run_name else ''
        if old_path and os.path.exists(old_path) and not os.path.exists(self.db_path):
            self.db_path = old_path

        self._init_db()

    @staticmethod
    def db_filename(run_dir: str, user: str = '') -> str:
        """Race-area DB file name for a run dir: <run_dir_name>_<user>_<uid>.db
        (uid = 6-char md5 of the absolute run dir path — deterministic, so a
        run re-created at the same path maps to the same name)."""
        import hashlib
        user = user or os.environ.get('USER', 'unknown')
        _abs = os.path.abspath(run_dir)
        uid = hashlib.md5(_abs.encode()).hexdigest()[:6]
        return f'{os.path.basename(_abs)}_{user}_{uid}.db'

    @staticmethod
    def _write_pointer(pointer_path: str, db_path: str):
        """Write pointer file in run_dir with absolute path to DB."""
        try:
            with open(pointer_path, 'w') as f:
                f.write(os.path.abspath(db_path) + '\n')
        except (OSError, IOError):
            pass  # Non-critical — tools can still find DB via race area scan

    @staticmethod
    def find_db_from_run_dir(run_dir: str) -> Optional[str]:
        """Find the RACE database for a run directory.

        Thin alias for `core.db.find_race_db_from_run_dir` — keep the
        StatusDB method for backward-compat with existing callers while
        the resolution lives in exactly one place.
        """
        from core.db import find_race_db_from_run_dir
        return find_race_db_from_run_dir(run_dir)

    def _init_db(self):
        conn = _sqlite_connect(self.db_path)
        # ── Migrate existing `jobs.status` CHECK constraint ─────────────────
        # SQLite's `CREATE TABLE IF NOT EXISTS` is a no-op when the table
        # already exists — so an upgrade of an existing DB keeps the OLD
        # constraint. If the stored CREATE TABLE statement lacks the newly
        # added status value, rebuild the table. This runs on every init
        # but is a 0-cost check when the constraint is already current.
        try:
            _row = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='jobs'"
            ).fetchone()
            if _row and _row[0] and 'BYPASSED_BY_DECISION' not in _row[0]:
                logger.info("RACE: migrating jobs.status CHECK constraint "
                            "to include BYPASSED_BY_DECISION")
                conn.executescript("""
                    BEGIN;
                    ALTER TABLE jobs RENAME TO jobs_old_pre_decision;
                """)
                # Fall through to the normal CREATE below (new constraint),
                # then copy the rows across and drop the old table.
                _needs_migrate = True
            else:
                _needs_migrate = False
        except sqlite3.Error as _mig_err:
            logger.warning(f"RACE: CHECK-constraint migration probe failed: {_mig_err}")
            _needs_migrate = False
        conn.execute('''CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_name TEXT NOT NULL,
            stage TEXT NOT NULL,
            subnode TEXT NOT NULL DEFAULT '',
            job_type TEXT DEFAULT 'subnode',
            status TEXT DEFAULT 'READY' CHECK (status IN (
                'READY','PENDING','RUNNING','DONE','FAIL',
                'INVALIDATED','BYPASSED','FORCE_VALIDATED','SKIPPED',
                'BYPASSED_BY_DECISION')),
            command TEXT,
            start_time TEXT,
            end_time TEXT,
            runtime_sec REAL,
            exit_code INTEGER,
            lsf_job_id TEXT,
            lsf_queue TEXT,
            resource_tier TEXT,
            pid INTEGER,
            hostname TEXT,
            cpu_used REAL,
            mem_peak_mb REAL,
            log_file TEXT,
            error_msg TEXT,
            retry_count INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now'))
        )''')
        # Complete the CHECK-constraint migration started above: copy rows
        # from the renamed old table into the fresh one (which has the
        # new constraint), drop the old table.
        if _needs_migrate:
            try:
                # Column list must match CREATE above. Use `*` is tempting
                # but can break if column order drifted — list explicitly.
                conn.execute("""
                    INSERT INTO jobs
                        (id, job_name, stage, subnode, job_type, status, command,
                         start_time, end_time, runtime_sec, exit_code, lsf_job_id,
                         lsf_queue, resource_tier, pid, hostname, cpu_used,
                         mem_peak_mb, log_file, error_msg, retry_count, created_at)
                    SELECT id, job_name, stage, subnode, job_type, status, command,
                           start_time, end_time, runtime_sec, exit_code, lsf_job_id,
                           lsf_queue, resource_tier, pid, hostname, cpu_used,
                           mem_peak_mb, log_file, error_msg, retry_count, created_at
                    FROM jobs_old_pre_decision
                """)
                conn.execute("DROP TABLE jobs_old_pre_decision")
                conn.commit()
                logger.info("RACE: jobs.status CHECK-constraint migration complete")
            except sqlite3.Error as _mig_err:
                conn.rollback()
                logger.error(f"RACE: migration copy failed — rolled back: {_mig_err}")
        # Hot-path indexes. get_completed() does `SELECT MAX(id) FROM jobs
        # GROUP BY job_name` for status recovery; without a (job_name, id)
        # index this is O(n log n) at scale (10k+ job history rows).
        conn.execute('CREATE INDEX IF NOT EXISTS idx_jobs_name_id '
                     'ON jobs(job_name, id DESC)')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_jobs_status '
                     'ON jobs(status)')
        conn.execute('''CREATE TABLE IF NOT EXISTS run_info (
            key TEXT PRIMARY KEY,
            value TEXT
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS stage_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            stage TEXT NOT NULL,
            metric_name TEXT NOT NULL,
            metric_value TEXT,
            captured_at TEXT DEFAULT (datetime('now'))
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS job_order (
            seq INTEGER PRIMARY KEY,
            job_name TEXT NOT NULL UNIQUE,
            stage TEXT NOT NULL,
            subnode TEXT,
            job_type TEXT
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS run_config (
            key TEXT PRIMARY KEY,
            value TEXT
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS dag_structure (
            job_name TEXT PRIMARY KEY,
            stage TEXT,
            subnode TEXT,
            job_type TEXT,
            deps TEXT,
            branch_key TEXT,
            branch_name TEXT,
            node_type TEXT
        )''')

        # ── New tables: comprehensive data collection ─────────────────────
        conn.execute('''CREATE TABLE IF NOT EXISTS design_info (
            key TEXT PRIMARY KEY,
            value TEXT,
            updated_at TEXT DEFAULT (datetime('now'))
        )''')
        from core.db import ensure_checklist_results_schema
        ensure_checklist_results_schema(conn)
        conn.execute('''CREATE TABLE IF NOT EXISTS release_info (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            release_tag TEXT NOT NULL,
            milestone TEXT NOT NULL DEFAULT '',
            phase TEXT NOT NULL DEFAULT '',
            release_dir TEXT,
            released_by TEXT,
            released_at TEXT DEFAULT (datetime('now')),
            description TEXT,
            status TEXT DEFAULT 'active' CHECK (status IN (
                'active','revoked','superseded')),
            files_json TEXT,
            signoff_json TEXT
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS decision_outcomes (
            stage       TEXT NOT NULL,
            outcome     TEXT NOT NULL,
            source      TEXT,
            decided_at  TEXT DEFAULT (datetime('now')),
            decided_by  TEXT,
            evidence    TEXT,
            run_seq     INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (stage, run_seq)
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS lsf_details (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_name TEXT NOT NULL,
            lsf_job_id TEXT,
            queue TEXT,
            resource_tier TEXT,
            requested_mem_mb INTEGER,
            requested_cpu INTEGER,
            requested_walltime TEXT,
            actual_mem_peak_mb REAL,
            actual_cpu_time_sec REAL,
            actual_walltime_sec REAL,
            exec_host TEXT,
            submit_time TEXT,
            start_time TEXT,
            end_time TEXT,
            exit_code INTEGER,
            exit_reason TEXT,
            cost_estimate REAL,
            submitted_at TEXT DEFAULT (datetime('now'))
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS run_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_name TEXT NOT NULL,
            stage TEXT,
            log_file TEXT,
            log_size_bytes INTEGER,
            error_count INTEGER DEFAULT 0,
            warning_count INTEGER DEFAULT 0,
            critical_errors TEXT,
            created_at TEXT DEFAULT (datetime('now'))
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS metrics_snapshot (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            stage TEXT NOT NULL,
            node_name TEXT,
            metric_category TEXT,
            metric_name TEXT NOT NULL,
            metric_value REAL,
            metric_unit TEXT,
            scenario TEXT,
            corner TEXT,
            captured_from TEXT,
            captured_at TEXT DEFAULT (datetime('now'))
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS config_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            config_file TEXT,
            change_type TEXT,
            changed_by TEXT,
            changed_at TEXT DEFAULT (datetime('now')),
            content_hash TEXT,
            summary TEXT
        )''')
        conn.commit()
        conn.close()

    @staticmethod
    def _close_safely(conn):
        """Best-effort close. Swallows OSError/sqlite3.Error — the caller
        already finished its logical work; a failed close shouldn't
        propagate as a user-visible exception. Logged at DEBUG for diag."""
        try:
            conn.close()
        except (OSError, sqlite3.Error) as _close_err:
            logger.debug(f'StatusDB close failed: {_close_err}')

    def record_pending(self, jobs: list):
        """Mark multiple jobs as PENDING in DB (batch insert)."""
        conn = _sqlite_connect(self.db_path)
        try:
            now = datetime.now().isoformat()
            for job in jobs:
                conn.execute(
                    'INSERT INTO jobs (job_name, stage, subnode, job_type, status, command, '
                    'start_time, resource_tier) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                    (job.name, job.stage, job.subnode, job.job_type, Job.PENDING,
                     job.command, now, job.resource_tier))
            conn.commit()
        finally:
            conn.close()

    def record_start(self, job: Job):
        conn = _sqlite_connect(self.db_path)
        try:
            now = datetime.now().isoformat()
            # Try to update existing PENDING row first
            cur = conn.execute(
                'UPDATE jobs SET status = ?, start_time = ? '
                'WHERE job_name = ? AND status = ?',
                (Job.RUNNING, now, job.name, Job.PENDING))
            if cur.rowcount == 0:
                # No PENDING row — insert fresh
                conn.execute(
                    'INSERT INTO jobs (job_name, stage, subnode, job_type, status, command, '
                    'start_time, resource_tier) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                    (job.name, job.stage, job.subnode, job.job_type, Job.RUNNING,
                     job.command, now, job.resource_tier))
            conn.commit()
        finally:
            conn.close()
        job.start_time = now
        job.status = Job.RUNNING

    def record_complete(self, job: Job, exit_code: int, error_msg: str = '', status_override: str = None):
        conn = _sqlite_connect(self.db_path)
        try:
            now = datetime.now().isoformat()
            status = status_override or (Job.DONE if exit_code == 0 else Job.FAIL)

            # Compute runtime
            runtime_sec = 0
            if job.start_time:
                try:
                    t0 = datetime.fromisoformat(job.start_time)
                    t1 = datetime.fromisoformat(now)
                    runtime_sec = (t1 - t0).total_seconds()
                except (ValueError, TypeError) as _parse_err:
                    # Timestamp format drift (future-format timestamp from an
                    # older/newer schema). Keep runtime_sec=0 so the row still
                    # records, but log the drift so operators notice.
                    logger.warning(
                        f'record_complete({job.name}): could not compute runtime '
                        f'from start={job.start_time!r} end={now!r}: {_parse_err}')

            hostname = socket.gethostname()

            conn.execute(
                'UPDATE jobs SET status = ?, end_time = ?, runtime_sec = ?, exit_code = ?, '
                'lsf_job_id = ?, pid = ?, hostname = ?, error_msg = ? '
                'WHERE job_name = ? AND status = ?',
                (status, now, runtime_sec, exit_code, job.lsf_job_id, job.pid,
                 hostname, error_msg, job.name, Job.RUNNING))
            conn.commit()
        finally:
            conn.close()
        job.end_time = now
        job.exit_code = exit_code
        job.status = status

    def reset_stale_jobs(self):
        """Reset stale RUNNING jobs back to READY on init.
        Only resets RUNNING (truly stale from crashes). Does NOT touch PENDING —
        those are legitimately queued by an active execute_jobs() in another thread."""
        conn = _sqlite_connect(self.db_path)
        try:
            conn.execute("UPDATE jobs SET status = ? WHERE status = ?",
                         (Job.READY, Job.RUNNING))
            conn.commit()
        finally:
            self._close_safely(conn)

    def _reset_pending_on_interrupt(self):
        """Reset PENDING→READY — called ONLY from _handle_interrupt.

        reset_stale_jobs() intentionally refuses to touch PENDING (it
        can't tell which PENDING rows belong to a sibling engine still
        alive). But when we KNOW the engine is exiting (SIGINT /
        SIGTERM / SIGHUP), the active-engine assumption is false and
        every PENDING row is in fact dead state. Without this reset,
        the next `cbflow run all` sees PENDING rows, `is_ready()`
        returns False forever, and the DAG deadlocks at the first
        downstream.
        """
        conn = _sqlite_connect(self.db_path)
        try:
            conn.execute("UPDATE jobs SET status = ? WHERE status = ?",
                         (Job.READY, Job.PENDING))
            conn.commit()
        finally:
            self._close_safely(conn)

    def record_ready(self, jobs: list):
        """Reset PENDING jobs back to READY in DB (after upstream failure)."""
        conn = _sqlite_connect(self.db_path)
        try:
            for job in jobs:
                conn.execute('UPDATE jobs SET status = ? WHERE job_name = ? AND status = ?',
                             (Job.READY, job.name, Job.PENDING))
            conn.commit()
        finally:
            self._close_safely(conn)

    def record_direct(self, job: Job, status: str):
        """Write a status directly to DB (for bypass/forcevalidate — no start/complete pair)."""
        conn = _sqlite_connect(self.db_path)
        try:
            now = datetime.now().isoformat()
            hostname = socket.gethostname()
            conn.execute(
                'INSERT INTO jobs (job_name, stage, subnode, job_type, status, command, '
                'start_time, end_time, runtime_sec, exit_code, hostname, resource_tier) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (job.name, job.stage, job.subnode, job.job_type, status,
                 job.command, now, now, 0, 0, hostname, job.resource_tier))
            conn.commit()
        finally:
            self._close_safely(conn)
        job.status = status

    def save_job_order(self, jobs: dict):
        """Save canonical DAG order to job_order table. Rebuilds every time."""
        conn = _sqlite_connect(self.db_path)
        try:
            conn.execute('DELETE FROM job_order')
            for seq, (name, job) in enumerate(jobs.items()):
                conn.execute(
                    'INSERT OR REPLACE INTO job_order (seq, job_name, stage, subnode, job_type) '
                    'VALUES (?, ?, ?, ?, ?)',
                    (seq, job.name, job.stage, job.subnode, job.job_type))
            conn.commit()
        finally:
            self._close_safely(conn)

    def seed_missing_jobs(self, jobs: dict):
        """Insert READY rows for jobs not yet in DB (e.g., dynamically added nodes)."""
        conn = _sqlite_connect(self.db_path)
        try:
            existing = {row[0] for row in conn.execute('SELECT DISTINCT job_name FROM jobs')}
            now = datetime.now().isoformat()
            count = 0
            for name, job in jobs.items():
                if name not in existing:
                    conn.execute(
                        'INSERT INTO jobs (job_name, stage, subnode, job_type, status, command, '
                        'resource_tier, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                        (job.name, job.stage, job.subnode, job.job_type, Job.READY,
                         job.command, job.resource_tier, now))
                    count += 1
            if count > 0:
                conn.commit()
        finally:
            self._close_safely(conn)
        return count

    def invalidate(self, job_names: list):
        """Set jobs to INVALIDATED — works on ANY current status."""
        conn = _sqlite_connect(self.db_path)
        try:
            for name in job_names:
                conn.execute('UPDATE jobs SET status = ? WHERE job_name = ? AND status != ?',
                             (Job.INVALIDATED, name, Job.INVALIDATED))
            conn.commit()
        finally:
            self._close_safely(conn)

    def get_completed(self) -> dict:
        """Get jobs whose LATEST entry is a completed state. Returns {name: status}."""
        conn = _sqlite_connect(self.db_path)
        cur = conn.execute(
            "SELECT job_name, status FROM jobs "
            "WHERE id IN (SELECT MAX(id) FROM jobs GROUP BY job_name) "
            "AND status IN ('DONE','BYPASSED','FORCE_VALIDATED')")
        result = {row[0]: row[1] for row in cur}
        conn.close()
        return result

    def set_run_info(self, key: str, value: str):
        conn = _sqlite_connect(self.db_path)
        try:
            conn.execute('INSERT OR REPLACE INTO run_info (key, value) VALUES (?, ?)',
                         (key, value))
            conn.commit()
        finally:
            self._close_safely(conn)

    def get_run_info(self, key: str) -> str:
        conn = _sqlite_connect(self.db_path)
        try:
            cur = conn.execute('SELECT value FROM run_info WHERE key = ?', (key,))
            row = cur.fetchone()
        finally:
            self._close_safely(conn)
        return row[0] if row else ''

    def record_metric(self, stage: str, metric_name: str, metric_value: str):
        conn = _sqlite_connect(self.db_path)
        try:
            conn.execute('INSERT INTO stage_metrics (stage, metric_name, metric_value) VALUES (?, ?, ?)',
                         (stage, metric_name, metric_value))
            conn.commit()
        finally:
            self._close_safely(conn)

    def record_decision_outcome(self, stage: str, outcome: str,
                                source: str = 'file', decided_by: str = 'engine',
                                evidence: str = ''):
        """Append a decision-outcome audit row.

        run_seq auto-increments per retrace of the stage so history is
        preserved (retrace() can roll back to an earlier outcome by
        inspecting the full table).
        """
        conn = _sqlite_connect(self.db_path)
        try:
            # Compute the next run_seq for this stage
            row = conn.execute(
                'SELECT COALESCE(MAX(run_seq), 0) + 1 FROM decision_outcomes WHERE stage = ?',
                (stage,)).fetchone()
            next_seq = row[0] if row else 1
            conn.execute(
                'INSERT INTO decision_outcomes (stage, outcome, source, decided_by, evidence, run_seq) '
                'VALUES (?, ?, ?, ?, ?, ?)',
                (stage, outcome, source, decided_by, evidence, next_seq))
            conn.commit()
        finally:
            self._close_safely(conn)

    def get_decision_outcome(self, stage: str) -> str:
        """Return the latest outcome for a decision stage, or '' if none."""
        conn = _sqlite_connect(self.db_path)
        try:
            row = conn.execute(
                'SELECT outcome FROM decision_outcomes WHERE stage = ? '
                'ORDER BY run_seq DESC LIMIT 1', (stage,)).fetchone()
            return row[0] if row else ''
        finally:
            self._close_safely(conn)

    def get_metrics(self, stage: str = None) -> list:
        conn = _sqlite_connect(self.db_path)
        if stage:
            cur = conn.execute('SELECT stage, metric_name, metric_value, captured_at '
                               'FROM stage_metrics WHERE stage = ? ORDER BY id', (stage,))
        else:
            cur = conn.execute('SELECT stage, metric_name, metric_value, captured_at '
                               'FROM stage_metrics ORDER BY id')
        rows = [{'stage': r[0], 'metric': r[1], 'value': r[2], 'time': r[3]} for r in cur]
        conn.close()
        return rows

    def set_config(self, key: str, value: str):
        """Store a config key-value in run_config table."""
        conn = _sqlite_connect(self.db_path)
        try:
            conn.execute('INSERT OR REPLACE INTO run_config (key, value) VALUES (?, ?)', (key, value))
            conn.commit()
        finally:
            self._close_safely(conn)

    def get_config(self, key: str, default: str = '') -> str:
        """Read a config value from run_config table."""
        conn = _sqlite_connect(self.db_path)
        row = conn.execute('SELECT value FROM run_config WHERE key = ?', (key,)).fetchone()
        conn.close()
        return row[0] if row else default

    def get_all_config(self) -> dict:
        """Read all config values from run_config table."""
        conn = _sqlite_connect(self.db_path)
        result = {r[0]: r[1] for r in conn.execute('SELECT key, value FROM run_config')}
        conn.close()
        return result

    def save_dag_structure(self, jobs: dict):
        """Save full DAG structure to dag_structure table."""
        conn = _sqlite_connect(self.db_path)
        try:
            conn.execute('DELETE FROM dag_structure')
            for name, job in jobs.items():
                conn.execute(
                    'INSERT INTO dag_structure (job_name, stage, subnode, job_type, deps, node_type) '
                    'VALUES (?, ?, ?, ?, ?, ?)',
                    (name, job.stage, job.subnode, job.job_type,
                     json.dumps(job.deps), job.stage.rstrip('0123456789_')))
            conn.commit()
        finally:
            self._close_safely(conn)

    def get_full_status(self) -> dict:
        """Get complete run status from DB."""
        conn = _sqlite_connect(self.db_path)

        # Run info
        run_info = {}
        for key, val in conn.execute('SELECT key, value FROM run_info'):
            run_info[key] = val

        # All jobs with full detail
        jobs = []
        for row in conn.execute(
            'SELECT job_name, stage, subnode, job_type, status, start_time, end_time, '
            'runtime_sec, exit_code, lsf_job_id, lsf_queue, resource_tier, '
            'hostname, error_msg, retry_count FROM jobs ORDER BY id'):
            jobs.append({
                'name': row[0], 'stage': row[1], 'subnode': row[2],
                'type': row[3], 'status': row[4],
                'start': row[5], 'end': row[6], 'runtime': row[7],
                'exit_code': row[8], 'lsf_job_id': row[9], 'lsf_queue': row[10],
                'tier': row[11], 'host': row[12], 'error': row[13], 'retries': row[14],
            })

        # Stage summary
        stages = {}
        for row in conn.execute(
            "SELECT stage, status, MIN(start_time), MAX(end_time), "
            "SUM(runtime_sec), COUNT(*), SUM(CASE WHEN status='DONE' THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN status='FAIL' THEN 1 ELSE 0 END) "
            "FROM jobs WHERE job_type='subnode' GROUP BY stage ORDER BY MIN(id)"):
            stages[row[0]] = {
                'status': row[1], 'start': row[2], 'end': row[3],
                'total_runtime': row[4] or 0,
                'total_jobs': row[5], 'done': row[6], 'failed': row[7],
            }

        # Metrics
        metrics = self.get_metrics()

        conn.close()
        return {
            'run_info': run_info,
            'stages': stages,
            'jobs': jobs,
            'metrics': metrics,
        }


# ═══════════════════════════════════════════════════════════════════════════════
# ENGINE
# ═══════════════════════════════════════════════════════════════════════════════

class RaceEngine:
    """Python-native DAG executor replacing GNU Make."""

    def __init__(self, run_dir: str, flow_type: str, env_vars: dict):
        self.run_dir = run_dir
        self.flow_type = flow_type
        self.env_vars = env_vars or {}
        self.jobs = {}
        self.stage_order = []
        self.db = None
        self._interrupted = False
        self._running_processes = {}  # job_name -> subprocess.Popen
        # Job state mutations (status, exit_code, start/end_time) and
        # the _running_processes dict are touched from THREE contexts:
        #   1. the main wavefront loop in execute() / retrace()
        #   2. ThreadPoolExecutor worker threads in _execute_job
        #   3. the SIGINT/SIGTERM/SIGHUP signal handler, which iterates
        #      self.jobs + self._running_processes to issue bkill/kill.
        # Pre-fix these three contexts raced freely — a late signal
        # handler reading job.status + job.lsf_job_id after the worker
        # cleared them could bkill a stale LSF id (reused by another
        # user's submission on the same cluster, documented edge case).
        # RLock lets the same thread re-enter nested helpers.
        self._state_lock = threading.RLock()

    def initialize(self, reset_stale=True) -> bool:
        """Build DAG and initialize status DB.

        Args:
            reset_stale: If True (default), reset stale RUNNING jobs and
                         run file-change detection.  Set to False for
                         lightweight init used by dashboard API calls and
                         action handlers — avoids disturbing active execution.
        """
        # Build DAG
        builder = DagBuilder(self.run_dir, self.flow_type, self.env_vars)
        self.jobs, self.stage_order = builder.build()
        if not self.jobs:
            logger.error(f"Failed to build DAG for {self.flow_type}")
            return False

        # Store resolved config for runtime lookups (e.g., _get_timeout)
        self._resolved_config = getattr(builder, '_resolved_cfg', {})
        # custom node -> base type (add-node): per-node keys inherit from the base
        self._custom_node_types = getattr(builder, '_custom_node_types', {})

        # Decision-stage metadata (empty dicts for flows without any decision
        # stages). The runtime hook `_resolve_decision` reads these to pick
        # the winning downstream chain after a decision stage completes.
        self._stage_types      = getattr(builder, '_stage_types', {})
        self._decision_outcomes = getattr(builder, '_decision_outcomes', {})
        self._decision_next    = getattr(builder, '_decision_next', {})
        self._decision_source  = getattr(builder, '_decision_source', {})
        self._decision_default = getattr(builder, '_decision_default', {})

        # Initialize status DB
        # Path: $project(race,db_path)/$project_name/$domain/$flow_type/$user_$run_name.db
        # Resolved from project_config.tcl or env vars
        db_base = self._resolve_db_path()
        project_name = self.env_vars.get('CBFLOW_PROJECT_NAME', '')
        if not project_name:
            # Empty project_name would compose a DB path with a `//` segment
            # (`$db_base//<disc>/<flow>/`) which SQLite accepts but makes
            # subsequent per-project cleanup + metrics lookup unreliable.
            # Warn loudly so the operator fixes project(name) in config.
            logger.warning(
                "CBFLOW_PROJECT_NAME not set in run env — StatusDB path "
                "will use an empty project segment. Set project(name) in "
                "project_config.tcl or export CBFLOW_PROJECT_NAME.")
        run_name = self.env_vars.get('CBFLOW_RUN_NAME', os.path.basename(self.run_dir))
        user = os.environ.get('USER', 'unknown')

        # Resolve discipline from flow_type via flow_registry so DFT/DV
        # runs land under the right domain subdirectory instead of PD/.
        # Pre-fix every discipline wrote to .../PD/<flow>/... which
        # collided on flow_type-reuse across disciplines. Same lookup as
        # start_run._initialize_race_db so both agree on the DB location;
        # an unmapped flow raises (no PD default).
        from core import registry
        discipline = registry.flow_discipline(self.flow_type)

        self.db = StatusDB(
            self.run_dir,
            project_name=project_name,
            domain=discipline,
            flow_type=self.flow_type,
            run_name=run_name,
            user=user,
            db_base_path=db_base,
        )
        logger.info(f"Status DB: {self.db.db_path}")
        self.db.set_run_info('flow_type', self.flow_type)
        self.db.set_run_info('run_dir', self.run_dir)
        self.db.set_run_info('project', project_name)
        self.db.set_run_info('user', user)
        self.db.set_run_info('initialized', datetime.now().isoformat())

        # ── Ownership: store owner on first init, verify on subsequent ────
        existing_owner = self.db.get_run_info('owner_uid')
        if not existing_owner:
            # First initialization — record owner
            self.db.set_run_info('owner', user)
            self.db.set_run_info('owner_uid', str(os.getuid()))
            self.db.set_run_info('owner_host', os.uname().nodename)
            self.db.set_run_info('created_at', datetime.now().isoformat())
            logger.info(f"Run owner: {user} (uid={os.getuid()})")

        # Restore completed state from DB (for resume after crash)
        completed = self.db.get_completed()
        for name, job in self.jobs.items():
            if name in completed:
                job.status = completed[name]

        # Save canonical DAG order and seed DB rows for new jobs
        self.db.save_job_order(self.jobs)
        self.db.seed_missing_jobs(self.jobs)

        # Save run config and DAG structure for reconstruction
        self.db.set_run_info('run_name', run_name)
        self.db.set_config('run_name', run_name)
        self.db.set_config('flow_type', self.flow_type)
        self.db.set_config('project_name', project_name)
        for k, v in self.env_vars.items():
            self.db.set_config(f'env.{k}', v)
        # Store user_config.tcl content
        uc_path = os.path.join(self.run_dir, 'setup', 'user_config.tcl')
        if os.path.exists(uc_path):
            with open(uc_path) as f:
                self.db.set_config('user_config_content', f.read())
        # Store runtime_flow_config.tcl content (branches)
        rtf_path = os.path.join(self.run_dir, 'setup', 'runtime_flow_config.tcl')
        if os.path.exists(rtf_path):
            with open(rtf_path) as f:
                self.db.set_config('runtime_flow_config_content', f.read())
        self.db.save_dag_structure(self.jobs)

        if reset_stale:
            # Clean up stale RUNNING from interrupted runs — reset to READY
            # Only on first startup, NOT on dashboard API refreshes
            self.db.reset_stale_jobs()

            # ── File change detection: auto-invalidate downstream ───
            changed = self._detect_input_changes()
            if changed:
                logger.info(f"File changes detected — auto-invalidating affected stages")
                for stage, changed_files in changed.items():
                    for f in changed_files:
                        logger.info(f"  CHANGED: {stage} → {f}")
                    self._auto_retrace_from(stage)

        # ── Populate design_info and track config changes ──
        self._populate_design_info()
        self._track_config_changes()

        logger.info(f"RACE initialized: {len(self.jobs)} jobs, "
                     f"{len(self.stage_order)} stages")

        # Check DB session count against limit
        self._check_db_session_limit()
        return True

    # ── Ownership enforcement ────────────────────────────────────────────────

    def _check_ownership(self):
        """Verify current user is the run owner. Raises PermissionError if not."""
        if not self.db:
            return
        owner_uid = self.db.get_run_info('owner_uid')
        if owner_uid:
            try:
                owner_uid_int = int(str(owner_uid).strip())
            except (ValueError, TypeError):
                logger.warning(f"Run owner_uid={owner_uid!r} is not an integer — skipping ownership check")
                return
            if os.getuid() != owner_uid_int:
                owner_name = self.db.get_run_info('owner') or 'unknown'
                # roles / access: a lead of the run's project (chip lead, discipline
                # lead, cad_admin) may act on another user's run; audited
                try:
                    from core import access
                    project = (self.env_vars or {}).get('CBFLOW_PROJECT_NAME', '')
                    me = access.whoami()
                    have = access.roles_of(me, project or None)
                    if have & {'cad_admin', 'chip_lead'} or any(r.startswith('discipline_lead.') for r in have):
                        access.audit(me, 'run.mutate.other', project, 'allow',
                                     f'{me}: {", ".join(sorted(have))} on a run of {owner_name}',
                                     os.path.basename(self.run_dir) if getattr(self, 'run_dir', '') else '')
                        return
                except Exception:  # noqa: BLE001 — access not available: owner-only
                    pass
                raise PermissionError(
                    f"Run owned by '{owner_name}' — only the owner (or a lead of the project) can modify this run"
                )

    # ── Design info + config tracking ─────────────────────────────────────

    def _populate_design_info(self):
        """Extract design metadata from resolved config and store in DB."""
        if not self.db:
            return
        info_keys = {
            'CBFLOW_DESIGN_NAME': 'design_name',
            'CBFLOW_BLOCK_NAME': 'block_name',
            'CBFLOW_PROJECT_NAME': 'project_name',
            'CBFLOW_PROJECT_PHASE': 'phase',
            'CBFLOW_FLOW_TYPE': 'flow_type',
        }
        conn = _sqlite_connect(self.db.db_path)
        try:
            for env_key, db_key in info_keys.items():
                val = self.env_vars.get(env_key, '')
                if val:
                    conn.execute(
                        "INSERT OR REPLACE INTO design_info (key, value, updated_at) "
                        "VALUES (?, ?, datetime('now'))", (db_key, val)
                    )
            # Store run_name and flow_type for quick access
            conn.execute(
                "INSERT OR REPLACE INTO design_info (key, value, updated_at) "
                "VALUES ('run_name', ?, datetime('now'))",
                (self.env_vars.get('CBFLOW_RUN_NAME', ''),)
            )
            conn.commit()
        finally:
            # Guarantee close() on exception — pre-fix a sqlite3.Error
            # between execute and close would leak the connection; in a
            # long-running engine this accumulates until SQLITE_LIMIT.
            conn.close()

    def _track_config_changes(self):
        """Track config file changes via content hashing."""
        import hashlib
        if not self.db:
            return
        config_files = [
            os.path.join(self.run_dir, 'setup', 'user_config.tcl'),
            os.path.join(self.run_dir, 'setup', 'override_config.tcl'),
            os.path.join(self.run_dir, 'setup', 'runtime_flow_config.tcl'),
        ]
        # Include all override_config.*.tcl files
        setup_dir = os.path.join(self.run_dir, 'setup')
        if os.path.isdir(setup_dir):
            for f in os.listdir(setup_dir):
                if f.startswith('override_config.') and f.endswith('.tcl'):
                    config_files.append(os.path.join(setup_dir, f))

        conn = _sqlite_connect(self.db.db_path)
        try:
            user = os.environ.get('USER', 'unknown')
            for cfg_path in config_files:
                if not os.path.exists(cfg_path):
                    continue
                with open(cfg_path, 'rb') as f:
                    content_hash = hashlib.md5(f.read()).hexdigest()
                fname = os.path.basename(cfg_path)
                # Check if hash changed
                row = conn.execute(
                    "SELECT content_hash FROM config_history "
                    "WHERE config_file = ? ORDER BY id DESC LIMIT 1", (fname,)
                ).fetchone()
                if not row:
                    conn.execute(
                        "INSERT INTO config_history (config_file, change_type, changed_by, content_hash, summary) "
                        "VALUES (?, 'created', ?, ?, 'Initial config')",
                        (fname, user, content_hash)
                    )
                elif row[0] != content_hash:
                    conn.execute(
                        "INSERT INTO config_history (config_file, change_type, changed_by, content_hash, summary) "
                        "VALUES (?, 'modified', ?, ?, 'Config updated')",
                        (fname, user, content_hash)
                    )
            conn.commit()
        finally:
            # Guarantee close on any exception path (file read error,
            # md5 computation, DB write failure) — pre-fix the conn was
            # only closed on the success path.
            conn.close()

    def _write_restricted_override_banner(self, lf, job):
        """Prepend an edit-restricted-vars warning to a job log.

        Scans setup/override_config.tcl (global) and
        setup/override_config.<stage>.tcl (per-node) for variables marked as
        protected in edit_restricted_config.tcl. If any are present, writes
        a warning banner at the top of the job log so it shows up in the
        run history and the dashboard's log viewer.
        """
        try:
            import restricted_vars
        except ImportError:
            return
        patterns = restricted_vars.load_patterns()
        if not patterns:
            return
        candidates = [
            os.path.join(self.run_dir, 'setup', 'override_config.tcl'),
            os.path.join(self.run_dir, 'setup', f'override_config.{job.stage}.tcl'),
        ]
        found = []
        for path in candidates:
            for lineno, var_name, raw in restricted_vars.scan_file(path, patterns):
                found.append((os.path.basename(path), lineno, var_name))
        if not found:
            return
        lf.write('=' * 70 + '\n')
        lf.write('  WARNING: edit-restricted variables present in override config\n')
        lf.write('=' * 70 + '\n')
        lf.write('  The following variables are normally controlled by the CAD\n')
        lf.write('  team / project lead. Overrides here have taken effect for\n')
        lf.write(f'  stage [{job.stage}] and may affect signoff-critical settings.\n')
        lf.write('-' * 70 + '\n')
        for fname, lineno, var_name in found:
            lf.write(f'  {fname}:{lineno} — {var_name}\n')
        lf.write('=' * 70 + '\n\n')
        lf.flush()

    def _record_log_summary(self, job_name: str, stage: str, log_file: str):
        """Scan a log file for errors/warnings and store summary in DB."""
        if not self.db or not log_file or not os.path.exists(log_file):
            return
        try:
            with open(log_file, 'r', errors='replace') as f:
                content = f.read()
            log_size = os.path.getsize(log_file)
            error_count = len(re.findall(r'\bERROR\b', content, re.IGNORECASE))
            warning_count = len(re.findall(r'\bWARNING\b', content, re.IGNORECASE))
            # Extract critical error lines (first 10)
            critical = []
            for line in content.splitlines():
                if re.search(r'\b(ERROR|FATAL|CRITICAL)\b', line, re.IGNORECASE):
                    critical.append(line.strip()[:200])
                    if len(critical) >= 10:
                        break
            import json
            conn = _sqlite_connect(self.db.db_path)
            conn.execute(
                "INSERT INTO run_logs (job_name, stage, log_file, log_size_bytes, "
                "error_count, warning_count, critical_errors) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (job_name, stage, os.path.relpath(log_file, self.run_dir),
                 log_size, error_count, warning_count,
                 json.dumps(critical) if critical else None)
            )
            conn.commit()
            conn.close()
        except (sqlite3.Error, OSError) as e:
            # Pre-fix: bare `except Exception: pass` masked real DB errors
            # (locked DB, schema mismatch, disk full) AND programming bugs
            # (TypeError on malformed args). Narrow to I/O-ish exceptions
            # and log at warning so operators see telemetry loss.
            logger.warning(f"_record_log_summary({job_name}): skipped: {e}")

    def _process_status_hook(self, job):
        """Discipline-stage status history (core.process_status.record_after_job):
        re-evaluates the block's process-board stages fed by this flow / node and
        records the changes in the project's process DB — in a background
        thread, a no-op without a process DB; never fails or slows the run."""
        try:
            from core import process_status
            ev = self.env_vars
            process_status.record_after_job(
                ev.get('CBFLOW_PROJECT_NAME', ''), ev.get('CBFLOW_DESIGN_NAME', '') or ev.get('CBFLOW_BLOCK_NAME', ''),
                ev.get('CBFLOW_PROJECT_PHASE', ''), self.flow_type, job.stage)
        except Exception as e:  # noqa: BLE001
            logger.debug(f'process status hook skipped for {job.name}: {e}')

    def _record_lsf_details(self, job_name: str, job):
        """Record LSF resource details for a completed job: requested vs
        actual memory / CPU / walltime from bjobs (bacct when purged) — the
        lsf-manager skill's data (unknown values stay NULL)."""
        if not self.db or not getattr(job, 'lsf_job_id', None):
            return
        acct = lsf_job_accounting(job.lsf_job_id)
        try:
            conn = _sqlite_connect(self.db.db_path)
            conn.execute(
                "INSERT INTO lsf_details (job_name, lsf_job_id, queue, resource_tier, "
                "requested_mem_mb, requested_cpu, actual_mem_peak_mb, actual_cpu_time_sec, actual_walltime_sec, "
                "exec_host, start_time, end_time, exit_code) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (job_name, job.lsf_job_id,
                 getattr(job, 'lsf_queue', None),
                 getattr(job, 'resource_tier', None),
                 acct.get('requested_mem_mb'), acct.get('requested_cpu'),
                 acct.get('mem_peak_mb'), acct.get('cpu_time_sec'), acct.get('walltime_sec'),
                 acct.get('exec_host') or getattr(job, 'hostname', None),
                 getattr(job, 'start_time', None),
                 getattr(job, 'end_time', None),
                 getattr(job, 'exit_code', None))
            )
            conn.commit()
            conn.close()
        except (sqlite3.Error, OSError) as e:
            # Narrow + log — see _record_log_summary rationale.
            logger.warning(f"_record_lsf_details({job_name}): skipped: {e}")

    # ── Per-stage block-state cleanup (bypass-safe load_design) ─────────────
    # Each FC PnR stage's save_design writes
    #   <run_dir>/.cbflow_block_state/<stage>.tcl
    # containing the block name it just saved. The next stage's load_design
    # walks back through its upstream chain looking for the most recent file
    # that exists. Bypass and retrace MUST delete the per-stage file for the
    # affected stage, otherwise stale block names from a prior run cycle leak
    # forward and cause load_design to copy_block the wrong upstream block.
    # File deletion only — no fc_shell invoked.

    def _block_state_path(self, stage: str) -> str:
        return os.path.join(self.run_dir, '.cbflow_block_state', f'{stage}.tcl')

    def _drop_block_state(self, stages):
        """Delete the per-stage block-state file for each stage in `stages`.
        Pure file removal; missing files are silently ignored."""
        for stage in stages:
            p = self._block_state_path(stage)
            try:
                os.remove(p)
                logger.debug(f"Removed block-state: {p}")
            except FileNotFoundError:
                pass
            except OSError as e:
                logger.warning(f"Could not remove block-state {p}: {e}")

    # ── Bypass markers ──────────────────────────────────────────────────────
    # work/<FLOW>/<stage>/BYPASSED: lets stage scripts see a bypassed node
    # (cbflow_node_bypassed / cbflow_source_node walk past it — its outputs/
    # may be stale from an earlier pass). Written when every job of the stage
    # is bypassed; removed when the stage is invalidated (retrace / force).

    def _bypass_marker(self, stage: str) -> str:
        return os.path.join(self.run_dir, 'work', self.flow_type, stage, 'BYPASSED')

    def _set_bypass_marker(self, stage: str):
        p = self._bypass_marker(stage)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w') as fh:
            fh.write(f"{stage} bypassed {datetime.now().isoformat()}\n")

    def _drop_bypass_markers(self, stages):
        for stage in stages:
            try:
                os.remove(self._bypass_marker(stage))
            except FileNotFoundError:
                pass

    # ── Invalidation helper ─────────────────────────────────────────────────

    def _invalidate_jobs(self, job_names: list):
        """Invalidate jobs: set in-memory status + update DB.
        Also drops the per-stage block-state files so a re-run of any
        invalidated stage doesn't read a stale upstream block name from
        the previous iteration."""
        invalidated_stages = set()
        for name in job_names:
            job = self.jobs.get(name)
            if job:
                job.status = Job.INVALIDATED
                invalidated_stages.add(job.stage)
        if job_names:
            self.db.invalidate(job_names)
        if invalidated_stages:
            self._drop_block_state(invalidated_stages)
            self._drop_bypass_markers(invalidated_stages)

    def bypass(self, stages: list) -> int:
        """Mark stages as skipped (bypass). Works on any current status.
        Also drops the per-stage block-state file so load_design's walk-back
        skips this stage on the next downstream run."""
        self._check_ownership()
        count = 0
        for stage in stages:
            for name, job in self.jobs.items():
                if job.stage == stage and job.status != Job.BYPASSED:
                    self.db.record_direct(job, Job.BYPASSED)
                    job.status = Job.BYPASSED
                    count += 1
            self._set_bypass_marker(stage)
            logger.info(f"Bypassed: {stage}")
        if stages:
            self._drop_block_state(stages)
        logger.info(f"Total bypassed: {count} jobs")
        return 0

    def forcevalidate(self, stages: list) -> int:
        """Mark stages + all upstream as completed (force-validate).
        If you force-validate cts1, then rtl1/sdc1/upf1 → init_design1 → synthesis1 → place1 → cts1
        all get marked as FORCE_VALIDATED."""
        self._check_ownership()
        all_jobs = set()
        for stage in stages:
            upstream = self._get_jobs_for_target(stage)
            all_jobs.update(upstream)

        count = 0
        validated_stages = set()
        for name in all_jobs:
            job = self.jobs.get(name)
            if job:
                self.db.record_direct(job, Job.FORCE_VALIDATED)
                count += 1
                validated_stages.add(job.stage)

        for stage in sorted(validated_stages):
            logger.info(f"Force-validated: {stage}")
        logger.info(f"Total force-validated: {count} jobs")
        return 0

    def forcevalidate_jobs(self, job_names: list) -> int:
        """Force-validate specific jobs by name (subnode-level)."""
        self._check_ownership()
        count = 0
        for jname in job_names:
            job = self.jobs.get(jname)
            if job:
                self.db.record_direct(job, Job.FORCE_VALIDATED)
                count += 1
                logger.info(f"Force-validated: {jname}")
        logger.info(f"Total force-validated: {count} jobs")
        return 0

    def bypass_jobs(self, job_names: list) -> int:
        """Bypass specific jobs by name (subnode-level). Works on any status."""
        self._check_ownership()
        count = 0
        for jname in job_names:
            job = self.jobs.get(jname)
            if job and job.status != Job.BYPASSED:
                self.db.record_direct(job, Job.BYPASSED)
                job.status = Job.BYPASSED
                count += 1
                logger.info(f"Bypassed: {jname}")
        # stage marker once every job of the stage is bypassed
        for stage in {self.jobs[j].stage for j in job_names if j in self.jobs}:
            if all(j.status == Job.BYPASSED for j in self.jobs.values() if j.stage == stage):
                self._set_bypass_marker(stage)
        logger.info(f"Total bypassed: {count} jobs")
        return 0

    def force(self, stages: list) -> int:
        """Force re-execute specific stages + upstream deps. Invalidate true downstream."""
        self._check_ownership()
        target_jobs = set()
        for stage in stages:
            stage_jobs = self._get_jobs_for_target(stage)
            target_jobs.update(stage_jobs)

        # Invalidate TRUE downstream via dependency graph
        target_stages = set(self.jobs[n].stage for n in target_jobs if n in self.jobs)
        downstream = set()
        self._collect_downstream(target_stages, downstream)
        # Only invalidate completed downstream jobs
        downstream = {n for n in downstream if self.jobs.get(n) and self.jobs[n].is_completed}

        # Invalidate target + downstream in one call
        self._invalidate_jobs(list(target_jobs | downstream))

        up_stages = sorted(target_stages)
        down_stages = sorted(set(self.jobs[n].stage for n in downstream if n in self.jobs))
        logger.info(f"Force re-execute: {', '.join(up_stages)}")
        if down_stages:
            logger.info(f"Downstream invalidated: {', '.join(down_stages)}")

        return self.execute_jobs(target_jobs)

    def force_jobs(self, job_names: list) -> int:
        """Force re-execute specific jobs (e.g. one MMMC scenario subnode of a
        dynamic stage). Jobs that depend on them — the stage's validate /
        finish and every later stage — are invalidated; sibling scenarios
        are not touched."""
        self._check_ownership()
        targets = {j for j in job_names if j in self.jobs}
        dependents = {}
        for name, job in self.jobs.items():
            for dep in job.deps:
                dependents.setdefault(dep, []).append(name)
        downstream, queue = set(), [d for j in targets for d in dependents.get(j, [])]
        while queue:
            n = queue.pop(0)
            if n in downstream or n in targets:
                continue
            downstream.add(n)
            queue.extend(dependents.get(n, []))
        downstream = {n for n in downstream if self.jobs[n].is_completed}
        self._invalidate_jobs(list(targets | downstream))
        logger.info(f"Force re-execute: {', '.join(sorted(targets))}")
        if downstream:
            logger.info("Downstream invalidated: " + ', '.join(
                sorted({self.jobs[n].stage for n in downstream})))
        return self.execute_jobs(targets)

    def _collect_downstream(self, source_stages: set, result: set):
        """Collect all jobs that are TRUE downstream of source_stages via dependency graph."""
        # Build reverse dep map: for each job, which jobs depend on it
        dependents = {}  # job_name -> list of job_names that depend on it
        for name, job in self.jobs.items():
            for dep in job.deps:
                if dep not in dependents:
                    dependents[dep] = []
                dependents[dep].append(name)

        # BFS from all jobs in source_stages
        queue = []
        for name, job in self.jobs.items():
            if job.stage in source_stages:
                # Find all jobs that depend on this job
                for dependent in dependents.get(name, []):
                    if self.jobs[dependent].stage not in source_stages:
                        queue.append(dependent)

        visited = set()
        while queue:
            name = queue.pop(0)
            if name in visited:
                continue
            visited.add(name)
            result.add(name)
            # Continue downstream
            for dependent in dependents.get(name, []):
                if dependent not in visited:
                    queue.append(dependent)

    def execute(self, target: str = 'all', env_vars: dict = None) -> int:
        """Execute target (stage name or 'all')."""
        self._check_ownership()
        if env_vars:
            self.env_vars.update(env_vars)

        # Determine which jobs to run
        if target == 'all':
            target_jobs = set(self.jobs.keys())
        else:
            target_jobs = self._get_jobs_for_target(target)

        return self.execute_jobs(target_jobs)

    def execute_jobs(self, target_jobs: set) -> int:
        """Execute a set of jobs respecting dependencies."""
        # Install signal handlers for graceful interrupt (main thread only).
        # Pre-fix only SIGINT was handled — SIGTERM (LSF/k8s) and SIGHUP
        # (ssh disconnect) orphaned children and leaked LSF jobs.
        import threading
        import atexit as _atexit
        if threading.current_thread() is threading.main_thread():
            signal.signal(signal.SIGINT, self._handle_interrupt)
            try:
                signal.signal(signal.SIGTERM, self._handle_interrupt)
            except (ValueError, OSError):
                pass
            try:
                signal.signal(signal.SIGHUP, self._handle_interrupt)
            except (ValueError, OSError, AttributeError):
                # Windows has no SIGHUP; harmless skip.
                pass
            # atexit backstop for any unhandled exception path that bypasses
            # the signal handlers (sys.exit, uncaught raise, OOM).
            if not getattr(self, '_atexit_registered', False):
                _atexit.register(self._kill_running_processes)
                self._atexit_registered = True

        target_desc = ', '.join(sorted({self.jobs[n].stage for n in target_jobs if n in self.jobs}))
        self.db.set_run_info('target', target_desc)
        self.db.set_run_info('started', datetime.now().isoformat())

        logger.info(f"Executing {len(target_jobs)} jobs ({target_desc})")

        # Topological execution
        completed = {n for n, j in self.jobs.items() if j.is_completed}
        failed = set()

        # Mark all non-completed target jobs as PENDING in DB upfront
        # Iterate in DAG order (self.jobs preserves insertion order) — NOT set order
        pending_jobs = []
        for name, job in self.jobs.items():
            if name in target_jobs and name not in completed and job.status in (Job.READY, Job.INVALIDATED):
                job.status = Job.PENDING
                pending_jobs.append(job)
        if pending_jobs:
            self.db.record_pending(pending_jobs)

        while target_jobs - completed - failed and not self._interrupted:
            # Re-sync from DB: catch external invalidation (retrace/bypass during execution)
            self._sync_from_db(target_jobs, completed, failed)

            # Find jobs whose deps are satisfied (still PENDING after sync)
            ready = []
            for name in target_jobs - completed - failed:
                job = self.jobs[name]
                if job.status == Job.PENDING and all(d in completed for d in job.deps):
                    ready.append(job)

            if not ready:
                # Check if we're stuck (deps failed)
                remaining = target_jobs - completed - failed
                if remaining:
                    stuck_deps = set()
                    for name in remaining:
                        for dep in self.jobs[name].deps:
                            if dep in failed:
                                stuck_deps.add(dep)
                    if stuck_deps:
                        logger.error(f"Blocked by failed jobs: {', '.join(stuck_deps)}")
                    else:
                        logger.error(f"Deadlock: {len(remaining)} jobs stuck")
                break

            # Execute ready jobs in parallel (independent branches run concurrently)
            import concurrent.futures
            if len(ready) == 1 or self._interrupted:
                # Single job or interrupted — run sequentially
                for job in ready:
                    if self._interrupted:
                        break
                    rc = self._execute_job(job)
                    if rc == 0:
                        completed.add(job.name)
                        # Decision hook: if this is the last subnode of a
                        # decision stage, read the outcome and bypass the
                        # non-selected branches before the next ready-sweep.
                        self._maybe_resolve_decision(job, completed, target_jobs)
                    else:
                        failed.add(job.name)
                        logger.error(f"FAILED: {job.name} (exit={rc})")
                        break
            else:
                # Multiple independent jobs ready — run in parallel. Cap
                # the per-launch names list to the first 10 so a 1000-job
                # fan-out doesn't produce a multi-kilobyte log line (full
                # list is in the DB; this is just the summary signal).
                _names = [j.name for j in ready]
                _preview = ', '.join(_names[:10])
                if len(_names) > 10:
                    _preview += f', … (+{len(_names) - 10} more)'
                logger.info(f"  Launching {len(ready)} jobs in parallel: {_preview}")
                results = {}
                # flow(max_parallel_jobs) caps concurrent local jobs; 0 means
                # unlimited (one worker per ready job).
                _max_par = int(_cfg.require(self._resolved_config, 'flow(max_parallel_jobs)'))
                _workers = len(ready) if _max_par <= 0 else min(len(ready), _max_par)
                with concurrent.futures.ThreadPoolExecutor(max_workers=_workers) as pool:
                    futures = {pool.submit(self._execute_job, job): job for job in ready}
                    for future in concurrent.futures.as_completed(futures):
                        job = futures[future]
                        try:
                            rc = future.result()
                            results[job.name] = rc
                            if rc == 0:
                                completed.add(job.name)
                                self._maybe_resolve_decision(job, completed, target_jobs)
                            else:
                                failed.add(job.name)
                                logger.error(f"FAILED: {job.name} (exit={rc})")
                                # Kill all other running processes to release licenses
                                self._kill_running_processes()
                        except Exception as e:
                            failed.add(job.name)
                            logger.error(f"FAILED: {job.name} (exception={e})")
                            self._kill_running_processes()

            if failed:
                # Reset all remaining PENDING jobs back to READY
                # (downstream jobs that will never run due to failure)
                remaining_pending = []
                for name in target_jobs - completed - failed:
                    job = self.jobs[name]
                    if job.status == Job.PENDING:
                        job.status = Job.READY
                        remaining_pending.append(job)
                if remaining_pending:
                    self.db.record_ready(remaining_pending)
                    logger.info(f"Reset {len(remaining_pending)} downstream jobs to READY")
                break

        # Ensure all processes are dead (release licenses)
        if self._running_processes:
            self._kill_running_processes()

        # Summary
        done_count = len([j for j in self.jobs.values()
                         if j.is_completed and j.name in target_jobs])
        fail_count = len(failed)
        total = len(target_jobs)

        self.db.set_run_info('completed', datetime.now().isoformat())
        self.db.set_run_info('result', 'PASS' if fail_count == 0 else 'FAIL')

        if self._interrupted:
            logger.warning(f"\nInterrupted. Completed {done_count}/{total} jobs.")
            return 130  # Standard SIGINT exit code
        elif fail_count > 0:
            logger.error(f"\nFAILED. {done_count}/{total} completed, "
                          f"{fail_count} failed.")
            self._report_failures(failed)
            return 1
        else:
            logger.info(f"\nSUCCESS. All {done_count} jobs completed.")
            return 0

    def retrace(self, from_stage: str = None, stages: list = None) -> bool:
        """Smart retrace — invalidate specified stages + TRUE downstream via dependency graph."""
        self._check_ownership()
        invalidate_names = []

        if from_stage:
            # Invalidate from_stage + true downstream via dependency graph
            for name, job in self.jobs.items():
                if job.stage == from_stage:
                    invalidate_names.append(name)
            downstream = set()
            self._collect_downstream({from_stage}, downstream)
            invalidate_names.extend(downstream)

        elif stages:
            for stage in stages:
                for name, job in self.jobs.items():
                    if job.stage == stage:
                        invalidate_names.append(name)
            # Also invalidate true downstream of all specified stages
            downstream = set()
            self._collect_downstream(set(stages), downstream)
            invalidate_names.extend(downstream)
        else:
            # Full retrace — all jobs
            invalidate_names = list(self.jobs.keys())

        # Deduplicate
        invalidate_names = list(dict.fromkeys(invalidate_names))

        self._invalidate_jobs(invalidate_names)

        logger.info(f"Retraced {len(invalidate_names)} jobs"
                     f"{f' from {from_stage}' if from_stage else ''}")
        return True

    def status(self) -> dict:
        """Return structured status of all stages."""
        result = {}
        for stage in self.stage_order:
            stage_job = self.jobs.get(stage)
            if stage_job:
                # Collect subnode statuses
                subnodes = {}
                for name, job in self.jobs.items():
                    if job.stage == stage and job.job_type != 'stage':
                        subnodes[job.subnode] = {
                            'status': job.status,
                            'runtime': self._calc_runtime(job),
                        }
                result[stage] = {
                    'status': stage_job.status,
                    'subnodes': subnodes,
                    'runtime': sum(s.get('runtime', 0) for s in subnodes.values()),
                }
        return result

    # ── Private Methods ──────────────────────────────────────────────────────

    def _detect_input_changes(self) -> dict:
        """Detect changes in source input files and work directories.

        Two types of change detection:
        1. SOURCE FILE CHANGES — checks if the original input files (from user_config.tcl)
           have been modified after the input node completed. This catches RTL/SDC/UPF edits.
        2. WORK DIR CHANGES — checks if any file in a stage's work directory
           was modified after the stage completed.

        If changes detected, the affected stage + all downstream get invalidated.

        Returns: {stage_name: [list of changed files]} or empty dict
        """
        changed = {}
        conn = _sqlite_connect(self.db.db_path)

        # ── 1. Source file change detection (input leaf nodes) ────────────
        # Read source file paths from user_config.tcl
        source_files = self._get_source_input_files()

        for stage in self.stage_order:
            # Get stage completion time from DB
            cur = conn.execute(
                "SELECT end_time FROM jobs WHERE job_name = ? "
                "AND status IN ('DONE','BYPASSED','FORCE_VALIDATED') "
                "ORDER BY id DESC LIMIT 1", (stage,))
            row = cur.fetchone()
            if not row or not row[0]:
                continue

            try:
                stage_done_time = datetime.fromisoformat(row[0]).timestamp()
            except (ValueError, TypeError):
                continue

            changed_files = []

            # Check source files mapped to this stage
            stage_base = stage.rstrip('0123456789')
            for src_path in source_files.get(stage_base, []):
                try:
                    if os.path.exists(src_path):
                        fmtime = os.path.getmtime(src_path)
                        if fmtime > stage_done_time:
                            changed_files.append(f'SOURCE: {src_path}')
                except OSError:
                    pass

            # Check work directory files
            work_dir = os.path.join(self.run_dir, 'work', self.flow_type, stage)
            if os.path.isdir(work_dir):
                for root, dirs, files in os.walk(work_dir):
                    dirs[:] = [d for d in dirs if d != 'reports']
                    for f in files:
                        # the bypass marker is engine bookkeeping, not a change
                        if f == 'BYPASSED' and root == work_dir:
                            continue
                        fp = os.path.join(root, f)
                        try:
                            actual = os.path.realpath(fp)
                            fmtime = os.path.getmtime(actual)
                            if fmtime > stage_done_time:
                                rel_path = os.path.relpath(fp, self.run_dir)
                                if rel_path not in changed_files:
                                    changed_files.append(rel_path)
                        except OSError:
                            pass

            if changed_files:
                changed[stage] = changed_files

        conn.close()
        return changed

    def _get_source_input_files(self) -> dict:
        """Read source input file paths from user_config.tcl.
        Maps input type (rtl, sdc, upf, netlist, etc.) to list of source file paths.
        These are the ORIGINAL files that the user provides — not the copies in work dirs."""
        source_map = {}  # {input_type: [file_paths]}
        user_config = os.path.join(self.run_dir, 'setup', 'user_config.tcl')
        if not os.path.exists(user_config):
            return source_map

        # Map of config key patterns to input node types
        key_to_type = {
            'rtl_filelist': 'rtl', 'rtl_format': None,
            'sdc_func_file': 'sdc', 'sdc_file': 'sdc',
            'upf_file': 'upf',
            'netlist': 'netlist', 'netlist_golden': 'netlist_golden',
            'netlist_revised': 'netlist_revised',
            'def_file': 'def',
            'gds_file': 'gds',
            'spef_file': 'spef',
            'constraints': 'constraints',
            'power_spec': 'power_spec',
        }

        with open(user_config) as f:
            for line in f:
                line = line.strip()
                m = re.match(r'set\s+\w+\(input,(\w+)\)\s+"([^"]*)"', line)
                if m:
                    key_name = m.group(1)
                    file_path = m.group(2)
                    if not file_path or not os.path.exists(file_path):
                        continue
                    # Find which input type this maps to
                    input_type = key_to_type.get(key_name)
                    if input_type is None:
                        # Try matching by prefix
                        for kp, it in key_to_type.items():
                            if key_name.startswith(kp.split('_')[0]) and it:
                                input_type = it
                                break
                    if input_type:
                        source_map.setdefault(input_type, []).append(file_path)

        return source_map

    def _auto_retrace_from(self, stage: str):
        """Auto-invalidate a stage and its TRUE downstream via dependency graph."""
        # Collect changed stage jobs (only completed ones)
        invalidated = [name for name, job in self.jobs.items()
                       if job.stage == stage and job.status in Job.COMPLETED_STATES]

        # Collect true downstream (only completed ones)
        downstream = set()
        self._collect_downstream({stage}, downstream)
        invalidated.extend(n for n in downstream
                           if self.jobs.get(n) and self.jobs[n].status in Job.COMPLETED_STATES)

        if invalidated:
            self._invalidate_jobs(invalidated)
            stages_affected = sorted(set(self.jobs[n].stage for n in invalidated if n in self.jobs))
            logger.info(f"  Auto-retraced {len(invalidated)} jobs: {' → '.join(stages_affected)}")

    def _check_db_session_limit(self):
        """Warn if RACE DB session count approaches or exceeds the configured limit."""
        # flow(race,db_max_sessions) from the resolved cascade
        # (flow_registry.tcl) — required.
        max_sessions = int(_cfg.require(self._resolved_config, 'flow(race,db_max_sessions)'))
        try:
            warn_threshold = int(max_sessions * 0.8)

            # Count DBs: prefer race area, fallback to workarea local scan
            count = 0
            if self.db and hasattr(self.db, 'db_path'):
                db_dir = os.path.dirname(self.db.db_path)
                if os.path.isdir(db_dir):
                    count = sum(1 for f in os.listdir(db_dir) if f.endswith('.db'))
            if count == 0:
                # Fallback: count local .race_*.db in workarea
                workarea = os.path.dirname(self.run_dir)
                count = sum(1 for d in Path(workarea).iterdir()
                           if d.is_dir()
                           for _ in d.glob('.race_*.db'))

            if count >= max_sessions:
                logger.error(f"RACE DB session limit reached ({count}/{max_sessions})! "
                            f"Run 'cbflow manage delete-db' to free sessions.")
            elif count >= warn_threshold:
                logger.warning(f"RACE DB sessions at {count}/{max_sessions} (80% threshold). "
                              f"Consider: cbflow manage list --path <race_area>")
        except (OSError, sqlite3.Error) as _e:
            # Non-critical — session count check is a courtesy; don't
            # block init on a filesystem glitch or DB enumeration miss.
            # Log at debug so the resolver can tell operators why the
            # courtesy check didn't fire when they ask.
            logger.debug(
                f'session count check skipped: {type(_e).__name__}: {_e}')

    def _resolve_db_path(self) -> str:
        """Resolve DB base path from project_config.tcl. MANDATORY.

        Reads project(race,db_path) from project config. Errors loudly if:
          - the key isn't set  (nothing to fall back on — every project
            needs a race area for cross-run tracking)
          - the resolved directory doesn't exist AND can't be created
            (writing to a bogus path silently corrupts the reproducibility
            story; better to fail fast so the CAD team fixes the config)

        Convention: $db_path/$project/$domain/$flow/$user_$run.db
        Example:    /proj/phoenix/cbflow_db/phoenix/PD/SYNTH_PNR/vmerugu_run0.db
        """
        project_name = self.env_vars.get('CBFLOW_PROJECT_NAME', '')
        # project(race,db_path) can live in the global project identity file
        # or ANY discipline's project overlay — the cascade resolver sources
        # them all (the flow's own discipline overlay last) and emits the
        # winning value; no regex scan of the config files here.
        cfg = getattr(self, '_resolved_config', None) or \
            _cfg.load_resolved_config(self.flow_type, self.run_dir, env=self.env_vars)
        db_path = _cfg.optional(cfg, 'project(race,db_path)') or ''
        # Project config files that fed the cascade (for error messages).
        cfg_hit = ' '.join(s.split(':', 1)[1] for s in cfg.get('_sources', '').split()
                           if s.startswith(('global_project:', 'disc_project:')))

        # ── Mandatory ─────────────────────────────────────────────────────
        if not db_path:
            raise RuntimeError(
                f"project(race,db_path) is not set in the {project_name} "
                f"project config. This is required — every run's DB must live "
                f"in a shared race area for cross-run tracking. Add:\n"
                f"    set project(race,db_path) \"/proj/{project_name}/race_db\"\n"
                f"to the {project_name} project config "
                f"(<DISC>/config/project/{project_name}/<ver>/{project_name}_<disc>_config.tcl).")

        # ── Validate ──────────────────────────────────────────────────────
        # Accept: (a) already a directory, or (b) parent exists and target
        # can be created. Reject: parent doesn't exist / permission denied.
        if not os.path.isdir(db_path):
            parent = os.path.dirname(os.path.abspath(db_path))
            if not os.path.isdir(parent):
                raise RuntimeError(
                    f"project(race,db_path) = '{db_path}' — parent directory "
                    f"'{parent}' does not exist. Create the race area on this "
                    f"host first, or update the path in {cfg_hit or project_name+'_config.tcl'}.")
            try:
                os.makedirs(db_path, exist_ok=True)
                logger.info(f"Created race db area: {db_path}")
            except OSError as e:
                raise RuntimeError(
                    f"project(race,db_path) = '{db_path}' — cannot create "
                    f"directory: {e}. Check permissions or update the path in "
                    f"{cfg_hit or project_name+'_config.tcl'}.")

        return db_path

    def _validate_required_inputs(self, job: Job) -> list:
        """Check if required input files exist before executing a stage.
        Returns list of missing files, or empty list if all OK."""
        if not hasattr(self, '_required_inputs_cache'):
            self._required_inputs_cache = {}
            # Read required_inputs from node config. Discipline-overlay config
            # lives under the discipline root (flow(discipline_dir,<DISC>)) of
            # the flow's flow(discipline,<FLOW>) — both required.
            from core import registry
            flow_dir = registry.discipline_dir(registry.flow_discipline(self.flow_type))
            cfg_ver = self.env_vars.get('FLOW_CONFIG_VERSION') or \
                registry.config_version('FLOW_CONFIG_VERSION')
            nc_path = os.path.join(flow_dir, 'config', 'flow', cfg_ver,
                                   'node_configs', f'{self.flow_type}_config.tcl')
            config = ''
            if os.path.exists(nc_path):
                with open(nc_path) as f:
                    config = f.read()
            if config:
                # Match both: set flow(required_inputs,stage) "files" AND array set {required_inputs,stage {files}}
                for m in re.finditer(r'required_inputs,(\w+)\)\s+"([^"]*)"', config):
                    stage = m.group(1)
                    files = m.group(2).split()
                    self._required_inputs_cache[stage] = files

        required = self._required_inputs_cache.get(job.stage, [])
        missing = []
        for f in required:
            full_path = os.path.join(self.run_dir, f)
            if not os.path.exists(full_path):
                missing.append(f)
        return missing

    def _sync_from_db(self, target_jobs: set, completed: set, failed: set):
        """Re-sync in-memory job status from DB to catch external changes.
        Called each iteration of execute_jobs() loop so that retrace/bypass/
        forcevalidate actions from the dashboard take effect immediately."""
        try:
            db_status = self.db.get_completed()  # {name: status} for completed jobs
            # Also get invalidated/ready jobs
            conn = _sqlite_connect(self.db.db_path)
            cur = conn.execute(
                "SELECT job_name, status FROM jobs "
                "WHERE id IN (SELECT MAX(id) FROM jobs GROUP BY job_name)")
            db_latest = {row[0]: row[1] for row in cur}
            conn.close()

            for name in list(target_jobs - completed - failed):
                job = self.jobs.get(name)
                if not job:
                    continue
                db_st = db_latest.get(name, '')
                if not db_st:
                    continue

                # External invalidation: DB says INVALIDATED but we think PENDING
                if db_st == Job.INVALIDATED and job.status == Job.PENDING:
                    job.status = Job.INVALIDATED
                    logger.info(f"  [{job.stage}/{job.subnode}] externally invalidated — skipping")

                # External bypass: DB says BYPASSED
                elif db_st == Job.BYPASSED and job.status != Job.BYPASSED:
                    job.status = Job.BYPASSED
                    completed.add(name)
                    logger.info(f"  [{job.stage}/{job.subnode}] externally bypassed")

                # Decision-driven bypass: DB says BYPASSED_BY_DECISION
                elif db_st == Job.BYPASSED_BY_DECISION and job.status != Job.BYPASSED_BY_DECISION:
                    job.status = Job.BYPASSED_BY_DECISION
                    completed.add(name)
                    logger.info(f"  [{job.stage}/{job.subnode}] bypassed by decision")

                # External force-validate: DB says FORCE_VALIDATED
                elif db_st == Job.FORCE_VALIDATED and job.status != Job.FORCE_VALIDATED:
                    job.status = Job.FORCE_VALIDATED
                    completed.add(name)
                    logger.info(f"  [{job.stage}/{job.subnode}] externally force-validated")

                # External ready reset (shouldn't happen often but handle it)
                elif db_st == Job.READY and job.status == Job.PENDING:
                    job.status = Job.READY

        except Exception as e:
            # Elevate from debug to warning — a DB sync failure means
            # external BYPASS/FORCE_VALIDATE/INVALIDATE commits from the
            # dashboard are silently ignored and the engine runs with
            # stale in-memory state. Operator needs to see this.
            logger.warning(f"RACE: DB sync failed ({type(e).__name__}: {e}) — "
                           f"external status commits may be ignored this tick")

    # ─── Decision-stage resolution ──────────────────────────────────────────

    def _maybe_resolve_decision(self, job: Job, completed: set, target_jobs: set):
        """Fire when a decision stage's LAST subnode (sentinel or finish) completes.

        Reads the chosen outcome via the configured source (file / exit_code /
        metric), writes the audit row, and marks every job in a NON-selected
        downstream branch as BYPASSED_BY_DECISION so the next ready-sweep
        unblocks the chosen chain naturally.

        Must hold `self._state_lock` across the whole body: two parallel
        subnodes of the SAME decision stage completing simultaneously could
        otherwise both pass the "fire once" guard, double-write the audit
        row, and race on the `self.jobs[*].status` bypass writes. Lock
        acquisition is cheap (uncontended in the single-decision case) and
        serializes only during decision resolution.
        """
        with self._state_lock:
            self._resolve_decision_locked(job, completed, target_jobs)

    def _resolve_decision_locked(self, job: Job, completed: set, target_jobs: set):
        """Body of _maybe_resolve_decision — must be called with _state_lock held."""
        stage = job.stage
        if stage not in self._decision_outcomes:
            return
        # Idempotence guard, scoped per-stage: if ANY of the downstream
        # stages listed in decision_next (for any outcome) is already
        # BYPASSED_BY_DECISION, this stage's resolution already fired —
        # don't double-record. Narrower than "any bypass anywhere" so
        # multiple decision stages in one flow resolve independently.
        downstream_stages = set()
        for nxt in self._decision_next.get(stage, {}).values():
            downstream_stages.update(nxt)
        _already_resolved = any(
            j.stage in downstream_stages and j.status == Job.BYPASSED_BY_DECISION
            for j in self.jobs.values()
        )
        if _already_resolved:
            return
        # Only fire once per decision stage — on the sentinel (if present)
        # or on the terminal subnode of the stage (`finish`).
        if job.job_type == 'stage' and job.subnode == '_sentinel':
            pass  # sentinel fires last — ideal hook
        elif job.subnode == 'finish':
            # Decision stage without a sentinel — fire on finish instead
            if stage in self.jobs and self.jobs[stage].job_type == 'stage':
                return  # sentinel will fire; wait for it
        else:
            return

        outcome = self._read_decision_outcome(stage)
        logger.info(f"  [decision] {stage} → outcome='{outcome}'")

        # Record audit row (run_seq increments on retrace — see retrace()).
        try:
            self.db.record_decision_outcome(stage, outcome,
                                            self._decision_source.get(stage, 'file'),
                                            'engine')
        except Exception as _e:
            logger.warning(f"  [decision] audit write failed for {stage}: {_e}")

        # Bypass the non-selected branches. The config author declares the
        # EXACT set of stages that fire per outcome via `decision_next` —
        # the engine honors that list verbatim (no transitive walk). Stages
        # downstream of a bypassed stage keep running IF they have another
        # satisfied dep (BYPASSED_BY_DECISION counts as satisfied). This
        # lets a stage like release_data1 execute in BOTH outcomes even
        # when its direct dep (signoff1) is bypassed in the pre-PD path.
        taken      = set(self._decision_next[stage].get(outcome, []))
        all_edges  = set()
        for oc, nxt in self._decision_next[stage].items():
            all_edges.update(nxt)
        bypass_set = all_edges - taken

        # Translate stage-level bypass into job-level status writes.
        bypassed_jobs = []
        for name, j in self.jobs.items():
            if j.stage in bypass_set and name not in completed and name in target_jobs:
                j.status = Job.BYPASSED_BY_DECISION
                bypassed_jobs.append(j)
        for j in bypassed_jobs:
            self.db.record_direct(j, Job.BYPASSED_BY_DECISION)
            completed.add(j.name)
        if bypassed_jobs:
            logger.info(f"  [decision] bypassed {len(bypassed_jobs)} jobs "
                        f"in {len(bypass_set)} non-selected stages")

    def _read_decision_outcome(self, stage: str) -> str:
        """Resolve the outcome key for a decision stage.

        Supports:
          · source=file: read work/<flow>/<stage>/outputs/decision_outcome.txt
          · source=exit_code: inspect self.jobs[<stage>_finish].exit_code and
            map via decision_exit_map,<stage>,<rc> (fallback only; file wins)
          · source=metric: deferred to a follow-up; currently falls back to default
        Falls back to decision_default on any error.
        """
        src = self._decision_source.get(stage, 'file')
        default_outcome = self._decision_default.get(stage, '')
        valid = set(self._decision_outcomes.get(stage, []))
        if src == 'file':
            path = os.path.join(self.run_dir, 'work', self.flow_type, stage,
                                'outputs', 'decision_outcome.txt')
            try:
                with open(path, encoding='utf-8') as f:
                    out = f.read().strip()
                if out in valid:
                    return out
                logger.warning(f"  [decision] {stage}: outcome '{out}' not in "
                               f"declared outcomes {sorted(valid)} — using default")
            except OSError as _e:
                logger.warning(f"  [decision] {stage}: cannot read outcome file "
                               f"({_e}); using default")
        elif src == 'exit_code':
            logger.debug(f"  [decision] {stage}: exit_code source not yet wired; "
                         f"using default")
        else:
            logger.debug(f"  [decision] {stage}: source={src!r} not implemented; "
                         f"using default")
        return default_outcome

    def _execute_job(self, job: Job) -> int:
        """Execute a single job. Returns exit code."""
        if job.job_type == 'stage' and job.subnode == '_sentinel':
            # Sentinel — mark stage complete in DB
            self.db.record_start(job)
            self.db.record_complete(job, 0)
            logger.info(f"  [{job.stage}] stage complete")
            return 0

        # ── Pre-execution check: required input files from upstream ──
        # Only check on the first subnode (setup) of each stage.
        # Skip in test mode — no real EDA outputs are produced.
        def _truthy(v):
            return str(v).strip().strip('"').lower() in ('true', '1', 'yes', 'on', 'y', 't')
        is_test_mode = _truthy(self.env_vars.get('CBFLOW_TEST_MODE', '')) or \
                       _truthy(os.environ.get('CBFLOW_TEST_MODE', ''))
        if not is_test_mode:
            # Check user_config.tcl for `set flow(test_mode) "..."`. Pre-fix
            # the test used `'test_mode' in line and '"true"' in line`, which
            # matched comments like `# test_mode "true" was removed` →
            # silently disabled input validation on real production runs.
            # Now anchor on an actual `set flow(test_mode) <truthy>` line.
            uc = os.path.join(self.run_dir, 'setup', 'user_config.tcl')
            if os.path.exists(uc):
                import re as _re_tm
                _tm_pat = _re_tm.compile(
                    r'^[ \t]*set\s+flow\(test_mode\)\s+"?([a-zA-Z0-9]+)"?')
                try:
                    with open(uc, encoding='utf-8') as f:
                        for line in f:
                            m = _tm_pat.match(line)
                            if m and _truthy(m.group(1)):
                                is_test_mode = True
                                break
                except (OSError, UnicodeDecodeError):
                    pass
        if not is_test_mode and job.subnode in ('setup', job.stage.rstrip('0123456789')):
            missing = self._validate_required_inputs(job)
            if missing:
                logger.error(f"  [{job.stage}/{job.subnode}] BLOCKED — required input files missing:")
                for f in missing:
                    logger.error(f"    MISSING: {f}")
                logger.error(f"  This usually means the upstream stage failed to produce its output.")
                logger.error(f"  Check the upstream stage's logs for errors.")
                self.db.record_start(job)
                self.db.record_complete(job, 1, f'Missing required inputs: {", ".join(missing)}')
                return 1

        # Subnode/leaf job — execute handler
        self.db.record_start(job)
        logger.info(f"  [{job.stage}/{job.subnode}] running...")

        # Build environment: os.environ + .run.cbflow.env + engine vars
        run_env = os.environ.copy()
        # Load ALL vars from .run.cbflow.env (SCRIPTS_ROOT, CONFIG_ROOT, etc.)
        env_file = os.path.join(self.run_dir, '.run.cbflow.env')
        if os.path.exists(env_file):
            with open(env_file) as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#') and '=' in line:
                        if line.startswith('export '):
                            line = line[7:]
                        k, v = line.split('=', 1)
                        run_env[k] = v.strip('"').strip("'")
        run_env.update(self.env_vars)
        run_env['CBFLOW_ENGINE'] = '1'
        run_env['CBFLOW_RUN_DIR'] = self.run_dir
        run_env['CBFLOW_NODE_NAME'] = job.stage
        run_env['CBFLOW_SUBNODE'] = job.subnode

        try:
            # Log to work/<FLOW>/<stage>/run/<node_name>.log (tool run log)
            log_dir = os.path.join(self.run_dir, 'work', self.flow_type, job.stage, 'run')
            os.makedirs(log_dir, exist_ok=True)
            log_file = os.path.join(log_dir, f'{job.name}.log')

            with open(log_file, 'w') as lf:
                self._write_restricted_override_banner(lf, job)
                proc = subprocess.Popen(
                    job.command, shell=True, env=run_env,
                    cwd=self.run_dir, start_new_session=True,
                    stdout=lf, stderr=subprocess.STDOUT)
                # Lock around registry insert — signal handler iterates
                # self._running_processes to issue killpg. Without the
                # lock, a signal firing exactly between Popen() and
                # the dict-set could miss this process entirely.
                with self._state_lock:
                    job.pid = proc.pid
                    self._running_processes[job.name] = proc
                try:
                    proc.wait(timeout=self._get_timeout(job))
                finally:
                    with self._state_lock:
                        self._running_processes.pop(job.name, None)

            exit_code = proc.returncode
            error_msg = ''

            if exit_code != 0:
                # Read log for detailed error context
                try:
                    with open(log_file) as lf:
                        lines = lf.readlines()

                    # Extract ERROR/FATAL/error lines for summary
                    error_lines = [l.rstrip() for l in lines if any(
                        k in l.upper() for k in ('ERROR', 'FATAL', 'FAILED', 'ABORT')
                    )]
                    tail = ''.join(lines[-30:]) if len(lines) > 30 else ''.join(lines)

                    if error_lines:
                        error_summary = '\n'.join(error_lines[-10:])
                        error_msg = f"ERRORS:\n{error_summary}\n\nLog tail:\n{tail}"
                    else:
                        error_msg = f"Process exited with code {exit_code} (no ERROR lines found)\n\nLog tail:\n{tail}"
                except OSError as _log_err:
                    logger.debug(f'log tail read failed for {log_file}: {_log_err}')
                    error_msg = f"Process exited with code {exit_code}. Log: {log_file}"

            self.db.record_complete(job, exit_code, error_msg)

            # ── Record log summary and LSF details to DB ──
            self._record_log_summary(job.name, job.stage, log_file)
            self._record_lsf_details(job.name, job)
            self._process_status_hook(job)

            if exit_code == 0:
                logger.info(f"  [{job.stage}/{job.subnode}] done")
            else:
                logger.error(f"  [{job.stage}/{job.subnode}] FAILED (exit={exit_code})")
                logger.error(f"  Log: {log_file}")
                # Print first few error lines to console
                if error_msg:
                    for line in error_msg.split('\n')[:5]:
                        logger.error(f"  {line}")

            return exit_code

        except subprocess.TimeoutExpired:
            # Pre-fix: proc.kill() only SIGKILLed the shell (Popen was
            # created with shell=True + start_new_session=True). Tool
            # grandchildren got reparented to init and kept running —
            # licenses held forever. Use killpg to tear down the whole
            # session, same as _kill_running_processes.
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except (ProcessLookupError, PermissionError, OSError):
                try:
                    proc.kill()
                except (ProcessLookupError, OSError) as _kill_err:
                    logger.debug(f'proc.kill failed for {job.name}: {_kill_err}')
            with self._state_lock:
                self._running_processes.pop(job.name, None)
            error_msg = f"Job timed out after {self._get_timeout(job)}s. Stage: {job.stage}, Subnode: {job.subnode}"
            self.db.record_complete(job, 124, error_msg)
            logger.error(f"  [{job.stage}/{job.subnode}] TIMEOUT — {error_msg}")
            return 124
        except Exception as e:
            # Pre-fix: exception path popped from registry without
            # killing proc. If an error raised after Popen() succeeded,
            # the subprocess leaked and we lost the handle to kill it.
            if proc is not None and proc.poll() is None:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                except (ProcessLookupError, PermissionError, OSError):
                    try:
                        proc.kill()
                    except OSError as _kill_err:
                        logger.warning(
                            f"proc.kill() for {job.name} raised {_kill_err!r} "
                            f"— process already gone or killpg succeeded first.")
            # Mutating _running_processes requires _state_lock — the signal
            # handler iterates the dict concurrently to issue bkill/killpg.
            # The old `pop` without the lock could race with the handler
            # mid-iteration and raise RuntimeError (dict mutated during iter)
            # or send a kill to a stale PID that was recycled.
            with self._state_lock:
                self._running_processes.pop(job.name, None)
            error_msg = f"Execution error: {str(e)}\nCommand: {job.command}"
            self.db.record_complete(job, 1, error_msg)
            logger.error(f"  [{job.stage}/{job.subnode}] ERROR: {e}",
                         exc_info=True)
            return 1

    def force_stop_job(self, job_name: str) -> dict:
        """Force-stop a running job by killing its process (local) or bkill (LSF)."""
        import signal

        # flow(use_lsf) is set in flow_config.tcl with a documented default and
        # may be overridden in user_config.tcl — the cascade resolver guarantees
        # one of those wrote it. Missing here means the cascade is broken; we
        # want a loud error rather than silently choosing 'false'.
        use_lsf = _cfg.require(self._resolved_config, 'flow(use_lsf)') == 'true'

        # Find matching running processes (exact match or stage-level: kill all subnodes)
        killed = []
        job_names_to_kill = []

        # If job_name matches a stage, kill all its subnodes
        for name, job in self.jobs.items():
            if name == job_name or job.stage == job_name:
                job_names_to_kill.append(name)

        if not job_names_to_kill:
            return {'ok': False, 'error': f'Job not found: {job_name}'}

        for name in job_names_to_kill:
            job = self.jobs.get(name)
            if not job:
                continue

            # Snapshot Popen handle under the lock so a worker thread
            # completing concurrently can't flip _running_processes
            # between our .get() and our kill. Pre-fix the get/pop
            # happened outside the lock on different sides of the kill
            # block — a race could leak a kill against a recycled PID
            # or lose the kill entirely if the worker popped first.
            with self._state_lock:
                proc = self._running_processes.get(name)
            if proc and proc.poll() is None:
                if use_lsf and job.lsf_job_id:
                    # LSF mode — use bkill
                    try:
                        subprocess.run(['bkill', str(job.lsf_job_id)],
                                       capture_output=True, timeout=10)
                        killed.append(f'{name} (bkill {job.lsf_job_id})')
                    except Exception as e:
                        logger.error(f"bkill failed for {name}: {e}")
                        proc.kill()
                        killed.append(f'{name} (kill pid={proc.pid})')
                else:
                    # Local mode — kill process group
                    try:
                        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                    except (ProcessLookupError, PermissionError):
                        proc.kill()
                    killed.append(f'{name} (kill pid={proc.pid})')

                # Hold _state_lock across the pop + status flip so the
                # main DAG tick doesn't observe status=READY before
                # _running_processes clears it (and vice versa for the
                # signal handler).
                with self._state_lock:
                    self._running_processes.pop(name, None)
                    job.status = Job.READY
                if self.db:
                    self.db.record_complete(job, 137, 'Force-stopped by user')

            elif use_lsf and job.lsf_job_id and job.status == 'RUNNING':
                # Process not in our dict but has LSF ID — bkill it
                try:
                    subprocess.run(['bkill', str(job.lsf_job_id)],
                                   capture_output=True, timeout=10)
                    killed.append(f'{name} (bkill {job.lsf_job_id})')
                except Exception as e:
                    logger.error(f"bkill failed for {name}: {e}")
                job.status = Job.READY
                if self.db:
                    self.db.record_complete(job, 137, 'Force-stopped by user (bkill)')

            elif job.pid and job.status == 'RUNNING':
                # Fallback: we have a PID but no Popen reference
                try:
                    os.kill(job.pid, signal.SIGTERM)
                    killed.append(f'{name} (kill pid={job.pid})')
                except (ProcessLookupError, PermissionError):
                    killed.append(f'{name} (pid={job.pid} already dead)')
                job.status = Job.READY
                if self.db:
                    self.db.record_complete(job, 137, 'Force-stopped by user')

        if killed:
            return {'ok': True, 'message': f'Stopped: {", ".join(killed)}'}
        return {'ok': False, 'error': f'No running process found for: {job_name}'}

    def _get_jobs_for_target(self, target: str) -> set:
        """Get all jobs needed to complete a target (stage + its dependencies).

        Two distinct paths:
        - target is a STAGE job → include the stage's siblings (subnodes) and
          all upstream stages' siblings. This is the "run the whole stage"
          semantic.
        - target is a non-stage job (a specific subnode) → include only that
          subnode + its direct upstream deps, NOT sibling subnodes. This is
          the "run just this subnode" semantic that `--subnode <X>` needs.
        """
        if target in self.jobs and self.jobs[target].job_type == 'stage':
            needed = set()
            self._collect_upstream(target, needed, fan_out_siblings=True)
            return needed
        elif target in self.jobs:
            # Specific subnode/job — do NOT fan out to siblings.
            needed = set()
            self._collect_upstream(target, needed, fan_out_siblings=False)
            return needed
        else:
            # Unknown target — DO NOT silently rewrite to a stage name. Doing
            # so caused subnode typos to pull in every sibling subnode of
            # the inferred stage (bug from production). Surface the error.
            logger.error(f"Unknown target: {target!r}")
            return set()

    def _collect_upstream(self, job_name: str, needed: set, fan_out_siblings: bool = False):
        """Recursively collect a job and all its upstream dependencies.

        fan_out_siblings: when True AND the current job is a STAGE, also pull
        in every sibling subnode of that stage. When False, only deps follow.
        Always False for recursive descent into upstream deps — we never want
        an upstream stage to fan its siblings into the schedule for a
        single-subnode target.
        """
        if job_name in needed:
            return
        needed.add(job_name)
        job = self.jobs.get(job_name)
        if not job:
            return
        for dep in job.deps:
            self._collect_upstream(dep, needed, fan_out_siblings=False)
        if fan_out_siblings and job.job_type == 'stage':
            for name, j in self.jobs.items():
                if j.stage == job.stage and name not in needed:
                    needed.add(name)
                    for dep in j.deps:
                        self._collect_upstream(dep, needed, fan_out_siblings=False)

    def _get_timeout(self, job: Job) -> int:
        """Per-stage timeout in seconds from runtime,timeout,<stage>.

        The node config for every shipped flow sets a per-stage timeout
        (`runtime,timeout,<stage>` in minutes). require() errors loudly when
        a stage lacks one — that's a node_config gap to fix, not a place to
        silently apply a 4-hour blanket.
        """
        timeout_key = f'runtime,timeout,{job.stage}'
        if _cfg.optional(self._resolved_config, timeout_key) is None:
            # a node added with add-node inherits its base stage's timeout
            # (export_data2 -> runtime,timeout,export_data1), like its subnodes
            type_base = getattr(self, '_custom_node_types', {}).get(job.stage)
            if type_base:
                for k in sorted(self._resolved_config):
                    if re.fullmatch(rf'runtime,timeout,{re.escape(type_base)}\d+', k):
                        timeout_key = k
                        break
        timeout_min = _cfg.require(self._resolved_config, timeout_key)
        try:
            return int(timeout_min) * 60
        except ValueError as e:
            raise ValueError(
                f"CBflow config: {timeout_key} is not an integer "
                f"(got {timeout_min!r})"
            ) from e

    def _calc_runtime(self, job: Job) -> float:
        if job.start_time and job.end_time:
            try:
                t0 = datetime.fromisoformat(job.start_time)
                t1 = datetime.fromisoformat(job.end_time)
                return (t1 - t0).total_seconds()
            except (ValueError, TypeError) as _e:
                logger.debug(
                    f'runtime_from_times: unparseable start/end '
                    f'(start={start!r} end={end!r}): {_e}')
        return 0

    def _kill_running_processes(self):
        """Kill all currently running job processes to release licenses.

        Pre-fix: only killed local Popen handles. When flow(use_lsf)=true,
        that Popen was the local bsub wrapper — killing it did NOT cancel
        the LSF job on the compute host. LSF jobs kept running after
        user Ctrl-C, holding tool licenses. Now also bkill every job
        that captured an lsf_job_id regardless of local-handle state.

        Threading: snapshot the registry + job state inside the state
        lock so a worker completing concurrently can't leave us with
        an in-between view (e.g. lsf_job_id captured but process not
        yet in _running_processes, or vice versa). bkill of a stale
        LSF id after the real job completed is DANGEROUS on clusters
        that reuse numeric ids — snapshot (name, lsf_id, status)
        atomically, decide outside the lock, act under the frozen
        values.
        """
        import signal as _sig
        with self._state_lock:
            procs = list(self._running_processes.items())
            self._running_processes.clear()
            # Freeze (name, lsf_job_id, status) so a concurrent worker
            # that completes between the snapshot and the bkill cannot
            # cause us to kill a stale id.
            lsf_snapshot = [
                (name, getattr(job, 'lsf_job_id', None), job.status)
                for name, job in getattr(self, 'jobs', {}).items()
            ]
        for name, proc in procs:
            if proc.poll() is None:
                try:
                    os.killpg(os.getpgid(proc.pid), _sig.SIGTERM)
                    logger.info(f"  Killed {name} (pid={proc.pid})")
                except (ProcessLookupError, PermissionError, OSError):
                    try:
                        proc.kill()
                    except (ProcessLookupError, OSError) as _kill_err:
                        logger.debug(f'proc.kill fallback failed for {name}: {_kill_err}')
        # Also bkill any LSF-dispatched jobs that were RUNNING/PENDING
        # when we took the snapshot (bsub may have returned already
        # with -K, or the local proc may have been reaped before we
        # got here). Status read from the frozen snapshot.
        for name, lsf_id, status in lsf_snapshot:
            if lsf_id and status in ('RUNNING', 'PENDING'):
                try:
                    subprocess.run(['bkill', str(lsf_id)],
                                   capture_output=True, timeout=10)
                    logger.info(f"  bkill {name} LSF={lsf_id}")
                except Exception as e:
                    logger.warning(f"  bkill failed for {name} LSF={lsf_id}: {e}")

    def _handle_interrupt(self, signum, frame):
        """Shared handler for SIGINT / SIGTERM / SIGHUP.

        Pre-fix only SIGINT was wired. LSF/k8s/`kill <pid>`/ssh-disconnect
        send SIGTERM or SIGHUP, which Python handles with default action
        (immediate exit) — _kill_running_processes was never called,
        every child subprocess (start_new_session=True) was orphaned,
        EDA licenses stayed held, LSF jobs kept running.

        Also resets PENDING→READY in the DB on exit — the normal
        reset_stale_jobs path intentionally doesn't touch PENDING
        (assumes they belong to an active engine), so without this
        reset the next invocation deadlocks on stuck-forever PENDING
        rows.
        """
        sig_name = {signal.SIGINT: 'SIGINT',
                    signal.SIGTERM: 'SIGTERM'}.get(signum, f'signal={signum}')
        try:
            if signum == signal.SIGHUP:
                sig_name = 'SIGHUP'
        except AttributeError:
            pass
        logger.warning(f"\n{sig_name} received — killing running jobs and stopping...")
        self._interrupted = True
        self._kill_running_processes()
        try:
            db = getattr(self, 'db', None)
            if db and hasattr(db, '_reset_pending_on_interrupt'):
                db._reset_pending_on_interrupt()
        except Exception as e:
            logger.warning(f"Failed to reset PENDING on interrupt: {e}")

    def _report_failures(self, failed: set):
        """Print failure summary."""
        print(f"\n{'=' * 60}")
        print(f"  FAILURE REPORT")
        print(f"{'=' * 60}")
        for name in sorted(failed):
            job = self.jobs.get(name)
            if job:
                print(f"  FAILED: {name}")
                print(f"    Command: {job.command[:80]}...")
                print(f"    Exit:    {job.exit_code}")
                if job.start_time:
                    print(f"    Started: {job.start_time}")
        print(f"{'=' * 60}\n")
