import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from runtime import api


class ExportN1Tests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('export_n1',ROOT/'scripts/export_n1.py')
        self.export = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.export)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.c = api.read(ROOT/'assets/fixtures/TCFC.json')['candidates'][0]
        api.write(self.work/'sizing.json',self.c['sizing'])
        api.write(self.work/'judge_result.json',self.c['n1_report'])
        self.vars_path = self.work/'vars.spice'
        self.write_vars(self.c['n1_sizing'])

    def write_vars(self,values):
        self.vars_path.write_text(''.join(f'.param {k}={v}\n' for k,v in values.items()))

    def build(self):
        return self.export.export_candidate('TCFC','my-e000',self.work/'sizing.json',
            self.vars_path,self.work/'judge_result.json',generation=3)

    def test_export_preserves_sizing_report_and_tt8(self):
        batch = self.build(); candidate = batch['candidates'][0]
        self.assertEqual(candidate['sizing'],self.c['sizing'])
        self.assertEqual(candidate['n1_report'],self.c['n1_report'])
        request = api.prepare_request(batch['circuit'],batch['candidates'],batch['generation'])
        expected = api.prepare_request('TCFC',[self.c],3)
        self.assertEqual(request['candidates'][0]['tt_metrics'],expected['candidates'][0]['tt_metrics'])

    def test_different_measured_sizing_rejected(self):
        changed = dict(self.c['n1_sizing']); changed['W_M0'] += .1; self.write_vars(changed)
        with self.assertRaisesRegex(ValueError,'measured sizing'): self.build()

    def test_duplicate_parameter_rejected(self):
        self.vars_path.write_text('.param W_M0=1.0\n.param W_M0=2.0\n')
        with self.assertRaisesRegex(ValueError,'duplicate'): self.export.read_sizing(self.vars_path)

    def test_spice_expressions_or_suffixes_require_explicit_numeric_export(self):
        for text in ('.param W_M0={base*2}\n','.param I_Ib=6.8u\n'):
            self.vars_path.write_text(text)
            with self.subTest(text=text),self.assertRaisesRegex(ValueError,'numeric'):
                self.export.read_sizing(self.vars_path)


if __name__=='__main__': unittest.main()
