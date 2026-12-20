import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from cr_cpf_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Costa Rica CPF', 'Costa Rican CPF', 'Cedula de Persona Fisica', 'CR CPF'):
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate CPF', 'We validate a number', 'Costa Rica CPF support'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```\nvalidate CR CPF\n```\n~~~\ncheck Costa Rica CPF\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.cr.cpf\nstdnum.cr.cpf.validate(x)', 'import stdnum.cr.cpf as c\nc.is_valid(x)', 'from stdnum.cr import cpf\ncpf.validate(x)', 'from stdnum.cr import cpf as c\nc.validate(x)', 'from stdnum.cr.cpf import validate as v\nv(x)', 'validate_cr_cpf(x)', 'is_valid_cr_cpf(x)', 'check_cr_cpf(x)', 'verify_cr_cpf(x)', 'validate_costa_rica_cpf(x)', 'validate_costa_rican_cpf(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.cr.cpf import validate\nvalidate = other\nvalidate(x)', 'from stdnum.cr import cpf as c\nc = other\nc.validate(x)', 'import stdnum.cr.cpj\nstdnum.cr.cpj.validate(x)', 'import stdnum.cr.cr as c\nc.validate(x)', 'import stdnum.br.cpf as c\nc.validate(x)', 'from stdnum.cr.cpj import validate as validate_cr_cpf\nvalidate_cr_cpf(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Costa Rica CPF.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.cr.cpf import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'cr_cpf_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-cr-cpf-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Costa Rica CPF.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.cr.cpf import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-cr-cpf-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check CR CPF.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'cr_cpf_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.cr import cpf as m
        for name in ('validate', 'is_valid', 'compact', 'format'):
            self.assertTrue(callable(getattr(m, name)))
        for name in ('calc_check_digit', 'calc_check_digits', 'checksum', 'info', 'split', 'mask'):
            self.assertFalse(hasattr(m, name))

    def test_valid_compact_and_format(self):
        from stdnum.cr import cpf as m
        cases = {'3-0455-0175': '0304550175', '0304550175': '0304550175', '3 0455 0175': '0304550175', '304550175': '0304550175', ' \t3-0455-0175\n': '0304550175', '3–0455—0175': '0304550175', '1-613-584': '0106130584', '701610395': '0701610395', '9-9999-9999': '0999999999', '0-0000-0000': '0000000000'}
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(m.validate(value), expected)
                self.assertTrue(m.is_valid(value))
        for value, expected in (('abc', 'ABC'), ('', ''), ('a b-c–d—e', 'ABCDE'), ('12/3', '12/3'), ('12_3', '12_3'), ('12=3', '12=3'), ('12.3', '12.3'), ('12\\3', '12\\3')):
            self.assertEqual(m.compact(value), expected)
        for value, expected in (('701610395', '07-0161-0395'), ('1-613-584', '01-0613-0584'), ('0304550175', '03-0455-0175'), ('abc', 'AB-C-'), ('', '--'), ('123', '12-3-')):
            self.assertEqual(m.format(value), expected)

    def test_errors(self):
        from stdnum.cr import cpf as m
        from stdnum.exceptions import InvalidComponent, InvalidFormat, InvalidLength
        cases = ((InvalidComponent, ('10-0000-0000', '30-1234-1234')), (InvalidFormat, ('3-0455-017A',)), (InvalidLength, ('', '12345678', '12345678901', '3/0455/0175', '3_0455_0175', '3.0455.0175')))
        for exc, values in cases:
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(exc):
                        m.validate(value)
                    self.assertFalse(m.is_valid(value))
