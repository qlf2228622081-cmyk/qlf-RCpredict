#!/usr/bin/env python3
"""Replay archived batches; GPU comparison does not invoke simulators or DE."""
import argparse
import json
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from runtime import api


def gpu_case(circuit, out, model_path=None):
    f = api.read(ROOT/f'assets/fixtures/{circuit}.json')
    request = api.prepare_request(circuit,f['candidates'])
    request_path = out/f'{circuit}.request.json'
    response_path = out/f'{circuit}.response.json'
    api.write(request_path,request)
    response = api.predict(request_path,response_path,model_path)
    tolerance = f['tolerances']
    maxima = {metric:0.0 for metric in api.inference.RISK_METRICS}
    actual = {p['candidate_id']:p for p in response['predictions']}
    for expected in f['predictions']:
        p = actual[expected['candidate_id']]
        api.compare(p['per_condition'],expected['per_condition'],
            tolerance['prediction_atol'],tolerance['prediction_rtol'])
        for condition,values in expected['per_condition'].items():
            for metric,value in values.items():
                maxima[metric] = max(maxima[metric],abs(p['per_condition'][condition][metric]-value))
    scores = api.score_response(request,response,{c['candidate_id']:c['n1_report'] for c in f['candidates']})
    api.write(out/f'{circuit}.scores.json',scores)
    for row in scores['scores']:
        golden = f['expected_scores'][row['candidate_id']]
        # CPU replay verifies archived arithmetic at 1e-10. GPU float values
        # use the predeclared prediction tolerance; categorical checks stay exact.
        api.compare({k:row[k] for k in golden},golden,
                    tolerance['prediction_atol'],tolerance['prediction_rtol'])
    order = [r['candidate_id'] for r in sorted(scores['scores'],key=lambda r:r['fitness'])]
    expected_order = sorted(f['expected_scores'],key=lambda cid:f['expected_scores'][cid]['fitness'])
    if order != expected_order: raise ValueError(f'{circuit}: GPU changed archived candidate ranking')
    return {'status':'pass','circuit':circuit,'candidates':len(actual),
            'max_abs_prediction_difference':maxima,'rank_order':order,
            'tolerances':tolerance,'runtime':response['runtime']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gpu',action='store_true')
    parser.add_argument('--model-path',type=Path,help='local frozen 3.5 checkpoint; otherwise use ANALOGFLOW_TABPFN_MODEL_PATH')
    parser.add_argument('--circuit',choices=list(api.FLOWS),action='append')
    parser.add_argument('--out',type=Path,required=True,help='external output directory')
    args = parser.parse_args()
    out = args.out.resolve()
    if out.is_relative_to(ROOT): raise ValueError('acceptance outputs must stay outside the sealed skill')
    out.mkdir(parents=True,exist_ok=True)
    result = {'status':'running','python':sys.version,'platform':platform.platform(),
              'skill_root':str(ROOT),'verification':api.verify_assets(args.model_path,assets_only=not args.gpu),
              'score_replay':api.replay_scores(),'new_physical_simulations':0}
    api.write(out/'acceptance.json',result)
    try:
        if args.gpu:
            result['gpu_cases'] = []
            for circuit in (args.circuit or list(api.FLOWS)):
                print(f'GPU replay: {circuit}',flush=True)
                result['gpu_cases'].append(gpu_case(circuit,out,args.model_path))
                api.write(out/'acceptance.json',result)
        result['status'] = 'pass'
    except Exception as exc:
        result.update(status='fail',error=f'{type(exc).__name__}: {exc}')
        raise
    finally: api.write(out/'acceptance.json',result)
    print(json.dumps({'status':result['status'],'report':str(out/'acceptance.json')}))


if __name__ == '__main__': main()
