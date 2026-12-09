"""Synthetic approval admission and actual SQLite durable reservations."""
import sqlite3

import pytest

from carr_library.providers import BudgetLedger, JobApproval, ProviderError

PROFILE = 'a' * 64
APPROVED = 'b' * 64
OTHER = 'c' * 64


class TextSubclass(str):
    pass


class AlwaysEqual(str):
    def __eq__(self, other):
        return True


class PermissiveTuple(tuple):
    def __contains__(self, item):
        return True


def approval(**changes):
    values = dict(job_id='job', profile_fingerprint=PROFILE,
                  request_hashes=(APPROVED,), budget_micros=100)
    values.update(changes)
    return JobApproval(**values)


@pytest.mark.parametrize('changes', [
    {'job_id': TextSubclass('job')},
    {'profile_fingerprint': None},
    {'profile_fingerprint': 42},
    {'profile_fingerprint': b'a' * 64},
    {'profile_fingerprint': TextSubclass(PROFILE)},
    {'request_hashes': PermissiveTuple((APPROVED,))},
    {'request_hashes': (TextSubclass(APPROVED),)},
    {'request_hashes': (AlwaysEqual(APPROVED),)},
    {'mode': AlwaysEqual('LOCAL_ONLY')},
    {'mode': TextSubclass('HYBRID')},
    {'currency': None},
    {'currency': 42},
    {'currency': b'USD'},
    {'currency': TextSubclass('USD')},
])
def test_approval_rejects_noncanonical_types(changes):
    with pytest.raises(ProviderError):
        approval(**changes)


def assert_empty(path):
    with sqlite3.connect(path) as db:
        for table in ('approval', 'operation'):
            assert db.execute(f'SELECT count(*) FROM {table}').fetchone() == (0,)


@pytest.mark.parametrize('changes,request_hash', [
    ({'request_hashes': PermissiveTuple((APPROVED,))}, OTHER),
    ({'request_hashes': (AlwaysEqual(APPROVED),)}, OTHER),
    ({}, AlwaysEqual(OTHER)),
])
def test_unauthorized_reservation_cannot_reach_sqlite(tmp_path, changes, request_hash):
    path = tmp_path / 'ledger.sqlite'
    ledger = BudgetLedger(path)
    with pytest.raises(ProviderError):
        ledger.reserve('operation', approval(**changes), request_hash, 10)
    assert_empty(path)


@pytest.mark.parametrize('identity,request_hash', [
    (TextSubclass('operation'), APPROVED),
    ('operation', TextSubclass(APPROVED)),
    ('operation', OTHER),
])
def test_direct_reservation_requires_exact_strings(tmp_path, identity, request_hash):
    path = tmp_path / 'ledger.sqlite'
    ledger = BudgetLedger(path)
    with pytest.raises(ProviderError):
        ledger.reserve(identity, approval(), request_hash, 10)
    assert_empty(path)


@pytest.mark.parametrize('mode', ['LOCAL_ONLY', 'APPROVED_REMOTE', 'HYBRID'])
@pytest.mark.parametrize('currency', ['USD', 'EUR'])
def test_valid_approval_survives_reopen(tmp_path, mode, currency):
    path = tmp_path / 'ledger.sqlite'
    ledger = BudgetLedger(path)
    ledger.reserve('operation', approval(mode=mode, currency=currency), APPROVED, 10)
    rows = BudgetLedger(path).report('job')
    assert len(rows) == 1
    assert rows[0]['request_hash'] == APPROVED
    assert rows[0]['estimate_micros'] == 10
    assert rows[0]['state'] == 'reserved'
    with pytest.raises(ProviderError):
        ledger.reserve('another', approval(mode=mode, currency=currency), APPROVED, 10)
