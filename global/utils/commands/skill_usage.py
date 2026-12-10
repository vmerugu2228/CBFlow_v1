#!/usr/bin/env python3
"""Tokens spent per skill, measured from Claude Code session transcripts.

    skill_usage.py [--dir <transcripts dir>] [--since YYYY-MM-DD] [--session <id>] [--json]

Default dir: ~/.claude/projects/<this repo's path, non-alphanumerics -> '-'>/ (the transcripts
Claude Code writes for sessions in this repo). Each assistant response (counted
once per message id) is attributed to the skill in use: from a Skill tool call,
a typed /<skill> command, a Bash call into .claude/skills/<name>/, a call of
the skill's MCP tools (mcp__cbflow-<skill>__*) or a delegation to the skill's
agent (Agent subagent_type <skill>), until the next user prompt; everything
else is "(no skill)". Skill agents' own transcripts (<session>/subagents/
agent-*.jsonl, type from agent-*.meta.json) count as "<skill> [agent]" — the
main-thread rows then show what the delegation costs the conversation.

Per skill: episodes (prompt turns that used it), responses, input / cache-write /
cache-read / output tokens, and a cost-weighted total in input-token units
(input 1, cache write 1.25, cache read 0.1, output 5 — the usual price ratios).
Use it before and after a change to a skill: same task, compare the weighted
total and the responses per episode.
"""
import argparse
import collections
import glob
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
SKILLS = {os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(ROOT, '.claude', 'skills', '*', 'SKILL.md'))}
W = {'input': 1.0, 'cache_write': 1.25, 'cache_read': 0.1, 'output': 5.0}
SKILL_PATH = re.compile(r'\.claude/skills/([A-Za-z0-9_-]+)/')
CMD_NAME = re.compile(r'<command-name>/?([A-Za-z0-9_:-]+)</command-name>')
MCP_TOOL = re.compile(r'^mcp__cbflow-([A-Za-z0-9_-]+?)__')


def default_dir():
    # Claude Code names the dir after the repo path, every non-alphanumeric -> '-'
    return os.path.join(os.path.expanduser('~'), '.claude', 'projects', re.sub(r'[^A-Za-z0-9]', '-', ROOT))


def is_prompt(d):
    """A genuine user turn (not a tool result)."""
    if d.get('type') != 'user' or d.get('isSidechain'):
        return False
    c = (d.get('message') or {}).get('content')
    if isinstance(c, str):
        return True
    return isinstance(c, list) and not any(isinstance(x, dict) and x.get('type') == 'tool_result' for x in c)


def text_of(d):
    c = (d.get('message') or {}).get('content')
    if isinstance(c, str):
        return c
    return ' '.join(x.get('text', '') for x in c or [] if isinstance(x, dict))


def scan(path, since, stats, fixed=None):
    """fixed: attribute every response to this key (a skill agent's transcript)."""
    cur = fixed
    seen = set()
    episode = set()
    for ln in open(path, errors='replace'):
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if since and (d.get('timestamp') or '')[:10] < since:
            continue
        if is_prompt(d) and not fixed:
            cur = None
            m = CMD_NAME.search(text_of(d))
            if m and m.group(1).split(':')[-1] in SKILLS:
                cur = m.group(1).split(':')[-1]
            episode = set()
        if d.get('type') != 'assistant':
            continue
        m = d.get('message') or {}
        for c in m.get('content') or []:
            if not isinstance(c, dict) or c.get('type') != 'tool_use':
                continue
            if c.get('name') == 'Skill':
                s = str((c.get('input') or {}).get('skill', '')).split(':')[-1]
                if s:
                    cur = s
            elif MCP_TOOL.match(c.get('name') or '') and not fixed:
                s = MCP_TOOL.match(c['name']).group(1)
                if s in SKILLS:
                    cur = s
            elif c.get('name') == 'Agent' and not fixed:
                s = str((c.get('input') or {}).get('subagent_type', ''))
                if s in SKILLS:
                    cur = s
            elif c.get('name') == 'Bash' and not fixed:
                mm = SKILL_PATH.search(str((c.get('input') or {}).get('command', '')))
                if mm and mm.group(1) in SKILLS:
                    cur = mm.group(1)
        mid = m.get('id') or d.get('requestId') or d.get('uuid')
        u = m.get('usage')
        if not u or mid in seen:
            continue
        seen.add(mid)
        k = cur or '(no skill)'
        s = stats[k]
        s['responses'] += 1
        s['input'] += u.get('input_tokens', 0) or 0
        s['cache_write'] += u.get('cache_creation_input_tokens', 0) or 0
        s['cache_read'] += u.get('cache_read_input_tokens', 0) or 0
        s['output'] += u.get('output_tokens', 0) or 0
        if k not in episode:
            episode.add(k)
            s['episodes'] += 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--dir', default=default_dir())
    ap.add_argument('--since')
    ap.add_argument('--session')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    files = sorted(glob.glob(os.path.join(a.dir, f'{a.session or "*"}.jsonl')))
    if not files:
        print(f'no transcripts in {a.dir}', file=sys.stderr)
        return 1
    stats = collections.defaultdict(lambda: collections.Counter())
    for f in files:
        scan(f, a.since, stats)
        # the session's subagents: a skill agent's whole transcript is its own row
        for sf in sorted(glob.glob(os.path.join(f[:-len('.jsonl')], 'subagents', 'agent-*.jsonl'))):
            try:
                typ = json.load(open(sf[:-len('.jsonl')] + '.meta.json')).get('agentType', '')
            except (OSError, ValueError):
                typ = ''
            scan(sf, a.since, stats, fixed=f'{typ} [agent]' if typ in SKILLS else '(other agents)')
    rows = []
    for k, s in stats.items():
        wt = sum(s[x] * W[x] for x in W)
        rows.append({'skill': k, **{x: s[x] for x in ('episodes', 'responses', 'input', 'cache_write', 'cache_read', 'output')},
                     'weighted': int(wt), 'weighted_per_episode': int(wt / max(1, s['episodes']))})
    rows.sort(key=lambda r: -r['weighted'])
    if a.json:
        print(json.dumps(rows, indent=1))
        return 0
    tot = sum(r['weighted'] for r in rows) or 1
    print(f'{len(files)} transcript(s){" since " + a.since if a.since else ""}; weighted = input-token units '
          f'(in 1, cache-write 1.25, cache-read 0.1, out 5)')
    print(f'{"skill":18s} {"episodes":>8s} {"responses":>9s} {"output":>10s} {"cache_read":>13s} {"weighted":>12s} {"share":>6s} {"per episode":>12s}')
    for r in rows:
        print(f'{r["skill"]:18s} {r["episodes"]:8d} {r["responses"]:9d} {r["output"]:10d} {r["cache_read"]:13d} '
              f'{r["weighted"]:12d} {100 * r["weighted"] / tot:5.1f}% {r["weighted_per_episode"]:12d}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
