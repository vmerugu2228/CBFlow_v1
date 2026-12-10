#!/usr/bin/env python3
"""
CBFlow Checklist Command Handler
Exit milestone checklist generation, status tracking, sign-off, and waiver management.
Usage: cbflow flow checklist <subcommand> [options]
"""

import argparse
import glob
import os
import sqlite3
import sys
import re
import json
from datetime import datetime, date, timedelta

# Configure unified logging
# Post cbflow_global utils-refactor: shared Python packages (core.paths,
# core.interactive, logging_config, cbflow_config, …) live under
# global/utils/, not PD/utils/. This PD-only command adds BOTH to sys.path
# so an un-sparsed clone resolves them whether the invoker set env or not.
import sys as _bootstrap_sys
_this = os.path.dirname(os.path.abspath(__file__))
_pd_utils = os.path.dirname(_this)
_umbrella = os.path.dirname(os.path.dirname(_pd_utils))
_global_utils = os.path.join(_umbrella, 'global', 'utils')
_global_cmds = os.path.join(_global_utils, 'commands')
if os.path.isdir(_global_cmds) and _global_cmds not in _bootstrap_sys.path:
    _bootstrap_sys.path.insert(0, _global_cmds)
if os.path.isdir(_global_utils) and _global_utils not in _bootstrap_sys.path:
    _bootstrap_sys.path.insert(0, _global_utils)
if _pd_utils not in _bootstrap_sys.path:
    _bootstrap_sys.path.insert(0, _pd_utils)

from logging_config import configure_logging, get_logger

import sys; sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import sys as _sys; _sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core.paths import get_cbflow_core_dir, get_flow_config_version

logger = configure_logging('cbflow.checklist')

# Phase-list cache (per run_dir). Phases are project-specific: each project
# declares its own list via `project(phases)` (e.g. bumblebee=LC1..LC5, others
# P0..P3). PHASE_ORDER is now derived at call time from the project's list.
_PHASE_ORDER_CACHE: dict = {}


def _phase_order(run_dir: str = None) -> dict:
    """Return {phase_name: index} for the project associated with run_dir.

    Pre 2026-11-03 this fell back to a hard-coded `['P0','P1','P2','P3']`
    when `get_phases()` returned empty, which silently misled projects
    using other phase names (bumblebee uses LC1-LC5) into treating every
    phase as unknown. The fallback is gone — phases must come from
    `project(phases)` in the project config. Callers invoking this
    without a run_dir may get an empty dict (indicating no project
    context); _phase_index guards against that explicitly.
    """
    key = run_dir or ''
    if key in _PHASE_ORDER_CACHE:
        return _PHASE_ORDER_CACHE[key]
    try:
        from tcl_config_parser import get_phases
        phases = get_phases(run_dir=run_dir)
    except Exception:
        phases = []
    order = {p.upper(): i for i, p in enumerate(phases)}
    _PHASE_ORDER_CACHE[key] = order
    return order


#: sentinel for "phase not in the current project's list". Large enough
#: to defer any comparison-based scheduling into the far future without
#: risking int overflow in downstream arithmetic. int(1e6) instead of
#: float('inf') so callers that pass the value into `str.zfill` / string
#: formatting still work.
_PHASE_INDEX_UNKNOWN = 10_000


def _phase_index(phase_name: str, run_dir: str = None) -> int:
    """Return 0-based index of `phase_name` in the project's phase list.

    Accepts either a phase name (P0, LC2, ...) or a numeric index string ("2").

    Unknown phase name → `_PHASE_INDEX_UNKNOWN` (a very large ordinal), NOT
    0. Returning 0 for unknown phases made a check with `min_phase "LC5"`
    look active from P0 in a P0..P3-only project — `cur < req` was False
    when both sides were 0 — silently blocking early sign-offs with a
    check that should have deferred. The sentinel keeps `cur < req` True
    for any real current phase, so unknown-phase checks stay dormant
    until the phase list is repaired or the check's min_phase is fixed.

    None / empty → 0 (documented "always active" semantics — matches the
    prior contract for the min_phase-omitted case).
    """
    if phase_name is None:
        return 0
    s = str(phase_name).strip()
    if not s:
        return 0
    if s.isdigit():
        return int(s)
    order = _phase_order(run_dir)
    if not order:
        # No phase list resolved — project config is incomplete. Fail
        # loud; prior behavior silently fell back to P0-P3 and misled
        # projects using LC1-LC5 (bumblebee) or other naming schemes.
        raise RuntimeError(
            f"_phase_index: project(phases) is empty or unresolved. "
            f"Phases are project-defined and must be declared in "
            f"global/config/project/<proj>/v1.0.0/<proj>_config.tcl "
            f"as `set project(phases) {{P0 P1 P2 P3}}` (or LC1-LC5, "
            f"or whatever your project uses). Called with "
            f"phase_name={phase_name!r} run_dir={run_dir!r}.")
    if s.upper() not in order:
        logger.warning(
            f'_phase_index: phase {s!r} not in project phase list '
            f'{list(order.keys())} — deferring check (sentinel index '
            f'{_PHASE_INDEX_UNKNOWN}). Add {s!r} to project(phases) or '
            f'fix the check\'s min_phase.')
        return _PHASE_INDEX_UNKNOWN
    return order[s.upper()]


def _phase_from_index(idx: int, run_dir: str = None) -> str:
    order = _phase_order(run_dir)
    for name, i in order.items():
        if i == idx:
            return name
    return f'phase[{idx}]'


# Back-compat shim — some legacy callers still reference PHASE_ORDER as a
# module-level dict. Populate with the current project's mapping when the
# module is imported; per-run_dir accuracy still comes from _phase_index().
PHASE_ORDER = _phase_order()



from _tcl_utils import find_balanced_close as _tcl_find_balanced_close
from _tcl_utils import tcl_quote as _tcl_quote


def _resolve_global_dir() -> str:
    """Resolve CBFLOW_GLOBAL_DIR, falling back to deriving from core_dir."""
    g = os.environ.get('CBFLOW_GLOBAL_DIR') or ''
    if g and os.path.isdir(g):
        return g
    # Fallback: global/ is a sibling of PD/ (CBFLOW_CORE_DIR). The checklist
    # was PD-only pre 2026-11-03 so this fallback never fired until the
    # exit-config layer moved under global/.
    core_dir = get_cbflow_core_dir()
    repo_root = os.path.dirname(core_dir)
    return os.path.join(repo_root, 'global')


def get_exit_config_dir() -> str:
    """Get exit criteria config directory.

    Post 2026-11-03 the exit-config layer lives at `global/config/exit/`
    (not under PD/) — exit milestones are discipline-owned but centrally
    declared, so every discipline reads from the same global tree. The
    `milestone_info(discipline)` field inside each config declares which
    discipline owns the milestone.
    """
    global_dir = _resolve_global_dir()
    version = get_flow_config_version()
    return os.path.join(global_dir, 'config', 'exit', version)


def get_milestone_config_path(milestone: str) -> str:
    """Get the config file path for a given milestone."""
    return os.path.join(get_exit_config_dir(), f'{milestone}_config.tcl')


def get_milestone_discipline(milestone: str) -> str:
    """Return the discipline owning `milestone` ('PD' / 'DFT' / 'DV').

    Reads `set milestone_info(discipline) "..."` from the milestone's
    config file. Returns '' when the field is absent (treat as unassigned
    — list / list-checks will show the milestone under every discipline
    filter in that case, to avoid silently hiding it).
    """
    path = get_milestone_config_path(milestone)
    if not os.path.exists(path):
        return ''
    try:
        with open(path) as f:
            content = f.read()
    except OSError:
        return ''
    m = re.search(r'set\s+milestone_info\(discipline\)\s+"([^"]*)"', content)
    return m.group(1).upper() if m else ''


def get_available_milestones(discipline: str = '') -> list:
    """Scan the exit config directory for milestone configs.

    When `discipline` is set (one of 'PD', 'DFT', 'DV'), only milestones
    whose `milestone_info(discipline)` matches (case-insensitive) are
    returned. Untagged milestones (missing discipline field) are included
    in every filtered list — this avoids silently hiding a milestone
    whose discipline tag was forgotten.
    """
    config_dir = get_exit_config_dir()
    if not os.path.isdir(config_dir):
        return []
    skip = ('waiver_config.tcl', 'threshold_overrides.tcl', 'remediation_config.tcl')
    all_ms = sorted(f.replace('_config.tcl', '') for f in os.listdir(config_dir)
                    if f.endswith('_config.tcl') and f not in skip)
    if not discipline:
        return all_ms
    disc = discipline.upper()
    return [m for m in all_ms
            if get_milestone_discipline(m) in ('', disc)]


def parse_milestone_info(content: str) -> dict:
    """Parse milestone_info fields from TCL config."""
    return dict(re.findall(r'set\s+milestone_info\((\w+)\)\s+"([^"]*)"', content))


def parse_tcl_array_block(content: str, array_name: str) -> dict:
    """Parse a TCL 'array set <name> { "key" { "f" "v" ... } ... }' block.

    Uses brace-depth counting to correctly handle nested TCL braces.
    """
    # Find start of array set block
    start_pat = rf'array\s+set\s+{re.escape(array_name)}\s+\{{'
    start_m = re.search(start_pat, content)
    if not start_m:
        return {}

    # Extract outer block by counting braces
    pos = start_m.end()
    depth = 1
    while pos < len(content) and depth > 0:
        if content[pos] == '{':
            depth += 1
        elif content[pos] == '}':
            depth -= 1
        pos += 1
    block = content[start_m.end():pos - 1]

    # Parse entries: "name" { ... } using brace counting
    result = {}
    entry_pat = re.compile(r'"([^"]+)"\s+\{')
    for em in entry_pat.finditer(block):
        name = em.group(1)
        p = em.end()
        d = 1
        while p < len(block) and d > 0:
            if block[p] == '{':
                d += 1
            elif block[p] == '}':
                d -= 1
            p += 1
        body = block[em.end():p - 1]
        result[name] = _parse_tcl_kv(body)
    return result


def _parse_tcl_kv(body: str) -> dict:
    r""""key" value pairs of a check body. A value is a Tcl list element:
    "quoted" (backslash substitution applies: "\\s" is the regex \s) or
    {braced} (literal, nested braces allowed — e.g. regex \d{3})."""
    out, i, n = {}, 0, len(body)
    while True:
        m = re.compile(r'"([^"]+)"\s+').search(body, i)
        if not m:
            return out
        key, i = m.group(1), m.end()
        if i < n and body[i] == '"':
            j, buf = i + 1, []
            while j < n and body[j] != '"':
                if body[j] == '\\' and j + 1 < n:
                    buf.append(body[j + 1]); j += 2
                else:
                    buf.append(body[j]); j += 1
            out[key] = ''.join(buf); i = j + 1
        elif i < n and body[i] == '{':
            j, d = i + 1, 1
            while j < n and d:
                if body[j] == '\\':
                    j += 2; continue
                d += {'{': 1, '}': -1}.get(body[j], 0); j += 1
            out[key] = body[i + 1:j - 1]; i = j
        else:
            i = m.end()


def parse_mandatory_files(content: str) -> list:
    """Parse `set mandatory_files {…}` or `set mandatory_files [list …]` from a
    TCL config. Braces / brackets are balanced, so `${design_name}` inside an
    entry does not end the list (it used to: BTO's 9 files read as 3)."""
    m = re.search(r'set\s+mandatory_files\s+([\{\[])', content)
    if not m:
        return []
    open_c = m.group(1)
    close_c = '}' if open_c == '{' else ']'
    i, depth = m.end(), 1
    while i < len(content) and depth:
        c = content[i]
        if c == '\\':
            i += 2
            continue
        if c == open_c:
            depth += 1
        elif c == close_c:
            depth -= 1
        i += 1
    body = content[m.end():i - 1]
    if open_c == '[':
        body = re.sub(r'^\s*list\b', '', body)
    quoted = re.findall(r'"([^"]+)"', body)
    return quoted if quoted else [w for w in body.replace('\\\n', ' ').split() if w != '\\']


def parse_simple_tcl_array(content: str, array_name: str) -> dict:
    """Parse a TCL 'array set <name> { k1 v1 k2 v2 ... }' (flat key-value pairs)."""
    pat = rf'array\s+set\s+{re.escape(array_name)}\s+\{{([^}}]+)\}}'
    m = re.search(pat, content)
    if not m:
        return {}
    pairs = re.findall(r'(\w+)\s+"?([^"\s}]+)"?', m.group(1))
    return dict(pairs)


def load_check_library(milestone_name: str, check_packs: dict) -> dict:
    """Load checks from category library files that apply to a milestone.

    Args:
        milestone_name: e.g. 'FP_EXIT', 'PRO_EXIT', 'BTO'
        check_packs: {category: min_phase} from the milestone config

    Returns:
        dict of check_name -> check_config (with pack_min_phase injected)
    """
    checks_dir = os.path.join(get_exit_config_dir(), 'checks')
    if not os.path.isdir(checks_dir):
        return {}

    library_checks = {}
    for category, pack_min_phase in check_packs.items():
        lib_file = os.path.join(checks_dir, f'{category}_checks.tcl')
        if not os.path.exists(lib_file):
            continue

        with open(lib_file, 'r') as f:
            content = f.read()

        # Parse the <category>_checks array
        all_checks = parse_tcl_array_block(content, f'{category}_checks')

        for name, cfg in all_checks.items():
            # Filter: only include checks whose applicable_milestones contains this milestone
            applicable = cfg.get('applicable_milestones', '')
            if milestone_name not in applicable.split():
                continue

            # Effective phase = max(check's own index, pack's index). Prefer
            # min_phase_index (numeric); fall back to legacy min_phase string.
            check_idx = _phase_index(
                cfg.get('min_phase_index', cfg.get('min_phase', '0')))
            pack_idx = _phase_index(pack_min_phase)
            cfg['min_phase_index'] = str(max(check_idx, pack_idx))
            cfg.pop('min_phase', None)
            cfg['source'] = f'{category}_checks'
            library_checks[name] = cfg

    return library_checks


def parse_milestone_config(config_path: str) -> dict:
    """Parse a complete milestone exit config TCL file into a structured dict."""
    if not os.path.exists(config_path):
        logger.error(f"Config file not found: {config_path}")
        return {}

    with open(config_path, 'r') as f:
        content = f.read()

    config = {
        'milestone_info': parse_milestone_info(content),
        'mandatory_checks': parse_tcl_array_block(content, 'mandatory_checks'),
        'optional_checks': parse_tcl_array_block(content, 'optional_checks'),
        'mandatory_files': parse_mandatory_files(content),
        'deliverables': parse_tcl_array_block(content, 'deliverables'),
        'check_packs': parse_simple_tcl_array(content, 'check_packs'),
    }

    # Load library checks from check packs and merge as optional checks
    if config['check_packs']:
        milestone_name = config['milestone_info'].get('name', '')
        lib_checks = load_check_library(milestone_name, config['check_packs'])
        # Library checks go into a separate key (not merged into optional_checks)
        # so they can be displayed/evaluated separately
        config['library_checks'] = lib_checks
    else:
        config['library_checks'] = {}

    return config


