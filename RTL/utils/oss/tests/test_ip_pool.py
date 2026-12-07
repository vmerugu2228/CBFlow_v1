#!/usr/bin/env python3
"""Unit tests of the IP pool tooling (RTL/utils/oss/ip_pool.py, filelist.py).

    python3 RTL/utils/oss/tests/test_ip_pool.py
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ip_pool as ipp                      # noqa: E402
from filelist import Filelist, read_filelist, write_filelist   # noqa: E402

POL = ipp.load_yaml(os.path.join(ipp.ROOT, 'ip_pool', 'policy.yaml'))

TEXT = {
    'MIT': 'Permission is hereby granted, free of charge, to any person obtaining a copy ... '
           'THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND',
    'ISC': 'Permission to use, copy, modify, and/or distribute this software for any purpose with '
           'or without fee is hereby granted',
    'Apache-2.0': 'Apache License\n Version 2.0, January 2004\n http://www.apache.org/licenses/',
    'SHL-0.51': 'SOLDERPAD HARDWARE LICENSE version 0.51\nThis license is based closely on the '
                'Apache License Version 2.0',
    'SHL-2.1': 'SOLDERPAD HARDWARE LICENCE Version 2.1\nThis licence ...',
    'BSD-2-Clause': 'Redistribution and use in source and binary forms, with or without modification, '
                    'are permitted ... 2. Redistributions in binary form must reproduce the above',
    'BSD-3-Clause': 'Redistribution and use in source and binary forms ... Neither the name of the '
                    'copyright holder nor the names of its contributors',
    'GPL-3.0': 'GNU GENERAL PUBLIC LICENSE\n Version 3, 29 June 2007',
    'LGPL-2.1': 'GNU LESSER GENERAL PUBLIC LICENSE\n Version 2.1, February 1999',
    'CERN-OHL-S-2.0': 'CERN Open Hardware Licence Version 2 - Strongly Reciprocal',
}


class Licence(unittest.TestCase):
    def test_fingerprints(self):
        for spdx, text in TEXT.items():
            self.assertEqual(ipp.detect_text(text, POL), spdx, spdx)

    def repo(self, files):
        d = tempfile.mkdtemp()
        for name, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(d, name)) or d, exist_ok=True)
            open(os.path.join(d, name), 'w').write(text)
        return d

    def test_permissive_repo_ok(self):
        d = self.repo({'LICENSE': TEXT['MIT'], 'rtl/a.v': '// SPDX-License-Identifier: MIT\nmodule a; endmodule\n'})
        spdx, files, by, per_file, problems = ipp.licence_check(d, ['rtl/a.v'], POL)
        self.assertEqual(spdx, 'MIT')
        self.assertEqual(problems, [])

    def test_gpl_file_in_mit_repo_refused(self):
        d = self.repo({'LICENSE': TEXT['MIT'],
                       'rtl/b.v': '// This file is free software under the GNU General Public License\nmodule b; endmodule\n'})
        problems = ipp.licence_check(d, ['rtl/b.v'], POL)[4]
        self.assertTrue(any('banner' in p for p in problems), problems)

    def test_copyleft_repo_refused(self):
        for lic in ('GPL-3.0', 'LGPL-2.1', 'CERN-OHL-S-2.0'):
            d = self.repo({'LICENSE': TEXT[lic], 'a.v': 'module a; endmodule\n'})
            problems = ipp.licence_check(d, ['a.v'], POL)[4]
            self.assertTrue(any('denied' in p for p in problems), (lic, problems))

    def test_banner_only_licence_accepted(self):
        mit_banner = '// ' + TEXT['MIT'] + '\nmodule c; endmodule\n'
        d = self.repo({'c.v': mit_banner})
        spdx, files, by, per_file, problems = ipp.licence_check(d, ['c.v'], POL)
        self.assertEqual((spdx, problems), ('MIT', []))
        self.assertIn('header-text', by)

    def test_no_licence_refused(self):
        d = self.repo({'a.v': 'module a; endmodule\n'})
        problems = ipp.licence_check(d, ['a.v'], POL)[4]
        self.assertTrue(any('no licence' in p for p in problems))


class Bender(unittest.TestCase):
    def test_targets(self):
        act = ipp.BENDER_ACTIVE
        self.assertTrue(ipp.bender_target('not(all(xilinx,vivado_ipx))', act))
        self.assertFalse(ipp.bender_target('test', act))
        self.assertTrue(ipp.bender_target('any(asic, fpga)', act))
        self.assertFalse(ipp.bender_target('all(any(all(not(asic), not(fpga)), x), not(y))', act))
        self.assertTrue(ipp.bender_target('*', act))


class Versions(unittest.TestCase):
    def test_vmatch(self):
        self.assertTrue(ipp.vmatch('v0.2.14', '>=0.2.11 <0.3'))
        self.assertFalse(ipp.vmatch('v0.3.0', '>=0.2.11 <0.3'))
        self.assertTrue(ipp.vmatch('v1.40.0', ''))
        self.assertEqual(ipp.norm_version('head'[:0], 'a' * 40, '2026-12-02'), '0.0.0-20261202-gaaaaaaaaaaaa')


class Filelists(unittest.TestCase):
    def test_round_trip_and_plain(self):
        d = tempfile.mkdtemp()
        fl = Filelist(files=[os.path.join(d, 'a.sv'), os.path.join(d, 'b.sv')],
                      incdirs=[os.path.join(d, 'inc')], defines={'SYNTHESIS': None, 'W': '8'})
        write_filelist(os.path.join(d, 'x.f'), fl, ['test'])
        back = read_filelist(os.path.join(d, 'x.f'))
        self.assertEqual((back.files, back.incdirs, back.defines), (fl.files, fl.incdirs, fl.defines))
        open(os.path.join(d, 'plain.f'), 'w').write(f'{d}/a.sv\n# c\n{d}/b.sv\n')
        p = read_filelist(os.path.join(d, 'plain.f'))
        self.assertEqual((p.files, p.incdirs, p.defines), ([f'{d}/a.sv', f'{d}/b.sv'], [], {}))
        self.assertEqual(fl.args('verilator')[:1], [f'-I{d}/inc'])

    def test_single_unit(self):
        d = tempfile.mkdtemp()
        write_filelist(os.path.join(d, 's.f'), Filelist(files=[f'{d}/a.sv'], single_unit=True))
        back = read_filelist(os.path.join(d, 's.f'))
        self.assertTrue(back.single_unit)
        self.assertIn('--single-unit', back.args('slang'))
        self.assertNotIn('--single-unit', back.args('verilator'))
        self.assertTrue(Filelist().extend(back).single_unit)


class Integrity(unittest.TestCase):
    def test_seal_verify(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, 'rtl'))
        open(os.path.join(d, 'rtl', 'a.sv'), 'w').write('module a; endmodule\n')
        open(os.path.join(d, 'LICENSE'), 'w').write(TEXT['MIT'])
        ipp.seal(d)
        self.assertEqual(ipp.verify(d), [])
        open(os.path.join(d, 'rtl', 'a.sv'), 'a').write('// edited\n')
        open(os.path.join(d, 'rtl', 'b.sv'), 'w').write('module b; endmodule\n')
        p = ipp.verify(d)
        self.assertIn('modified: rtl/a.sv', p)
        self.assertIn('added: rtl/b.sv', p)


class Resolve(unittest.TestCase):
    def ip(self, fam, ver, deps=(), mods=()):
        return {'family': fam, 'version': ver, 'status': 'qualified', 'provides': [{'name': fam, 'top': fam}],
                'depends': [{'family': f, 'version': v} for f, v in deps], 'modules': list(mods),
                'packages': [], 'filelist': {'files': []}, '_dir': '/x'}

    def test_order_and_duplicates(self):
        ips = [self.ip('a', 'v1.0.0', [('b', '>=1')], ['ma']), self.ip('b', 'v1.2.0', [], ['mb'])]
        self.assertEqual([d['family'] for d in ipp.closure(['a'], ips)], ['b', 'a'])
        ips.append(self.ip('c', 'v1.0.0', [], ['ma']))
        with self.assertRaises(ipp.PoolError):
            ipp.closure(['a', 'c'], ips)

    def test_rejected_dependency_blocks(self):
        dep = self.ip('u', 'v1.0.0', [], ['mu'])
        dep['status'] = 'rejected'
        with self.assertRaises(ipp.PoolError):
            ipp.closure(['t'], [self.ip('t', 'v1.0.0', [('u', '')], ['mt']), dep])


if __name__ == '__main__':
    unittest.main(verbosity=1)
