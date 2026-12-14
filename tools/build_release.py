#!/usr/bin/env python3
"""Build the fixed skill and licensed model archives locally; never upload."""
import argparse
import gzip
import hashlib
import json
import math
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT/'skills/analogflow-standard5-tabpfn'


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(2**20),b''): h.update(block)
    return h.hexdigest()


def write(path,value):
    path.write_text(json.dumps(value,indent=2)+'\n')


def normalize(info):
    info.uid=info.gid=0; info.uname=info.gname=''; info.mtime=0
    return info


def archive(path,folder,entries):
    with path.open('wb') as raw:
        with gzip.GzipFile(filename='',fileobj=raw,mode='wb',compresslevel=1,mtime=0) as compressed:
            with tarfile.open(fileobj=compressed,mode='w') as tar:
                directory = tarfile.TarInfo(folder); directory.type=tarfile.DIRTYPE; directory.mode=0o755
                tar.addfile(normalize(directory))
                for source,name in entries:
                    tar.add(source,arcname=f'{folder}/{name}',recursive=False,filter=normalize)
    digest=sha(path)
    receipt=path.with_name(path.name+'.sha256')
    receipt.write_text(f'{digest}  {path.name}\n')
    return {'filename':path.name,'bytes':path.stat().st_size,'sha256':digest}


def split_model_archive(path,count=None):
    size=path.stat().st_size
    part_size=32*1024*1024 if count is None else math.ceil(size/count)
    count=math.ceil(size/part_size);parts=[]
    with path.open('rb') as source:
        for i in range(1,count+1):
            target=path.with_name(path.name+f'.part{i:03d}');h=hashlib.sha256();remaining=part_size
            existing=target.exists()
            out=None if existing else target.open('wb')
            try:
                while remaining:
                    block=source.read(min(2**20,remaining))
                    if not block:break
                    if out is not None:out.write(block)
                    h.update(block);remaining-=len(block)
            finally:
                if out is not None:out.close()
            if existing and (target.stat().st_size!=part_size-remaining or sha(target)!=h.hexdigest()):
                raise FileExistsError(f'existing transfer part differs: {target}')
            parts.append({'filename':target.name,'bytes':target.stat().st_size,'sha256':h.hexdigest()})
    manifest={'archive_filename':path.name,'archive_bytes':size,'archive_sha256':sha(path),'parts':parts}
    record=path.parent/'MODEL_PARTS.json';content=json.dumps(manifest,indent=2)+'\n'
    if not record.exists() or record.read_text()!=content:record.write_text(content)
    return manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model-path',type=Path,required=True)
    parser.add_argument('--out',type=Path,default=ROOT/'dist')
    args=parser.parse_args(); out=args.out.resolve(); out.mkdir(parents=True,exist_ok=True)
    if out.is_relative_to(SKILL):raise ValueError('release output must stay outside the skill')
    model=args.model_path.expanduser().resolve()
    manifest=json.loads((SKILL/'assets/manifest.json').read_text())
    expected=manifest['checkpoint']
    if not model.is_file() or sha(model)!=expected['sha256']:
        raise ValueError('the unchanged frozen TabPFN 3.5 checkpoint is required')
    files=sorted(p for p in SKILL.rglob('*') if p.is_file() and p.name!='SHA256SUMS'
        and '__pycache__' not in p.parts and p.suffix!='.pyc')
    if any(p.is_symlink() or p.suffix in ('.safetensors','.pt','.pth','.ckpt') for p in files):
        raise ValueError('the installable skill must contain no checkpoint or symbolic-link assets')
    sums=''.join(f'{sha(p)}  {p.relative_to(SKILL)}\n' for p in files)
    (SKILL/'SHA256SUMS').write_text(sums)
    result=[archive(out/'analogflow-standard5-tabpfn-v1.0.0.tar.gz',SKILL.name,
        [(p,str(p.relative_to(SKILL))) for p in files+[SKILL/'SHA256SUMS']])]
    with tempfile.TemporaryDirectory(prefix='rcpredict-model-notices-') as tmp:
        metadata=Path(tmp)
        (metadata/'LICENSE').write_bytes((SKILL/'licenses/TABPFN-3.5-LICENSE.txt').read_bytes())
        (metadata/'NOTICE').write_text(
            'The TABPFN-3.5 Model is licensed by Prior Labs GmbH under the TABPFN-3.5 Non-Commercial License.\n'
            'Copyright © Prior Labs GmbH 2026.\n'
            'THE SERVICES ARE PROVIDED FREE OF CHARGE: COMPANY SHALL NOT BE LIABLE FOR DAMAGES RESULTING FROM SLIGHT NEGLIGENCE. LIABILITY FOR GROSS NEGLIGENCE AND INTENTIONAL MISCONDUCT REMAINS UNAFFECTED.\n\n'
            'Model rights are granted directly by Prior Labs under the accompanying LICENSE.\n'
            'This distribution does not transfer the repository owner\'s separate authorization.\n'
            'The base checkpoint is unchanged. This is not an official Prior Labs release.\n'
            'Upstream license: https://huggingface.co/Prior-Labs/tabpfn_3_5/raw/main/LICENSE\n')
        write(metadata/'MODEL_INFO.json',{'model':'TabPFN-3.5','filename':expected['filename'],
            'bytes':model.stat().st_size,'sha256':expected['sha256'],'checkpoint_modified':False,
            'source':'https://huggingface.co/Prior-Labs/tabpfn_3_5',
            'runtime_package_version':manifest['model']['tabpfn_version'],
            'contexts_and_calibration':'supplied in the separate AnalogFlow skill archive'})
        (metadata/'README.md').write_text(
            '# Fixed local TabPFN weight\n\n'
            'Read LICENSE and NOTICE. Run `sha256sum -c SHA256SUMS` after extraction.\n'
            'Set ANALOGFLOW_TABPFN_MODEL_PATH to the absolute checkpoint path.\n'
            'Circuit contexts and calibration are in the separate installable skill.\n'
            'No model download or upgrade is performed by inference.\n')
        entries=[(p,p.name) for p in sorted(metadata.iterdir())]
        checks=''.join(f'{sha(p)}  {name}\n' for p,name in entries)
        checks+=f'{expected["sha256"]}  {expected["filename"]}\n'
        (metadata/'SHA256SUMS').write_text(checks)
        entries += [(metadata/'SHA256SUMS','SHA256SUMS'),(model,expected['filename'])]
        result.append(archive(out/'tabpfn-v3.5-20260909-local-weights.tar.gz',
            'tabpfn-v3.5-20260909',entries))
    transfer=split_model_archive(out/'tabpfn-v3.5-20260909-local-weights.tar.gz')
    write(out/'BUILD_REPORT.json',{'tag':'v1.0.0-standard5','artifacts':result,
        'weight_transfer':transfer,'checkpoint_sha256':expected['sha256'],'checkpoint_bytes':model.stat().st_size})
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
