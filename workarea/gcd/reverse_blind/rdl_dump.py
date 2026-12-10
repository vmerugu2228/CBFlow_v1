
import json, sys
from systemrdl import RDLCompiler
from systemrdl.node import RegNode, FieldNode
c = RDLCompiler(); c.compile_file(sys.argv[1]); root = c.elaborate()
regs = []
for n in root.descendants(unroll=True):
    if isinstance(n, RegNode):
        fl = []
        for f in n.fields():
            fl.append({'name': f.inst_name, 'lsb': f.lsb, 'msb': f.msb, 'sw': str(f.get_property('sw')).split('.')[-1],
                       'reset': f.get_property('reset') if isinstance(f.get_property('reset'), int) else None,
                       'onwrite': str(f.get_property('onwrite')) if f.get_property('onwrite') else '',
                       'singlepulse': bool(f.get_property('singlepulse')), 'hw': str(f.get_property('hw')).split('.')[-1]})
        regs.append({'name': n.get_path(), 'addr': n.absolute_address, 'width': n.get_property('regwidth'), 'fields': fl})
json.dump(regs, open(sys.argv[2], 'w'), indent=1)
