"""Probe helper tests only: no installed model or application-level acceptance."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import argparse
import pytest

SPEC = importlib.util.spec_from_file_location('res09_probe', Path(__file__).resolve().parents[2] / 'scripts/res09_local_runtime_probe.py')
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


@pytest.mark.parametrize('bad', ['http://localhost:5000', 'https://127.0.0.1:5000',
    'http://127.0.0.1:0', 'http://127.0.0.1:65536', 'http://127.0.0.1:05000',
    'http://127.0.0.1:5000/', 'http://127.0.0.1:5000?x=1', 'http://127.0.0.1:5000@evil.test',
    'http://[::1]:5000', 'http://192.168.1.1:5000'])
def test_origin_rejects_noncanonical_or_nonloopback(bad):
    with pytest.raises(argparse.ArgumentTypeError):
        probe.origin(bad)


@pytest.mark.parametrize('port', [1, 5000, 65535])
def test_origin_accepts_explicit_ipv4(port):
    url = f'http://127.0.0.1:{port}'
    assert probe.origin(url) == url


def test_no_consent_no_call(monkeypatch, tmp_path):
    monkeypatch.setattr(probe, 'run', lambda *args: pytest.fail('Probe must not run without consent.'))
    with pytest.raises(SystemExit) as exc:
        probe.main(['--origin', 'http://127.0.0.1:5000', '--model-label', 'fixture', '--output', str(tmp_path/'new')])
    assert exc.value.code == 2 and not (tmp_path/'new').exists()


@pytest.fixture
def evidence():
    parts, mask = ['Olena 42', '\n```\nKEEP_LITERAL_42\n```\n', '\n\n', 'River bank'], [True, False, False, True]
    receipts, ops, posts = [], [], []
    for i, (part, remote) in enumerate(zip(parts, mask)):
        text = 'Synthetic ' + part if remote else part
        op = 'job_' + str(i) if remote else None
        row = dict(index=i, text=text, source_sha256=probe.digest(part.encode()),
                   translation_sha256=probe.digest(text.encode()), operation_id=op,
                   request_hash='a'*64 if remote else None, response_sha256='b'*64 if remote else None)
        receipts.append(row)
        if remote:
            ops.append(dict(id=op, job='job', state='complete', estimate_micros=0,
                            request_hash=row['request_hash'], output_sha256=row['response_sha256']))
            posts.append((row['source_sha256'], 'en', 'uk'))
    documents = [dict(title='First', kind='document', context={'source_anchor': {'edition': 'first'}},
                      sections=[dict(kind='paragraph', text=parts[0]), dict(kind='literal', text=parts[1])]),
                 dict(title='Second', kind='document', context={'source_anchor': {'edition': 'second'}},
                      sections=[dict(kind='paragraph', text=parts[3])])]
    job = dict(id='job', source_text=''.join(parts), source_language='en', target_language='uk', receipts=receipts,
               structure={'documents': documents})
    return parts, mask, deepcopy(receipts[:1]), job, ops, posts


def test_exact_receipts(evidence):
    probe.verify_receipts(*evidence)


@pytest.mark.parametrize('case', ['reordered_posts', 'wrong_pair', 'repeated_post', 'missing_post',
    'changed_prefix', 'literal_changed', 'source_hash', 'output_hash', 'wrong_index',
    'missing_operation', 'extra_operation', 'duplicate_operation', 'nonzero_budget', 'uncertain',
    'wrong_job', 'wrong_request', 'wrong_response'])
def test_reject_inconsistent_receipts(evidence, case):
    parts, mask, accepted, job, ops, posts = evidence
    if case == 'reordered_posts': posts.reverse()
    elif case == 'wrong_pair': posts[0] = (posts[0][0], 'uk', 'en')
    elif case == 'repeated_post': posts.append(posts[0])
    elif case == 'missing_post': posts.pop()
    elif case == 'changed_prefix': accepted[0]['text'] += '!'
    elif case == 'literal_changed':
        job['receipts'][1]['text'] += '!'
        job['receipts'][1]['translation_sha256'] = probe.digest(job['receipts'][1]['text'].encode())
    elif case == 'source_hash': job['receipts'][3]['source_sha256'] = 'f'*64
    elif case == 'output_hash': job['receipts'][3]['translation_sha256'] = 'f'*64
    elif case == 'wrong_index': job['receipts'][3]['index'] = 1
    elif case == 'missing_operation': ops.pop()
    elif case == 'extra_operation': ops.append(dict(ops[0], id='extra'))
    elif case == 'duplicate_operation': ops[1]['id'] = ops[0]['id']
    elif case == 'nonzero_budget': ops[1]['estimate_micros'] = 1
    elif case == 'uncertain': ops[1]['state'] = 'uncertain'
    elif case == 'wrong_job': ops[1]['job'] = 'other'
    elif case == 'wrong_request': ops[1]['request_hash'] = 'c'*64
    else: ops[1]['output_sha256'] = 'd'*64
    with pytest.raises(RuntimeError):
        probe.verify_receipts(*evidence)


@pytest.fixture
def exported(tmp_path, evidence):
    job = evidence[3]
    for name in probe.FILES:
        (tmp_path/name).write_bytes(b'Synthetic fixture')
    (tmp_path/'original.txt').write_bytes(job['source_text'].encode())
    (tmp_path/'translated.txt').write_bytes(''.join(row['text'] for row in job['receipts']).encode())
    documents = deepcopy(job['structure']['documents'])
    for item, indexes in zip(documents, ((0, 1), (3,))):
        for section, i in zip(item['sections'], indexes):
            section['translated'] = job['receipts'][i]['text']
    structured = dict(schema='carr-structured-translation-export/1', documents=documents,
                      source_is_immutable=True, quotation_authority=False)
    (tmp_path/'structured-translation.json').write_text(json.dumps(structured), encoding='utf-8')
    report = dict(schema='carr-translation-export/4', job_id=job['id'], source_sha256=probe.digest(job['source_text'].encode()),
                  documents=2, source_language='en', target_language='uk', quotation_authority=False,
                  source_is_immutable=True, local_runtime_identity='not attested by the local API',
                  files={name: probe.digest((tmp_path/name).read_bytes()) for name in probe.FILES})
    (tmp_path/'translation-provenance.json').write_text(json.dumps(report), encoding='utf-8')
    return tmp_path, job, report


def test_exact_export(exported):
    folder, job, report = exported
    assert probe.verify_export(folder, job) == report['files']


@pytest.mark.parametrize('case', ['original', 'derivative', 'html', 'missing_file', 'extra_file', 'quote', 'model_claim', 'pair', 'documents'])
def test_reject_export_corruption(exported, case):
    folder, job, report = exported
    if case == 'original': (folder/'original.txt').write_bytes(b'changed')
    elif case == 'derivative': (folder/'translated.txt').write_bytes(b'changed')
    elif case == 'html': (folder/'structured-bilingual.html').write_bytes(b'changed')
    elif case == 'missing_file': report['files'].pop('bilingual.txt')
    elif case == 'extra_file': report['files']['../outside'] = 'a'*64
    elif case == 'quote': report['quotation_authority'] = True
    elif case == 'model_claim': report['local_runtime_identity'] = 'attested'
    elif case == 'pair': report['target_language'] = 'fr'
    else: report['documents'] = 1
    (folder/'translation-provenance.json').write_text(json.dumps(report), encoding='utf-8')
    with pytest.raises(RuntimeError):
        probe.verify_export(folder, job)


def test_transport_delegates_only_exact_local_requests():
    calls = []
    def sent(*args, **kwargs):
        calls.append((args, kwargs))
        return b'{}'
    profile = SimpleNamespace(local=True, provider='libretranslate-local', endpoint='http://127.0.0.1:5000', fingerprint='fixture')
    transport = probe.CountedTransport(SimpleNamespace(get=sent, post=sent), profile)
    assert transport.get(profile, '/languages', {}) == b'{}'
    body = json.dumps(dict(q='Олена', source='uk', target='en', format='text')).encode()
    assert transport.post(profile, '/translate', body, {}) == b'{}'
    assert transport.calls == ['GET', 'POST']
    assert transport.posts == [(probe.digest('Олена'.encode()), 'uk', 'en')]
    assert len(calls) == 2
    for route, payload, headers in [('/other', body, {}), ('/translate', body, {'Authorization':'x'}),
                                    ('/translate', b'{}', {})]:
        with pytest.raises(RuntimeError):
            transport.post(profile, route, payload, headers)
    assert len(calls) == 2


def test_expected_rejection_keeps_evidence():
    state = {'receipts': ['accepted'], 'wire': []}
    def reject():
        raise ValueError('local language inventory changed')
    probe.expect_rejected(reject, lambda: state, ValueError, 'inventory changed')


@pytest.mark.parametrize('case', ['accepted', 'wrong_reason', 'mutated_receipts', 'sent_request'])
def test_rejection_probe_refuses_false_success(case):
    state = {'receipts': ['accepted'], 'wire': []}
    def reject():
        if case == 'accepted':
            return
        if case == 'wrong_reason':
            raise ValueError('unrelated error')
        if case == 'mutated_receipts':
            state['receipts'].append('changed')
        else:
            state['wire'].append('POST')
        raise ValueError('local language inventory changed')
    with pytest.raises(RuntimeError):
        probe.expect_rejected(reject, lambda: state, ValueError, 'inventory changed')


@pytest.mark.parametrize('case', ['anchor', 'original_section', 'literal', 'translation', 'authority', 'document_count'])
def test_structured_export_rejects_rehashed_semantic_corruption(exported, case):
    folder, job, report = exported
    path = folder / 'structured-translation.json'
    payload = json.loads(path.read_text(encoding='utf-8'))
    if case == 'anchor': payload['documents'][0]['context']['source_anchor']['edition'] = 'wrong'
    elif case == 'original_section': payload['documents'][0]['sections'][0]['text'] += '!'
    elif case == 'literal': payload['documents'][0]['sections'][1]['translated'] += '!'
    elif case == 'translation': payload['documents'][0]['sections'][0]['translated'] += '!'
    elif case == 'authority': payload['quotation_authority'] = True
    else: payload['documents'].pop()
    path.write_text(json.dumps(payload), encoding='utf-8')
    report['files'][path.name] = probe.digest(path.read_bytes())
    (folder/'translation-provenance.json').write_text(json.dumps(report), encoding='utf-8')
    with pytest.raises(RuntimeError):
        probe.verify_export(folder, job)


@pytest.mark.parametrize('case', ['valid', 'changed_bytes', 'wrong_asset', 'wrong_workspace', 'wrong_edition', 'wrong_anchor_hash', 'reordered'])
def test_retained_source_assets_and_anchors(tmp_path, case):
    sources, docs = [], []
    for i, original in enumerate((b'First source', 'Другий текст'.encode())):
        path = tmp_path / str(i)
        path.write_bytes(original)
        asset = probe.digest(original)
        book = {'asset': asset, 'edition': str(i)}
        sources.append((book, path, original))
        docs.append({'context': {'source_anchor': {'workspace': 'work', 'edition': str(i), 'asset_sha256': asset}}})
    if case == 'changed_bytes': sources[0][1].write_bytes(b'changed')
    elif case == 'wrong_asset': sources[0][0]['asset'] = 'a'*64
    elif case == 'wrong_workspace': docs[0]['context']['source_anchor']['workspace'] = 'wrong'
    elif case == 'wrong_edition': docs[0]['context']['source_anchor']['edition'] = 'wrong'
    elif case == 'wrong_anchor_hash': docs[0]['context']['source_anchor']['asset_sha256'] = 'a'*64
    elif case == 'reordered': docs.reverse()
    if case == 'valid':
        assert len(probe.verify_retained_sources('work', sources, {'documents': docs})) == 2
    else:
        with pytest.raises(RuntimeError):
            probe.verify_retained_sources('work', sources, {'documents': docs})
