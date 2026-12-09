"""Independent response observations; fixtures are not model inference."""
from copy import deepcopy
from types import SimpleNamespace
import importlib.util
import json
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location('res09_probe', Path(__file__).resolve().parents[2] / 'scripts/res09_local_runtime_probe.py')
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


def test_response_hash_observation():
    raw = json.dumps({'translatedText': 'Олена &amp; 42'}, ensure_ascii=False).encode()
    assert probe.response_evidence(raw) == (probe.digest(raw), probe.digest('Олена &amp; 42'.encode()))


@pytest.mark.parametrize('raw', [b'\xff', b'{', b'[]', b'null', b'{}', b'{"translatedText": 42}', b'{"translatedText":"\\ud800"}'])
def test_invalid_response_observed_without_raising(raw):
    assert probe.response_evidence(raw) == (probe.digest(raw), None)


def test_transport_retains_only_hashes_and_returns_original_response():
    profile = SimpleNamespace(local=True, provider='libretranslate-local', endpoint='http://127.0.0.1:5000', fingerprint='fixture')
    raw = b'{"translatedText":"synthetic response"}'
    observed = probe.CountedTransport(SimpleNamespace(get=lambda *a, **k: b'[]', post=lambda *a, **k: raw), profile)
    assert observed.get(profile, '/languages', {}) == b'[]'
    assert observed.post(profile, '/translate', b'{"q":"text","source":"en","target":"uk","format":"text"}', {}) is raw
    assert observed.discovery_responses == [probe.discovery_evidence(b'[]')]
    assert observed.translation_responses == [probe.response_evidence(raw)]


@pytest.mark.parametrize('case', ['valid', 'swapped_pair', 'rehashed_output', 'rehashed_response', 'reordered', 'missing', 'extra', 'malformed', 'mask_length'])
def test_wire_binding(case):
    responses = [probe.response_evidence(b'{"translatedText":"one"}'), probe.response_evidence(b'{"translatedText":"two"}')]
    job = dict(source_language='en', target_language='uk', receipts=[
        dict(response_sha256=responses[0][0], translation_sha256=responses[0][1]), {},
        dict(response_sha256=responses[1][0], translation_sha256=responses[1][1])])
    mask = [True, False, True]
    if case == 'swapped_pair': job.update(source_language='uk', target_language='en')
    elif case == 'rehashed_output': job['receipts'][2]['translation_sha256'] = 'f'*64
    elif case == 'rehashed_response': job['receipts'][2]['response_sha256'] = 'e'*64
    elif case == 'reordered': responses.reverse()
    elif case == 'missing': responses.pop()
    elif case == 'extra': responses.append(responses[0])
    elif case == 'malformed':
        responses[1] = probe.response_evidence(b'{}')
        job['receipts'][2] = dict(response_sha256=responses[1][0], translation_sha256=None)
    elif case == 'mask_length': mask.pop()
    if case == 'valid':
        probe.verify_wire_responses(job, mask, responses, 'en', 'uk')
    else:
        with pytest.raises(RuntimeError):
            probe.verify_wire_responses(job, mask, responses, 'en', 'uk')