def parse_waiver_config() -> dict:
    """Parse waiver_config.tcl into {policy, waivers, patterns}."""
    waiver_path = os.path.join(get_exit_config_dir(), 'waiver_config.tcl')
    result = {'policy': {}, 'waivers': {}, 'patterns': {}}
    if not os.path.exists(waiver_path):
        return result

    with open(waiver_path, 'r') as f:
        content = f.read()

    # Parse waiver_policy
    m = re.search(r'array\s+set\s+waiver_policy\s+\{([^}]+)\}', content)
    if m:
        result['policy'] = dict(re.findall(r'(\w+)\s+(\S+)', m.group(1)))

    # Parse waiver entries (W001,field "value")
    m = re.search(r'array\s+set\s+waiver\s+\{(.*?)\}\s*$', content, re.DOTALL | re.MULTILINE)
    if m:
        for wid, field, val in re.findall(r'(\w+),(\w+)\s+"([^"]*)"', m.group(1)):
            result['waivers'].setdefault(wid, {})[field] = val

    # Parse waiver_patterns
    m = re.search(r'array\s+set\s+waiver_patterns\s+\{(.*?)\}\s*$', content, re.DOTALL | re.MULTILINE)
    if m:
        for scope_m in re.finditer(r'(\w+)\s+\{([^}]*)\}', m.group(1)):
            result['patterns'][scope_m.group(1)] = re.findall(r'"([^"]+)"', scope_m.group(2))

    return result


def parse_threshold_overrides() -> dict:
    """Parse threshold_overrides.tcl into {policy, project, phase} dicts."""
    override_path = os.path.join(get_exit_config_dir(), 'threshold_overrides.tcl')
    result = {'policy': {}, 'project': {}, 'phase': {}}
    if not os.path.exists(override_path):
        return result

    with open(override_path, 'r') as f:
        content = f.read()

    m = re.search(r'array\s+set\s+override_policy\s+\{([^}]+)\}', content)
    if m:
        result['policy'] = dict(re.findall(r'(\w+)\s+(\S+)', m.group(1)))

    # default_thresholds: milestone,metric value; phase_defaults: phase,milestone,metric value
    result['default'], result['phase_default'] = {}, {}
    for bm in re.finditer(r'array\s+set\s+default_thresholds\s+\{([^}]+)\}', content):
        for ms, met, val in re.findall(r'(\w+),(\w+)\s+([\d.e+-]+)', bm.group(1)):
            result['default'][(ms, met)] = val
    for bm in re.finditer(r'array\s+set\s+phase_defaults\s+\{([^}]+)\}', content):
        for ph, ms, met, val in re.findall(r'(\w+),(\w+),(\w+)\s+([\d.e+-]+)', bm.group(1)):
            result['phase_default'][(ph, ms, met)] = val

    # threshold_override: project,milestone,metric value (may have multiple blocks)
    for bm in re.finditer(r'array\s+set\s+threshold_override\s+\{([^}]+)\}', content):
        for p, ms, met, val in re.findall(r'(\w+),(\w+),(\w+)\s+([\d.e+-]+)', bm.group(1)):
            result['project'][(p, ms, met)] = val

    # phase_override: project,phase,milestone,metric value
    for bm in re.finditer(r'array\s+set\s+phase_override\s+\{([^}]+)\}', content):
        for p, ph, ms, met, val in re.findall(r'(\w+),(\w+),(\w+),(\w+)\s+([\d.e+-]+)', bm.group(1)):
            result['phase'][(p, ph, ms, met)] = val

    return result


def get_active_waivers_for_milestone(milestone: str, project: str = '*') -> list:
    """Return list of active, non-expired waivers for a milestone."""
    today = date.today().isoformat()
    active = []
    for wid, f in parse_waiver_config()['waivers'].items():
        if f.get('status') != 'active' or f.get('milestone') != milestone:
            continue
        wp = f.get('project', '*')
        if project != '*' and wp != '*' and wp != project:
            continue
        if f.get('expiry_date', '') and f['expiry_date'] < today:
            continue
        active.append({'id': wid, **f})
    return active


# Units of threshold_overrides.tcl values by metric (its header: timing in ps,
# utilization / congestion / density as ratio, power in mW, IR drop in mV,
# skew in ps); a check declares its own unit — overrides convert to it.
_OVR_UNIT_BY_METRIC = [
    (r'(wns|tns|skew|insertion_delay|latency|slack)', 'ps'),
    (r'(utilization|congestion|density)', 'ratio'),
    (r'ir_drop', 'mV'),
    (r'power', 'mW'),
    (r'(coverage)', '%'),
    (r'(violations|count|drc|shorts|opens)', 'count'),
]
_OVR_CONVERT = {('ps', 'ns'): 1e-3, ('ps', 'ps'): 1.0, ('ratio', '%'): 100.0, ('ratio', 'ratio'): 1.0,
                ('ratio', ''): 1.0, ('mV', 'mV'): 1.0, ('mW', 'mW'): 1.0, ('%', '%'): 1.0,
                ('count', ''): 1.0, ('count', 'count'): 1.0}


def resolve_threshold_overrides(milestone: str, project: str, phase: str) -> dict:
    """{metric: (value, source)} from threshold_overrides.tcl, layered
    default_thresholds -> phase_defaults -> project -> project+phase (last wins)."""
    ov = parse_threshold_overrides()
    out = {}
    for (ms, met), v in ov.get('default', {}).items():
        if ms == milestone:
            out[met] = (v, 'default_thresholds')
    for (ph, ms, met), v in ov.get('phase_default', {}).items():
        if ms == milestone and ph == phase:
            out[met] = (v, f'phase_defaults {ph}')
    for (p, ms, met), v in ov.get('project', {}).items():
        if ms == milestone and p == project:
            out[met] = (v, f'threshold_override {p}')
    for (p, ph, ms, met), v in ov.get('phase', {}).items():
        if ms == milestone and p == project and ph == phase:
            out[met] = (v, f'phase_override {p} {ph}')
    return out


def apply_threshold_overrides(checks: dict, milestone: str, project: str, phase: str) -> list:
    """Apply threshold_overrides.tcl to metric checks (in place): a check named
    like the override metric, or declaring it as metric_name, gets the override
    converted to the check's unit. Respects override_policy
    allow_relaxation / allow_tightening. Returns notes (applied / skipped)."""
    ovr = resolve_threshold_overrides(milestone, project, phase)
    if not ovr:
        return []
    pol = parse_threshold_overrides().get('policy', {})
    allow_relax = str(pol.get('allow_relaxation', 'true')).lower() == 'true'
    allow_tight = str(pol.get('allow_tightening', 'true')).lower() == 'true'
    notes = []
    for name, cfg in checks.items():
        met = cfg.get('metric_name') or name
        if met not in ovr or cfg.get('default_threshold', '') == '' or not cfg.get('operator'):
            continue
        val, src = ovr[met]
        ounit = next((u for pat, u in _OVR_UNIT_BY_METRIC if re.search(pat, met)), None)
        factor = _OVR_CONVERT.get((ounit, cfg.get('unit', '')))
        if factor is None:
            notes.append(f'{name}: override {met}={val} ({src}) not applied — unit {ounit} vs check unit {cfg.get("unit", "")!r}')
            continue
        try:
            new, old = float(val) * factor, float(cfg['default_threshold'])
        except ValueError:
            continue
        op = cfg['operator']
        relaxes = (new < old) if op in ('>=', '>') else (new > old) if op in ('<=', '<') else False
        tightens = (new > old) if op in ('>=', '>') else (new < old) if op in ('<=', '<') else False
        if (relaxes and not allow_relax) or (tightens and not allow_tight):
            notes.append(f'{name}: override {met}={val} ({src}) refused by override_policy')
            continue
        cfg['default_threshold'] = f'{new:g}'
        cfg['threshold_source'] = src
        notes.append(f'{name}: threshold {old:g} -> {new:g} {cfg.get("unit", "")} ({src}: {met}={val})')
    return notes


def get_project_overrides(project: str, milestone: str, phase: str = '') -> dict:
    """Get all threshold overrides for a project/milestone combo (phase > project)."""
    ov = parse_threshold_overrides()
    result = {met: val for (p, ms, met), val in ov['project'].items() if p == project and ms == milestone}
    if phase:
        result.update({met: val for (p, ph, ms, met), val in ov['phase'].items()
                       if p == project and ph == phase and ms == milestone})
    return result


def format_checklist_text(config: dict, waivers: list, overrides: dict) -> str:
    """Format a milestone checklist as a terminal text report."""
    L = []  # output lines
    info = config.get('milestone_info', {})
    waivered = {w.get('check') for w in waivers}
    sep, thin = '='*72, '─'*68

    L += ['', sep, f'  EXIT MILESTONE CHECKLIST: {info.get("name","UNKNOWN")}', sep,
          f'  Description : {info.get("description","")}',
          f'  Stage       : {info.get("stage","")}',
          f'  Generated   : {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}', sep]

    # Checks helper
    def _fmt_checks(title, checks, show_overrides=False):
        L.append(f'\n  {title} ({len(checks)})\n  {thin}')
        for i, (name, f) in enumerate(checks.items(), 1):
            tag = '[WAIVED]' if name in waivered else '[  --  ]'
            L.append(f'  {i:>3}. {tag}  {name}')
            L.append(f'               Description : {f.get("description","")}')
            L.append(f'               Script      : {f.get("script","")}')
            L.append(f'               Criteria    : {f.get("criteria","")}')
            if show_overrides and overrides:
                criteria_lc = f.get('criteria', '').lower().replace(' ', '')
                for metric, val in overrides.items():
                    if metric.lower() in criteria_lc:
                        L.append(f'               Override    : {metric} = {val}')
            L.append('')

    _fmt_checks('MANDATORY CHECKS', config.get('mandatory_checks', {}), show_overrides=True)
    _fmt_checks('OPTIONAL CHECKS', config.get('optional_checks', {}))

    mfiles = config.get('mandatory_files', [])
    L.append(f'  REQUIRED FILES ({len(mfiles)})\n  {thin}')
    for i, fp in enumerate(mfiles, 1):
        L.append(f'  {i:>3}. [  --  ]  {fp}')

    deliverables = config.get('deliverables', {})
    L.append(f'\n  DELIVERABLES ({len(deliverables)})\n  {thin}')
    for i, (name, f) in enumerate(deliverables.items(), 1):
        L.append(f'  {i:>3}. {name}  ({f.get("type","")})  {f.get("source","")} -> {f.get("target","")}')

    L.append(f'\n  ACTIVE WAIVERS ({len(waivers)})\n  {thin}')
    if waivers:
        for w in waivers:
            L.append(f'    [{w.get("id","?")}] {w.get("check","?")} - {w.get("reason","")}')
            L.append(f'           Approved: {w.get("approved_by","")} on {w.get("approved_date","")}  '
                     f'Expires: {w.get("expiry_date","")}  Risk: {w.get("risk_level","")}')
    else:
        L.append('    No active waivers for this milestone.')

    L += ['', sep, '']
    return '\n'.join(L)


def format_checklist_json(config: dict, waivers: list, overrides: dict) -> str:
    """Format a milestone checklist as JSON."""
    waivered = {w.get('check') for w in waivers}

    def _with_status(checks):
        return {n: {**f, 'status': 'WAIVED' if n in waivered else 'PENDING'}
                for n, f in checks.items()}

    return json.dumps({
        'milestone_info': config.get('milestone_info', {}),
        'generated': datetime.now().isoformat(),
        'mandatory_checks': _with_status(config.get('mandatory_checks', {})),
        'optional_checks': _with_status(config.get('optional_checks', {})),
        'mandatory_files': config.get('mandatory_files', []),
        'deliverables': config.get('deliverables', {}),
        'active_waivers': waivers, 'threshold_overrides': overrides,
    }, indent=2)


def format_checklist_html(config: dict, waivers: list, overrides: dict) -> str:
    """Format a milestone checklist as a self-contained HTML report."""
    info = config.get('milestone_info', {})
    ms_name = info.get('name', 'UNKNOWN')
    ms_desc = info.get('description', '')
    ms_stage = info.get('stage', '')
    waivered_checks = {w.get('check') for w in waivers}
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    def _b(n):
        return f'<span class="badge {"waived" if n in waivered_checks else "pending"}">{"WAIVED" if n in waivered_checks else "PENDING"}</span>'

    def _cr(checks):
        return ''.join(f'<tr><td>{i}</td><td><code>{n}</code></td><td>{f.get("description","")}</td>'
                       f'<td><code>{f.get("script","")}</code></td><td><code>{f.get("criteria","")}</code></td>'
                       f'<td>{_b(n)}</td></tr>' for i, (n, f) in enumerate(checks.items(), 1))

    mandatory, optional = config.get('mandatory_checks', {}), config.get('optional_checks', {})
    mfiles, deliverables = config.get('mandatory_files', []), config.get('deliverables', {})

    none6 = '<tr><td colspan="6" style="text-align:center;color:#999;">None</td></tr>'
    none2 = '<tr><td colspan="2" style="text-align:center;color:#999;">None</td></tr>'
    fr = ''.join(f'<tr><td>{i}</td><td><code>{fp}</code></td><td><span class="badge pending">PENDING</span></td></tr>' for i, fp in enumerate(mfiles, 1))
    dr = ''.join(f'<tr><td>{i}</td><td><code>{n}</code></td><td><code>{f.get("source","")}</code></td><td><code>{f.get("target","")}</code></td><td>{f.get("type","")}</td></tr>' for i, (n, f) in enumerate(deliverables.items(), 1))
    wr = ''.join(f'<tr><td>{w.get("id","")}</td><td><code>{w.get("check","")}</code></td><td>{w.get("reason","")}</td><td>{w.get("approved_by","")}</td><td>{w.get("expiry_date","")}</td><td>{w.get("risk_level","")}</td></tr>' for w in waivers) if waivers else none6
    ovr = ''.join(f'<tr><td><code>{m}</code></td><td>{v}</td></tr>' for m, v in overrides.items()) if overrides else none2

    css = ('body{font-family:sans-serif;margin:2em;background:#f8f9fa;color:#333}'
           'h1{color:#1a5276;border-bottom:3px solid #1a5276;padding-bottom:.3em}h2{color:#2c3e50;margin-top:1.5em}'
           'table{border-collapse:collapse;width:100%;margin:1em 0;background:#fff}'
           'th,td{border:1px solid #ddd;padding:8px 12px;text-align:left;font-size:.9em}'
           'th{background:#2c3e50;color:#fff}tr:nth-child(even){background:#f2f2f2}'
           '.badge{padding:3px 8px;border-radius:4px;font-size:.8em;font-weight:bold}'
           '.badge.pending{background:#f0ad4e;color:#fff}.badge.waived{background:#5bc0de;color:#fff}'
           'code{background:#eee;padding:2px 5px;border-radius:3px}')

    chk_hdr = '<tr><th>#</th><th>Check</th><th>Description</th><th>Script</th><th>Criteria</th><th>Status</th></tr>'
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><title>CBFlow Checklist - {ms_name}</title>'
            f'<style>{css}</style></head><body><h1>Checklist: {ms_name}</h1>'
            f'<p><b>Description:</b> {ms_desc} | <b>Stage:</b> {ms_stage} | <b>Generated:</b> {timestamp}</p>'
            f'<h2>Mandatory Checks ({len(mandatory)})</h2><table>{chk_hdr}{_cr(mandatory)}</table>'
            f'<h2>Optional Checks ({len(optional)})</h2><table>{chk_hdr}{_cr(optional)}</table>'
            f'<h2>Required Files ({len(mfiles)})</h2><table><tr><th>#</th><th>File</th><th>Status</th></tr>{fr}</table>'
            f'<h2>Deliverables ({len(deliverables)})</h2><table><tr><th>#</th><th>Name</th><th>Source</th><th>Target</th><th>Type</th></tr>{dr}</table>'
            f'<h2>Waivers ({len(waivers)})</h2><table><tr><th>ID</th><th>Check</th><th>Reason</th><th>By</th><th>Expires</th><th>Risk</th></tr>{wr}</table>'
            f'<h2>Overrides</h2><table><tr><th>Metric</th><th>Value</th></tr>{ovr}</table>'
            f'<div style="margin-top:2em;color:#999;font-size:.85em;text-align:center">Generated by CBFlow</div></body></html>')


