import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from runtime import api


class ProtocolTests(unittest.TestCase):
    def fixture(self):
        return json.loads((ROOT / 'assets/fixtures/TCFC.json').read_text())

    def test_four_contexts_and_scope(self):
        result = api.verify_assets(assets_only=True)
        self.assertEqual(set(result['circuits']), {'NMCNR', 'SMCNR', 'Cascode', 'TCFC'})
        self.assertEqual(result['context_rows'], 4000)

    def test_archived_score_equivalence(self):
        self.assertEqual(api.replay_scores()['status'], 'pass')

    def test_bad_n1_fails_before_inference(self):
        f = self.fixture()
        c = copy.deepcopy(f['candidates'][0])
        c['n1_report']['groups']['measurement'] = False
        with self.assertRaises(ValueError):
            api.prepare_request('TCFC', [c])

    def test_n1_sizing_receipt_must_match(self):
        c = copy.deepcopy(self.fixture()['candidates'][0])
        c['n1_sizing']['W_M0'] += .1
        with self.assertRaisesRegex(ValueError, 'measured sizing'):
            api.prepare_request('TCFC', [c])

    def test_missing_n1_corner_is_rejected(self):
        c = copy.deepcopy(self.fixture()['candidates'][0])
        c['n1_report']['per_corner'].pop('fs_1p98V_125C')
        with self.assertRaisesRegex(ValueError,'corner axis'):
            api.prepare_request('TCFC',[c])

    def test_context_overlap_is_rejected(self):
        import numpy as np
        m = api.manifest(); e = m['circuits']['TCFC']
        with np.load(ROOT / e['context_path'], allow_pickle=False) as z:
            sizing = dict(zip(e['sizing_names'], z['X'][0, :len(e['sizing_names'])].tolist()))
        c = copy.deepcopy(self.fixture()['candidates'][0]); c['sizing'] = sizing
        with self.assertRaisesRegex(ValueError, 'overlap'):
            api.prepare_request('TCFC', [c])

    def test_response_missing_duplicate_and_scope_rejected(self):
        f = self.fixture(); request = api.prepare_request('TCFC', f['candidates'])
        response = api.fixture_response(f, request)
        reports = {c['candidate_id']: c['n1_report'] for c in f['candidates']}
        for mode in ('missing', 'duplicate', 'scope', 'identity', 'nonfinite'):
            broken = copy.deepcopy(response)
            if mode == 'missing': broken['predictions'].pop()
            if mode == 'duplicate': broken['predictions'].append(broken['predictions'][0])
            if mode == 'scope': broken['conditions'][0][0] = 'rc_high'
            if mode == 'identity': broken['prediction_identity'] = '0' * 64
            if mode == 'nonfinite':
                p = broken['predictions'][0]['per_condition']
                p[next(iter(p))]['m_t'] = float('nan')
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                api.score_response(request, broken, reports)

    def test_changed_report_and_sizing_rejected(self):
        f = self.fixture(); request = api.prepare_request('TCFC', f['candidates'])
        response = api.fixture_response(f, request)
        reports = {c['candidate_id']: copy.deepcopy(c['n1_report']) for c in f['candidates']}
        reports[f['candidates'][0]['candidate_id']]['per_corner']['tt_1p80V_27C']['gain_db'] += 1
        with self.assertRaisesRegex(ValueError, 'N1 report identity'):
            api.score_response(request, response, reports)
        broken = copy.deepcopy(request)
        broken['candidates'][0]['sizing']['W_M0'] += .1
        with self.assertRaises(ValueError):
            api.score_response(broken, response, reports)

    def test_unsupported_circuit_rejected(self):
        with self.assertRaises(ValueError): api.prepare_request('other', [])

    def test_modified_asset_is_rejected(self):
        path = ROOT / 'assets/contracts/TCFC.json'
        old = path.read_bytes()
        try:
            path.write_bytes(old + b' ')
            with self.assertRaisesRegex(ValueError, 'checksum'):
                api.verify_assets(assets_only=True)
        finally:
            path.write_bytes(old)


if __name__ == '__main__':
    unittest.main()
