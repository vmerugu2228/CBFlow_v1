#!/usr/bin/env python3
"""Verified-fix store shared by the skills (timing-eco, drc-fix, checklist, rtl2gds …).

    fixdb.py lookup (--run-dir <run> | --tech <t> [--block <b>]) --sig k=v [k=v ...] [--limit 5] [--all]
    fixdb.py record --run-dir <run> --skill <skill> --sig k=v [k=v ...] --fix "<what was applied>"
                    --evidence <gate json> [--check <name>] [--accepted-by-user "<reason>"]
    fixdb.py list   --tech <t> [--block <b>] [--skill S]

A problem signature is a few key=value pairs, e.g. kind=timing check=setup
stage=route scenario=func_ss_* cell=sky130_fd_sc_hd__dfxtp_1, or kind=drc
rule=met1.2 layer=met1, or kind=checklist check=bto_setup_timing. `lookup`
returns the entries whose signature contains every given pair (glob values
allowed in the query), same block first, newest first, with what was done and
whether its gate accepted it — known fixes first, known dead ends to avoid.

An entry is recorded only with gate evidence, never on the model's judgement:
  - a compare_qor.py / compare_drc.py JSON: verdict ACCEPT -> accepted,
    REJECT -> failed; ACCEPT_UNVERIFIED / ACCEPT_NEW_HOTSPOTS need
    --accepted-by-user "<reason>" (the person decided);
  - a checklist status JSON (logs/checklist_status_*.json) + --check: that
    check PASS -> accepted, FAIL -> failed.
Entries expire after flow(learned,expiry_days) (flow_registry.tcl) and carry
the framework commit they were made with. A learning only suggests the first
attempt; every gate still runs.

Store: .claude/skills/checklist/learned/<tech>/fixes.jsonl (one JSON per line).
"""
import argparse
import datetime
import fnmatch
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ckl_common as C  # noqa: E402

REGISTRY = os.path.join(C.ROOT, 'global', 'config', 'flow', 'v1.0.0', 'flow_registry.tcl')


def die(msg):
    print(f'fixdb: {msg}', file=sys.stderr)
    sys.exit(1)


def expiry_days():
    r = subprocess.run(['tclsh'], input=f'source {{{REGISTRY}}}\nputs $flow(learned,expiry_days)\n',
                       capture_output=True, text=True)
    if r.returncode or not r.stdout.strip().isdigit():
        die(f'flow(learned,expiry_days) is not set ({REGISTRY})')
    return int(r.stdout.strip())


def store(tech):
    return os.path.join(C.LEARNED, tech, 'fixes.jsonl')


def entries(tech):
    p = store(tech)
    out = []
    if os.path.exists(p):
        for ln in open(p):
            try:
                out.append(json.loads(ln))
            except ValueError:
                pass
    return out


def parse_sig(pairs):
    sig = {}
    for kv in pairs or []:
        if '=' not in kv:
            die(f'--sig {kv}: key=value')
        k, v = kv.split('=', 1)
        sig[k.strip()] = v.strip()
    if not sig:
        die('--sig needs at least one key=value')
    return sig


def context(a):
    if getattr(a, 'run_dir', None):
        ctx = C.run_context(a.run_dir)
        return ctx['tech'], ctx['block'], ctx
    if not a.tech:
        die('give --run-dir or --tech')
    return a.tech, getattr(a, 'block', None) or '', {}


def live(e, today):
    return e.get('expires', '9999') >= today


def lookup(tech, block, q, all_=False):
    """Store entries matching signature q (glob values), this block's first, newest first."""
    today = datetime.date.today().isoformat()
    hits = []
    for e in entries(tech):
        s = e.get('signature', {})
        if all(k in s and fnmatch.fnmatch(str(s[k]), v) for k, v in q.items()) and (all_ or live(e, today)):
            hits.append(e)
    hits.sort(key=lambda e: (e.get('block') != block, e.get('date', '') and -int(e['date'].replace('-', ''))))
    return hits


def cmd_lookup(a):
    tech, block, _ = context(a)
    q = parse_sig(a.sig)
    hits = lookup(tech, block, q, a.all)
    if not hits:
        print(f'no learned fix for {q} ({tech}) — explore as usual, record the outcome')
        return 0
    acc = [e for e in hits if e['outcome'] == 'accepted']
    print(f'{len(hits)} learned entr{"y" if len(hits) == 1 else "ies"} for {q} ({tech}): '
          f'{len(acc)} accepted, {len(hits) - len(acc)} failed')
    for e in hits[:a.limit]:
        mark = '+' if e['outcome'] == 'accepted' else '-'
        print(f' {mark} {e["date"]} {e.get("block", "")} {e["skill"]} {e["run"]}: {e["fix"]}'
              f'  [{e["evidence"]["verdict"]}{"; user: " + e["user_reason"] if e.get("user_reason") else ""}]')
    return 0


