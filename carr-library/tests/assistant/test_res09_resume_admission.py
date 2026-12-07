"""Service-boundary regressions; no external provider or model is invoked."""
from contextlib import nullcontext
from copy import deepcopy
from types import SimpleNamespace
from threading import Event

import pytest
from carr_library.assistant import translation as mod


class Store:
    def __init__(self, value):
        self.value = deepcopy(value)
        self.history = []
        self.fail_intent = None

    def lock(self, identity):
        return nullcontext()

    def load(self, identity):
        return deepcopy(self.value)

    def save(self, value):
        if self.fail_intent and value['pending'] is not None:
            callback, self.fail_intent = self.fail_intent, None
            callback()
        self.history.append(deepcopy(value))
        self.value = deepcopy(value)


@pytest.mark.parametrize('provider,schema', [
    ('libretranslate-local','local'), ('google-translation-v2','basic'),
    ('google-translation-v3','advanced')])
@pytest.mark.parametrize('changed', [False, True])
def test_live_language_cache_binds_exact_discovery_request(monkeypatch, provider, schema, changed):
    service = mod.TranslationService.__new__(mod.TranslationService)
    profile = SimpleNamespace(provider=provider, id='p', fingerprint='a'*64,
                              endpoint='selected-origin', model='selected-model')
    cache = dict(profile_fingerprint=profile.fingerprint, schema=schema,
                 endpoint=profile.endpoint, model=profile.model, languages=[{'language':'uk'}],
                 request_hash=('c' if changed else 'b')*64,
                 operation_id='d'*32, response_sha256='e'*64)
    service.gateway = SimpleNamespace(ledger=SimpleNamespace(report=lambda identity: [
        dict(id=identity, job=identity, state='complete', request_hash='b'*64,
             estimate_micros=0, output_sha256='e'*64)]))
    service._current_profile = lambda p: p
    service._languages_path = lambda p: SimpleNamespace(exists=lambda: True)
    monkeypatch.setattr(mod, 'read_json', lambda *a, **k: cache)
    monkeypatch.setattr(mod, 'validate_language_cache', lambda v, **k: v)
    monkeypatch.setattr(mod, '_cache_schema', lambda p: schema)
    def request(p, *, operation):
        assert p is profile and operation == 'languages'
        return SimpleNamespace(fingerprint=lambda selected: 'b'*64)
    monkeypatch.setattr(mod, 'translation_request', request)
    if changed:
        with pytest.raises(ValueError, match='refresh languages'):
            service.languages(profile)
    else:
        assert service.languages(profile) == tuple(cache['languages'])


@pytest.fixture
def scenario(monkeypatch):
    service = mod.TranslationService.__new__(mod.TranslationService)
    stop = Event()
    profile = SimpleNamespace(provider='google-translation-v2')
    calls, operations = [], {}
    value = {'schema': mod.SCHEMA, 'status':'queued','pending':None,'receipts':[], 'approval':{},
             'source_language':'en','target_language':'uk','ledger_identity':[1,2],
             'allocations':[0]}
    service.jobs = Store(value)
    service._binding = lambda job: profile
    service._operations = lambda job: operations
    service._check_receipts = lambda *a: None
    service._ledger_identity = lambda: [1,2]
    service._verify_structure_sources = lambda *a, **k: None
    service._summary = lambda job: dict(status=job['status'], completed=len(job['receipts']))
    monkeypatch.setattr(mod, 'job_parts', lambda job: (('source',),(True,)))
    monkeypatch.setattr(mod, 'approval_from_dict', lambda a: a)
    monkeypatch.setattr(mod, 'is_advanced_job', lambda job: False)
    monkeypatch.setattr(mod, 'translation_request', lambda *a, **k:
                        SimpleNamespace(fingerprint=lambda p: 'd'*64))
    monkeypatch.setattr(mod, 'decode_translation_response', lambda *a, **k:
                        dict(text='похідний текст', detected_source=None))
    def perform(*args, **kwargs):
        calls.append(kwargs['operation_id'])
        if kwargs['cancelled']():
            raise mod.ProviderError('cancelled before transmission')
        operations[kwargs['operation_id']] = dict(state='complete')
        return b'{}'
    service.gateway = SimpleNamespace(perform=perform)
    return SimpleNamespace(service=service, stop=stop, calls=calls, operations=operations, profile=profile)


@pytest.mark.parametrize('error', [ValueError('source changed'), PermissionError('revoked'),
                                  TimeoutError('deadline'), RuntimeError('invalid state'),
                                  OSError('disk full')])
def test_concurrent_stop_does_not_hide_unrelated_source_failure(scenario, error):
    s = scenario
    def fail(*a, **k):
        s.stop.set()
        raise error
    s.service._verify_structure_sources = fail
    with pytest.raises(type(error), match=str(error)):
        s.service.resume('job', cancelled=s.stop.is_set)
    assert s.service.jobs.value['status'] == 'attention'
    assert not s.calls and not s.service.jobs.value['receipts']


