"""Design Browser data: the DEF floorplans captured when a block's runs were
published (classic tracker table run_floorplan), slimmed for a canvas.

Read-only reuse of the classic modules (tracker_db.get_floorplan, floorplan
parse_def_pins / parse_def_blockages / cell_connectivity); nothing classic is
modified. Every call takes (project, block, pid) and refuses a published run
of another block, so the block's visibility check covers it.
"""
import os
import sqlite3

import floorplan
import state_paths
import tracker_db

DENSITY_MAX = 160            # density grid sent at most this many columns / rows
_PHYS = ('fill', 'decap', 'tap', 'endcap', 'phy', 'antenna', 'diode', 'welltap')


def _db(p):
    return state_paths.tracker_db(p)


def published(p, b):
    """The block's published runs that carry a floorplan, newest first."""
    db = _db(p)
    if not os.path.isfile(db):
        return []
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT p.id pid, p.flow, p.phase, p.milestone, p.published_at, p.run_dir, f.total_cells "
            "FROM run_floorplan f JOIN published_runs p ON p.id=f.published_run_id "
            "WHERE p.block=? ORDER BY p.published_at DESC", (b,)).fetchall()
    except sqlite3.Error:
        return []
    finally:
        con.close()
    return [{'pid': r['pid'], 'flow': r['flow'], 'phase': r['phase'], 'milestone': r['milestone'],
             'published_at': r['published_at'], 'run': os.path.basename(r['run_dir'] or ''),
             'cells': r['total_cells']} for r in rows]


def _owned(p, b, pid):
    return any(x['pid'] == pid for x in published(p, b))


def _kind(cell, macro_name, macros):
    """m = hard macro (memory / IP / child block), p = physical-only (filler / tap / decap / endcap), c = std cell"""
    n = (macro_name or '').lower()
    if not n.startswith('sky130_fd_sc') and macro_name in macros and macros[macro_name].get('w', 0) * macros[macro_name].get('h', 0) > 400:
        return 'm'
    base = n.split('__')[-1]
    if any(base.startswith(x) for x in _PHYS) or cell.upper().startswith(('FILLER', 'TAP', 'PHY', 'DECAP')):
        return 'p'
    return 'c'


def _density(d):
    cols, rows, counts = d.get('cols') or 0, d.get('rows') or 0, d.get('counts') or []
    if not cols or not rows or len(counts) != cols * rows:
        return None
    fx, fy = max(1, -(-cols // DENSITY_MAX)), max(1, -(-rows // DENSITY_MAX))
    nc, nr = -(-cols // fx), -(-rows // fy)
    out = [0] * (nc * nr)
    for r in range(rows):
        base = r * cols
        orow = (r // fy) * nc
        for c in range(cols):
            v = counts[base + c]
            if v:
                out[orow + c // fx] += v
    return {'cols': nc, 'rows': nr, 'counts': out, 'max': max(out) if out else 0}


def floorplan_view(p, b, pid):
    """Canvas data: die box (µm), rows, logic cells + hard macros as [x, y, w, h, kind, macro#]
    (fillers / taps / decaps only counted: physical_cells), macro names, hard macros
    by name, density grid (all cells). None if the run is not this block's."""
    if not _owned(p, b, pid):
        return None
    fp = tracker_db.get_floorplan(_db(p), pid)
    if not fp:
        return None
    u = float(fp['units'] or 1000)
    bd = fp['boundary'] or {}
    macros = fp['macros'] or {}
    names, idx = [], {}
    cells, inst, hard, phys = [], [], [], 0
    for c in fp['cells']:
        m = c.get('macro', '')
        if m not in idx:
            idx[m] = len(names)
            names.append(m)
        w, h = (macros.get(m) or {}).get('w', 0), (macros.get(m) or {}).get('h', 0)
        if str(c.get('orient', 'N')).upper() in ('E', 'W', 'FE', 'FW'):
            w, h = h, w
        k = _kind(c.get('name', ''), m, macros)
        if k == 'p':                  # fillers / taps / decaps: counted, not drawn one by one
            phys += 1
            continue
        x, y = round(c['x'] / u, 2), round(c['y'] / u, 2)
        cells.append([x, y, round(w, 2), round(h, 2), k, idx[m]])
        inst.append(c.get('name', ''))
        if k == 'm':
            hard.append({'name': c.get('name', ''), 'macro': m, 'x': x, 'y': y, 'w': round(w, 3), 'h': round(h, 3)})
    rows = []
    for r in fp['rows'] or []:
        rows.append([round(r['x'] / u, 3), round(r['y'] / u, 3),
                     round(r.get('count_x', 1) * r.get('step_x', 0) / u, 3)])
    row_h = (macros.get(next((c.get('macro') for c in fp['cells'] if _kind(c.get('name', ''), c.get('macro'), macros) == 'c'), ''), {}) or {}).get('h', 0)
    return {'pid': pid, 'die': [bd.get('x1', 0) / u, bd.get('y1', 0) / u, bd.get('x2', 0) / u, bd.get('y2', 0) / u],
            'units': u, 'rows': rows, 'row_h': row_h, 'cells': cells, 'inst': inst, 'macros': names, 'hard': hard,
            'physical_cells': phys,
            'total_cells': fp.get('total_cells') or len(cells), 'downsampled': fp.get('downsampled'),
            'density': _density(fp.get('density') or {}),
            'def': os.path.basename(fp.get('def_path') or ''), 'def_available': os.path.isfile(fp.get('def_path') or '')}


def _def_path(p, b, pid):
    if not _owned(p, b, pid):
        return None
    fp = tracker_db.get_floorplan(_db(p), pid)
    d = (fp or {}).get('def_path', '')
    return d if d and os.path.isfile(d) else None


def pins(p, b, pid):
    d = _def_path(p, b, pid)
    return None if d is None else {'pins': floorplan.parse_def_pins(d)}


def blockages(p, b, pid):
    d = _def_path(p, b, pid)
    return None if d is None else {'blockages': floorplan.parse_def_blockages(d)}


def cell(p, b, pid, inst):
    if not inst or len(inst) > 1024 or any(ch in inst for ch in '\n\r\x00'):
        return None
    d = _def_path(p, b, pid)
    return None if d is None else {'inst': inst, 'pins': floorplan.cell_connectivity(d, inst)}
