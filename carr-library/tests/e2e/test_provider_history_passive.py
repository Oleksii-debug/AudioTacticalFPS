"""Passive journal reads and atomic reconciliation of synthetic local records."""
from contextlib import contextmanager, closing
import sqlite3

import pytest

from carr_library.application import LibraryApp
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.provider_history import ProviderHistory
from carr_library.providers import ProviderError
from tests.e2e.test_provider_history_binding_review import operation, current


def files(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob('*') if path.is_file()}


def test_empty_history_view_creates_no_database_or_state(tmp_path):
    root = tmp_path / 'empty-library'
    root.mkdir()
    before = files(root)
    assert ProviderHistory(root).records() == []
    assert files(root) == before
    assert not (root / 'api-operations.sqlite').exists()
    assert not (root / 'state').exists()


def test_restored_history_is_readable_without_new_authority_or_changed_bytes(operation, tmp_path):
    case = operation()
    app = LibraryApp(case.root)
    app.create_workspace('Synthetic history backup')
    backup = tmp_path / 'history-backup'
    checksum = create_backup(app, backup)
    verify_backup(backup, checksum)
    restored = restore_backup(backup, tmp_path / 'restored-library', checksum)
    before = files(restored)
    assert 'api-operations.sqlite' not in before
    history = ProviderHistory(restored)
    row, = history.records()
    assert row['state'] == 'uncertain'
    assert not row['original_ledger'] and not row['can_reconcile']
    assert files(restored) == before
    with pytest.raises(ProviderError, match='read-only'):
        history.reconcile_no_charge(case.operation, confirmed=True,
                                    expected_context_sha256=case.context_sha256)
    assert not (restored / 'api-operations.sqlite').exists()
    assert current(case)[-1] == 'uncertain'


def test_current_history_read_does_not_initialize_or_migrate_existing_ledger(operation):
    case = operation()
    # This operation predates any translation receipt. Passive inspection must
    # not run BudgetLedger's initializer or manufacture its optional table.
    with closing(sqlite3.connect(case.ledger.path)) as db:
        with db:
            db.execute('DROP TABLE translation_receipt')
    before = files(case.root)
    row, = ProviderHistory(case.root).records()
    assert row['state'] == 'uncertain' and row['original_ledger'] and row['can_reconcile']
    assert files(case.root) == before
    with closing(sqlite3.connect(case.ledger.path)) as db:
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='translation_receipt'").fetchall()


def test_reconciliation_checks_binding_after_the_actual_operation_lock(operation, monkeypatch):
    case = operation()
    guard = case.ledger._operation_guard
    original_history = case.history.path.read_bytes()

    @contextmanager
    def changed_before_guard_yields(identity):
        with guard(identity):
            with closing(sqlite3.connect(case.ledger.path)) as db:
                with db:
                    db.execute('UPDATE operation SET request_hash=? WHERE id=?',
                               ('f' * 64, case.operation))
            yield

    monkeypatch.setattr(case.ledger, '_operation_guard', changed_before_guard_yields)
    with pytest.raises(ProviderError):
        case.history.reconcile_no_charge(case.operation, confirmed=True,
                                        expected_context_sha256=case.context_sha256)
    assert current(case) == (case.approval.job_id, 'f' * 64, 100, 'uncertain')
    assert case.history.path.read_bytes() == original_history
