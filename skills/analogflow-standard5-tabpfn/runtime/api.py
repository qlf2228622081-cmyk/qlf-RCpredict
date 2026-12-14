"""Portable, identity-checked adapter between AnalogFlow N1, TabPFN and DE."""
from __future__ import annotations

import copy
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from . import inference, p1_filter, scoring

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'assets/manifest.json'
ALIASES = {'amp_nmcnr':'NMCNR', 'amp_smcnr':'SMCNR', 'amp_cascode_miller':'Cascode', 'amp_tcfc':'TCFC'}
FLOWS = {v:k for k,v in ALIASES.items()}


def read(path):
    return encode_nonfinite(json.loads(Path(path).read_text()))


def encode_nonfinite(value):
    """Lossless JSON representation for historical N1 nonfinite diagnostics."""
    if isinstance(value,float) and not math.isfinite(value):
        return {'__nonfinite_float__':'nan' if math.isnan(value) else ('+inf' if value>0 else '-inf')}
    if isinstance(value,dict): return {k:encode_nonfinite(v) for k,v in value.items()}
    if isinstance(value,list): return [encode_nonfinite(v) for v in value]
    return value


def restore_nonfinite(value):
    if isinstance(value,dict):
        if set(value)=={'__nonfinite_float__'}:
            label = value['__nonfinite_float__']
            if label not in ('nan','+inf','-inf'): raise ValueError('invalid nonfinite diagnostic encoding')
            return float(label)
        return {k:restore_nonfinite(v) for k,v in value.items()}
    if isinstance(value,list): return [restore_nonfinite(v) for v in value]
    return value