@pytest.mark.parametrize('case', ['valid', 'cache_profile', 'cache_endpoint', 'cache_model', 'cache_catalog', 'cache_catalog_hash', 'replaced_catalog', 'operation', 'job', 'request', 'response', 'state', 'cost', 'extra_operation', 'extra_response'])
def test_discovery_binding(case):
    profile = SimpleNamespace(id='p', fingerprint='f', endpoint='http://127.0.0.1:5000', model='label')
    approval = SimpleNamespace(job_id='job', request_hashes=('req',))
    catalog = ({'language':'en','name':'English','targets':['uk']}, {'language':'uk','name':'Ukrainian','targets':['en']})
    responses = [('raw', probe.catalog_digest(catalog))]
    cache = dict(profile_id='p', profile_fingerprint='f', endpoint=profile.endpoint, model='label',
                 languages=deepcopy(list(catalog)), languages_sha256=probe.catalog_digest(catalog), operation_id='job', request_hash='req', response_sha256='raw')
    operations = [dict(id='job', job='job', request_hash='req', output_sha256='raw', state='complete', estimate_micros=0)]
    if case == 'cache_profile': cache['profile_fingerprint'] = 'other'
    elif case == 'cache_endpoint': cache['endpoint'] = 'http://127.0.0.1:5001'
    elif case == 'cache_model': cache['model'] = 'other'
    elif case == 'cache_catalog': cache['languages'][0]['targets'] = []
    elif case == 'cache_catalog_hash': cache['languages_sha256'] = 'bad'
    elif case == 'replaced_catalog':
        catalog[0]['targets'] = []
        cache['languages'] = deepcopy(list(catalog))
        cache['languages_sha256'] = probe.catalog_digest(catalog)
    elif case == 'operation': operations[0]['id'] = 'other'
    elif case == 'job': operations[0]['job'] = 'other'
    elif case == 'request': cache['request_hash'] = operations[0]['request_hash'] = 'other'
    elif case == 'response': cache['response_sha256'] = operations[0]['output_sha256'] = 'other'
    elif case == 'state': operations[0]['state'] = 'uncertain'
    elif case == 'cost': operations[0]['estimate_micros'] = 1
    elif case == 'extra_operation': operations.append(operations[0])
    elif case == 'extra_response': responses.append(responses[0])
    if case == 'valid':
        probe.verify_discovery(cache, catalog, responses, operations, approval, profile)
    else:
        with pytest.raises(RuntimeError):
            probe.verify_discovery(cache, catalog, responses, operations, approval, profile)


@pytest.mark.parametrize('raw', [b'\xff', b'{', b'null', b'{}', b'[{}]', b'[{"code":"en","name":"English","targets":[],"extra":1}]'])
def test_invalid_discovery_observed_without_raising(raw):
    assert probe.discovery_evidence(raw) == (probe.digest(raw), None)


def test_observed_discovery_normalization():
    raw = b'[{"code":"en","name":"English","targets":["uk"]},{"code":"uk","name":"Ukrainian","targets":[]}]'
    expected = [{'language':'en','name':'English','targets':['uk']}, {'language':'uk','name':'Ukrainian','targets':[]}]
    assert probe.discovery_evidence(raw) == (probe.digest(raw), probe.catalog_digest(expected))


@pytest.mark.parametrize('bom', [b'', b'\xef\xbb\xbf'])
def test_observer_utf8_bom_matches_adapter_contract(bom):
    translated = bom + b'{"translatedText":"answer"}'
    languages = bom + b'[{"code":"en","name":"English","targets":["uk"]},{"code":"uk","name":"Ukrainian","targets":[]}]'
    assert probe.response_evidence(translated) == (probe.digest(translated), probe.digest(b'answer'))
    assert probe.discovery_evidence(languages) == (probe.digest(languages), probe.catalog_digest([
        {'language': 'en', 'name': 'English', 'targets': ['uk']},
        {'language': 'uk', 'name': 'Ukrainian', 'targets': []}]))


@pytest.mark.parametrize('raw', [
    b'{"translatedText":"one","translatedText":"two"}',
    b'{"translatedText":"answer","detectedLanguage":{"language":"en","language":"uk","confidence":100}}',
    b'{"translatedText":"answer","detectedLanguage":{"language":"en","confidence":NaN}}',
    b'{"translatedText":"answer","detectedLanguage":{"language":"en","confidence":Infinity}}',
])
def test_response_observer_rejects_ambiguous_json(raw):
    assert probe.response_evidence(raw) == (probe.digest(raw), None)


@pytest.mark.parametrize('raw', [
    b'[{"code":"en","code":"uk","name":"English","targets":[]}]',
    b'[{"code":"en","name":"English","name":"Other","targets":[]}]',
])
def test_discovery_observer_rejects_ambiguous_json(raw):
    assert probe.discovery_evidence(raw) == (probe.digest(raw), None)
