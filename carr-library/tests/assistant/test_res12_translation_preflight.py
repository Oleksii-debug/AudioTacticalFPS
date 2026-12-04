"""An invalid reviewed local inventory must remain inert and require attention."""
from contextlib import nullcontext
from copy import deepcopy
from threading import Event
from types import SimpleNamespace

import pytest
from carr_library.assistant import translation as mod


class Store:
    def __init__(self, value):
        self.value = deepcopy(value)
        self.history = []

    def lock(self, identity):
        return nullcontext()

    def load(self, identity):
        return deepcopy(self.value)

    def save(self, value):
        self.history.append(deepcopy(value))
        self.value = deepcopy(value)


@pytest.mark.parametrize('status', ['queued', 'paused', 'attention'])
@pytest.mark.parametrize('gate', ['inventory', 'direction'])
@pytest.mark.parametrize('stop', [False, True])
@pytest.mark.parametrize('pending', [False, True])
def test_local_review_rejection_preserves_checkpoint(monkeypatch, status, gate, stop, pending):
    service = mod.TranslationService.__new__(mod.TranslationService)
    profile = SimpleNamespace(provider=mod.LOCAL_TRANSLATION_PROVIDER)
    cancelled = Event()
    accepted = [{'index': 0, 'operation_id': 'job_0', 'text': 'accepted'}]
    intent = {'index': 1, 'operation_id': 'job_1'} if pending else None
    job = dict(schema=mod.LOCAL_SCHEMA, status=status, receipts=accepted, pending=intent, approval={},
               source_language='en', target_language='uk', allocations=[0, 0])
    service.jobs = Store(job)
    service._binding = lambda value: profile
    operations = {'job_1': dict(state='cancelled_before_send', job='job',
                                request_hash='d'*64, estimate_micros=0)} if pending else {}
    service._operations = lambda value: operations
    service._check_receipts = lambda *args: None
    service.gateway = SimpleNamespace(perform=lambda *a, **k: pytest.fail('A provider request was replayed.'))
    monkeypatch.setattr(mod, 'job_parts', lambda value: (('accepted', 'pending'), (True, True)))
    monkeypatch.setattr(mod, 'translation_request', lambda *a, **k:
                        SimpleNamespace(fingerprint=lambda p: 'd'*64))
    def fail(*args):
        if stop:
            cancelled.set()
        raise ValueError('reviewed local ' + gate + ' changed')
    service._local_catalog = fail if gate == 'inventory' else lambda *a: []
    service._check_local_receipt_directions = fail if gate == 'direction' else lambda *a: None
    with pytest.raises(ValueError, match='reviewed local ' + gate + ' changed'):
        service.resume('job', cancelled=cancelled.is_set)
    changed = stop and status != 'attention'
    expected = dict(job, status='attention') if changed else job
    assert service.jobs.value == expected
    assert service.jobs.history == ([expected] if changed else [])
    assert service.jobs.value['receipts'] == accepted
    assert service.jobs.value['pending'] == intent


@pytest.mark.parametrize('gate', ['binding', 'ledger', 'uncertain-intent'])
def test_unadmitted_job_is_not_rewritten(monkeypatch, gate):
    service = mod.TranslationService.__new__(mod.TranslationService)
    profile = SimpleNamespace(provider=mod.LOCAL_TRANSLATION_PROVIDER)
    intent = {'index': 0, 'operation_id': 'job_0'} if gate == 'uncertain-intent' else None
    job = dict(schema=mod.LOCAL_SCHEMA, status='queued', receipts=[], pending=intent, approval={},
               source_language='en', target_language='uk', allocations=[0])
    service.jobs = Store(job)
    def fail(*args):
        raise PermissionError('unadmitted job')
    service._binding = fail if gate == 'binding' else lambda value: profile
    service._operations = lambda value: {}
    service._check_receipts = fail if gate == 'ledger' else lambda *args: None
    service._local_catalog = lambda *a: pytest.fail('Unadmitted job read live inventory.')
    monkeypatch.setattr(mod, 'job_parts', lambda value: (('source',), (True,)))
    monkeypatch.setattr(mod, 'translation_request', lambda *a, **k:
                        SimpleNamespace(fingerprint=lambda p: 'd'*64))
    with pytest.raises(mod.ProviderError if gate == 'uncertain-intent' else PermissionError):
        service.resume('job', cancelled=lambda: True)
    assert service.jobs.value == job
    assert service.jobs.history == []


def test_res12_invalid_local_inventory_preserves_rejection_if_attention_write_fails(monkeypatch):
    service = mod.TranslationService.__new__(mod.TranslationService)
    profile = SimpleNamespace(provider=mod.LOCAL_TRANSLATION_PROVIDER)
    job = dict(schema=mod.LOCAL_SCHEMA, status='queued', receipts=[], pending=None, approval={})
    service.jobs = Store(job)
    service._binding = lambda value: profile
    service._operations = lambda value: {}
    service._check_receipts = lambda *args: None
    primary = ValueError('reviewed local inventory changed')
    def fail(*args):
        raise primary
    def full_disk(*args):
        raise OSError('synthetic attention write failure')
    service._local_catalog = fail
    monkeypatch.setattr(service.jobs, 'save', full_disk)
    with pytest.raises(ValueError) as exc:
        service.resume('job', cancelled=lambda: True)
    assert exc.value is primary
    assert any('Could not persist translation attention state: OSError' in note
               for note in getattr(primary, '__notes__', []))
    assert service.jobs.value == job
    assert service.jobs.history == []
