import copy
import json
import os
from pathlib import Path
import zipfile

import pytest
from verify_comparison import audit, bind_cases, compare, madlad_manifest, PINS

DATA = Path(os.environ.get('RES09_MADLAD_ZIP', str(Path(__file__).parent.parent / 'res09-madlad.zip')))
PRIOR = Path(os.environ.get('RES09_PRIOR_JSON', str(Path(__file__).parent / 'prior-comparison.json')))


def test_pinned_archive():
    report = audit(DATA, PINS['madlad'])
    assert report['commit'] == '89deab62a165b32577c090c1355be776f7f8b6ce'
    assert [r['posts'] for r in report['directions'].values()] == [80, 80]
    assert [r['literal_count'] for r in report['directions'].values()] == [222, 222]


@pytest.mark.parametrize('name', ['argos', 'hplt'])
def test_pair(name):
    prior = json.loads(PRIOR.read_text(encoding='utf-8'))[name]
    report = compare(prior, audit(DATA, PINS['madlad']))
    assert [r['paired_cases'] for r in report.values()] == [32, 32]
    assert [r['hplt_exact_pass'] for r in report.values()] == [0, 2]


@pytest.mark.parametrize('mutation', ['hash', 'name', 'duplicate', 'missing', 'extra', 'malformed'])
def test_manifest_mutations(mutation):
    with zipfile.ZipFile(DATA) as z:
        raw = z.read('model-before.sha256')
    madlad_manifest(raw)
    rows = raw.decode().splitlines()
    if mutation == 'hash': rows[0] = '0'*64 + '  model.bin'
    elif mutation == 'name': rows[0] = rows[0].replace('model.bin', 'other.bin')
    elif mutation == 'duplicate': rows[1] = rows[0]
    elif mutation == 'missing': rows.pop()
    elif mutation == 'extra': rows.append(rows[0])
    elif mutation == 'malformed': rows[0] = 'invalid'
    with pytest.raises(ValueError, match='MADLAD manifest'):
        madlad_manifest('\n'.join(rows).encode())


@pytest.mark.parametrize('direction', ['en-uk', 'uk-en'])
@pytest.mark.parametrize('mutation', ['source', 'derivative', 'frame', 'token', 'duplicate'])
def test_forged_review(direction, mutation):
    with zipfile.ZipFile(DATA) as z:
        docs = json.loads(z.read(f'probe/{direction}/structured-translation.json'))['documents']
        cases = json.loads(z.read(f'probe/quality-review-{direction}.json'))['cases']
    if mutation == 'source': cases[0]['source'] += 'x'
    elif mutation == 'derivative': cases[0]['derivative'] += 'x'
    elif mutation == 'frame':
        row = next(s for d in docs for s in d['sections'] if s['text'] == 'RES09-Q001\n')
        row['translated'] += 'x'
    elif mutation == 'token':
        flags = cases[22]['exact_tokens']; flags['QX-17'] = not flags['QX-17']
    elif mutation == 'duplicate': docs.extend(copy.deepcopy(docs))
    with pytest.raises(ValueError):
        bind_cases(docs, cases)


def test_wrong_pin():
    with pytest.raises(ValueError, match='archive pin mismatch'):
        audit(DATA, PINS['argos'])


def test_unknown_pin():
    with pytest.raises(ValueError, match='unsupported archive pin'):
        audit(DATA, '0'*64)