def format_status_text(milestone: str, sd: dict) -> str:
    """Format milestone status as a terminal text report."""
    sep, thin = '='*72, '─'*68
    icon_map = {'PASS': '[PASS]', 'FAIL': '[FAIL]', 'WAIVED': '[WAIV]',
                'PENDING': '[ -- ]', 'NA': '[ NA ]', 'SKIPPED': '[SKIP]',
                # CONFIG_ERROR = current-phase-drift / phase env corrupt.
                # Sign-off gate BLOCKS on this — surface it distinctly
                # so the operator can trace the cause instead of seeing
                # the anonymous `[??]` fallback.
                'CONFIG_ERROR': '[CFGE]'}
    opt_map  = {'PASS': '[PASS]', 'FAIL': '[WARN]', 'WAIVED': '[WAIV]',
                'PENDING': '[ -- ]', 'NA': '[ NA ]', 'SKIPPED': '[SKIP]',
                'CONFIG_ERROR': '[CFGE]'}
    L = ['', sep, f'  MILESTONE STATUS: {milestone}', sep,
         f'  Run Dir: {sd.get("run_dir","")}  |  {sd.get("timestamp","")}',
         f'  Completion: {sd.get("completion_pct",0):.1f}%  |  Verdict: {sd.get("verdict","UNKNOWN")}',
         sep, '', '  MANDATORY CHECKS', f'  {thin}']
    for c in sd.get('mandatory_checks', []):
        L.append(f'    {icon_map.get(c["status"],"[??]")}  {c["name"]}')
        if c.get('detail'):
            L.append(f'              {c["detail"]}')
    L += ['', '  OPTIONAL CHECKS', f'  {thin}']
    for c in sd.get('optional_checks', []):
        L.append(f'    {opt_map.get(c["status"],"[??]")}  {c["name"]}')
    lib_checks = sd.get('library_checks', [])
    active_lib = [c for c in lib_checks if c.get('status') != 'SKIPPED']
    if active_lib:
        L += ['', f'  LIBRARY CHECKS ({len(active_lib)} active)', f'  {thin}']
        for c in active_lib:
            icon = (icon_map if c.get('severity') == 'critical' else opt_map).get(c["status"], "[??]")
            L.append(f'    {icon}  {c["name"]}' + ('  (critical)' if c.get('severity') == 'critical' else ''))
    if sd.get('threshold_overrides'):
        L += ['', '  THRESHOLD OVERRIDES (threshold_overrides.tcl)', f'  {thin}']
        L += [f'    {n}' for n in sd['threshold_overrides']]
    L += ['', '  REQUIRED FILES', f'  {thin}']
    for f in sd.get('file_status', []):
        L.append(f'    {"[PASS]" if f["exists"] else "[FAIL]"}  {f["path"]}')
    blockers = sd.get('blocking_items', [])
    if blockers:
        L += ['', f'  BLOCKING ITEMS ({len(blockers)})', f'  {thin}']
        L += [f'    * {b}' for b in blockers]
    L += ['', sep, '']
    return '\n'.join(L)


def _expand_placeholders(path: str, run_dir: str = None) -> str:
    """Expand `${design_name}`, `${DESIGN_NAME}`, `${flow_type}` in a path.

    Every library-check and milestone config uses `${design_name}` in
    report_pattern / mandatory_files paths. Prior to this fix the string
    was passed to os.path.exists literally — so MTO / signoff checks
    could NEVER locate their reports even when produced. Resolve the
    values from the environment set by cbflow's run bootstrap.
    """
    if not path or '${' not in path:
        return path
    env = {k: os.environ.get(k, '') for k in ('CBFLOW_DESIGN_NAME', 'CBFLOW_FLOW_TYPE')}
    # outside a run shell: the run's own .run.cbflow.env
    if run_dir and not all(env.values()):
        ef = os.path.join(run_dir, '.run.cbflow.env')
        if os.path.isfile(ef):
            for line in open(ef, errors='replace'):
                mm = re.match(r'\s*export\s+(CBFLOW_DESIGN_NAME|CBFLOW_FLOW_TYPE)=["\']?([^"\'\s]*)', line)
                if mm and not env[mm.group(1)]:
                    env[mm.group(1)] = mm.group(2)
    subs = {
        'design_name': env['CBFLOW_DESIGN_NAME'],
        'DESIGN_NAME': env['CBFLOW_DESIGN_NAME'],
        'flow_type':   env['CBFLOW_FLOW_TYPE'],
        'FLOW_TYPE':   env['CBFLOW_FLOW_TYPE'],
        'run_dir':     run_dir or '',
    }
    for k, v in subs.items():
        path = path.replace('${' + k + '}', v)
    return path


