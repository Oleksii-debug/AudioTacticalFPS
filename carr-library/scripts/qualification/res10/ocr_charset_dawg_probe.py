"""Diagnostic: restore exact source DAWG vocabulary against a changed LSTM alphabet.

Never changes the supplied models, installs weights, or registers a product pack.
The diagnostic output must independently pass OCR quality gates before use.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

KINDS = ('punc', 'word', 'number')
CORE = ('lstm', 'lstm-unicharset', 'lstm-recoder')


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def run(args, log, timeout=180):
    p = subprocess.run([str(x) for x in args], capture_output=True, timeout=timeout,
                       env={**os.environ, 'OMP_THREAD_LIMIT':'1'})
    log.write_bytes(p.stdout + p.stderr)
    if p.returncode:
        raise RuntimeError(f'{args[0]} exit {p.returncode}; see {log}')


def unpack(model, dest):
    dest.mkdir()
    run(['combine_tessdata','-u',model,dest/'model.'], dest/'unpack.log')
    return {p.name.removeprefix('model.'):p for p in dest.glob('model.*')}


def vocabulary(path):
    # Spaces are significant in punctuation and number DAWGs; never strip them.
    raw=path.read_text(encoding='utf-8').splitlines()
    if not raw or len(raw)!=len(set(raw)):
        raise ValueError(f'empty or duplicate vocabulary: {path.name}')
    return set(raw)


def restore(base, candidate, out, *, base_sha, candidate_sha):
    base, candidate, out = base.resolve(), candidate.resolve(), out.resolve()
    if sha(base)!=base_sha or sha(candidate)!=candidate_sha:
        raise ValueError('input model digest mismatch')
    out.mkdir(parents=True,exist_ok=False)
    b=unpack(base,out/'baseline-components'); c=unpack(candidate,out/'candidate-components')
    if not set(CORE)<=b.keys() or not set(CORE)<=c.keys():
        raise ValueError('missing LSTM components')
    keys={f'lstm-{kind}-dawg' for kind in KINDS}
    if not keys<=b.keys() or keys & c.keys():
        raise ValueError('requires all source DAWGs and a dictionary-free candidate')
    built=out/'rebuilt';built.mkdir(); receipts={}
    for kind in KINDS:
        name=f'lstm-{kind}-dawg'
        words=built/f'{kind}.txt'; verify=built/f'{kind}-verify.txt'
        component=built/f'model.{name}'
        run(['dawg2wordlist',b['lstm-unicharset'],b[name],words],built/f'{kind}-extract.log')
        expected=vocabulary(words)
        run(['wordlist2dawg',words,component,c['lstm-unicharset']],built/f'{kind}-build.log')
        run(['dawg2wordlist',c['lstm-unicharset'],component,verify],built/f'{kind}-verify.log')
        if expected!=vocabulary(verify):
            raise ValueError(f'vocabulary changed: {kind}')
        receipts[kind]={'entries':len(expected),'source_sha256':sha(b[name]),
                        'rebuilt_sha256':sha(component),'exact_vocabulary':True}
    model_dir=out/'model';model_dir.mkdir(); final=model_dir/candidate.name
    shutil.copyfile(candidate,final)
    run(['combine_tessdata','-o',final,*[built/f'model.lstm-{k}-dawg' for k in KINDS]],out/'combine.log')
    new=unpack(final,out/'verified-components')
    if set(new)!=set(c)|keys or any(sha(p)!=sha(new[n]) for n,p in c.items()):
        raise ValueError('non-dictionary candidate component changed')
    for kind, receipt in receipts.items():
        if sha(new[f'lstm-{kind}-dawg'])!=receipt['rebuilt_sha256']:
            raise ValueError('embedded dictionary digest mismatch')
    if sha(base)!=base_sha or sha(candidate)!=candidate_sha:
        raise ValueError('input model changed')
    report={'execution':'PASS','baseline_sha256':base_sha,'parent_candidate_sha256':candidate_sha,
            'derived_candidate_sha256':sha(final),'candidate_components':{n:sha(p) for n,p in c.items()},
            'dictionaries':receipts,'quality':'NOT_RUN'}
    (out/'dawg-report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return final,report


def main():
    p=argparse.ArgumentParser();p.add_argument('--base',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--base-sha',required=True);p.add_argument('--candidate-sha',required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();_,report=restore(a.base,a.candidate,a.out,base_sha=a.base_sha,candidate_sha=a.candidate_sha)
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':main()
