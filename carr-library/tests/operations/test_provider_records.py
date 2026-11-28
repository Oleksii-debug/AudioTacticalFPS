"""The shared view reads actual provider ledger rows without constructing a provider."""
from hashlib import sha256
import json
import os
import sqlite3
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.operations import OperationFacade
from carr_library.operations.models import ResourceStateError
from carr_library.operations.provider_records import read_rows
from carr_library.providers import BudgetLedger, JobApproval

REQUEST = 'b' * 64
RESPONSE = 'c' * 64


def reserve(app, *, operation=None):
    ledger = BudgetLedger(app.root / 'api-operations.sqlite')
    approval = JobApproval(uuid4().hex, 'a' * 64, (REQUEST,), budget_micros=1000)
    operation = operation or uuid4().hex
    ledger.reserve(operation, approval, REQUEST, 25)
    return ledger, approval, operation


@pytest.mark.parametrize('state', [
    'reserved', 'cancelled_before_send', 'complete', 'uncertain', 'reconciled_no_charge'])
def test_existing_ledger_states_are_projected_without_retry_reconciliation_or_new_store(tmp_path, monkeypatch, state):
    import carr_library.providers as providers
    app = LibraryApp(tmp_path / 'library')
    ledger, approval, operation = reserve(app)
    if state == 'cancelled_before_send':
        ledger.cancel_before_send(operation)
    elif state == 'complete':
        ledger.finish(operation, output_sha256=RESPONSE)
    elif state == 'uncertain':
        ledger.finish(operation)
    elif state == 'reconciled_no_charge':
        ledger.reconcile_no_charge(operation, confirmed=True)
    original = ledger.report(approval.job_id)[0]
    before = ledger.path.read_bytes()
    names = sorted(str(path.relative_to(app.root)) for path in app.root.rglob('*'))
    def forbidden(*args, **kwargs):
        pytest.fail('Read-only shared view constructed a ledger, gateway or vault.')
    for cls in (providers.BudgetLedger, providers.ProviderGateway, providers.WindowsCredentialVault):
        monkeypatch.setattr(cls, '__init__', forbidden)
    facade = OperationFacade(app)
    view = facade.get('provider', operation)
    record = facade.record('provider', operation)
    assert view.status == record.state == state and view.controls == ()
    assert record.parent_job_id == 'provider-job:' + approval.job_id
    assert record.request_sha256 == REQUEST and record.adapter.model_id is None
    assert record.settings_sha256 is None and record.created is None and record.updated is None
    assert dict(record.budget) == {'reserved_estimate_micros': 25}
    assert 'approved_total_budget' in record.unavailable_fields
    canonical = json.dumps(original, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')
    assert record.checkpoint_encoding == 'canonical_owner_row'
    assert record.checkpoint_sha256 == sha256(canonical).hexdigest()
    assert record.verification == 'recorded_metadata_only'
    if state == 'complete':
        assert record.artifacts[0].sha256 == RESPONSE and record.artifacts[0].bytes is None
    else:
        assert record.artifacts == ()
    if state == 'uncertain':
        assert record.error_category == 'review_required'
    assert any(row.key == record.key for row in facade.list())
    with pytest.raises(ValueError, match='does not expose'):
        facade.control('provider', operation, 'cancel')
    assert ledger.path.read_bytes() == before
    assert sorted(str(path.relative_to(app.root)) for path in app.root.rglob('*')) == names
    assert not (app.root / 'runtime').exists()


def test_translation_chunk_identity_is_preserved_as_existing_parent_operation(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    selected = uuid4().hex + '_12'
    _, approval, operation = reserve(app, operation=selected)
    record = OperationFacade(app).record('provider', operation)
    assert record.id == selected and record.parent_job_id == 'provider-job:' + approval.job_id
    assert record.workspace_id is None and record.project_id is None


def test_missing_ledger_and_unknown_operation_are_not_created_by_reading(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    assert read_rows(app.root) == ()
    assert OperationFacade(app).list() == ()
    with pytest.raises(ValueError, match='no saved ledger'):
        OperationFacade(app).record('provider', uuid4().hex)
    assert not (app.root / 'api-operations.sqlite').exists()
    ledger, _, _ = reserve(app)
    before = ledger.path.read_bytes()
    with pytest.raises(ValueError, match='not in'):
        OperationFacade(app).record('provider', uuid4().hex)
    assert ledger.path.read_bytes() == before


@pytest.mark.parametrize('column,value', [
    ('state', 'pretend-complete'), ('state', 'PRIVATE /diagnostic/source'),
    ('request_hash', 'PRIVATE key'), ('request_hash', 'f' * 63),
    ('estimate_micros', -1), ('estimate_micros', 1.5),
    ('estimate_micros', 10**12 + 1), ('job', '../private'),
    ('output_sha256', RESPONSE), ('id', 'x' * 101)])
def test_malformed_existing_rows_are_refused_without_returning_private_values(tmp_path, column, value):
    app = LibraryApp(tmp_path / 'library')
    ledger, _, operation = reserve(app)
    with sqlite3.connect(ledger.path) as db:
        db.execute('UPDATE operation SET ' + column + '=?', (value,))
    before = ledger.path.read_bytes()
    with pytest.raises(ValueError) as error:
        read_rows(app.root)
    assert 'PRIVATE' not in str(error.value) and '../private' not in str(error.value)
    assert ledger.path.read_bytes() == before


def test_view_in_place_of_operation_table_and_oversized_cells_are_not_interpreted(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    ledger, _, _ = reserve(app)
    with sqlite3.connect(ledger.path) as db:
        db.execute('ALTER TABLE operation RENAME TO old_operation')
        db.execute('CREATE VIEW operation AS SELECT * FROM old_operation')
    with pytest.raises(ValueError, match='operation table'):
        read_rows(app.root)
    with sqlite3.connect(ledger.path) as db:
        db.execute('DROP VIEW operation')
        db.execute('ALTER TABLE old_operation RENAME TO operation')
        db.execute('UPDATE operation SET id=?', ('PRIVATE' * 10000,))
    with pytest.raises(ValueError) as error:
        read_rows(app.root)
    assert 'PRIVATE' not in str(error.value)


def test_row_byte_and_time_limits_are_finite_and_cancellation_wins(tmp_path, monkeypatch):
    import carr_library.operations.provider_records as module
    app = LibraryApp(tmp_path / 'library')
    ledger, _, _ = reserve(app)
    reserve(app)
    before = ledger.path.read_bytes()
    with pytest.raises(ResourceStateError, match='discovery'):
        read_rows(app.root, maximum=1)
    monkeypatch.setattr(module, '_MAX_BYTES', 1)
    with pytest.raises(ResourceStateError, match='byte'):
        read_rows(app.root)
    monkeypatch.setattr(module, '_MAX_BYTES', 256 * 1024**2)
    monkeypatch.setattr(module, '_MAX_SECONDS', -1)
    with pytest.raises(ResourceStateError, match='time'):
        read_rows(app.root)
    with pytest.raises(InterruptedError):
        read_rows(app.root, cancelled=lambda: True)
    assert ledger.path.read_bytes() == before


def test_aliased_or_locked_ledger_is_refused_and_its_owner_keeps_the_lock(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    ledger, _, _ = reserve(app)
    alias = tmp_path / 'alias.sqlite'
    os.link(ledger.path, alias)
    with pytest.raises(ValueError):
        read_rows(app.root)
    alias.unlink()
    connection = sqlite3.connect(ledger.path)
    try:
        connection.execute('BEGIN EXCLUSIVE')
        with pytest.raises(ValueError, match='read-only'):
            read_rows(app.root)
        assert connection.in_transaction
    finally:
        connection.rollback()
        connection.close()


@pytest.mark.parametrize('identity', ['../secret', 'x' * 101, '', "x';DELETE", 'has space'])
def test_provider_identity_cannot_become_a_path_or_query(tmp_path, identity):
    app = LibraryApp(tmp_path / 'library')
    with pytest.raises(ValueError, match='identity'):
        read_rows(app.root, selected=identity)
    assert not (app.root / 'api-operations.sqlite').exists()


def test_record_current_root_binding_applies_to_provider_rows(tmp_path):
    first, second = LibraryApp(tmp_path / 'first'), LibraryApp(tmp_path / 'second')
    _, _, operation = reserve(first)
    facade = OperationFacade(first)
    first.root = second.root
    with pytest.raises(ResourceStateError, match='changed'):
        facade.record('provider', operation)
    assert not (second.root / 'api-operations.sqlite').exists()



def test_saved_provider_operation_and_actual_live_reservation_share_identity(tmp_path):
    from carr_library.operations import ResourceBroker, ResourceLimits, ResourceRequest
    app = LibraryApp(tmp_path / 'library')
    ledger, _, operation = reserve(app)
    before = ledger.path.read_bytes()
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(min_free_disk_bytes=0))
    facade = OperationFacade(app, broker=broker)
    with broker.reserve(ResourceRequest(), operation_id='provider:' + operation, timeout=0):
        view = facade.get('provider', operation)
        assert view.live is True and view.status == 'reserved'
        record = facade.record('provider', operation)
        assert record.key == view.key
        assert facade.resources()['leases'][0]['operation_id'] == record.key
    assert ledger.path.read_bytes() == before and broker.snapshot()['leases'] == []
