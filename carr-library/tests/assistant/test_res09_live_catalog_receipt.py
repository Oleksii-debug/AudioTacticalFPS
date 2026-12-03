"""Live cache admission with an actual SQLite ledger; other boundaries controlled.

No network, credential lookup, model or full application startup is involved.
The ordinary cache shape and typed request are independently covered elsewhere.
"""
import json
import sqlite3
from types import SimpleNamespace

import pytest
from carr_library.assistant import translation as mod
from carr_library.providers import BudgetLedger, JobApproval

OPERATION = 'a' * 32
REQUEST = 'b' * 64
RESPONSE = 'c' * 64
PROVIDERS = ('libretranslate-local', 'google-translation-v2', 'google-translation-v3')


@pytest.fixture(params=PROVIDERS)
def live_cache(tmp_path, monkeypatch, request):
    provider = request.param
    local = provider == 'libretranslate-local'
    profile = SimpleNamespace(provider=provider, local=local, id='p', fingerprint='d'*64,
                              endpoint='reviewed-endpoint', model='reviewed-model')
    path = tmp_path / 'languages.json'
    ledger = BudgetLedger(tmp_path / 'api-operations.sqlite')
    approval = JobApproval(OPERATION, profile.fingerprint, (REQUEST,), budget_micros=0,
                           max_calls=1, mode='LOCAL_ONLY' if local else 'APPROVED_REMOTE',
                           allow_loopback=local)
    ledger.reserve(OPERATION, approval, REQUEST, 0)
    ledger.finish(OPERATION, output_sha256=RESPONSE)
    value = {'profile_id': profile.id, 'profile_fingerprint': profile.fingerprint,
             'schema': mod._cache_schema(profile), 'endpoint': profile.endpoint, 'model': profile.model,
             'request_hash': REQUEST, 'operation_id': OPERATION, 'response_sha256': RESPONSE,
             'languages': [{'language': 'en'}, {'language': 'uk'}]}
    path.write_text(json.dumps(value), encoding='utf-8')
    service = mod.TranslationService.__new__(mod.TranslationService)
    service._current_profile = lambda p: p
    service._languages_path = lambda p: path
    service.gateway = SimpleNamespace(ledger=ledger)
    def validated(record, *, profile_id):
        assert profile_id == record['profile_id'] == profile.id
        return record
    def typed_request(selected, *, operation):
        assert selected is profile and operation == 'languages'
        return SimpleNamespace(fingerprint=lambda p: REQUEST)
    monkeypatch.setattr(mod, 'validate_language_cache', validated)
    monkeypatch.setattr(mod, 'translation_request', typed_request)
    return SimpleNamespace(service=service, profile=profile, path=path, ledger=ledger, value=value,
                           approval=approval)


def test_exact_live_catalog_read_is_idempotent(live_cache):
    rig = live_cache
    original = rig.path.read_bytes()
    operations = rig.ledger.report(OPERATION)
    for _ in range(3):
        assert rig.service.languages(rig.profile) == tuple(rig.value['languages'])
    assert rig.ledger.report(OPERATION) == operations
    assert rig.path.read_bytes() == original


@pytest.mark.parametrize('defect', ['deleted', 'wrong_id', 'wrong_job', 'request_hash', 'response_hash',
    'missing_response', 'reserved', 'uncertain', 'cancelled_before_send', 'reconciled_no_charge',
    'nonzero_estimate', 'extra_operation'])
def test_stale_live_catalog_receipt_fails_before_use(live_cache, defect):
    rig = live_cache
    # Deliberate synthetic corruption after a real completed reservation.
    with sqlite3.connect(rig.ledger.path) as db:
        if defect == 'deleted':
            db.execute('DELETE FROM operation WHERE id=?', (OPERATION,))
        elif defect == 'extra_operation':
            db.execute('INSERT INTO operation VALUES(?,?,?,?,?,?)',
                       ('extra', OPERATION, REQUEST, 0, 'cancelled_before_send', None))
        else:
            column, value = {
                'wrong_id': ('id', 'e'*32), 'wrong_job': ('job', 'f'*32),
                'request_hash': ('request_hash', 'e'*64), 'response_hash': ('output_sha256', 'e'*64),
                'missing_response': ('output_sha256', None), 'reserved': ('state', 'reserved'),
                'uncertain': ('state', 'uncertain'), 'cancelled_before_send': ('state', 'cancelled_before_send'),
                'reconciled_no_charge': ('state', 'reconciled_no_charge'), 'nonzero_estimate': ('estimate_micros', 1),
            }[defect]
            # column is a fixed fixture mapping, not input.
            db.execute(f'UPDATE operation SET {column}=? WHERE id=?', (value, OPERATION))
    before = rig.path.read_bytes()
    with sqlite3.connect(rig.ledger.path) as db:
        prior = db.execute('SELECT * FROM operation ORDER BY id').fetchall()
    with pytest.raises(ValueError, match='refresh languages'):
        rig.service.languages(rig.profile)
    assert rig.path.read_bytes() == before
    with sqlite3.connect(rig.ledger.path) as db:
        assert db.execute('SELECT * FROM operation ORDER BY id').fetchall() == prior


@pytest.mark.parametrize('field,value', [('operation_id', 'e'*32), ('response_sha256', 'e'*64)])
def test_cache_cannot_claim_a_different_discovery_receipt(live_cache, field, value):
    rig = live_cache
    rig.value[field] = value
    rig.path.write_text(json.dumps(rig.value), encoding='utf-8')
    operations = rig.ledger.report(OPERATION)
    before = rig.path.read_bytes()
    with pytest.raises(ValueError, match='refresh languages'):
        rig.service.languages(rig.profile)
    assert rig.path.read_bytes() == before
    assert rig.ledger.report(OPERATION) == operations


def test_fresh_discovery_receipt_restores_catalog_without_reusing_old_operation(live_cache):
    rig = live_cache
    with sqlite3.connect(rig.ledger.path) as db:
        db.execute('DELETE FROM operation WHERE id=?', (OPERATION,))
    with pytest.raises(ValueError, match='refresh languages'):
        rig.service.languages(rig.profile)
    # Simulate the separately approved fresh discovery's ledger completion and
    # cache commit. This does not claim to execute the discovery gateway itself.
    new_id, new_response = 'e'*32, 'f'*64
    approval = JobApproval(new_id, rig.profile.fingerprint, (REQUEST,), budget_micros=0,
                           max_calls=1, mode=rig.approval.mode, allow_loopback=rig.profile.local)
    rig.ledger.reserve(new_id, approval, REQUEST, 0)
    rig.ledger.finish(new_id, output_sha256=new_response)
    rig.value.update(operation_id=new_id, response_sha256=new_response)
    rig.path.write_text(json.dumps(rig.value), encoding='utf-8')
    assert rig.service.languages(rig.profile) == tuple(rig.value['languages'])
    assert rig.ledger.report(OPERATION) == []
    assert len(rig.ledger.report(new_id)) == 1