def evidence_outcome(path, check, user_reason):
    try:
        d = json.load(open(path))
    except (OSError, ValueError) as ex:
        die(f'--evidence {path}: {ex}')
    if 'verdict' in d and ('reasons' in d or 'rules' in d or 'scenarios' in d):
        v = d['verdict']
        if v == 'ACCEPT':
            return 'accepted', v
        if v == 'REJECT':
            return 'failed', v
        if v.startswith('ACCEPT_'):
            if not user_reason:
                die(f'{v}: the gate did not fully accept it — record only with --accepted-by-user "<the person\'s reason>"')
            return 'accepted', v
        die(f'unknown gate verdict {v!r}')
    if 'mandatory_checks' in d:
        if not check:
            die('checklist evidence needs --check <name>')
        for lst in ('mandatory_checks', 'optional_checks', 'library_checks'):
            for c in d.get(lst) or []:
                if c.get('name') == check:
                    st = c.get('status', '')
                    if st == 'PASS':
                        return 'accepted', f'{check} PASS'
                    if st == 'FAIL':
                        return 'failed', f'{check} FAIL'
                    die(f'{check} is {st} — no gate result to learn from')
        die(f'check {check} not in {path}')
    die(f'{path} is neither a compare_qor / compare_drc result nor a checklist status JSON')


def cmd_record(a):
    tech, block, ctx = context(a)
    sig = parse_sig(a.sig)
    outcome, verdict = evidence_outcome(a.evidence, a.check, a.accepted_by_user)
    if '\n' in a.fix or not a.fix.strip():
        die('--fix: one non-empty line')
    today = datetime.date.today()
    sha = subprocess.run(['git', '-C', C.ROOT, 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True).stdout.strip()
    e = {'date': today.isoformat(), 'tech': tech, 'block': block, 'phase': ctx.get('phase', ''), 'run': ctx.get('run', ''),
         'skill': a.skill, 'signature': sig, 'fix': a.fix.strip(), 'outcome': outcome,
         'evidence': {'file': os.path.relpath(os.path.abspath(a.evidence), C.ROOT), 'verdict': verdict},
         'framework': sha, 'expires': (today + datetime.timedelta(days=expiry_days())).isoformat()}
    if a.accepted_by_user:
        e['user_reason'] = a.accepted_by_user
    for x in entries(tech):
        if (x['signature'], x['fix'], x['run'], x['outcome']) == (sig, e['fix'], e['run'], outcome):
            print('fixdb: already recorded')
            return 0
    os.makedirs(os.path.dirname(store(tech)), exist_ok=True)
    with open(store(tech), 'a') as fh:
        fh.write(json.dumps(e) + '\n')
    print(f'recorded ({outcome}, {verdict}) for {sig} in {os.path.relpath(store(tech), C.ROOT)}')
    return 0


def cmd_list(a):
    today = datetime.date.today().isoformat()
    rows = [e for e in entries(a.tech) if (not a.block or e.get('block') == a.block) and (not a.skill or e['skill'] == a.skill)]
    if not rows:
        print('no entries')
        return 0
    for e in rows:
        print(f'{"+" if e["outcome"] == "accepted" else "-"} {e["date"]} {e.get("block", ""):12s} {e["skill"]:10s} '
              f'{" ".join(f"{k}={v}" for k, v in e["signature"].items())} :: {e["fix"]}'
              f'{"" if live(e, today) else "  (expired)"}')
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('lookup')
    p.add_argument('--run-dir'); p.add_argument('--tech'); p.add_argument('--block')
    p.add_argument('--sig', nargs='+', required=True)
    p.add_argument('--limit', type=int, default=5); p.add_argument('--all', action='store_true')
    p = sub.add_parser('record')
    p.add_argument('--run-dir', required=True); p.add_argument('--skill', required=True)
    p.add_argument('--sig', nargs='+', required=True); p.add_argument('--fix', required=True)
    p.add_argument('--evidence', required=True); p.add_argument('--check')
    p.add_argument('--accepted-by-user')
    p = sub.add_parser('list')
    p.add_argument('--tech', required=True); p.add_argument('--block'); p.add_argument('--skill')
    a = ap.parse_args()
    return {'lookup': cmd_lookup, 'record': cmd_record, 'list': cmd_list}[a.cmd](a)


if __name__ == '__main__':
    sys.exit(main())
