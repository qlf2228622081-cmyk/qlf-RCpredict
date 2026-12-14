#!/usr/bin/env python3
"""Receiving-environment CLI; never launches AnalogFlow or EDA itself."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from runtime import api


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    verify = sub.add_parser('verify', help='check delivery inventory and user-owned frozen checkpoint')
    weights = verify.add_mutually_exclusive_group()
    weights.add_argument('--model-path',type=Path,help='local frozen 3.5 weight; overrides ANALOGFLOW_TABPFN_MODEL_PATH')
    weights.add_argument('--assets-only',action='store_true',help='CPU package check without a weight')
    sub.add_parser('replay-scores', help='CPU replay of archived predictions and scores')
    fixture = sub.add_parser('fixture', help='export an archived candidate batch for acceptance')
    fixture.add_argument('--circuit', required=True)
    fixture.add_argument('--output', type=Path, required=True)
    prepare = sub.add_parser('prepare', help='validate same-candidate N1 and prepare model input')
    prepare.add_argument('--input', type=Path, required=True)
    prepare.add_argument('--output', type=Path, required=True)
    predict = sub.add_parser('predict', help='run frozen TabPFN on CUDA')
    predict.add_argument('--request', type=Path, required=True)
    predict.add_argument('--response', type=Path, required=True)
    predict.add_argument('--model-path',type=Path,help='local frozen 3.5 weight; otherwise use ANALOGFLOW_TABPFN_MODEL_PATH')
    score = sub.add_parser('score', help='compute the frozen Strategy B tuple')
    score.add_argument('--request', type=Path, required=True)
    score.add_argument('--response', type=Path, required=True)
    score.add_argument('--input', type=Path, required=True)
    score.add_argument('--output', type=Path, required=True)
    p1 = sub.add_parser('p1', help='project before N1 using the receiving DE box and grid')
    p1.add_argument('--input', type=Path, required=True)
    p1.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'verify': result = api.verify_assets(args.model_path,assets_only=args.assets_only)
    elif args.command == 'replay-scores': result = api.replay_scores()
    elif args.command == 'fixture':
        circuit = api.canonical(args.circuit)
        f = api.read(ROOT/f'assets/fixtures/{circuit}.json')
        result = {'circuit':circuit, 'generation':0, 'candidates':f['candidates']}
        api.write(args.output,result)
    elif args.command == 'prepare':
        data = api.read(args.input)
        result = api.prepare_request(data['circuit'],data['candidates'],data.get('generation',0))
        api.write(args.output,result)
    elif args.command == 'predict': result = api.predict(args.request,args.response,args.model_path)
    elif args.command == 'score':
        data = api.read(args.input)
        if api.canonical(data['circuit']) != api.read(args.request)['circuit']:
            raise ValueError('N1 export circuit differs from request')
        result = api.score_response(api.read(args.request),api.read(args.response),
            {c['candidate_id']:c['n1_report'] for c in data['candidates']})
        api.write(args.output,result)
    elif args.command == 'p1':
        data = api.read(args.input)
        result = api.project_p1(data['circuit'],data['sizing'],data['search_box'],data['steps'])
        api.write(args.output,result)
    # No large N1 report, predictions or tensors in the terminal by default.
    print(json.dumps({'command':args.command,'status':result.get('status','complete'),
        **({k:result[k] for k in ['files_checked','context_rows','circuits','checkpoint'] if k in result})}))


if __name__ == '__main__':
    try: main()
    except (ValueError,KeyError,TypeError,RuntimeError,OSError) as exc:
        print(f'standard5: {exc}',file=sys.stderr)
        raise SystemExit(2)
