"""Real SQLite reservation/receipt transitions with synthetic values only."""
import sqlite3
from contextlib import closing

import pytest

from carr_library.providers import BudgetLedger, JobApproval, ProviderError

REQ = 'a' * 64
OUT = 'b' * 64
APPROVAL = JobApproval('job', 'c' * 64, (REQ,), budget_micros=100,
                       max_calls=2, mode='APPROVED_REMOTE')

@pytest.fixture
def ledger(tmp_path):
    return BudgetLedger(tmp_path / 'budget.sqlite')


def reserve(ledger, identity='first', estimate=60):
    ledger.reserve(identity, APPROVAL, REQ, estimate)


@pytest.mark.parametrize('bad', ['synthetic private data', 'd' * 64, '', 'A' * 64, None, 42])
def test_unapproved_request_never_persists(ledger, bad):
    with pytest.raises(ProviderError):
        ledger.reserve('first', APPROVAL, bad, 60)
    assert ledger.report('job') == []
    with closing(sqlite3.connect(ledger.path)) as db:
        assert db.execute('SELECT count(*) FROM approval').fetchone()[0] == 0


@pytest.mark.parametrize('bad', ['', 'synthetic secret value', 'F' * 64, 'b' * 63, 42, True, b'b' * 64])
def test_nonhash_output_never_persists(ledger, bad):
    reserve(ledger)
    with pytest.raises(ProviderError):
        ledger.finish('first', output_sha256=bad)
    row, = ledger.report('job')
    assert (row['state'], row['output_sha256']) == ('reserved', None)


@pytest.mark.parametrize('state', ['complete', 'uncertain', 'cancelled_before_send', 'reconciled_no_charge'])
@pytest.mark.parametrize('late', [None, 'd' * 64])
def test_finalized_state_cannot_be_overwritten_after_reopen(ledger, state, late):
    reserve(ledger)
    if state == 'complete':
        ledger.finish('first', output_sha256=OUT)
    elif state == 'uncertain':
        ledger.finish('first')
    elif state == 'cancelled_before_send':
        ledger.cancel_before_send('first')
    else:
        ledger.finish('first')
        ledger.reconcile_no_charge('first', confirmed=True)
    original = ledger.report('job')
    reopened = BudgetLedger(ledger.path)
    with pytest.raises(ProviderError):
        reopened.finish('first', output_sha256=late)
    assert reopened.report('job') == original


@pytest.mark.parametrize('late', [None, OUT])
def test_nonexistent_reservation_cannot_be_finalized(ledger, late):
    with pytest.raises(ProviderError):
        ledger.finish('missing', output_sha256=late)
    assert ledger.report('job') == []


def test_completed_charge_cannot_be_downgraded_and_released(ledger):
    reserve(ledger)
    ledger.finish('first', output_sha256=OUT)
    with pytest.raises(ProviderError):
        ledger.finish('first')
    with pytest.raises(ProviderError):
        ledger.reconcile_no_charge('first', confirmed=True)
    with pytest.raises(ProviderError, match='budget'):
        reserve(ledger, 'second', 60)
    assert ledger.report('job')[0]['output_sha256'] == OUT


def test_exact_cancelled_reservation_can_retry_and_complete(ledger):
    reserve(ledger)
    ledger.cancel_before_send('first')
    reserve(ledger)
    ledger.finish('first', output_sha256=OUT)
    assert ledger.report('job')[0]['state'] == 'complete'


def test_explicit_uncertain_reconciliation_releases_budget_not_identity(ledger):
    reserve(ledger)
    ledger.finish('first')
    ledger.reconcile_no_charge('first', confirmed=True)
    with pytest.raises(ProviderError):
        reserve(ledger)
    reserve(ledger, 'second', 100)
    ledger.finish('second', output_sha256=OUT)
    assert [row['state'] for row in ledger.report('job')] == ['reconciled_no_charge', 'complete']