def json_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def write(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n'); tmp.replace(path)


def canonical(circuit):
    circuit = ALIASES.get(circuit, circuit)
    if circuit not in FLOWS: raise ValueError(f'unsupported circuit: {circuit}')
    return circuit


def inside(relative):
    path = (ROOT / relative).resolve()
    if not path.is_relative_to(ROOT.resolve()): raise ValueError('asset path escapes skill directory')
    return path


def verify_assets(model_path=None, *, assets_only=False):
    sums = ROOT / 'SHA256SUMS'
    if not sums.exists(): raise ValueError('checksum inventory is absent; delivery is not sealed')
    checked = 0
    for line in sums.read_text().splitlines():
        digest, rel = line.split('  ', 1)
        path = inside(rel)
        if not path.is_file() or inference.sha256(path) != digest:
            raise ValueError(f'checksum mismatch: {rel}')
        checked += 1
    m = read(MANIFEST)
    inference._load_manifest(MANIFEST, inference.sha256(MANIFEST))
    if set(m['circuits']) != set(FLOWS): raise ValueError('four-circuit delivery is incomplete')
    # Contexts belong to the delivery; the user-owned weight stays outside it.
    for entry in m['circuits'].values():
        path = inside(entry['context_path'])
        if inference.sha256(path) != entry['context_sha256']:
            raise ValueError('context differs from manifest')
        with np.load(path, allow_pickle=False) as z:
            inference.validate_context_arrays(entry, {k:z[k] for k in ('X','Y','train_map')})
    checkpoint = {'status':'not_checked','source':'external_local'}
    if not assets_only:
        inference.resolve_checkpoint(m,model_path)
        checkpoint.update(status='pass',sha256=m['checkpoint']['sha256'])
    return {'status':'pass', 'files_checked':checked, 'circuits':list(m['circuits']),
            'context_rows':sum(v['rows'] for v in m['circuits'].values()),
            'condition_scope':m['condition_scope'], 'manifest_sha256':inference.sha256(MANIFEST),
            'checkpoint':checkpoint}


def manifest():
    # Full inventory verification is an explicit extraction/startup task.
    return read(MANIFEST)


def trusted_n1(report, contract):
    if not isinstance(report, dict) or report.get('exam_ok') is not True or \
            report.get('groups', {}).get('measurement') is not True or \
            report.get('tampered') or report.get('error'):
        raise ValueError('N1 report must pass exam and measurement validity')
    # Restore diagnostic infinities before good-enough scoring: an infinite
    # settling time must remain a failure, never disappear as a missing dict.
    result = restore_nonfinite(copy.deepcopy(report))
    scoring.mark_measurement_failures(result)
    tt = scoring.extract_tabpfn_tt_metrics(result, contract)
    if not tt: raise ValueError('invalid or missing same-candidate N1 TT8 input')
    if tt['pm_min_deg'] <= 0: raise ValueError('N1 TT phase margin must be positive')
    return result, tt


def project_p1(circuit, sizing, search_box, steps):
    circuit = canonical(circuit)
    domain = read(ROOT/'assets/p1_domains.json')['circuits'][circuit]
    return p1_filter.filter_candidate(sizing, domain, search_box, steps)


def prepare_request(circuit, candidates, generation=0):
    circuit = canonical(circuit); m = manifest(); entry = m['circuits'][circuit]
    if not isinstance(generation, int) or isinstance(generation, bool) or generation < 0:
        raise ValueError('generation must be a nonnegative integer')
    if not isinstance(candidates, list) or not candidates: raise ValueError('nonempty candidates required')
    contract = read(ROOT/f'assets/contracts/{circuit}.json')
    domain = read(ROOT/'assets/p1_domains.json')['circuits'][circuit]
    prepared, ids = [], set()
    for item in candidates:
        cid = item.get('candidate_id')
        if not isinstance(cid, str) or not cid or cid in ids: raise ValueError('candidate IDs must be unique nonempty strings')
        ids.add(cid); sizing = item.get('sizing')
        if not isinstance(sizing,dict) or set(sizing) != set(entry['sizing_names']):
            raise ValueError('complete sizing differs from frozen sizing axis')
        if any(isinstance(v,bool) or not isinstance(v,(float,int)) or not math.isfinite(v) for v in sizing.values()):
            raise ValueError('sizing must contain finite numbers')
        if inference.geometry_key(sizing) in set(entry['geometry']): raise ValueError('candidate geometry overlaps context')
        if p1_filter.width_violations(sizing, domain): raise ValueError('P1 width violation; project before running N1')
        measured = item.get('n1_sizing')
        if not isinstance(measured,dict) or set(measured)!=set(sizing) or any(
                isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in measured.values()
                ) or measured != sizing:
            raise ValueError('N1 measured sizing differs from candidate; export actual N1 vars')
        if set(item.get('n1_report',{}).get('per_corner',{})) != set(entry['n1_pvt']):
            raise ValueError('N1 corner axis differs from frozen nonstability scoring axis')
        _, tt = trusted_n1(item.get('n1_report'), contract)
        inference.query_features(sizing, tt, entry['sizing_names'], inference.CONDITIONS)
        prepared.append({'candidate_id':cid, 'sizing':sizing, 'sizing_key':json_hash(sizing),
                         'tt_metrics':tt, 'n1_report_sha256':json_hash(item['n1_report'])})
    body = {'schema':'ah_tabpfn_feedback_generation.v1','generation':generation,'circuit':circuit,
            'conditions':[list(x) for x in inference.CONDITIONS], 'input_metrics':list(inference.INPUT_METRICS),
            'metrics':list(inference.RISK_METRICS), 'candidates':prepared,
            'expected_context_manifest_sha256':inference.sha256(MANIFEST)}
    return {**body,'request_id':json_hash(body)}


def validate_request(request):
    m = manifest(); circuit = canonical(request.get('circuit'))
    if request.get('schema') != 'ah_tabpfn_feedback_generation.v1' or request.get('circuit') != circuit:
        raise ValueError('unsupported request schema/circuit identity')
    if request.get('request_id') != json_hash({k:v for k,v in request.items() if k!='request_id'}):
        raise ValueError('request identity mismatch')
    generation = request.get('generation')
    if isinstance(generation,bool) or not isinstance(generation,int) or generation < 0:
        raise ValueError('request generation must be a nonnegative integer')
    if request.get('expected_context_manifest_sha256') != inference.sha256(MANIFEST):
        raise ValueError('request manifest identity mismatch')
    if request.get('conditions') != [list(x) for x in inference.CONDITIONS] or \
            request.get('input_metrics') != list(inference.INPUT_METRICS) or request.get('metrics') != list(inference.RISK_METRICS):
        raise ValueError('request RC/PVT/metric scope mismatch')
    candidates = request.get('candidates')
    if not isinstance(candidates,list) or not candidates: raise ValueError('request candidates are absent')
    ids = [c.get('candidate_id') for c in candidates]
    if any(not isinstance(cid,str) or not cid for cid in ids) or len(ids)!=len(set(ids)):
        raise ValueError('request candidate IDs are missing or duplicate')
    for c in candidates:
        entry = m['circuits'][circuit]
        sizing = c.get('sizing')
        if not isinstance(sizing,dict) or set(sizing)!=set(entry['sizing_names']) or any(
            isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in sizing.values()):
            raise ValueError('request requires complete finite sizing')
        if c.get('sizing_key') != json_hash(c['sizing']): raise ValueError('candidate sizing identity mismatch')
        if inference.geometry_key(sizing) in set(entry['geometry']): raise ValueError('candidate geometry overlaps context')
        if p1_filter.width_violations(sizing,read(ROOT/'assets/p1_domains.json')['circuits'][circuit]):
            raise ValueError('P1 width violation')
        inference.query_features(sizing,c.get('tt_metrics',{}),entry['sizing_names'],inference.CONDITIONS)
        if any(isinstance(v,bool) or not isinstance(v,(int,float)) for v in c['tt_metrics'].values()) or c['tt_metrics']['pm_min_deg'] <= 0:
            raise ValueError('request TT8 must be numeric with positive phase margin')
        digest = c.get('n1_report_sha256')
        if not isinstance(digest,str) or len(digest)!=64 or any(ch not in '0123456789abcdef' for ch in digest):
            raise ValueError('request must bind a validated N1 report')
    return m, circuit


def predict(request_path, response_path, model_path=None):
    request = read(request_path); validate_request(request)
    return inference.run(Path(request_path), Path(response_path), MANIFEST, inference.sha256(MANIFEST), model_path)


def fixture_response(fixture, request):
    """Archived numerical values with fresh delivery identities; for CPU replay only."""
    m, circuit = validate_request(request)
    return {'status':'complete','generation':request['generation'],'circuit':circuit,
            'request_id':request['request_id'], 'context_manifest_sha256':inference.sha256(MANIFEST),
            'prediction_identity':inference._prediction_identity(m,circuit,m['circuits'][circuit]),
            'conditions':request['conditions'],'input_metrics':request['input_metrics'],'metrics':request['metrics'],
            'predictions':fixture['predictions'], 'runtime':{'mode':'archived_replay_no_new_inference'}}


def score_response(request, response, n1_reports):
    m,circuit = validate_request(request)
    if response.get('status')!='complete' or response.get('request_id')!=request['request_id'] or \
            response.get('generation')!=request['generation'] or response.get('circuit')!=circuit:
        raise ValueError('response request/generation/circuit identity mismatch')
    if response.get('context_manifest_sha256')!=inference.sha256(MANIFEST) or \
            response.get('prediction_identity')!=inference._prediction_identity(m,circuit,m['circuits'][circuit]):
        raise ValueError('response model/context identity mismatch')
    if any(response.get(k)!=request[k] for k in ['conditions','input_metrics','metrics']):
        raise ValueError('response RC/PVT/metric scope mismatch')
    predictions = response.get('predictions')
    if not isinstance(predictions,list): raise ValueError('response predictions missing')
    ids = [x.get('candidate_id') for x in predictions]
    expected = {c['candidate_id'] for c in request['candidates']}
    if len(ids)!=len(set(ids)) or set(ids)!=expected: raise ValueError('response candidate set mismatch')
    if set(n1_reports)!=expected: raise ValueError('N1 report candidate set mismatch')
    by_id = {p['candidate_id']:p for p in predictions}
    guards = read(ROOT/'assets/guards.json')['circuits'][circuit]
    contract = read(ROOT/f'assets/contracts/{circuit}.json')
    scores = []
    for c in request['candidates']:
        cid = c['candidate_id']; p = by_id[cid]; report = n1_reports[cid]
        if p.get('sizing_key')!=c['sizing_key']: raise ValueError('response sizing identity mismatch')
        if json_hash(report)!=c['n1_report_sha256']: raise ValueError('N1 report identity mismatch')
        n1,tt = trusted_n1(report,contract)
        if tt != c['tt_metrics']: raise ValueError('N1 TT8 differs from request')
        e = m['circuits'][circuit]
        if inference.geometry_key(c['sizing']) in set(e['geometry']): raise ValueError('candidate geometry overlaps context')
        domain = read(ROOT/'assets/p1_domains.json')['circuits'][circuit]
        if p1_filter.width_violations(c['sizing'],domain): raise ValueError('P1 width violation')
        per = p.get('per_condition', {})
        if set(per)!={f'{rc}|{pvt}' for rc,pvt in inference.CONDITIONS}: raise ValueError('prediction condition set mismatch')
        proxy = {}
        for rc,pvt in inference.CONDITIONS:
            vals = per[f'{rc}|{pvt}']
            if set(vals)!=set(inference.RISK_METRICS) or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in vals.values()):
                raise ValueError('prediction must contain four finite stability values')
            proxy[pvt] = vals
        scored = scoring.strategy_b_score(n1['per_corner'],proxy,contract,guards,'tabpfn',expected_proxy_corners=list(inference.PVT))
        scores.append({'candidate_id':cid,'sizing_key':c['sizing_key'],**scored})
    return {'status':'complete','request_id':request['request_id'],'circuit':circuit,
            'prediction_identity':response['prediction_identity'],'scores':scores,
            'selection_rule':'minimize fitness lexicographically; apply existing DE parent/trial tie policy',
            'physical_signoff':False}


