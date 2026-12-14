#!/usr/bin/env python3
"""Export one real N1 job with a checked sizing receipt; no simulation is run."""
import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from runtime import api

PARAM = re.compile(r'\.param\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*'
    r'([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*',re.I)


def read_sizing(path):
    path = Path(path)
    if path.suffix.lower()=='.json':
        def unique(pairs):
            result = {}
            for key,value in pairs:
                if key in result: raise ValueError(f'duplicate sizing parameter: {key}')
                result[key] = value
            return result
        values = json.loads(path.read_text(),object_pairs_hook=unique)
    else:
        values = {}
        for index,line in enumerate(path.read_text().splitlines(),1):
            line = line.strip()
            if not line or line.startswith(('*','#')): continue
            match = PARAM.fullmatch(line)
            if not match: raise ValueError(f'{path.name}:{index}: numeric .param export required; expressions and suffixes are not converted')
            key,value = match.groups()
            if key in values: raise ValueError(f'duplicate sizing parameter: {key}')
            values[key] = float(value)
    if not isinstance(values,dict) or not values or any(
        isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in values.values()):
        raise ValueError('sizing must be a complete dictionary of finite numeric values')
    return values


def export_candidate(circuit,candidate_id,sizing_path,n1_vars_path,n1_report_path,generation=0):
    circuit = api.canonical(circuit)
    candidate = {'candidate_id':candidate_id,'sizing':read_sizing(sizing_path),
        'n1_sizing':read_sizing(n1_vars_path),'n1_report':api.read(n1_report_path),
        'n1_vars_sha256':hashlib.sha256(Path(n1_vars_path).read_bytes()).hexdigest()}
    # Validate full sizing, measurement/corner quality, correspondence and TT8
    # before emitting a batch. No model file or GPU is needed here.
    api.prepare_request(circuit,[candidate],generation)
    return {'circuit':circuit,'generation':generation,'candidates':[candidate]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--circuit',required=True)
    parser.add_argument('--candidate-id',required=True)
    parser.add_argument('--generation',type=int,default=0)
    parser.add_argument('--sizing',type=Path,required=True,help='requested complete sizing JSON or numeric vars.spice')
    parser.add_argument('--n1-vars',type=Path,required=True,help='actual vars.spice from the completed N1 job')
    parser.add_argument('--n1-report',type=Path,required=True,help='judge_result.json from that same N1 job')
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    batch = export_candidate(args.circuit,args.candidate_id,args.sizing,args.n1_vars,args.n1_report,args.generation)
    api.write(args.output,batch)
    print(json.dumps({'status':'complete','circuit':batch['circuit'],'candidate_id':args.candidate_id,'output':str(args.output)}))


if __name__=='__main__':
    try: main()
    except (ValueError,KeyError,TypeError,OSError) as exc:
        print(f'export_n1: {exc}',file=sys.stderr)
        raise SystemExit(2)