def _find_check_report(run_dir: str, check_name: str, check_config: dict = None) -> str:
    """Find a report file for a check in the run directory, or return None.

    Resolution order (each with `${design_name}` etc. expanded):
      1. Explicit `report_file` / `grep_file` (fixed absolute-ish path
         inside run_dir) — used by mandatory / optional checks.
      2. `report_pattern` (a filename basename) walked recursively under
         `<run_dir>/work/` — used by 292 library checks that were
         previously ignored entirely because the engine only read
         `report_file`. First match wins.
      3. Convention fallback: reports/<check_name>.rpt etc.
    """
    # Path 1: fixed path via report_file / grep_file
    if check_config:
        for field in ('report_file', 'grep_file'):
            val = _expand_placeholders(check_config.get(field, ''), run_dir)
            if val:
                path = os.path.join(run_dir, val) if not os.path.isabs(val) else val
                if os.path.exists(path):
                    return path

    # Path 2: basename via report_pattern — walk under work/ (library checks)
    if check_config:
        pat = _expand_placeholders(check_config.get('report_pattern', ''), run_dir)
        if pat:
            work_root = os.path.join(run_dir, 'work')
            # Support explicit path in report_pattern (e.g. "work/PV/drc1/reports/drc_results.rpt")
            if os.sep in pat or '/' in pat:
                path = os.path.join(run_dir, pat) if not os.path.isabs(pat) else pat
                if os.path.exists(path):
                    return path
                # If explicit path doesn't exist, fall through to basename walk
                pat = os.path.basename(pat)
            if os.path.isdir(work_root):
                # Bounded walk — first match wins, prefer shallower paths.
                # os.walk gives DFS which is fine for a well-formed work/ tree.
                matches = []
                for root, _, files in os.walk(work_root):
                    if pat in files:
                        matches.append(os.path.join(root, pat))
                if matches:
                    # Prefer the shortest (shallowest) match — reports/ over logs/
                    matches.sort(key=len)
                    return matches[0]

    # Path 3: convention fallback
    candidates = [
        os.path.join(run_dir, 'reports', f'{check_name}.rpt'),
        os.path.join(run_dir, 'reports', f'{check_name}_summary.rpt'),
        os.path.join(run_dir, 'logs', f'{check_name}.log'),
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


_OPERATORS = {
    '==': lambda a, b: a == b,
    '!=': lambda a, b: a != b,
    '<':  lambda a, b: a <  b,
    '<=': lambda a, b: a <= b,
    '>':  lambda a, b: a >  b,
    '>=': lambda a, b: a >= b,
}


def _parse_metric_value(raw):
    """Best-effort numeric or string coercion for metric comparison.

    Numeric parsing tolerates common report-file suffixes (`ps`, `%`,
    `mV`, `V`, comma thousand separators) which real checkers routinely
    emit. Falls back to the trimmed original if none of that fits.
    """
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    # Try direct numeric
    for parser in (int, float):
        try:
            return parser(s.replace(',', ''))
        except (ValueError, TypeError):
            pass
    # Strip common unit suffixes and retry
    stripped = re.sub(r'\s*(ps|ns|us|ms|mV|V|%|MHz|GHz|W|mW)\s*$', '', s, flags=re.I).replace(',', '')
    for parser in (int, float):
        try:
            return parser(stripped)
        except (ValueError, TypeError):
            pass
    return s  # non-numeric string (e.g. 'PASS' vs 'PASS')


def _evaluate_metric_pattern(report_path: str, check_config: dict) -> tuple:
    """Extract a metric via regex and compare against threshold.

    Returns (status, detail, metric_value) where status is
    'PASS' / 'FAIL' / 'PENDING'. PENDING means the pattern didn't match
    (not a failure — the check is genuinely unmeasurable). FAIL means
    matched but comparison against threshold failed.

    check_config fields honored:
      metric_pattern       — Python regex; capture group 1 is the value
      operator             — one of == != < <= > >= (default '==')
      default_threshold    — threshold value (numeric or string)
      threshold            — alias for default_threshold
    """
    pat = check_config.get('metric_pattern', '')
    if not pat:
        return None
    # Explicit encoding + replace — C-locale UnicodeDecodeError hazard.
    try:
        with open(report_path, 'r', encoding='utf-8', errors='replace') as f:
            content = f.read()
    except OSError as e:
        return ('FAIL', f'metric read error: {e}', None)
    try:
        m = re.search(pat, content, re.MULTILINE)
    except re.error as e:
        return ('PENDING', f'metric regex invalid: {e}', None)
    if not m:
        return ('PENDING',
                f'metric_pattern not found in {os.path.basename(report_path)}',
                None)
    if not m.groups():
        # No capture group → check-config error (the author almost
        # certainly meant to extract a value, not just confirm the
        # token exists). CONFIG_ERROR surfaces to sign-off and blocks
        # the approved verdict — never auto-PASS on a bare match.
        return ('CONFIG_ERROR',
                f'metric_pattern has no capture group — add (...) around the value you want to compare',
                m.group(0))
    raw_value = m.group(1)
    value = _parse_metric_value(raw_value)
    op = check_config.get('operator', '==').strip()
    threshold_raw = check_config.get('default_threshold',
                                     check_config.get('threshold', ''))
    threshold = _parse_metric_value(threshold_raw)
    if op == 'between':
        # threshold "lo,hi" — inclusive range
        try:
            lo, hi = (float(x) for x in str(threshold_raw).split(','))
            ok = isinstance(value, (int, float)) and lo <= value <= hi
        except ValueError:
            return ('CONFIG_ERROR', f'between needs "lo,hi" threshold, got {threshold_raw!r}', raw_value)
        status = 'PASS' if ok else 'FAIL'
        return (status, f'{status} ({raw_value} in [{threshold_raw}])', raw_value)
    if op not in _OPERATORS:
        return ('PENDING', f'unknown operator {op!r}', raw_value)
    # If both sides look numeric, compare as numbers; else fall back to
    # string equality/inequality (numeric ops on strings are ambiguous
    # and return PENDING).
    if isinstance(value, (int, float)) and isinstance(threshold, (int, float)):
        try:
            ok = _OPERATORS[op](value, threshold)
        except TypeError:
            return ('PENDING', f'incomparable metric ({value!r} {op} {threshold!r})', raw_value)
    else:
        if op in ('==', '!='):
            ok = _OPERATORS[op](str(value), str(threshold))
        else:
            return ('PENDING',
                    f'non-numeric metric with numeric op ({value!r} {op} {threshold!r})',
                    raw_value)
    status = 'PASS' if ok else 'FAIL'
    detail = f'{status} ({raw_value} {op} {threshold_raw})'
    return (status, detail, raw_value)


def _evaluate_report(report_path: str) -> str:
    """Read a report file and determine PASS/FAIL/PENDING/SKIP status.

    A SKIP marker (from test_mode runs that didn't actually execute the
    check — see validation/v1.0.0/checks/check_common.tcl::test_mode_pass)
    MUST be surfaced as SKIP so sign-off can distinguish "verified" from
    "stub run never checked" and refuse BTO/MTO sign-off on test_mode
    runs.
    """
    # Explicit encoding + errors='replace' — EDA reports often contain
    # non-ASCII bytes (degree sign, box-drawing chars, micro symbol).
    # A bare open() uses locale encoding and raises UnicodeDecodeError
    # on C-locale hosts (containers / LSF), which the enclosing except
    # would misreport as FAIL purely due to locale.
    try:
        with open(report_path, 'r', encoding='utf-8', errors='replace') as f:
            content = f.read()
    except OSError:
        return 'FAIL'
    # SKIP wins over PASS/FAIL — test_mode output explicitly declares
    # the check did not run. Also honor the detail field containing
    # 'Test mode — check not executed'.
    if re.search(r'"status"\s*:\s*"SKIP"', content):
        return 'SKIP'
    if re.search(r'Test mode\s*—?\s*check not executed', content,
                 re.IGNORECASE):
        return 'SKIP'
    # FAIL has priority over PASS — EDA summary lines commonly include
    # both columns (`Tests: 100 PASS, 42 FAIL`, `Status: PASS; 3 FAILED
    # endpoints`), and the FAIL side is the authoritative one. Checking
    # PASS first would let tape-out sign off on failing designs.
    if re.search(r'\bFAIL(ED)?\b', content, re.IGNORECASE):
        return 'FAIL'
    if re.search(r'\bPASS(ED)?\b', content, re.IGNORECASE):
        return 'PASS'
    return 'PENDING'


def _evaluate_checks(run_dir: str, checks: dict, waivered: set, phase: str = '') -> list:
    """Evaluate checks against a run directory. Returns [{name, status, detail}].

    Phase-aware: checks with min_phase higher than current phase are SKIPPED.
    Supports grep-based evaluation via grep_pattern/grep_pass_if fields.
    """
    results = []
    for name, config in checks.items():
        # Phase filtering: skip checks not yet active at current phase.
        # New schema: min_phase_index is a 0-based ordinal into project(phases).
        # Legacy schema: min_phase names a phase directly (P0..P3 / LCx / ...).
        req_raw = config.get('min_phase_index', config.get('min_phase'))
        if phase and req_raw is not None and str(req_raw).strip() != '':
            # If the CURRENT phase itself is unknown to the project's phase
            # list (config drift, renamed phase, unset env), we can't
            # meaningfully compare against min_phase. Skip the check with an
            # informative message rather than the previous behavior which
            # returned _PHASE_INDEX_UNKNOWN for both sides, made them
            # compare equal, and silently activated every unknown-phase
            # check. That inverted the docstring's "defer" intent.
            phase_order = _phase_order(run_dir)
            phase_key = str(phase).strip().upper()
            # Two distinct kinds of "can't compare against min_phase" —
            # they need DIFFERENT verdicts in the sign-off gate downstream:
            #  1. phase-name-unknown: `phase='LCX'` on a P0..P3 project.
            #     The project(phases) list either drifted or the run's
            #     phase env is corrupt. → CONFIG_ERROR (blocks sign-off).
            #  2. numeric-out-of-range: `phase='99'` on a P0..P3 project.
            #     Same category — a numeric ordinal past the last real
            #     phase is meaningless. `_phase_index` short-circuits
            #     `s.isdigit()` to `int(s)` without validating, so we
            #     have to catch it here.
            #  3. current phase valid, check's min_phase is unknown/late
            #     → SKIPPED (defer; treated as pass in sign-off).
            #  4. current phase valid, check's min_phase not yet reached
            #     → SKIPPED (defer; treated as pass in sign-off).
            phase_known = False
            if phase_key:
                if phase_key.isdigit():
                    # Numeric ordinal — must fall within the project's phase list.
                    idx = int(phase_key)
                    phase_known = 0 <= idx < len(phase_order)
                else:
                    phase_known = phase_key in phase_order
            if not phase_known:
                results.append({
                    'name': name, 'status': 'CONFIG_ERROR',
                    'detail': (f'Current phase {phase!r} not in project '
                               f'phase list {list(phase_order.keys())} '
                               f'— cannot evaluate min_phase; fix '
                               f'project(phases) or the run\'s phase env')})
                continue
            cur = _phase_index(phase, run_dir=run_dir)
            req = _phase_index(req_raw, run_dir=run_dir)
            if cur < req or req >= _PHASE_INDEX_UNKNOWN:
                # req >= UNKNOWN: the check's min_phase is not in the project
                # list either — defer explicitly with the raw name (rather
                # than showing "phase[10000]" from _phase_from_index).
                if req >= _PHASE_INDEX_UNKNOWN:
                    req_label = str(req_raw)
                else:
                    req_label = (req_raw if not str(req_raw).isdigit()
                                 else _phase_from_index(int(req_raw),
                                                        run_dir=run_dir))
                results.append({'name': name, 'status': 'SKIPPED',
                                'detail': f'Requires phase {req_label} (current: {phase})'})
                continue

        if name in waivered:
            results.append({'name': name, 'status': 'WAIVED', 'detail': 'Waived'})
            continue

        report = _find_check_report(run_dir, name, check_config=config)

        if report:
            # Metric-pattern evaluation — extract numeric value via regex,
            # compare against default_threshold with declared operator.
            # This is the branch 292 library checks depend on; before
            # this fix _evaluate_checks never consulted metric_pattern
            # and the entire library-check subsystem was inert.
            if config.get('metric_pattern'):
                mp = _evaluate_metric_pattern(report, config)
                if mp is not None:
                    status, detail, _mv = mp
                    results.append({'name': name, 'status': status, 'detail': detail,
                                    'value': '' if _mv is None else str(_mv)})
                    continue
            # Grep-based evaluation. Explicit encoding+replace — same
            # C-locale UnicodeDecodeError bug as _evaluate_report.
            if config.get('grep_pattern'):
                try:
                    with open(report, 'r', encoding='utf-8', errors='replace') as f:
                        content = f.read()
                    found = bool(re.search(config['grep_pattern'], content, re.MULTILINE))
                    pass_if = config.get('grep_pass_if', 'found')
                    if (pass_if == 'found' and found) or (pass_if == 'not_found' and not found):
                        status = 'PASS'
                    else:
                        status = 'FAIL'
                    detail = f'{status} (grep {"found" if found else "not found"}: {config["grep_pattern"]})'
                    value = 'found' if found else 'not found'
                except OSError as e:
                    status, detail, value = 'FAIL', f'Grep I/O error: {e}', ''
            elif config.get('script') == 'check_file_exists.tcl':
                # criteria "file exists": the file is the deliverable (a
                # netlist, scandef, pattern file …), not a report with a verdict
                value = ''
                status = 'PASS' if os.path.getsize(report) > 0 else 'FAIL'
                detail = f'{status} ({os.path.basename(report)} {"exists" if status == "PASS" else "is empty"})'
            else:
                value = ''
                # Standard PASS/FAIL keyword evaluation
                status = _evaluate_report(report)
                detail = (f'{status} (from {os.path.basename(report)})' if status != 'PENDING'
                          else f'No clear verdict: {os.path.basename(report)}')
            results.append({'name': name, 'status': status, 'detail': detail, 'value': value})
        else:
            # No report for this check in the run: the check was not run —
            # NA (data not available), distinct from PENDING (report found,
            # no clear verdict).
            results.append({'name': name, 'status': 'NA', 'detail': 'No report found (not run)'})
    return results


def _find_run_db(run_dir: str) -> str:
    """Find the RACE SQLite database for a run directory.

    Resolution order:
      1. .race_db_pointer file (points to race area DB)
      2. Local .race_*.db files (legacy fallback)
      3. None
    """
    # Check pointer file first (race area DB)
    pointer_path = os.path.join(run_dir, '.race_db_pointer')
    if os.path.exists(pointer_path):
        try:
            with open(pointer_path) as f:
                stored_path = f.read().strip()
            if stored_path and os.path.exists(stored_path):
                return stored_path
        except (OSError, IOError):
            pass

    # Fallback: local DB files
    pattern = os.path.join(run_dir, '.race_*.db')
    matches = glob.glob(pattern)
    if matches:
        return matches[0]
    return None


def _write_checklist_to_db(run_dir: str, milestone: str, phase: str,
                           mand_res: list, opt_res: list, lib_res: list,
                           checks_config: dict) -> None:
    """Write checklist evaluation results to the run's SQLite database.

    Args:
        run_dir: Path to the run directory containing the .race_*.db file.
        milestone: Milestone name (e.g. 'FP_EXIT', 'BTO').
        phase: Design phase (e.g. 'P0', 'P1') or empty string.
        mand_res: Evaluation results for mandatory checks (from _evaluate_checks).
        opt_res: Evaluation results for optional checks (from _evaluate_checks).
        lib_res: Evaluation results for library checks (from _evaluate_checks).
        checks_config: Parsed milestone config dict (from parse_milestone_config).
    """
    db_path = _find_run_db(run_dir)
    if not db_path:
        logger.debug(f"No RACE database found in {run_dir}, skipping DB write")
        return

    mandatory_checks = checks_config.get('mandatory_checks', {})
    optional_checks = checks_config.get('optional_checks', {})
    library_checks = checks_config.get('library_checks', {})

    evaluated_by = os.environ.get('USER', '')

    try:
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()

        try:
            from core.db import ensure_checklist_results_schema
        except ImportError:
            sys.path.insert(0, os.path.join(os.environ.get('CBFLOW_GLOBAL_DIR', ''), 'utils'))
            from core.db import ensure_checklist_results_schema
        ensure_checklist_results_schema(conn)

        rows = []
        for check_type, results, cfg_dict in [
            ('mandatory', mand_res, mandatory_checks),
            ('optional', opt_res, optional_checks),
            ('library', lib_res, library_checks),
        ]:
            for r in results:
                name = r['name']
                cfg = cfg_dict.get(name, {})
                category = cfg.get('category', cfg.get('source', ''))
                # '' is not an allowed severity (CHECK) — store NULL
                severity = cfg.get('severity', '') or None
                report_file = cfg.get('report_file', cfg.get('grep_file', ''))
                threshold = cfg.get('criteria', '')
                if cfg.get('operator') and cfg.get('default_threshold', '') != '':
                    threshold = f"{cfg['operator']} {cfg['default_threshold']}"
                    if cfg.get('unit'):
                        threshold += f" {cfg['unit']}"
                rows.append((
                    milestone,
                    name,
                    check_type,
                    category,
                    severity,
                    r.get('status', 'PENDING'),
                    r.get('value', ''),
                    threshold,
                    r.get('detail', ''),
                    report_file,
                    phase,
                    evaluated_by,
                    cfg.get('id', ''),
                    cfg.get('description', ''),
                ))

        # The latest evaluation of a milestone/phase replaces the previous one
        # (SmartGrid snapshots exactly one checklist per published run).
        cur.execute('DELETE FROM checklist_results WHERE milestone=? AND phase=?',
                    (milestone, phase or ''))
        cur.executemany(
            '''INSERT INTO checklist_results
               (milestone, check_name, check_type, category, severity,
                status, metric_value, threshold, detail, report_file,
                phase, evaluated_by, check_id, description)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            rows,
        )

        conn.commit()
        conn.close()
        logger.info(f"Wrote {len(rows)} checklist results to {os.path.basename(db_path)}")
    except Exception as e:
        logger.warning(f"Failed to write checklist results to DB: {e}")


def _load_and_validate_config(milestone: str, run_dir: str = None):
    """Load milestone config, validate paths. Returns (config, path) or (None, None)."""
    if run_dir and not os.path.isdir(run_dir):
        logger.error(f"Run directory does not exist: {run_dir}")
        return None, None
    config_path = get_milestone_config_path(milestone)
    if not os.path.exists(config_path):
        logger.error(f"Milestone config not found: {config_path}")
        return None, None
    config = parse_milestone_config(config_path)
    if not config:
        logger.error(f"Failed to parse milestone config: {config_path}")
        return None, None
    if run_dir:
        config = _apply_tool_checklist_map(
            config, milestone, _tool_checklist_map(run_dir, _detect_flow_type(run_dir)))
    return config, config_path


# ── Tool-provided check data ────────────────────────────────────────────────
# Check definitions (global/config/exit/) are tool-neutral: name, operator,
# threshold. Where the data lives depends on the tool the run selected, so the
# tool's node-config overlay declares it as data in its flow array:
#   <flow>(checklist,exit_node,<MILESTONE>)   node holding that exit's reports
#   <flow>(checklist,report)                  default report (may use ${exit_node})
#   <flow>(checklist,report,<check>)          per-check report
#   <flow>(checklist,metric,<check>)          regex, group 1 = the value
#   <flow>(checklist,grep,<check>)            regex that must be found
#   <flow>(checklist,mandatory_files,<MILESTONE>)  files the exit requires
# The map is read from the run's own node config (selected tool overlay +
# user config), so nothing here names a tool.
_TOOL_MAP_TCL = r"""
set run_dir [lindex $argv 0]; set cfg [lindex $argv 1]; set arr [lindex $argv 2]
set ::env(CBFLOW_RUN_DIR) $run_dir
foreach p {handle_info handle_warning handle_error handle_debug} { proc $p {args} {} }
source [file join $run_dir .run.cbflow.tcl]
if {[catch {source $cfg} e]} { puts stderr "checklist map: $e" }
upvar #0 $arr a
if {[array exists a]} {
    foreach k [lsort [array names a checklist,*]] {
        puts "[string range $k 10 end]\t[string map {\n { } \t { }} $a($k)]"
    }
    if {[info exists a(smartgrid,milestone)]} { puts "@milestone\t$a(smartgrid,milestone)" }
}
"""


def _tool_checklist_map(run_dir: str, flow_type: str) -> dict:
    """{key: value} of <flow>(checklist,*) from the run's resolved node config."""
    if not flow_type:
        return {}
    import glob as _glob
    import subprocess
    cfgs = sorted(_glob.glob(os.path.join(run_dir, 'work', flow_type, '*', 'run', 'config.tcl')))
    if not cfgs or not os.path.exists(os.path.join(run_dir, '.run.cbflow.tcl')):
        return {}
    try:
        out = subprocess.run(['tclsh', '/dev/stdin', run_dir, cfgs[0], flow_type.lower()],
                             input=_TOOL_MAP_TCL, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        logger.warning(f"checklist: cannot read tool checklist map ({e})")
        return {}
    tmap = {}
    for line in out.stdout.splitlines():
        if '\t' in line:
            k, v = line.split('\t', 1)
            tmap[k] = v
    return tmap


def _apply_tool_checklist_map(config: dict, milestone: str, tmap: dict) -> dict:
    """Point each check the tool covers at the tool's report + pattern;
    checks it does not cover keep their definition (NA when absent)."""
    if not tmap:
        return config
    node = tmap.get(f'exit_node,{milestone}', '')

    def sub(v):
        return v.replace('${exit_node}', node)
    default_report = sub(tmap.get('report', ''))
    for kind in ('mandatory_checks', 'optional_checks', 'library_checks'):
        for name, c in (config.get(kind) or {}).items():
            if f'metric,{name}' in tmap:
                c['metric_pattern'] = tmap[f'metric,{name}']
                c.pop('grep_pattern', None)
            elif f'grep,{name}' in tmap:
                c['grep_pattern'] = tmap[f'grep,{name}']
                c['grep_pass_if'] = tmap.get(f'grep_pass_if,{name}', 'found')
                c.pop('metric_pattern', None)
            elif f'report,{name}' in tmap:
                # file-existence check: the tool names the file it writes
                c['report_file'] = sub(tmap[f'report,{name}'])
                c.pop('report_pattern', None)
                c.pop('grep_file', None)
                continue
            else:
                # not covered by the tool map: its own report_pattern, read
                # from the exit node's reports first (several stages write
                # the same report names), the run-wide search as fallback
                pat = c.get('report_pattern', '')
                if pat and node and default_report:
                    c['report_file'] = os.path.join(os.path.dirname(default_report),
                                                    os.path.basename(pat))
                continue
            rpt = sub(tmap.get(f'report,{name}', default_report))
            if rpt:
                c['report_file'] = rpt
                c.pop('report_pattern', None)
                c.pop('grep_file', None)
    mf = tmap.get(f'mandatory_files,{milestone}')
    if mf is not None:
        config['mandatory_files'] = [sub(x) for x in mf.split()]
    return config


def cmd_generate(args: argparse.Namespace) -> int:
    """Generate a formatted checklist for a milestone.

    When run from a run directory, auto-detects milestone, project, and phase.
    """
    milestone = getattr(args, 'milestone', '') or ''
    project = getattr(args, 'project', '') or os.environ.get('CBFLOW_PROJECT', '')
    phase = getattr(args, 'phase', '') or ''
    output_format = getattr(args, 'format', 'text') or 'text'

    # Auto-detect from CWD if in a run directory
    run_dir = _detect_run_dir()
    if run_dir:
        if not phase:
            phase = _detect_phase(run_dir)
        if not project:
            project = _detect_project(run_dir)
        if not milestone:
            flow_type = _detect_flow_type(run_dir)
            milestone = _detect_milestone_for_flow(flow_type, run_dir)
            if milestone:
                logger.info(f"Auto-detected: flow={flow_type}, milestone={milestone}, "
                           f"phase={phase}, project={project}")

    if not milestone:
        _avail = get_available_milestones()
        if sys.stdin.isatty() and _avail:
            print('  Available milestones:')
            _al = list(_avail)
            for i, m in enumerate(_al, 1):
                print(f'    {i}. {m}')
            choice = input(f'  Select milestone [1-{len(_al)}] or name: ').strip()
            try:
                idx = int(choice) - 1
                if 0 <= idx < len(_al):
                    milestone = _al[idx]
            except ValueError:
                if choice in _al:
                    milestone = choice
            if not milestone:
                logger.error("  No milestone selected.")
                return 1
        else:
            logger.error(f"--milestone required (not in a run directory)")
            logger.error(f"Available: {', '.join(_avail)}")
            return 1

    config, _ = _load_and_validate_config(milestone)
    if not config:
        logger.error(f"Available milestones: {', '.join(get_available_milestones())}")
        return 1
    logger.info(f"Generating checklist for milestone: {milestone}" +
                (f" (phase: {phase})" if phase else ""))

    # Load waivers
    waivers = get_active_waivers_for_milestone(milestone, project=project or '*')

    # Load threshold overrides
    overrides = {}
    if project:
        overrides = get_project_overrides(project, milestone, phase=phase)

    # Format output
    if output_format == 'json':
        output = format_checklist_json(config, waivers, overrides)
    elif output_format == 'html':
        output = format_checklist_html(config, waivers, overrides)
    else:
        output = format_checklist_text(config, waivers, overrides)

    print(output)
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    """Check actual status of a milestone against a run directory."""
    milestone, run_dir = args.milestone, args.run_dir
    if not milestone:
        milestone = _detect_milestone_for_flow(_detect_flow_type(run_dir), run_dir)
        if not milestone:
            logger.error("--milestone required: the run's flow declares no exit "
                         "(<flow>(smartgrid,milestone)) and has no <FLOW>_SIGNOFF config")
            return 1
        logger.info(f"Auto-detected milestone: {milestone}")
    project = getattr(args, 'project', '') or os.environ.get('CBFLOW_PROJECT', '')
    phase = getattr(args, 'phase', '') or ''

    # Auto-detect phase from run if not provided
    if not phase:
        phase = _detect_phase(run_dir)

    config, _ = _load_and_validate_config(milestone, run_dir)
    if not config:
        return 1
    logger.info(f"Checking milestone status: {milestone} in {run_dir}" +
                (f" (phase: {phase})" if phase else ""))

    waivers = get_active_waivers_for_milestone(milestone, project=project or '*')
    waivered_checks = {w.get('check') for w in waivers}

    # threshold_overrides.tcl (default / phase / project layers) onto metric checks
    if not project:
        project = _detect_project(run_dir)
    ovr_notes = []
    for _k in ('mandatory_checks', 'optional_checks', 'library_checks'):
        ovr_notes += apply_threshold_overrides(config.get(_k, {}), milestone, project, phase)
    for n in ovr_notes:
        logger.info(f"  threshold: {n}")

    # Evaluate checks (phase-aware)
    mand_res = _evaluate_checks(run_dir, config.get('mandatory_checks', {}), waivered_checks, phase=phase)
    opt_res = _evaluate_checks(run_dir, config.get('optional_checks', {}), waivered_checks, phase=phase)

    # Evaluate library checks (from check packs — treated as optional/informational)
    lib_res = _evaluate_checks(run_dir, config.get('library_checks', {}), waivered_checks, phase=phase)

    # Compute blockers and passed counts (SKIPPED checks don't count)
    active_mand = [r for r in mand_res if r['status'] != 'SKIPPED']
    blocking, m_pass, m_total = [], 0, len(active_mand)
    for r in active_mand:
        if r['status'] in ('PASS', 'WAIVED'):
            m_pass += 1
        else:
            blocking.append(f'Mandatory check {"FAILED" if r["status"]=="FAIL" else "not run"}: {r["name"]}')

    # A failing critical library check blocks the exit too (severity from the
    # check definition) — real data saying a critical metric is out of range.
    lib_cfg = config.get('library_checks', {})
    for r in lib_res:
        r['severity'] = (lib_cfg.get(r['name']) or {}).get('severity', '')
        if r['status'] == 'FAIL' and r['severity'] == 'critical':
            blocking.append(f'Critical check FAILED: {r["name"]}')

    # Evaluate mandatory files (${design_name} etc. expanded, as sign-off does)
    file_status = []
    for fp in config.get('mandatory_files', []):
        rp = _expand_placeholders(fp, run_dir)
        file_status.append({'path': rp, 'exists': os.path.exists(os.path.join(run_dir, rp))})
    for fs in file_status:
        m_total += 1
        if fs['exists']:
            m_pass += 1
        else:
            blocking.append(f'Missing mandatory file: {fs["path"]}')

    pct = (m_pass / m_total * 100) if m_total > 0 else 0.0
    verdict = 'PASS' if not blocking else 'BLOCKED'

    status_data = {
        'milestone': milestone, 'run_dir': run_dir,
        'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'completion_pct': pct, 'verdict': verdict,
        'mandatory_checks': mand_res, 'optional_checks': opt_res,
        'library_checks': lib_res,
        'file_status': file_status, 'blocking_items': blocking,
        'active_waivers': waivers, 'threshold_overrides': ovr_notes,
    }

    # Write results to SQLite database
    _write_checklist_to_db(run_dir, milestone, phase, mand_res, opt_res, lib_res, config)

    print(format_status_text(milestone, status_data))

    # Save report
    logs_dir = os.path.join(run_dir, 'logs')
    os.makedirs(logs_dir, exist_ok=True)
    rpt = os.path.join(logs_dir, f'checklist_status_{milestone}_{datetime.now().strftime("%Y%m%d_%H%M%S")}.json')
    with open(rpt, 'w') as f:
        json.dump(status_data, f, indent=2, default=str)
    logger.info(f"Status report saved to: {rpt}")
    return 0 if verdict == 'PASS' else 1


def cmd_signoff(args: argparse.Namespace) -> int:
    """Record a sign-off for a milestone."""
    milestone, run_dir, approver = args.milestone, args.run_dir, args.approver
    phase = getattr(args, 'phase', '') or ''

    if _verify_discipline_matches(args, milestone) != 0:
        return 1

    # Auto-detect phase from run if not provided
    if not phase:
        phase = _detect_phase(run_dir)

    config, _ = _load_and_validate_config(milestone, run_dir)
    if not config:
        return 1
    logger.info(f"Sign-off: {milestone} by {approver} in {run_dir}" +
                (f" (phase: {phase})" if phase else ""))

    project = os.environ.get('CBFLOW_PROJECT', '')
    waivers = get_active_waivers_for_milestone(milestone, project=project or '*')
    waivered_checks = {w.get('check') for w in waivers}

    # Evaluate all checks using shared helpers (phase-aware)
    mandatory_eval = _evaluate_checks(
        run_dir, config.get('mandatory_checks', {}), waivered_checks, phase=phase)
    optional_eval = _evaluate_checks(
        run_dir, config.get('optional_checks', {}), waivered_checks, phase=phase)
    library_eval = _evaluate_checks(
        run_dir, config.get('library_checks', {}), waivered_checks, phase=phase)

    # Build snapshot dict from evaluations
    checks_snapshot = {}
    all_passed = True
    for ctype, evals, src in [('mandatory', mandatory_eval, config['mandatory_checks']),
                               ('optional', optional_eval, config['optional_checks'])]:
        for r in evals:
            checks_snapshot[r['name']] = {
                'type': ctype, 'status': r['status'],
                'description': src.get(r['name'], {}).get('description', ''),
            }
            # SKIPPED (phase not yet reached) counts as pass here only
            # because _phase_filter_passed already surfaces unparseable
            # phase names as CONFIG_ERROR. The downstream verdict path
            # in cmd_signoff downgrades any milestone with a SKIPPED
            # mandatory check to 'conditional', so a min_phase typo
            # can't auto-skip critical BTO/MTO checks silently.
            if ctype == 'mandatory' and r['status'] not in ('PASS', 'WAIVED', 'SKIPPED'):
                all_passed = False

    # Check mandatory files
    # Expand ${design_name} etc. in mandatory-file paths — MTO/BTO configs
    # use these placeholders and prior code checked them literally, so
    # MTO could never pass mandatory-file validation even on a clean run.
    files_snapshot = {}
    for fp in config.get('mandatory_files', []):
        resolved = _expand_placeholders(fp, run_dir)
        files_snapshot[resolved] = os.path.exists(os.path.join(run_dir, resolved))
    if files_snapshot and not all(files_snapshot.values()):
        all_passed = False

    # Determine verdict.
    # For BTO/MTO, waivers are disallowed by policy, so a 'conditional'
    # verdict must map to a non-zero CLI exit (CI treats conditional as
    # success otherwise). Any SKIPPED mandatory check on BTO/MTO is
    # suspect (misconfigured min_phase cascade or deferred critical
    # check) and downgrades the milestone to 'conditional'.
    # Also enforces the waiver_policy allow_bto_waivers / allow_mto_waivers
    # fields.
    # Tape-out milestone list — TAPEOUT_MILESTONES in release_config.tcl; can be
    # extended per discipline when DFT or DV add their own tape-out
    # equivalents (e.g. ATPG_POSTPD_EXIT could be gated the same way).
    # Reading from `project(tape_out_milestones)` lets each project opt
    # extra milestones into the "no silent waiver" policy.
    from core import release_exits as _rex
    _tape_out_milestones = set(_rex.tapeout_milestones())   # release_config.tcl
    try:
        from tcl_config_parser import _resolved as _cfg_resolved
        from cbflow_config import optional as _cfg_opt
        _ex = _cfg_opt(_cfg_resolved('SYNTH_PNR', run_dir=None),
                       'project(tape_out_milestones)')
        if _ex:
            _tape_out_milestones = set(_ex.strip().split()) or _tape_out_milestones
    except Exception:
        pass
    # Compute mand_snaps once at the first use site so both the verdict
    # branch and the summary dict share the same list.
    mand_snaps = [c for c in checks_snapshot.values() if c['type'] == 'mandatory']
    _skipped_count = sum(1 for c in mand_snaps if c['status'] == 'SKIPPED')
    _waiver_policy_blocks = False
    if waivers and milestone in _tape_out_milestones:
        _policy_file = os.path.join(get_exit_config_dir(), 'waiver_config.tcl')
        try:
            with open(_policy_file, encoding='utf-8', errors='replace') as _pf:
                _policy_src = _pf.read()
            # Any line like `allow_bto_waivers false` or `allow_mto_waivers false`
            # applies.
            _policy_key = f'allow_{milestone.lower()}_waivers'
            _m = re.search(rf'{_policy_key}\s+(true|false|0|1|yes|no)',
                           _policy_src, re.IGNORECASE)
            if _m and _m.group(1).lower() in ('false', '0', 'no'):
                _waiver_policy_blocks = True
        except OSError:
            pass

    if _waiver_policy_blocks:
        verdict = 'rejected'
    elif not all_passed:
        verdict = 'rejected'
    elif waivers or _skipped_count > 0:
        verdict = 'conditional'
    else:
        verdict = 'approved'

    # Build sign-off record
    timestamp = datetime.now()
    # mand_snaps already computed above (near line 1218) — don't recompute.
    signoff_record = {
        'milestone': milestone, 'approver': approver,
        'timestamp': timestamp.isoformat(), 'run_dir': run_dir,
        'verdict': verdict, 'checks': checks_snapshot,
        'mandatory_files': files_snapshot,
        'active_waivers': [{'id': w.get('id',''), 'check': w.get('check',''),
                            'reason': w.get('reason',''), 'approved_by': w.get('approved_by',''),
                            'expiry_date': w.get('expiry_date','')} for w in waivers],
        'summary': {
            'total_mandatory': len(mand_snaps),
            'passed':  sum(1 for c in mand_snaps if c['status'] == 'PASS'),
            'failed':  sum(1 for c in mand_snaps if c['status'] == 'FAIL'),
            'waived':  sum(1 for c in mand_snaps if c['status'] == 'WAIVED'),
            'pending': sum(1 for c in mand_snaps if c['status'] == 'PENDING'),
            'skipped': sum(1 for c in mand_snaps if c['status'] == 'SKIPPED'),
            # config_error counts CONFIG_ERROR verdicts (phase-drift /
            # phase env corrupt). Included in the bucket totals so
            # `passed+failed+waived+pending+skipped+config_error ==
            # total_mandatory` — downstream tools that trust that
            # invariant no longer silently miss checks.
            'config_error': sum(1 for c in mand_snaps if c['status'] == 'CONFIG_ERROR'),
            'files_present': sum(files_snapshot.values()),
            'files_missing': sum(1 for v in files_snapshot.values() if not v),
        },
    }

    # Save sign-off file
    logs_dir = os.path.join(run_dir, 'logs')
    os.makedirs(logs_dir, exist_ok=True)
    signoff_file = os.path.join(
        logs_dir,
        f'signoff_{milestone}_{timestamp.strftime("%Y%m%d_%H%M%S")}.json'
    )

    with open(signoff_file, 'w') as f:
        json.dump(signoff_record, f, indent=2, default=str)

    # Write results to SQLite database
    _write_checklist_to_db(run_dir, milestone, phase,
                           mandatory_eval, optional_eval, library_eval, config)

    # Print summary
    s = signoff_record['summary']
    logger.info(f'\n{"="*60}\n  Sign-Off Recorded: {milestone}\n{"="*60}')
    logger.info(f'  Approver: {approver}  |  {timestamp.strftime("%Y-%m-%d %H:%M:%S")}  |  Verdict: {verdict.upper()}')
    logger.info(f'  Mandatory: {s["passed"]} pass, {s["failed"]} fail, {s["waived"]} waived, {s["pending"]} pending')
    logger.info(f'  Files: {s["files_present"]} present, {s["files_missing"]} missing')
    logger.info(f'  Saved to: {signoff_file}\n{"="*60}\n')

    if verdict == 'rejected':
        logger.warning('REJECTED verdict. Resolve blocking items before proceeding.')
    elif verdict == 'conditional':
        logger.warning('CONDITIONAL verdict. Active waivers are in effect.')

    return 0 if verdict != 'rejected' else 1


def cmd_list(args: argparse.Namespace) -> int:
    """List all available milestones with their check counts and descriptions."""
    disc_filter = (getattr(args, 'discipline', '') or '').upper()
    milestones = get_available_milestones(discipline=disc_filter)
    if not milestones:
        if disc_filter:
            logger.error(f"No {disc_filter} milestones defined under {get_exit_config_dir()}")
        else:
            logger.error(f"No milestone configs found at {get_exit_config_dir()}")
        return 1

    hdr = f'  AVAILABLE EXIT MILESTONES'
    if disc_filter:
        hdr += f'  —  discipline={disc_filter}'
    logger.info(f'\n{"="*80}\n{hdr}\n{"="*80}')
    logger.info(f'  Config directory: {get_exit_config_dir()}')
    logger.info(f'  {"Milestone":<18} {"Disc":<5} {"Stage":<14} {"Mand":>5} {"Opt":>5} {"Lib":>5}  Description')
    logger.info(f'  {"─"*18} {"─"*5} {"─"*14} {"─"*5} {"─"*5} {"─"*5}  {"─"*30}')

    for ms_name in milestones:
        cfg = parse_milestone_config(get_milestone_config_path(ms_name))
        info = cfg.get('milestone_info', {})
        disc = (info.get('discipline', '') or '').upper() or '-'
        logger.info(f'  {ms_name:<18} {disc:<5} {info.get("stage",""):<14} '
                    f'{len(cfg.get("mandatory_checks",{})):>5} '
                    f'{len(cfg.get("optional_checks",{})):>5} '
                    f'{len(cfg.get("library_checks",{})):>5}  '
                    f'{info.get("description","")}')

    logger.info(f'  Total: {len(milestones)} milestones\n{"="*72}\n')
    return 0


def cmd_waiver(args: argparse.Namespace) -> int:
    """Manage waivers: list, add, or revoke."""
    action = args.action

    if action == 'list':
        return _waiver_list(args)
    elif action == 'add':
        return _waiver_add(args)
    elif action == 'revoke':
        return _waiver_revoke(args)
    else:
        logger.error(f"Unknown waiver action: {action}")
        return 1


def _waiver_list(args: argparse.Namespace) -> int:
    """List all active waivers, optionally filtered by milestone."""
    ms_filter = getattr(args, 'milestone', None)
    waiver_data = parse_waiver_config()
    today = date.today().isoformat()

    title = f'WAIVERS FOR MILESTONE: {ms_filter}' if ms_filter else 'ALL WAIVERS'
    logger.info(f'\n{"="*72}\n  {title}\n{"="*72}')

    displayed = 0
    for wid in sorted(waiver_data['waivers'].keys()):
        f = waiver_data['waivers'][wid]
        if ms_filter and f.get('milestone') != ms_filter:
            continue
        status = f.get('status', 'unknown')
        expiry = f.get('expiry_date', '')
        if status == 'active' and expiry and expiry < today:
            status = 'expired'
        displayed += 1
        logger.info(f'\n  [{wid}] {status.upper()} | {f.get("milestone","")} / {f.get("check","")}')
        logger.info(f'    Project: {f.get("project","*")}  Block: {f.get("block","*")}')
        logger.info(f'    Reason: {f.get("reason","")}')
        logger.info(f'    Approved: {f.get("approved_by","")} on {f.get("approved_date","")}  '
                    f'Expires: {expiry}  Risk: {f.get("risk_level","")}')
        if f.get('conditions'):
            logger.info(f'    Conditions: {f["conditions"]}')

    if displayed == 0:
        logger.info('  No waivers found.')
    logger.info(f'\n  Total: {displayed} waiver(s)\n{"="*72}\n')
    return 0


def _waiver_add(args: argparse.Namespace) -> int:
    """Add a new waiver by printing the TCL snippet to add to waiver_config.tcl."""
    milestone = getattr(args, 'milestone', None)
    check = getattr(args, 'check', None)
    reason, approver = getattr(args, 'reason', None), getattr(args, 'approver', None)
    expiry, project = getattr(args, 'expiry', None), getattr(args, 'project', None) or '*'

    if not all([milestone, check, reason, approver]):
        logger.error("Required: --milestone, --check, --reason, --approver")
        return 1

    config, _ = _load_and_validate_config(milestone)
    if not config:
        return 1

    if _verify_discipline_matches(args, milestone) != 0:
        return 1

    # Include library_checks — pre-fix the validator only knew about
    # mandatory + optional, so library checks like `setup_wns` (critical
    # at BTO) were silently un-waivable despite being evaluated at
    # sign-off.
    all_checks = (
        set(config.get('mandatory_checks', {}).keys())
        | set(config.get('optional_checks', {}).keys())
        | set(config.get('library_checks', {}).keys())
    )
    if check not in all_checks:
        logger.error(f"Check '{check}' not in {milestone}. "
                     f"Available (mandatory + optional + library): "
                     f"{', '.join(sorted(all_checks))}")
        return 1

    # waiver_policy: no waivers at milestones the policy forbids (BTO / MTO),
    # expiry within max_waiver_duration_days
    policy = parse_waiver_config().get('policy', {})
    if str(policy.get(f'allow_{milestone.lower()}_waivers', 'true')).lower() == 'false':
        logger.error(f"Waivers are not allowed at {milestone} (waiver_policy allow_{milestone.lower()}_waivers false) "
                     f"— fix the check instead")
        return 1
    max_days = int(policy.get('max_waiver_duration_days', 0) or 0)
    if expiry and max_days:
        try:
            exp_d = date.fromisoformat(expiry)
        except ValueError:
            logger.error(f"--expiry {expiry!r}: use YYYY-MM-DD")
            return 1
        if exp_d > date.today() + timedelta(days=max_days):
            logger.error(f"--expiry {expiry} exceeds waiver_policy max_waiver_duration_days {max_days} "
                         f"(latest {(date.today() + timedelta(days=max_days)).isoformat()})")
            return 1
        if exp_d < date.today():
            logger.error(f"--expiry {expiry} is in the past")
            return 1

    # Generate next waiver ID
    existing = list(parse_waiver_config()['waivers'].keys())
    nums = [int(w[1:]) for w in existing if w[0] == 'W' and w[1:].isdigit()]
    new_id = f'W{(max(nums) + 1 if nums else 1):03d}'

    today_str = date.today().isoformat()
    expiry_str = expiry or ''

    if not expiry_str:
        expiry_str = (date.today() + timedelta(days=max_days or 90)).isoformat()
        logger.info(f"No expiry provided — waiver_policy maximum: {expiry_str}")

    # Build TCL snippet
    fields = [('milestone', milestone), ('check', check), ('project', project),
              ('block', '*'), ('reason', reason), ('approved_by', approver),
              ('approved_date', today_str), ('expiry_date', expiry_str),
              ('status', 'active'), ('risk_level', 'medium'), ('conditions', '')]
    snippet = f'    # Waiver {new_id}\n' + '\n'.join(
        f'    {new_id},{k:<16}"{v}"' for k, v in fields)

    logger.info(f'\n{"="*72}\n  NEW WAIVER: {new_id}\n{"="*72}')
    logger.info(f'  {milestone} / {check} | Project: {project} | Approver: {approver} | Expires: {expiry_str}')
    logger.info(f'  Reason: {reason}')
    logger.info(f'{"─"*72}\n  Add to "array set waiver" block in:')
    logger.info(f'  {os.path.join(get_exit_config_dir(), "waiver_config.tcl")}\n')
    print(snippet)
    logger.info(f'\n{"="*72}\n')
    return 0


def _waiver_revoke(args: argparse.Namespace) -> int:
    """Mark a waiver as revoked in waiver_config.tcl."""
    waiver_id = getattr(args, 'waiver_id', None)
    if not waiver_id:
        milestone, check = getattr(args, 'milestone', None), getattr(args, 'check', None)
        if not milestone or not check:
            logger.error("Provide --waiver-id, or both --milestone and --check.")
            return 1
        for wid, f in parse_waiver_config()['waivers'].items():
            if f.get('milestone') == milestone and f.get('check') == check:
                waiver_id = wid
                break
        if not waiver_id:
            logger.error(f"No waiver found for {milestone}/{check}")
            return 1

    wpath = os.path.join(get_exit_config_dir(), 'waiver_config.tcl')
    if not os.path.exists(wpath):
        logger.error(f"Waiver config not found: {wpath}")
        return 1
    with open(wpath, 'r') as fh:
        content = fh.read()

    pat = rf'({re.escape(waiver_id)},status\s+)"active"'
    if not re.search(pat, content):
        logger.error(f"Waiver {waiver_id} is not active or not found.")
        return 1
    content = re.sub(pat, r'\1"revoked"', content)

    with open(wpath, 'w') as fh:
        fh.write(content)
    logger.info(f'\n{"="*60}\n  Waiver {waiver_id} REVOKED. Updated: {wpath}\n{"="*60}\n')
    return 0


# ═══════════════════════════════════════════════════════════════════════════════
# CHECK MANAGEMENT — add, remove, list checks in milestone configs
# ═══════════════════════════════════════════════════════════════════════════════

def _verify_discipline_matches(args: argparse.Namespace, milestone: str) -> int:
    """Return 0 when --discipline is omitted or matches the milestone's
    `milestone_info(discipline)`; non-zero (and logs error) otherwise.

    Lets operators guard against typos — e.g. passing --discipline DFT
    on a PD milestone fails fast instead of silently editing the wrong
    config.
    """
    want = (getattr(args, 'discipline', '') or '').upper()
    if not want:
        return 0
    actual = get_milestone_discipline(milestone)
    if not actual:
        logger.warning(f"Milestone '{milestone}' has no discipline tag — "
                       f"accepting --discipline={want} but recommend tagging the config.")
        return 0
    if actual != want:
        logger.error(f"--discipline={want} does not match milestone '{milestone}' "
                     f"which is owned by {actual}. Drop --discipline to proceed, "
                     f"or verify the milestone name.")
        return 1
    return 0


def cmd_add_check(args: argparse.Namespace) -> int:
    """Add a check to a milestone config file.

    Supports three check types:
      1. Script-based: runs a TCL/Python script, checks exit code
      2. Grep-based:   greps a report file for a pattern, PASS if found (or not found)
      3. File-based:   checks if a file exists (added to mandatory_files)

    Examples:
      cbflow flow checklist add-check --milestone PRO_EXIT \\
        --name timing_closure --type mandatory \\
        --description "Setup timing must be clean" \\
        --script "check_timing_closure.tcl" \\
        --criteria "setup_wns >= 0"

      cbflow flow checklist add-check --milestone BTO \\
        --name drc_clean --type mandatory \\
        --description "DRC must be zero violations" \\
        --grep-file "work/SYNTH_PNR/signoff1/reports/signoff_check_drc.rpt" \\
        --grep-pattern "Total.*0.*violation" \\
        --grep-pass-if "found"

      cbflow flow checklist add-check --milestone BTO \\
        --name gds_exists --type file \\
        --file-path r"outputs/${design_name}.gds"
    """
    milestone = args.milestone
    config_path = get_milestone_config_path(milestone)

    if not os.path.exists(config_path):
        logger.error(f"Milestone config not found: {config_path}")
        logger.error(f"Available milestones: {', '.join(get_available_milestones())}")
        return 1

    if _verify_discipline_matches(args, milestone) != 0:
        return 1

    with open(config_path, 'r') as f:
        content = f.read()

    check_name = args.name
    check_type = args.check_type  # mandatory or optional
    description = args.description or f"Check: {check_name}"

    # Every user-provided field below is spliced through the shared
    # `_tcl_quote` (from _tcl_utils.tcl_quote) into a Tcl `"..."` string
    # literal. Without escaping, an embedded `"` closes the string early
    # and blows the parse of the whole config file. And — critically —
    # inside a Tcl `"..."` string, `$foo` performs variable substitution
    # and `[cmd]` executes an embedded command AT SOURCE TIME. That's a
    # command-injection sink (add-check --description '[exec rm -rf /]'
    # would run on the next `source` of the milestone config). The
    # shared helper escapes `\`, `"`, `$`, and `[` — one source of truth
    # for the escape rules across every consumer.

    # Check if name already exists. Three subtleties:
    #  1. Substring match `f'"{check_name}"' in content` false-positives
    #     against any check whose VALUE happens to contain the token
    #     (e.g. `"applicable_milestones" "BTO drc PV_SIGNOFF"` matches
    #     a search for `"drc"`). The proper form is a regex bounded by
    #     the key-position pattern: `(newline|;|start)<ws>*"<name>"<ws>*{`.
    #  2. Names ADDED by this tool get `_tcl_quote`d on write, so an
    #     escape-sensitive name like `foo$bar` is stored as `foo\$bar`
    #     in the file. To detect duplicates, we search for the escaped
    #     form.
    #  3. Shipped configs (PV_SIGNOFF_config.tcl etc.) are hand-authored —
    #     their names were never `_tcl_quote`d, so a name like `pv_$env`
    #     sits on disk in RAW form. Search for BOTH the escaped form
    #     (matches tool-added checks) and the raw form (matches shipped
    #     configs). Either match blocks a duplicate.
    _quoted_name = _tcl_quote(check_name)
    _forms = {_quoted_name}
    if check_name != _quoted_name:
        _forms.add(check_name)
    for _form in _forms:
        _key_pattern = re.compile(
            r'(^|[\n\r;])\s*"' + re.escape(_form) + r'"\s*\{',
            re.MULTILINE)
        if _key_pattern.search(content):
            logger.error(f"Check '{check_name}' already exists in {milestone}. Remove it first or use a different name.")
            return 1

    # ── Build the check entry ────────────────────────────────────────────
    if args.file_path:
        # File existence check — add to mandatory_files
        file_path = _tcl_quote(args.file_path)
        # Find the `set mandatory_files {` opening and locate its MATCHING
        # close-brace via balanced-brace counting. A simple non-greedy
        # `(.*?)\}` would stop at the first `}` inside the list — which is
        # the `}` inside literals like "outputs/${design_name}.v", and the
        # new entry would be spliced inside that string, corrupting the
        # config. Counting braces is the only correct walk.
        opener = re.search(r'set\s+mandatory_files\s*\{', content)
        if opener:
            depth = 1
            i = opener.end()
            n = len(content)
            while i < n and depth > 0:
                c = content[i]
                if c == '{':
                    depth += 1
                elif c == '}':
                    depth -= 1
                    if depth == 0:
                        break
                i += 1
            if depth != 0:
                logger.error(
                    f'mandatory_files block in {config_file} has unbalanced '
                    'braces — refusing to edit. Fix manually.')
                return 1
            existing = content[opener.end():i].rstrip()
            new_files = f'{existing}\n    "{file_path}"'
            content = (content[:opener.start()]
                       + f'set mandatory_files {{{new_files}\n}}'
                       + content[i + 1:])
            logger.info(f'Added file check: "{file_path}" to mandatory_files')
        else:
            # No mandatory_files block — create one
            content += f'\nset mandatory_files {{\n    "{file_path}"\n}}\n'
            logger.info(f'Created mandatory_files with: "{file_path}"')

    else:
        # Script or grep check. All values escaped for Tcl `"..."` context.
        script = args.script or ""
        criteria = args.criteria or ""

        # Build check fields
        fields = f'        "description" "{_tcl_quote(description)}"\n'
        if script:
            fields += f'        "script" "{_tcl_quote(script)}"\n'
        if criteria:
            fields += f'        "criteria" "{_tcl_quote(criteria)}"\n'

        # Grep-based check — encode grep info in script/criteria
        if args.grep_file:
            grep_file = args.grep_file
            grep_pattern = args.grep_pattern or ""
            grep_pass_if = args.grep_pass_if or "found"  # "found" or "not_found"
            fields += f'        "grep_file" "{_tcl_quote(grep_file)}"\n'
            fields += f'        "grep_pattern" "{_tcl_quote(grep_pattern)}"\n'
            fields += f'        "grep_pass_if" "{_tcl_quote(grep_pass_if)}"\n'
            if not script:
                fields += f'        "script" "grep_check"\n'
            if not criteria:
                fields += f'        "criteria" "grep {_tcl_quote(grep_pass_if)}: {_tcl_quote(grep_pattern)}"\n'

        check_entry = f'    "{_tcl_quote(check_name)}" {{\n{fields}    }}\n'

        # Find the right array block and append
        array_name = 'mandatory_checks' if check_type == 'mandatory' else 'optional_checks'

        # Find the array's OPENING brace, then walk forward counting braces
        # until the balanced closing brace. A regex like `(.*?)(\}})` would
        # match the FIRST `}` inside the first entry (same class of bug that
        # was fixed for mandatory_files in commit 10b1922); every subsequent
        # add-check would splice the new entry INSIDE the first check, then
        # corrupt the TCL parse for the whole file. And a naive counter that
        # ignores comments/strings will trip on legitimate Tcl like
        #   "criteria" "closing brace: }"     ← quoted `}` shouldn't decrement
        #   # trailing }                       ← comment `}` shouldn't decrement
        # so we tokenize: skip `# ... \n` comments, skip content inside
        # `"..."` and `{...}` string literals (with `\` escape handling).
        open_pat = rf'array\s+set\s+{re.escape(array_name)}\s+\{{'
        open_m = re.search(open_pat, content)
        if open_m:
            body_start = open_m.end()
            body_end = _tcl_find_balanced_close(content, body_start,
                                                open_depth=1)
            if body_end < 0:
                raise ValueError(
                    f'unbalanced braces in {config_path}: '
                    f'array set {array_name} block never closed')
            existing = content[body_start:body_end].rstrip()
            content = (content[:body_start]
                       + f'{existing}\n{check_entry}'
                       + content[body_end:])
        else:
            # Array doesn't exist — create it
            content += f'\narray set {array_name} {{\n{check_entry}}}\n'

        logger.info(f'Added {check_type} check: "{check_name}" to {milestone}')

    # Write back
    with open(config_path, 'w') as f:
        f.write(content)

    # Show confirmation
    print(f'\n  Check added to {milestone}:')
    print(f'  {"─" * 50}')
    print(f'  Name:        {check_name}')
    print(f'  Type:        {check_type}')
    print(f'  Description: {description}')
    if args.script:
        print(f'  Script:      {args.script}')
    if args.criteria:
        print(f'  Criteria:    {args.criteria}')
    if args.grep_file:
        print(f'  Grep file:   {args.grep_file}')
        print(f'  Grep pattern:{args.grep_pattern}')
        print(f'  Pass if:     {args.grep_pass_if or "found"}')
    if args.file_path:
        print(f'  File:        {args.file_path}')
    print(f'  Config:      {config_path}')
    print(f'  {"─" * 50}\n')
    return 0


def cmd_remove_check(args: argparse.Namespace) -> int:
    """Remove a check from a milestone config file."""
    milestone = args.milestone
    config_path = get_milestone_config_path(milestone)

    if not os.path.exists(config_path):
        logger.error(f"Milestone config not found: {config_path}")
        return 1

    if _verify_discipline_matches(args, milestone) != 0:
        return 1

    with open(config_path, 'r') as f:
        content = f.read()

    check_name = args.name

    if f'"{check_name}"' not in content:
        logger.error(f"Check '{check_name}' not found in {milestone}")
        return 1

    # Remove from mandatory_checks or optional_checks.
    #
    # Previous implementation used a non-greedy regex for the array body:
    #   r'(array set <name> \{)(.*?)(\})'
    # which stopped at the FIRST `}` inside the body — typically the close
    # of the first check entry — truncating the search space. For a target
    # entry past that first `}`, the search would miss, fall through to a
    # file-path strip that removed only the quoted name and left the body
    # dict dangling, producing malformed TCL like:
    #    "prev_check" { ... } { "description" ... }
    # Fix: use brace-depth counting to find the array's actual closing `}`.
    removed = False
    for array_name in ('mandatory_checks', 'optional_checks'):
        open_m = re.search(rf'array\s+set\s+{array_name}\s+\{{', content)
        if not open_m:
            continue
        body_start = open_m.end()
        body_end = _tcl_find_balanced_close(content, body_start, open_depth=1)
        if body_end < 0:
            continue  # malformed existing config — leave for a human
        block = content[body_start:body_end]

        entry_pat = rf'\s*"{re.escape(check_name)}"\s*\{{'
        em = re.search(entry_pat, block)
        if not em:
            continue
        # Count braces to find end of this entry
        pos = em.end()
        depth = 1
        while pos < len(block) and depth > 0:
            if block[pos] == '{': depth += 1
            elif block[pos] == '}': depth -= 1
            pos += 1
        new_block = block[:em.start()] + block[pos:]
        content = content[:body_start] + new_block + content[body_end:]
        removed = True
        logger.info(f'Removed "{check_name}" from {array_name} in {milestone}')
        break

    # If not found in an array, try mandatory_files (file-exists checks are
    # stored as plain string entries, not key→body dicts). Guard against
    # false-positive on substrings by matching the quoted token bounded by
    # its surrounding whitespace / newline + path context.
    if not removed:
        file_pat = rf'(?m)^\s*"{re.escape(check_name)}"\s*\\?\n?'
        if re.search(file_pat, content):
            content = re.sub(file_pat, '', content)
            removed = True
            logger.info(f'Removed "{check_name}" from mandatory_files in {milestone}')

    if not removed:
        logger.error(f"Could not remove '{check_name}' from {milestone}")
        return 1

    with open(config_path, 'w') as f:
        f.write(content)

    print(f'\n  Removed check "{check_name}" from {milestone}')
    print(f'  Config: {config_path}\n')
    return 0


def _detect_run_dir() -> str:
    """Detect if CWD is a run directory. Returns run_dir path or empty string."""
    cwd = os.getcwd()
    # A run dir has .run.cbflow.env or .race_*.db or setup/user_config.tcl
    if os.path.exists(os.path.join(cwd, '.run.cbflow.env')):
        return cwd
    if glob.glob(os.path.join(cwd, '.race_*.db')):
        return cwd
    if os.path.exists(os.path.join(cwd, '.race_db_pointer')):
        return cwd
    if os.path.exists(os.path.join(cwd, 'setup', 'user_config.tcl')):
        return cwd
    return ''


def _detect_flow_type(run_dir: str) -> str:
    """Detect flow type from run directory."""
    db_path = _find_run_db(run_dir)
    if db_path:
        try:
            conn = sqlite3.connect(db_path)
            row = conn.execute(
                "SELECT value FROM run_info WHERE key = 'flow_type'"
            ).fetchone()
            conn.close()
            if row:
                return row[0]
        except (sqlite3.OperationalError, OSError):
            pass
    # Fallback: parse dir name via shared helper (accepts P\d+/LC\d+/
    # BTO/MTO/R\d+ phases).
    from core.paths import flow_type_from_run_dir_name
    dirname = os.path.basename(os.path.abspath(run_dir))
    return flow_type_from_run_dir_name(dirname)


def _run_flow_milestone(run_dir: str, flow_type: str) -> str:
    """The run's own exit: <arr>(smartgrid,milestone) of its resolved node
    config (evaluated like the checklist tool map), or ''."""
    return _tool_checklist_map(run_dir, flow_type).get('@milestone', '')


def _detect_milestone_for_flow(flow_type: str, run_dir: str = '') -> str:
    """Primary milestone of a flow: the run's own exit (<arr>(smartgrid,milestone)),
    else <FLOW>_SIGNOFF when such a config exists; '' when neither (the caller
    asks for --milestone — no guessing)."""
    if run_dir:
        m = _run_flow_milestone(run_dir, flow_type)
        if m and os.path.exists(get_milestone_config_path(m)):
            return m
    signoff_name = f'{flow_type}_SIGNOFF'
    if os.path.exists(get_milestone_config_path(signoff_name)):
        return signoff_name
    return ''


def _detect_project(run_dir: str) -> str:
    """Detect project name from run directory."""
    db_path = _find_run_db(run_dir)
    if db_path:
        try:
            conn = sqlite3.connect(db_path)
            row = conn.execute(
                "SELECT value FROM run_info WHERE key = 'project'"
            ).fetchone()
            conn.close()
            if row:
                return row[0]
        except (sqlite3.OperationalError, OSError):
            pass
    return ''


def _detect_phase(run_dir: str) -> str:
    """Auto-detect project phase from run directory.

    Resolution order:
      1. SQLite DB: run_config 'env.CBFLOW_PROJECT_PHASE'
      2. Run dir name prefix matching the project's declared phase list
         (bumblebee uses LC1-LC5; other projects declare their own in
         project(phases)). Pre 2026-11-03 this iterated a hard-coded
         ('P0','P1','P2','P3') tuple, silently misreading LC1_run_* dirs.
      3. Empty string (no phase filtering)
    """
    # Try DB first
    db_path = _find_run_db(run_dir)
    if db_path:
        try:
            conn = sqlite3.connect(db_path)
            row = conn.execute(
                "SELECT value FROM run_config WHERE key = 'env.CBFLOW_PROJECT_PHASE'"
            ).fetchone()
            conn.close()
            if row and row[0]:
                return row[0]
        except (sqlite3.OperationalError, OSError):
            pass

    # Try run dir name prefix against the project's phase list.
    dirname = os.path.basename(os.path.abspath(run_dir))
    order = _phase_order(run_dir)
    for p in order.keys():
        if dirname.upper().startswith(f'{p}_'):
            return p

    return ''


def _check_id_prefix(category: str) -> str:
    """Map category to check ID prefix."""
    prefixes = {
        'timing': 'TMG', 'timing_checks': 'TMG',
        'placement': 'PLC', 'placement_checks': 'PLC',
        'clock': 'CLK', 'clock_checks': 'CLK',
        'power': 'PWR', 'power_checks': 'PWR',
        'routing': 'RTG', 'routing_checks': 'RTG',
        'physical': 'PHY', 'physical_checks': 'PHY',
        'si': 'SI', 'si_checks': 'SI',
        'manufacturing': 'MFG', 'manufacturing_checks': 'MFG',
        'sta_flow': 'STA', 'sta_flow_checks': 'STA',
        'lec_flow': 'LEC', 'lec_flow_checks': 'LEC',
        'clp_flow': 'CLP', 'clp_flow_checks': 'CLP',
        'pv_flow': 'PV', 'pv_flow_checks': 'PV',
        'emir_flow': 'EMIR', 'emir_flow_checks': 'EMIR',
        'eco_flow': 'ECO', 'eco_flow_checks': 'ECO',
    }
    return prefixes.get(category, category[:3].upper())


def _color(text: str, color: str) -> str:
    """Apply ANSI color to text. Returns plain text if not a TTY."""
    if not sys.stdout.isatty():
        return text
    codes = {
        'red': '\033[91m', 'green': '\033[92m', 'yellow': '\033[93m',
        'cyan': '\033[96m', 'bold': '\033[1m', 'dim': '\033[2m',
        'reset': '\033[0m',
    }
    return f'{codes.get(color, "")}{text}{codes["reset"]}'


def _status_color(status: str) -> str:
    """Color a status string: PASS=green, FAIL=red, SKIP=dim, etc."""
    if status == 'PASS':
        return _color('PASS', 'green')
    elif status == 'FAIL':
        return _color('FAIL', 'red')
    elif status == 'SKIPPED':
        return _color('SKIP', 'dim')
    elif status == 'WAIVED':
        return _color('WAIV', 'yellow')
    return status[:4]


def cmd_list_checks(args: argparse.Namespace) -> int:
    """List all checks in a milestone in tabular format with check IDs."""
    milestone = getattr(args, 'milestone', '') or ''
    phase = getattr(args, 'phase', '') or ''
    output_file = getattr(args, 'output', '') or ''
    summary_mode = getattr(args, 'summary', False)
    run_dir = getattr(args, 'run_dir', '') or ''

    # Auto-detect from CWD if in a run directory
    if not run_dir:
        detected = _detect_run_dir()
        if detected:
            run_dir = detected
    if run_dir:
        if not phase:
            phase = _detect_phase(run_dir)
        if not milestone:
            flow_type = _detect_flow_type(run_dir)
            milestone = _detect_milestone_for_flow(flow_type, run_dir)
            if milestone:
                logger.info(f"Auto-detected: flow={flow_type}, milestone={milestone}, phase={phase}")

    if not milestone:
        _avail = get_available_milestones()
        if sys.stdin.isatty() and _avail:
            print('  Available milestones:')
            _al = list(_avail)
            for i, m in enumerate(_al, 1):
                print(f'    {i}. {m}')
            choice = input(f'  Select milestone [1-{len(_al)}] or name: ').strip()
            try:
                idx = int(choice) - 1
                if 0 <= idx < len(_al):
                    milestone = _al[idx]
            except ValueError:
                if choice in _al:
                    milestone = choice
            if not milestone:
                logger.error("  No milestone selected.")
                return 1
        else:
            logger.error(f"--milestone required (not in a run directory)")
            logger.error(f"Available: {', '.join(_avail)}")
            return 1

    config_path = get_milestone_config_path(milestone)
    if not os.path.exists(config_path):
        logger.error(f"Milestone config not found: {config_path}")
        logger.error(f"Available: {', '.join(get_available_milestones())}")
        return 1

    # with a run: the flow's tool map (report / metric / mandatory files) as status uses it
    cfg = (_load_and_validate_config(milestone, run_dir)[0] if run_dir else None) \
        or parse_milestone_config(config_path)
    info = cfg.get('milestone_info', {})

    # Build unified check list with IDs
    all_checks = []
    id_counters = {}

    def _add_checks(checks_dict, check_type):
        for name, fields in checks_dict.items():
            cat = fields.get('source', fields.get('category', ''))
            if not cat or cat in ('mandatory', 'optional'):
                # Inline checks: derive prefix from check name or script
                script = fields.get('script', '')
                if 'timing' in name or 'timing' in script or 'qor' in name:
                    cat = 'timing'
                elif 'utilization' in name or 'density' in name:
                    cat = 'placement'
                elif 'clock' in name or 'cts' in name:
                    cat = 'clock'
                elif 'power' in name or 'ir_drop' in name:
                    cat = 'power'
                elif 'routing' in name or 'route' in name or 'drc' in name:
                    cat = 'routing'
                elif 'congestion' in name:
                    cat = 'routing'
                elif 'legality' in name or 'physical' in name:
                    cat = 'physical'
                elif name.startswith('si_') or 'signal_integrity' in name:
                    cat = 'si'
                else:
                    cat = 'CHK'
            prefix = _check_id_prefix(cat)
            id_counters.setdefault(prefix, 0)
            id_counters[prefix] += 1
            check_id = f'{prefix}-{id_counters[prefix]:03d}'

            # min_phase_index (0-based ordinal) is preferred; min_phase name
            # is kept as a legacy fallback for pre-migration configs.
            req_raw = fields.get('min_phase_index', fields.get('min_phase', '0'))
            req_idx = _phase_index(req_raw, run_dir=run_dir)
            proj_phases = list(_phase_order(run_dir=run_dir).keys())
            min_name = (req_raw if not str(req_raw).isdigit()
                        else _phase_from_index(req_idx, run_dir=run_dir))
            last_name = proj_phases[-1] if proj_phases else min_name
            phase_range = f'{min_name}-{last_name}' if min_name != last_name else min_name
            script = fields.get('script', fields.get('report_pattern', fields.get('grep_pattern', '')))
            severity = fields.get('severity', '-')

            # Phase filter: skip if check's required phase > current phase
            if phase:
                cur = _phase_index(phase, run_dir=run_dir)
                if cur < req_idx:
                    continue

            # Evaluate status if run_dir provided
            status = '-'
            if run_dir:
                report = _find_check_report(run_dir, name, check_config=fields)
                if report:
                    if fields.get('grep_pattern'):
                        try:
                            with open(report) as f:
                                content = f.read()
                            found = bool(re.search(fields['grep_pattern'], content))
                            pass_if = fields.get('grep_pass_if', 'found')
                            status = 'PASS' if (pass_if == 'found' and found) or (pass_if == 'not_found' and not found) else 'FAIL'
                        except Exception:
                            status = 'FAIL'
                    else:
                        status = _evaluate_report(report)
                else:
                    status = 'PENDING'

            all_checks.append({
                'id': check_id, 'name': name, 'type': check_type,
                'description': fields.get('description', ''),
                'script': script[:30] if script else '-',
                'phase': phase_range, 'min_phase': min_name,
                'severity': severity, 'status': status,
            })

    _add_checks(cfg.get('mandatory_checks', {}), 'mandatory')
    _add_checks(cfg.get('optional_checks', {}), 'optional')
    _add_checks(cfg.get('library_checks', {}), 'library')

    # ── Summary mode ──────────────────────────────────────────────────
    if summary_mode:
        lines = _format_summary(milestone, info, all_checks, phase, cfg)
        output = '\n'.join(lines)
        if output_file:
            with open(output_file, 'w') as f:
                f.write(output + '\n')
            print(f'  Summary written to: {output_file}')
        else:
            print(output)
        return 0

    # ── Full tabular output ───────────────────────────────────────────
    lines = []
    sep = '═' * 120
    thin = '─' * 120

    phase_label = f' (Phase: {phase})' if phase else ''
    lines.append(f'\n{sep}')
    lines.append(f'  {milestone} — {info.get("description", "")}{phase_label}')
    lines.append(f'  Stage: {info.get("stage", "")}  |  Node: {info.get("stage_node", "")}  |  Checks: {len(all_checks)}')
    lines.append(sep)

    # Table header
    has_status = run_dir != ''
    if has_status:
        hdr = f'  {"ID":<10} {"Status":<6} {"Type":<10} {"Phase":<7} {"Severity":<10} {"Check Name":<32} {"Description":<40}'
        lines.append(hdr)
        lines.append(f'  {thin}')
        for c in all_checks:
            st = _status_color(c['status'])
            lines.append(
                f'  {c["id"]:<10} {st:<15} {c["type"]:<10} {c["phase"]:<7} {c["severity"]:<10} '
                f'{c["name"]:<32} {c["description"][:40]}'
            )
    else:
        hdr = f'  {"ID":<10} {"Type":<10} {"Phase":<7} {"Severity":<10} {"Check Name":<32} {"Script/Pattern":<30}'
        lines.append(hdr)
        lines.append(f'  {thin}')
        for c in all_checks:
            lines.append(
                f'  {c["id"]:<10} {c["type"]:<10} {c["phase"]:<7} {c["severity"]:<10} '
                f'{c["name"]:<32} {c["script"]:<30}'
            )

    # Mandatory files
    files = cfg.get('mandatory_files', [])
    if files:
        lines.append(f'\n  MANDATORY FILES ({len(files)}):')
        lines.append(f'  {"─" * 68}')
        for i, fp in enumerate(files, 1):
            lines.append(f'  {i:2d}. {fp}')

    lines.append(f'\n{sep}\n')

    output = '\n'.join(lines)
    if output_file:
        # Strip ANSI colors for file output
        clean = re.sub(r'\033\[[0-9;]*m', '', output)
        with open(output_file, 'w') as f:
            f.write(clean + '\n')
        print(f'  Checklist written to: {output_file}')
    else:
        print(output)

    return 0


def _format_summary(milestone: str, info: dict, checks: list, phase: str, cfg: dict) -> list:
    """Format a compact summary of check counts by type, severity, and category."""
    L = []
    sep = '═' * 80
    thin = '─' * 80

    phase_label = f' (Phase: {phase})' if phase else ''
    L.append(f'\n{sep}')
    L.append(f'  {milestone} — SUMMARY{phase_label}')
    L.append(f'  {info.get("description", "")}')
    L.append(sep)

    # By type
    types = {}
    for c in checks:
        types.setdefault(c['type'], []).append(c)
    L.append(f'\n  BY TYPE:')
    L.append(f'  {"Type":<12} {"Count":>6}  {"PASS":>6} {"FAIL":>6} {"PEND":>6} {"SKIP":>6}')
    L.append(f'  {thin}')
    for t in ['mandatory', 'optional', 'library']:
        if t not in types:
            continue
        tc = types[t]
        p = sum(1 for c in tc if c['status'] == 'PASS')
        f = sum(1 for c in tc if c['status'] == 'FAIL')
        pn = sum(1 for c in tc if c['status'] == 'PENDING')
        sk = sum(1 for c in tc if c['status'] == 'SKIPPED')
        L.append(f'  {t:<12} {len(tc):>6}  {p:>6} {f:>6} {pn:>6} {sk:>6}')

    total = len(checks)
    tp = sum(1 for c in checks if c['status'] == 'PASS')
    tf = sum(1 for c in checks if c['status'] == 'FAIL')
    tpn = sum(1 for c in checks if c['status'] == 'PENDING')
    tsk = sum(1 for c in checks if c['status'] == 'SKIPPED')
    L.append(f'  {"TOTAL":<12} {total:>6}  {tp:>6} {tf:>6} {tpn:>6} {tsk:>6}')

    # By severity
    sevs = {}
    for c in checks:
        sevs.setdefault(c['severity'], []).append(c)
    L.append(f'\n  BY SEVERITY:')
    L.append(f'  {"Severity":<12} {"Count":>6}  {"PASS":>6} {"FAIL":>6}')
    L.append(f'  {thin}')
    for s in ['critical', 'major', 'minor', '-']:
        if s not in sevs:
            continue
        sc = sevs[s]
        p = sum(1 for c in sc if c['status'] == 'PASS')
        f = sum(1 for c in sc if c['status'] == 'FAIL')
        L.append(f'  {s:<12} {len(sc):>6}  {p:>6} {f:>6}')

    # By category
    cats = {}
    for c in checks:
        prefix = c['id'].split('-')[0]
        cats.setdefault(prefix, []).append(c)
    L.append(f'\n  BY CATEGORY:')
    L.append(f'  {"Category":<12} {"Count":>6}  {"PASS":>6} {"FAIL":>6}')
    L.append(f'  {thin}')
    for cat in sorted(cats.keys()):
        cc = cats[cat]
        p = sum(1 for c in cc if c['status'] == 'PASS')
        f = sum(1 for c in cc if c['status'] == 'FAIL')
        L.append(f'  {cat:<12} {len(cc):>6}  {p:>6} {f:>6}')

    # By phase. The project's phase list drives the display order so
    # bumblebee's LC1-LC5 (or any custom scheme) renders in sequence.
    phases = {}
    for c in checks:
        phases.setdefault(c['phase'], []).append(c)
    L.append(f'\n  BY PHASE:')
    L.append(f'  {"Phase":<12} {"Count":>6}')
    L.append(f'  {thin}')
    proj_phases = list(_phase_order().keys())
    # Phases present in results but NOT in project(phases) still render,
    # appended after the ordered list — surfaces drift ("ran against P1
    # but project declares LC1-LC5") instead of silently hiding rows.
    for p in proj_phases + [x for x in phases if x and x.upper() not in {q.upper() for q in proj_phases}]:
        if p in phases:
            L.append(f'  {p:<12} {len(phases[p]):>6}')

    # Files
    files = cfg.get('mandatory_files', [])
    L.append(f'\n  MANDATORY FILES: {len(files)}')

    # Failed checks (if any evaluated)
    failed = [c for c in checks if c['status'] == 'FAIL']
    if failed:
        L.append(f'\n  {_color(f"FAILED CHECKS ({len(failed)}):", "red")}')
        L.append(f'  {thin}')
        for c in failed:
            L.append(f'  {_color(c["id"], "red")}  {c["name"]}  ({c["severity"]})')

    L.append(f'\n{sep}\n')
    return L


def _checklist_access_gate(args):
    """roles / access (core.access): sign-off and waiver requests need a discipline
    lead; revoking (approving) waivers the chip lead; check definitions are
    framework config of the milestone's discipline (its flow owner). The
    approver recorded is the authenticated user (access.whoami)."""
    from core import access
    cmd = args.command
    disc = getattr(args, 'discipline', '') or ''
    if not disc and getattr(args, 'milestone', None):
        try:
            cfg = get_milestone_config_path(args.milestone)
        except Exception:  # noqa: BLE001
            cfg = ''
        if cfg and os.path.isfile(cfg):
            m = re.search(r'milestone_info\(discipline\)\s+"(\w+)"', open(cfg).read())
            disc = m.group(1) if m else ''
    project = getattr(args, 'project', '') or ''
    run_dir = getattr(args, 'run_dir', None)
    if not project and run_dir:
        try:
            from core.env import load_run_env
            project = load_run_env(run_dir).get('CBFLOW_PROJECT_NAME', '')
        except Exception:  # noqa: BLE001
            project = ''
    if cmd == 'sign-off':
        access.require_cli('checklist.signoff', project or None, disc or None, target=args.milestone)
        args.approver = access.whoami()
    elif cmd == 'waiver' and getattr(args, 'action', '') == 'add':
        access.require_cli('waiver.request', project or None, disc or None, target=f'{args.milestone} {args.check}')
        args.approver = access.whoami()
    elif cmd == 'waiver' and getattr(args, 'action', '') == 'revoke':
        access.require_cli('waiver.approve', project or None, target=f'{args.milestone} {args.check}')
    elif cmd in ('add-check', 'remove-check'):
        access.require_cli(f'config.framework:{disc or "PD"}', None, disc or 'PD', target=f'{cmd} {args.milestone}')


def _checklist_approval_gate(args):
    """Approval gate (core.approval_gate): sign-off needs an approved signoff
    request (both steps), waiver add an approved waiver request of the exit /
    check (off / warn / enforce per project)."""
    cmd = args.command
    if not (cmd == 'sign-off' or (cmd == 'waiver' and getattr(args, 'action', '') == 'add')):
        return None
    from core import approval_gate
    run_dir = getattr(args, 'run_dir', None)
    project = getattr(args, 'project', '') or ''
    if not project and run_dir:
        try:
            from core.env import load_run_env
            project = load_run_env(run_dir).get('CBFLOW_PROJECT_NAME', '')
        except Exception:  # noqa: BLE001
            project = ''
    if not project:
        return None
    if cmd == 'sign-off':
        return approval_gate.cli(project, 'signoff', exit_=args.milestone, run_dir=run_dir,
                                 phase=getattr(args, 'phase', '') or '')
    return approval_gate.cli(project, 'waiver', exit_=args.milestone or '', check_id=args.check or '')


def create_parser() -> argparse.ArgumentParser:
    """Create the argument parser for checklist commands."""
    parser = argparse.ArgumentParser(
        prog='cbflow flow checklist',
        description='CBFlow Exit Milestone Checklist Management',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  cbflow flow checklist generate --milestone FP_EXIT --format json
  cbflow flow checklist status --milestone FP_EXIT --run-dir /path/to/run
  cbflow flow checklist sign-off --milestone FP_EXIT --run-dir /path/to/run --approver chip_lead
  cbflow flow checklist list
  cbflow flow checklist list --discipline DFT
  cbflow flow checklist list-checks --milestone BTO --phase P3
  cbflow flow checklist waiver --action list --milestone FP_EXIT
  cbflow flow checklist waiver --action add --milestone FP_EXIT --check congestion_analysis --reason "..." --approver chip_lead

Milestones are declared in global/config/exit/v1.0.0/<MILESTONE>_config.tcl
(PD: FP_EXIT PLACE_EXIT CTS_EXIT PRO_EXIT BTO MTO; DFT: CORE_DFT_EXIT ...
ATPG_POSTPD_EXIT; DV: SPEC_RAMP_EXIT ... DV_SIGNOFF_EXIT; RTL: SPEC_EXIT
LINT_SIGNOFF CDC_SIGNOFF UPF_SIGNOFF). Waivers: max 90 days, none on BTO/MTO.
        """)
    sub = parser.add_subparsers(dest='command', help='Checklist commands')

    # Exit milestones are discipline-owned but centrally declared in
    # global/config/exit/v1.0.0/. The --discipline flag filters by owner
    # ('PD' / 'DFT' / 'DV'); omit it to see every discipline.
    from core import registry as _flow_registry       # flow(disciplines): PD DFT DV RTL
    _DISC_CHOICES = _flow_registry.flow_disciplines()

    # generate
    g = sub.add_parser('generate', help='Generate a formatted checklist for a milestone')
    g.add_argument('--milestone', default='', help='Exit milestone name (auto-detected from run dir if omitted)')
    g.add_argument('--discipline', choices=_DISC_CHOICES, default='', help='Filter candidate milestones by owning discipline')
    g.add_argument('--project', default='', help='Project name for threshold overrides')
    g.add_argument('--phase', default='', help='Design phase (e.g., P0, P1, P2)')
    g.add_argument('--format', choices=['text', 'json', 'html'], default='text', help='Output format')

    # status
    s = sub.add_parser('status', help='Check milestone status against a run directory')
    s.add_argument('--milestone', default='', help="Exit milestone name (default: the run flow's exit)")
    s.add_argument('--run-dir', required=True, dest='run_dir', help='Run directory path')
    s.add_argument('--discipline', choices=_DISC_CHOICES, default='', help='Discipline of the target milestone (for cross-checks)')
    s.add_argument('--project', default='', help='Project name')
    s.add_argument('--phase', default='', help='Design phase')

    # sign-off
    so = sub.add_parser('sign-off', help='Record a sign-off for a milestone')
    so.add_argument('--milestone', required=True, help='Exit milestone name')
    so.add_argument('--run-dir', required=True, dest='run_dir', help='Run directory path')
    so.add_argument('--approver', required=True, help='Approver name')
    so.add_argument('--discipline', choices=_DISC_CHOICES, default='', help='Discipline of the signed-off milestone (recorded in audit log)')
    so.add_argument('--phase', default='', help='Design phase (P0/P1/P2/P3)')

    # list milestones
    lm = sub.add_parser('list', help='List all available milestones')
    lm.add_argument('--discipline', choices=_DISC_CHOICES, default='', help='Only list milestones owned by this discipline')

    # list-checks
    lc = sub.add_parser('list-checks', help='List all checks in a milestone',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description="""List checks in tabular format with check IDs, severity, phase, and status.

Examples:
  cbflow flow checklist list-checks --milestone FP_EXIT
  cbflow flow checklist list-checks --milestone PRO_EXIT --phase P2
  cbflow flow checklist list-checks --milestone BTO --phase P3 --run-dir . --summary
  cbflow flow checklist list-checks --milestone BTO --output checks_BTO.txt
""")
    lc.add_argument('--milestone', default='', help='Milestone name (auto-detected from run dir if omitted)')
    lc.add_argument('--discipline', choices=_DISC_CHOICES, default='', help='Scope auto-detection to this discipline')
    lc.add_argument('--phase', default='', help='Filter checks active at this phase (P0/P1/P2/P3)')
    lc.add_argument('--run-dir', dest='run_dir', default='', help='Run directory to evaluate PASS/FAIL status')
    lc.add_argument('--output', '-o', default='', help='Write output to file (no ANSI colors)')
    lc.add_argument('--summary', '-s', action='store_true', help='Show compact summary (counts by type/severity/category)')

    # add-check
    _fmt = argparse.RawDescriptionHelpFormatter
    ac = sub.add_parser('add-check', help='Add a check to a milestone',
        formatter_class=_fmt,
        description="""Add a new check to an exit milestone configuration.

Three check modes:
  1. Script-based:  --script <file> --criteria <expr>
  2. Grep-based:    --grep-file <report> --grep-pattern <regex> [--grep-pass-if found|not_found]
  3. File existence: --file-path <path>

Examples:
  cbflow flow checklist add-check --milestone PRO_EXIT --name timing_clean \\
    --type mandatory --description "Setup WNS must be >= 0" \\
    --script check_timing.tcl --criteria "setup_wns >= 0"

  cbflow flow checklist add-check --milestone BTO --name drc_zero \\
    --type mandatory --description "DRC violations must be zero" \\
    --grep-file "work/SYNTH_PNR/signoff1/reports/signoff_check_drc.rpt" \\
    --grep-pattern "Total.*0.*violation" --grep-pass-if found

  cbflow flow checklist add-check --milestone BTO --name gds_exists \\
    --type file --file-path r"outputs/${design_name}.gds"
""")
    ac.add_argument('--milestone', required=True, help='Target milestone')
    ac.add_argument('--discipline', choices=_DISC_CHOICES, default='', help='Discipline of the target milestone (defensive — add-check fails if milestone discipline differs)')
    ac.add_argument('--name', required=True, help='Check name (unique identifier)')
    ac.add_argument('--type', dest='check_type', required=True,
                    choices=['mandatory', 'optional', 'file'],
                    help='Check type: mandatory, optional, or file')
    ac.add_argument('--description', help='Human-readable description')
    ac.add_argument('--script', help='Script to execute (TCL/Python)')
    ac.add_argument('--criteria', help='Pass/fail criteria expression')
    ac.add_argument('--grep-file', dest='grep_file', help='Report file to grep')
    ac.add_argument('--grep-pattern', dest='grep_pattern', help='Regex pattern to search')
    ac.add_argument('--grep-pass-if', dest='grep_pass_if', choices=['found', 'not_found'],
                    default='found', help='PASS if pattern is found or not_found (default: found)')
    ac.add_argument('--file-path', dest='file_path', help='File path for existence check')

    # remove-check
    rc = sub.add_parser('remove-check', help='Remove a check from a milestone')
    rc.add_argument('--milestone', required=True, help='Target milestone')
    rc.add_argument('--discipline', choices=_DISC_CHOICES, default='', help='Discipline of the target milestone (defensive)')
    rc.add_argument('--name', required=True, help='Check name to remove')

    # waiver
    w = sub.add_parser('waiver', help='Manage waivers (list, add, revoke)')
    w.add_argument('--action', required=True, choices=['list', 'add', 'revoke'], help='Waiver action')
    w.add_argument('--discipline', choices=_DISC_CHOICES, default='', help='Filter waivers (list) or scope target milestone (add) by discipline')
    w.add_argument('--milestone', help='Milestone to filter or target')
    w.add_argument('--check', help='Check name (for add/revoke)')
    w.add_argument('--reason', help='Justification (for add)')
    w.add_argument('--approver', help='Approver name (for add)')
    w.add_argument('--expiry', help='Expiry date YYYY-MM-DD (for add, default: +90 days)')
    w.add_argument('--project', default='', help='Project scope (default: all)')
    w.add_argument('--waiver-id', dest='waiver_id', help='Waiver ID to revoke (e.g., W001)')

    return parser


def main() -> int:
    """Main entry point."""
    parser = create_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 0

    # Command dispatch
    commands = {
        'generate': cmd_generate,
        'status': cmd_status,
        'sign-off': cmd_signoff,
        'list': cmd_list,
        'list-checks': cmd_list_checks,
        'add-check': cmd_add_check,
        'remove-check': cmd_remove_check,
        'waiver': cmd_waiver,
    }

    _checklist_access_gate(args)
    gate = _checklist_approval_gate(args)

    if args.command in commands:
        rc = commands[args.command](args)
        if rc == 0 and gate:
            from core import approval_gate
            approval_gate.cli_consume(gate, {'command': ' '.join(['cbflow', 'flow', 'checklist'] + sys.argv[1:])})
        return rc
    else:
        logger.error(f"Unknown command: {args.command}")
        return 1


if __name__ == '__main__':
    sys.exit(main())
