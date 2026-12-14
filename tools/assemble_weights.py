#!/usr/bin/env python3
"""Verify and reassemble manually downloaded fixed weight-archive parts."""
import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path


def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(2**20),b''):h.update(block)
    return h.hexdigest()


def assemble(parts_dir,output=None):
    parts_dir=Path(parts_dir).expanduser().resolve()
    manifest=json.loads((parts_dir/'MODEL_PARTS.json').read_text())
    name=manifest['archive_filename']
    if Path(name).name!=name:raise ValueError('invalid archive filename')
    target=Path(output).expanduser().resolve() if output else parts_dir/name
    if target.exists():
        if target.is_file() and target.stat().st_size==manifest['archive_bytes'] and digest(target)==manifest['archive_sha256']:
            return target
        raise FileExistsError(f'output exists and differs; choose another --output: {target}')
    parts=manifest['parts']
    if not isinstance(parts,list) or not parts:raise ValueError('part list is empty')
    target.parent.mkdir(parents=True,exist_ok=True)
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent,prefix=target.name+'.',suffix='.assembling',delete=False) as out:
            temporary=Path(out.name);full=hashlib.sha256();total=0
            for i,part in enumerate(parts,1):
                if part['filename']!=name+f'.part{i:03d}':raise ValueError('part names or order differ from manifest')
                path=(parts_dir/part['filename']).resolve()
                if not path.is_relative_to(parts_dir):raise ValueError('part path escapes download directory')
                h=hashlib.sha256();count=0
                with path.open('rb') as stream:
                    for block in iter(lambda:stream.read(2**20),b''):
                        h.update(block);full.update(block);out.write(block);count+=len(block);total+=len(block)
                if count!=part['bytes'] or h.hexdigest()!=part['sha256']:
                    raise ValueError(f'part checksum/size mismatch: {part["filename"]}')
            if total!=manifest['archive_bytes'] or full.hexdigest()!=manifest['archive_sha256']:
                raise ValueError('assembled archive checksum/size mismatch')
        os.replace(temporary,target);temporary=None
        return target
    finally:
        if temporary is not None:temporary.unlink(missing_ok=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--parts-dir',type=Path,required=True)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args();output=assemble(args.parts_dir,args.output)
    print(json.dumps({'status':'pass','archive':str(output),'bytes':output.stat().st_size}))


if __name__=='__main__':
    try:main()
    except (ValueError,KeyError,TypeError,OSError) as exc:
        raise SystemExit(f'assemble_weights: {exc}')
