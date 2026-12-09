"""Synthetic regression tests; never require model weights or historical archives."""
from copy import deepcopy

import pytest
from verify_comparison import IDS, MADLAD_FILES, bind_cases, compare, digest, madlad_manifest


def fixture():
    rows, cases = [], []
    for cid in IDS:
        token = {'Q023': 'QX-17', 'Q024': 'A_B-09'}.get(cid)
        source = 'Source ' + (token or cid)
        output = 'Derivative ' + (token or cid)
        for literal in ('```text\n', 'RES09-' + cid + '\n', '```\n'):
            rows.append(dict(kind='literal', text=literal, translated=literal))
        rows.append(dict(kind='paragraph', text=source + '\n\n', translated=output + '\n\n'))
        cases.append(dict(id=cid, source=source, derivative=output, reference=output,
                          source_sha256=digest(source), derivative_sha256=digest(output),
                          exact_tokens={token: True} if token else {}, checklist='synthetic'))
    return [dict(sections=rows)], cases


def test_valid_synthetic_frames():
    docs, cases = fixture()
    assert bind_cases(docs, cases) == cases


@pytest.mark.parametrize('field', ['source', 'derivative', 'source_sha256', 'derivative_sha256', 'id'])
def test_reject_changed_case(field):
    docs, cases = fixture()
    cases[0][field] += 'x'
    with pytest.raises(ValueError):
        bind_cases(docs, cases)


@pytest.mark.parametrize('mutation', ['frame', 'output', 'order', 'duplicate', 'token', 'missing'])
def test_reject_changed_structure(mutation):
    docs, cases = fixture()
    rows = docs[0]['sections']
    if mutation == 'frame':
        rows[0]['translated'] += 'x'
    elif mutation == 'output':
        rows[3]['translated'] += 'x'
    elif mutation == 'order':
        cases[0], cases[1] = cases[1], cases[0]
    elif mutation == 'duplicate':
        docs.append(deepcopy(docs[0]))
    elif mutation == 'token':
        cases[22]['exact_tokens']['QX-17'] = False
    else:
        cases.pop()
    with pytest.raises(ValueError):
        bind_cases(docs, cases)


def test_compare_both_directions():
    _, cases = fixture()
    a = dict(directions={d: dict(cases=deepcopy(cases)) for d in ('en-uk', 'uk-en')})
    b = deepcopy(a)
    assert all(r['paired_cases'] == 32 and r['exact_checks'] == 2 for r in compare(a, b).values())
    b['directions']['uk-en']['cases'][0]['reference'] += 'x'
    with pytest.raises(ValueError, match='incomparable'):
        compare(a, b)


@pytest.mark.parametrize('mutation', ['hash', 'name', 'duplicate', 'missing', 'extra', 'malformed'])
def test_manifest_mutations(mutation):
    rows = [checksum + '  ' + name for name, checksum in MADLAD_FILES.items()]
    madlad_manifest('\n'.join(rows).encode())
    if mutation == 'hash':
        rows[0] = '0' * 64 + '  model.bin'
    elif mutation == 'name':
        rows[0] = rows[0].replace('model.bin', 'other.bin')
    elif mutation == 'duplicate':
        rows[1] = rows[0]
    elif mutation == 'missing':
        rows.pop()
    elif mutation == 'extra':
        rows.append(rows[0])
    else:
        rows[0] = 'invalid'
    with pytest.raises(ValueError, match='MADLAD manifest'):
        madlad_manifest('\n'.join(rows).encode())