@pytest.mark.parametrize('status', ['queued', 'paused', 'running', 'attention'])
@pytest.mark.parametrize('stop_during_check', [False, True])
@pytest.mark.parametrize('boundary', ['inventory', 'receipt'])
@pytest.mark.parametrize('error_type', [ValueError, PermissionError])
def test_local_preflight_refusal_preserves_receipts_and_classifies_stop(
        scenario, status, stop_during_check, boundary, error_type):
    s = scenario
    s.profile.provider = mod.LOCAL_TRANSLATION_PROVIDER
    s.service.jobs.value['schema'] = mod.LOCAL_SCHEMA
    s.service.jobs.value.update(status=status, receipts=[{'synthetic': 'accepted'}])
    before = deepcopy(s.service.jobs.value)
    def reject(*args):
        if stop_during_check:
            s.stop.set()
        raise error_type('local preflight rejected')
    if boundary == 'inventory':
        s.service._local_catalog = reject
    else:
        s.service._local_catalog = lambda *args: []
        s.service._check_local_receipt_directions = reject
    with pytest.raises(error_type, match='local preflight rejected'):
        s.service.resume('job', cancelled=s.stop.is_set)
    expected = deepcopy(before)
    if stop_during_check:
        expected['status'] = 'attention'
    assert s.service.jobs.value == expected
    assert len(s.service.jobs.history) == int(stop_during_check and status != 'attention')
    assert not s.calls and not s.operations


def test_concurrent_stop_does_not_hide_changed_local_inventory(scenario):
    s = scenario
    s.profile.provider = mod.LOCAL_TRANSLATION_PROVIDER
    s.service.jobs.value['schema'] = mod.LOCAL_SCHEMA
    s.service.jobs.value['language_catalog_sha256'] = '0'*64
    def inventory(profile):
        s.stop.set()
        return [{'language':'en','name':'English','targets':['uk']},
                {'language':'uk','name':'Ukrainian','targets':['en']}]
    s.service.languages = inventory
    with pytest.raises(ValueError, match='inventory changed'):
        s.service.resume('job', cancelled=s.stop.is_set)
    assert s.service.jobs.value['status'] == 'attention' and not s.calls


def test_stop_after_source_validation_publishes_no_request_intent(scenario):
    s = scenario
    s.service._verify_structure_sources = lambda *a, **k: s.stop.set()
    assert s.service.resume('job', cancelled=s.stop.is_set)['status'] == 'paused'
    assert not s.calls
    assert all(row['pending'] is None for row in s.service.jobs.history)
    s.stop.clear()
    s.service._verify_structure_sources = lambda *a, **k: None
    assert s.service.resume('job')['status'] == 'complete'
    assert s.calls == ['job_0']


def test_failed_intent_write_is_not_reported_as_clean_pause(scenario):
    s = scenario
    def fail():
        s.stop.set()
        raise OSError('intent write failed')
    s.service.jobs.fail_intent = fail
    with pytest.raises(OSError, match='intent write failed'):
        s.service.resume('job', cancelled=s.stop.is_set)
    assert s.service.jobs.value['status'] == 'attention' and not s.calls


def test_real_source_interruption_still_pauses(scenario):
    s = scenario
    def interrupted(*a, **k):
        s.stop.set()
        raise InterruptedError('source cancellation')
    s.service._verify_structure_sources = interrupted
    assert s.service.resume('job', cancelled=s.stop.is_set)['status'] == 'paused'
    assert not s.calls


def test_known_unsent_gateway_cancellation_can_resume(scenario):
    s = scenario
    original = s.service.gateway.perform
    def cancelled(*a, **k):
        s.stop.set()
        s.operations[k['operation_id']] = dict(state='cancelled_before_send', job='job',
                                              request_hash='d'*64, estimate_micros=0)
        raise mod.ProviderError('stopped before send')
    s.service.gateway.perform = cancelled
    assert s.service.resume('job', cancelled=s.stop.is_set)['status'] == 'paused'
    assert not s.calls and s.service.jobs.value['pending'] is not None
    s.stop.clear()
    s.service.gateway.perform = original
    assert s.service.resume('job')['status'] == 'complete' and s.calls == ['job_0']


def test_uncertain_gateway_cancellation_is_never_replayed(scenario):
    s = scenario
    def uncertain(*a, **k):
        s.stop.set()
        s.calls.append(k['operation_id'])
        s.operations[k['operation_id']] = dict(state='uncertain')
        raise mod.ProviderError('uncertain charge')
    s.service.gateway.perform = uncertain
    with pytest.raises(mod.ProviderError, match='uncertain charge'):
        s.service.resume('job', cancelled=s.stop.is_set)
    assert s.service.jobs.value['status'] == 'attention'
    with pytest.raises(mod.ProviderError, match='not retried'):
        s.service.resume('job')
    assert s.calls == ['job_0']
