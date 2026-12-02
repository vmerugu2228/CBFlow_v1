#!/usr/bin/env python3
# =============================================================================
# filelist.py — CBflow RTL filelists with include directories and defines
#
# A filelist is one entry per line:
#   <path>                      a source file (absolute, or relative to the filelist)
#   +incdir+<d>[+<d>...]        include directories       (also: -I<d>, -I <d>)
#   +define+<K>[=<V>][+...]     preprocessor defines      (also: -D<K>[=<V>])
#   -f <file> / -F <file>       a nested filelist
#   # ... / // ...              comments
# Plain filelists (paths only) — what every flow wrote before the IP pool — read the
# same as before: incdirs and defines come back empty.
#
#   read_filelist(path) -> Filelist(files, incdirs, defines)
#   write_filelist(path, fl, header=None)
#   fl.args(tool) -> argument list for slang | verilator | yosys_slang | yosys_verilog | iverilog
# =============================================================================

import os
from dataclasses import dataclass, field


@dataclass
class Filelist:
    files: list = field(default_factory=list)
    incdirs: list = field(default_factory=list)
    defines: dict = field(default_factory=dict)

    def extend(self, other):
        for f in other.files:
            if f not in self.files:
                self.files.append(f)
        for d in other.incdirs:
            if d not in self.incdirs:
                self.incdirs.append(d)
        self.defines.update(other.defines)
        return self

    def args(self, tool):
        """front-end arguments for the include directories and defines"""
        out = []
        for d in self.incdirs:
            out += {'slang': ['-I', d], 'yosys_slang': ['-I', d], 'yosys_verilog': ['-I' + d],
                    'verilator': ['-I' + d], 'iverilog': ['-I', d]}[tool]
        for k, v in self.defines.items():
            kv = k if v is None or v == '' else f'{k}={v}'
            out += {'slang': ['-D', kv], 'yosys_slang': ['-D', kv], 'yosys_verilog': ['-D' + kv],
                    'verilator': ['+define+' + kv], 'iverilog': ['-D' + kv]}[tool]
        return out


def _add_defines(fl, spec):
    for kv in spec.split('+'):
        if not kv:
            continue
        k, _, v = kv.partition('=')
        fl.defines[k] = v if _ else None


def read_filelist(path, _seen=None):
    _seen = _seen if _seen is not None else set()
    path = os.path.abspath(path)
    if path in _seen:
        raise ValueError(f'filelist {path} includes itself')
    _seen.add(path)
    base = os.path.dirname(path)
    fl = Filelist()

    def absp(p):
        p = os.path.expandvars(p)
        return p if os.path.isabs(p) else os.path.normpath(os.path.join(base, p))

    toks = []
    for line in open(path):
        line = line.split('//')[0].strip() if not line.lstrip().startswith('#') else ''
        if line:
            toks += line.split()
    i = 0
    while i < len(toks):
        t = toks[i]
        if t.startswith('+incdir+'):
            fl.incdirs += [absp(d) for d in t[len('+incdir+'):].split('+') if d]
        elif t.startswith('+define+'):
            _add_defines(fl, t[len('+define+'):])
        elif t == '-I' and i + 1 < len(toks):
            i += 1
            fl.incdirs.append(absp(toks[i]))
        elif t.startswith('-I'):
            fl.incdirs.append(absp(t[2:]))
        elif t.startswith('-D'):
            _add_defines(fl, t[2:])
        elif t in ('-f', '-F') and i + 1 < len(toks):
            i += 1
            fl.extend(read_filelist(absp(toks[i]), _seen))
        elif t.startswith('-') or t.startswith('+'):
            pass                                    # other tool options: not ours
        else:
            fl.files.append(absp(t))
        i += 1
    return fl


def write_filelist(path, fl, header=None):
    lines = [f'# {h}' for h in (header or [])]
    if fl.incdirs:
        lines.append('+incdir+' + '+'.join(fl.incdirs))
    for k, v in fl.defines.items():
        lines.append('+define+' + (k if v is None or v == '' else f'{k}={v}'))
    lines += fl.files
    with open(path, 'w') as fh:
        fh.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    import sys
    f = read_filelist(sys.argv[1])
    print(f'files {len(f.files)}  incdirs {f.incdirs}  defines {f.defines}')