def compare(actual, expected, atol=1e-10, rtol=1e-10, path=''):
    if isinstance(expected,dict):
        if not isinstance(actual,dict) or set(actual)!=set(expected): raise ValueError(f'replay keys differ at {path}')
        for k,v in expected.items(): compare(actual[k],v,atol,rtol,path+'/'+k)
    elif isinstance(expected,list):
        if not isinstance(actual,list) or len(actual)!=len(expected): raise ValueError(f'replay length differs at {path}')
        for i,v in enumerate(expected): compare(actual[i],v,atol,rtol,path+f'/{i}')
    elif isinstance(expected,(int,float)) and not isinstance(expected,bool):
        if not isinstance(actual,(int,float)) or not math.isclose(actual,expected,abs_tol=atol,rel_tol=rtol):
            raise ValueError(f'replay number differs at {path}: {actual} vs {expected}')
    elif actual!=expected: raise ValueError(f'replay value differs at {path}')


def replay_scores():
    result = {}
    for circuit in FLOWS:
        f = read(ROOT/f'assets/fixtures/{circuit}.json')
        req = prepare_request(circuit,f['candidates'])
        res = fixture_response(f,req)
        reports = {c['candidate_id']:c['n1_report'] for c in f['candidates']}
        actual = score_response(req,res,reports)
        for row in actual['scores']:
            golden = f['expected_scores'][row['candidate_id']]
            compare({k:row[k] for k in golden},golden)
        result[circuit] = len(actual['scores'])
    return {'status':'pass','mode':'archived_score_replay_no_new_inference','candidates':result}
