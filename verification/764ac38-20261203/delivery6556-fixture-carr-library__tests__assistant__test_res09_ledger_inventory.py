"""Translation checkpoint-to-ledger inventory: real SQLite, no provider calls."""
from contextlib import nullcontext
from copy import deepcopy
from types import SimpleNamespace
from hashlib import sha256

import pytest
from carr_library.assistant import translation as mod
from carr_library.providers import BudgetLedger, JobApproval

ID = 'a' * 32
OTHER = 'b' * 32
HASH = sha256(b'synthetic exact request').hexdigest()
OUTPUT = sha256(b'synthetic response').hexdigest()


def setup(tmp_path, local=True):
    ledger = BudgetLedger(tmp_path / 'ledger.sqlite')
    estimate = 0 if local else 10
    approval = JobApproval(ID, 'f' * 64, (HASH,), max_calls=4,
                           budget_micros=4 * estimate,
                           mode='LOCAL_ONLY' if local else 'APPROVED_REMOTE',
                           allow_loopback=local)
    service = mod.TranslationService.__new__(mod.TranslationService)
    service.gateway = SimpleNamespace(ledger=ledger)
    operation = ID + '_0'
    ledger.reserve(operation, approval, HASH, estimate)
    ledger.finish(operation, output_sha256=OUTPUT)
    job = dict(schema=mod.LOCAL_SCHEMA if local else mod.SCHEMA,
               id=ID, receipts=[dict(index=0, operation_id=operation,
                                   request_hash=HASH, response_sha256=OUTPUT)],
               pending=None, allocations=[estimate, None, estimate])
    return service, job, approval, estimate


def record(ledger, approval, estimate, operation, state):
    ledger.reserve(operation, approval, HASH, estimate)
    if state == 'complete':
        ledger.finish(operation, output_sha256=OUTPUT)
    elif state == 'uncertain':
        ledger.finish(operation)
    elif state == 'cancelled_before_send':
        ledger.cancel_before_send(operation)
    elif state == 'reconciled_no_charge':
        ledger.reconcile_no_charge(operation, confirmed=True)
    else:
        assert state == 'reserved'


@pytest.mark.parametrize('local', [True, False])
@pytest.mark.parametrize('state', ['complete', 'uncertain', 'reserved',
                                   'cancelled_before_send', 'reconciled_no_charge'])
@pytest.mark.parametrize('suffix', ['_2', '_unexpected'])
def test_untracked_ledger_entry_blocks_resume(tmp_path, local, state, suffix):
    service, job, approval, estimate = setup(tmp_path, local)
    ledger = service.gateway.ledger
    record(ledger, approval, estimate, ID + suffix, state)
    before = ledger.report(ID)
    original = deepcopy(job)
    with pytest.raises(PermissionError, match='untracked'):
        service._check_receipts(job, service._operations(job))
    assert job == original
    assert ledger.report(ID) == before


@pytest.mark.parametrize('state', ['complete', 'uncertain', 'reserved',
                                   'cancelled_before_send', 'reconciled_no_charge', None])
def test_tracked_pending_entry_left_for_existing_resume_policy(tmp_path, state):
    service, job, approval, estimate = setup(tmp_path)
    operation = ID + '_2'
    job['pending'] = dict(index=2, operation_id=operation)
    ledger = service.gateway.ledger
    if state is not None:
        record(ledger, approval, estimate, operation, state)
    before = ledger.report(ID)
    # This layer checks inventory membership only. The existing resume policy
    # independently rejects unresolved/charged/missing pending results.
    service._check_receipts(job, service._operations(job))
    assert ledger.report(ID) == before


def test_literal_receipt_and_other_job_do_not_add_expected_operations(tmp_path):
    service, job, approval, estimate = setup(tmp_path)
    job['receipts'].append(dict(index=1, operation_id=None))
    ledger = service.gateway.ledger
    another = JobApproval(OTHER, 'f' * 64, (HASH,), allow_loopback=True)
    record(ledger, another, 0, OTHER + '_0', 'complete')
    service._check_receipts(job, service._operations(job))
    # An operation for a literal chunk of THIS job cannot be silently ignored.
    record(ledger, approval, estimate, ID + '_1', 'complete')
    with pytest.raises(PermissionError, match='untracked'):
        service._check_receipts(job, service._operations(job))


def test_missing_accepted_receipt_still_rejected(tmp_path):
    service, job, _, _ = setup(tmp_path)
    with pytest.raises(PermissionError, match='Accepted translation receipts'):
        service._check_receipts(job, {})


@pytest.mark.parametrize('local', [True, False])
def test_resume_never_marks_literal_tail_complete_with_untracked_receipt(tmp_path, monkeypatch, local):
    service, job, approval, estimate = setup(tmp_path, local)
    ledger = service.gateway.ledger
    job.update(title='Synthetic', status='paused', source_language='uk', target_language='en',
               profile={'provider':'libretranslate-local' if local else 'google-translation-v2'},
               approval={}, structure=None)
    job['receipts'][0]['text'] = 'Synthetic derivative'
    job['allocations'] = [estimate, None]
    record(ledger, approval, estimate, ID + '_unexpected', 'complete')
    original = deepcopy(job)
    before = ledger.report(ID)
    writes = []
    service.jobs = SimpleNamespace(lock=lambda identity: nullcontext(),
                                   load=lambda identity: deepcopy(original),
                                   save=lambda value: writes.append(deepcopy(value)))
    service._binding = lambda value: SimpleNamespace(provider=job['profile']['provider'])
    # No local catalog in the base literal-only path; composed #431 has one.
    service._local_catalog = lambda *args: []
    service._check_local_receipt_directions = lambda *args: None
    service.gateway.perform = lambda *args, **kwargs: pytest.fail('No provider call permitted')
    monkeypatch.setattr(mod, 'job_parts', lambda value: (('Олена, 17', '\n'), (True, False)))
    monkeypatch.setattr(mod, 'approval_from_dict', lambda value: approval)
    monkeypatch.setattr(mod, 'is_advanced_job', lambda value: False)
    with pytest.raises(PermissionError, match='untracked'):
        service.resume(ID)
    assert writes == []
    assert ledger.report(ID) == before
