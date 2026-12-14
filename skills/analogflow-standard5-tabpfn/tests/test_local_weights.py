import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from runtime import api, inference

ENV = 'ANALOGFLOW_TABPFN_MODEL_PATH'


class LocalWeightsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)/'my-checkpoint.safetensors'
        self.path.write_bytes(b'external checkpoint fixture')
        self.manifest = {'checkpoint':{'source':'external_local','env_var':ENV,
            'sha256':hashlib.sha256(self.path.read_bytes()).hexdigest(),
            'filename':'tabpfn-v3.5-20260909.safetensors'}}

    def test_explicit_external_path_has_priority(self):
        with patch.dict(os.environ,{ENV:'/missing/checkpoint'}):
            self.assertEqual(inference.resolve_checkpoint(self.manifest,self.path),self.path.resolve())

    def test_env_path_is_supported(self):
        with patch.dict(os.environ,{ENV:str(self.path)}):
            self.assertEqual(inference.resolve_checkpoint(self.manifest),self.path.resolve())

    def test_missing_configuration_fails(self):
        with patch.dict(os.environ,{},clear=True), self.assertRaisesRegex(ValueError,ENV):
            inference.resolve_checkpoint(self.manifest)

    def test_missing_file_and_directory_fail(self):
        for path in (self.path.parent/'absent.safetensors',self.path.parent):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError,'regular file'):
                inference.resolve_checkpoint(self.manifest,path)

    def test_other_weights_fail_without_loading_model(self):
        self.path.write_bytes(b'different checkpoint')
        with self.assertRaisesRegex(ValueError,'SHA256 mismatch'):
            inference.resolve_checkpoint(self.manifest,self.path)

    def test_cpu_verification_needs_no_checkpoint(self):
        with patch.dict(os.environ,{},clear=True):
            result = api.verify_assets(assets_only=True)
        self.assertEqual(result['checkpoint']['status'],'not_checked')
        self.assertEqual(result['context_rows'],4000)

    def test_delivery_has_no_model_file(self):
        files=[p for p in ROOT.rglob('*') if p.is_file() and p.suffix in ('.safetensors','.ckpt','.pt','.pth')]
        self.assertEqual(files,[])


if __name__=='__main__': unittest.main()
