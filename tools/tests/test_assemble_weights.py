import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


class AssemblyTests(unittest.TestCase):
    def setUp(self):
        spec=importlib.util.spec_from_file_location('assemble_weights',ROOT/'assemble_weights.py')
        self.module=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.module)
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.work=Path(self.temp.name); self.filename='weights.tar.gz'
        self.content=b'first part'+b'second part';parts=[]
        for i,data in enumerate((b'first part',b'second part'),1):
            name=self.filename+f'.part{i:03d}';(self.work/name).write_bytes(data)
            parts.append({'filename':name,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
        (self.work/'MODEL_PARTS.json').write_text(json.dumps({'archive_filename':self.filename,
            'archive_bytes':len(self.content),'archive_sha256':hashlib.sha256(self.content).hexdigest(),'parts':parts}))

    def test_reassembles_and_checks_complete_archive(self):
        output=self.module.assemble(self.work)
        self.assertEqual(output.read_bytes(),self.content)

    def test_bad_part_never_creates_output(self):
        (self.work/(self.filename+'.part001')).write_bytes(b'corrupt')
        with self.assertRaisesRegex(ValueError,'part'):
            self.module.assemble(self.work)
        self.assertFalse((self.work/self.filename).exists())

    def test_missing_part_never_creates_output(self):
        (self.work/(self.filename+'.part002')).unlink()
        with self.assertRaises(OSError):self.module.assemble(self.work)
        self.assertFalse((self.work/self.filename).exists())

    def test_existing_unrelated_output_is_preserved(self):
        output=self.work/self.filename;output.write_bytes(b'keep this file')
        with self.assertRaises(FileExistsError):self.module.assemble(self.work)
        self.assertEqual(output.read_bytes(),b'keep this file')


if __name__=='__main__':unittest.main()
