"""Actual public maintenance orchestration over current signed and setup owners.

Only the Windows registry/setup and protected vault are the existing disclosed
portable fixtures. TUF, archives, databases, native locks, backup and recovery
execute normally. These source cases do not claim actual Windows setup or V5-to-V6 acceptance.
"""
from contextlib import closing
from hashlib import sha256
import importlib.util
import json
import os
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.installation_lease import installation_lease
from carr_library.library_backup import restore_backup
from carr_library.application import LibraryApp
from carr_library.storage.revisions import Storage
from carr_library.operations import ResourceBroker, ResourceRequest
from carr_library.security import maintenance as entry
from carr_library.security._files import TrustError, json_bytes
from carr_library.security.anchors import AnchorUnavailable
from carr_library.security.updates import UpdateCancelled
from carr_library.security.managed_installation import ManagedUpdateTransaction
from .test_managed_installation import managed, maintenance, _assert_original


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def configured(managed, repository, tmp_path, monkeypatch):
    d = managed
    bootstrap = tmp_path / 'reviewed-root.json'
    bootstrap.write_bytes(repository.bootstrap)
    cache = tmp_path / 'external-entry-cache'
    anchors = []
    def anchor(reference, binding, *, product, profile_id):
        assert reference == 'carr/provider/entry-test/' + '1' * 32
        assert profile_id == 'entry-test' and product == d.tx.policy.product
        assert binding == sha256(str(d.root).encode('utf-8')).hexdigest()
        anchors.append((reference, binding))
        return d.anchor
    def adapter(owner):
        assert owner is maintenance
        return d.adapter
    monkeypatch.setattr(entry, 'WindowsVaultAnchor', anchor)
    monkeypatch.setattr(entry, 'WindowsManagedSetupAdapter', adapter)
    options = dict(program=d.root, data=d.app.root, recovery=d.tx.work,
                   repository=repository.root, bootstrap=bootstrap,
                   bootstrap_sha256=sha256(repository.bootstrap).hexdigest(),
                   product=d.tx.policy.product, channel=d.tx.policy.channel,
                   current_build=1, cache=cache, target=repository.target_path,
                   anchor_profile='entry-test', anchor_reference='carr/provider/entry-test/' + '1' * 32,
                   maintenance=maintenance, package_sha256=d.package.release.sha256)
    return SimpleNamespace(data=d, options=options, bootstrap=bootstrap, cache=cache,
                           anchors=anchors, repository=repository)


def invoke(value, action='apply', **changes):
    options = dict(value.options, **changes)
    if action == 'recover':
        options.pop('package_sha256')
    return entry.run_maintenance(action, **options)


def cli(value, action='apply', **changes):
    options = dict(value.options, **changes)
    options.pop('maintenance')
    if action == 'recover':
        options.pop('package_sha256')
    args = [action]
    for key, item in options.items():
        args.extend(['--' + key.replace('_', '-'), str(item)])
    return entry.main(args, maintenance=maintenance)


def test_public_cli_applies_real_signed_target_and_preserves_actual_backup_and_original(
        configured, tmp_path, capsys):
    value, d = configured, configured.data
    before = d.app.database.read_bytes()
    assert cli(value) == 0
    report = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert report['schema'] == 'carr-managed-maintenance/1'
    assert report['operation'] == 'apply' and report['status'] == 'complete'
    assert report['layout'] == 'standard-setup' and report['data_retargeted'] is False
    assert report['bootstrap_sha256'] == value.options['bootstrap_sha256']
    assert report['source_kind'] == 'local' and report['target'] == value.repository.target_path
    assert report['reviewed_package_sha256'] == d.package.release.sha256
    assert d.anchor.load().sequence == 2 and value.anchors
    assert (d.root / 'app/version.txt').read_text() == '3.2.0'
    assert maintenance.inventory(Path(report['previous']) / 'app') == d.old_files
    restored = LibraryApp(restore_backup(Path(report['backup']), tmp_path / 'fresh-restored',
                                        report['backup_sha256']))
    row = restored.search(d.workspace, 'Ukrainian')[0]
    assert restored.copy(d.workspace, row.ref, row.revision, 'quote') == 'Ukrainian'
    assert restored.assets.resolve(d.book['asset']).read_bytes() == d.app.assets.resolve(d.book['asset']).read_bytes()
    assert d.app.database.read_bytes() == before
    assert ResourceBroker.for_app(d.app.root).snapshot()['leases'] == []


@pytest.mark.parametrize('field', ['bootstrap_sha256', 'package_sha256'])
def test_reviewed_digest_mismatch_cannot_activate_or_change_existing_program(configured, field, monkeypatch):
    def no_library_binding(*args, **kwargs):
        pytest.fail('A refused signed selection cannot bind the live library.')
    monkeypatch.setattr(entry, 'open_existing_library', no_library_binding)
    with pytest.raises((TrustError, ValueError), match='Bootstrap trust|changed after review'):
        invoke(configured, **{field: 'f' * 64})
    d = configured.data
    assert d.adapter.started == 0 and not d.tx.journal.exists()
    _assert_original(d)
    if field == 'bootstrap_sha256':
        assert not configured.anchors and not configured.cache.exists()


def test_missing_protected_anchor_does_not_provision_or_download(configured, monkeypatch):
    def missing():
        raise AnchorUnavailable('Actual protected state is absent.')
    monkeypatch.setattr(configured.data.anchor, 'load', missing)
    with pytest.raises(AnchorUnavailable, match='absent'):
        invoke(configured)
    assert not configured.cache.exists()
    assert configured.data.adapter.started == 0 and not configured.data.tx.journal.exists()
    assert (configured.data.root / 'app/version.txt').read_text() == '3.1.0'


def test_public_entry_refuses_actual_running_installed_application(configured):
    d = configured.data
    with installation_lease(d.root):
        with pytest.raises(RuntimeError, match='Close Resonance'):
            invoke(configured)
        assert d.adapter.started == 0 and not d.tx.journal.exists()
    _assert_original(d)


def test_public_entry_refuses_actual_library_reservation_without_releasing_it(configured):
    d = configured.data
    broker = ResourceBroker.for_app(d.app.root)
    with broker.reserve(ResourceRequest(cpu_slots=1), operation_id='real-library-owner') as lease:
        with pytest.raises(TrustError, match='Finish current library operations'):
            invoke(configured)
        assert lease._lock.held and not lease._released
        assert broker.snapshot()['leases'][0]['id'] == lease.id
        assert d.adapter.started == 0
    _assert_original(d)


def test_cancelled_public_entry_never_creates_transfer_or_activation(configured):
    with pytest.raises(UpdateCancelled):
        invoke(configured, cancelled=lambda: True)
    assert not configured.cache.exists() and not configured.anchors
    assert configured.data.adapter.started == 0 and not configured.data.tx.journal.exists()


def test_public_cli_rolls_back_actual_wrapper_health_failure_and_can_report_recovery(configured, capsys):
    d = configured.data
    d.adapter.failure = 'health'
    with pytest.raises(TrustError, match='health'):
        cli(configured)
    _assert_original(d)
    assert json.loads(d.tx.journal.read_bytes())['phase'] == 'rolled-back'
    d.adapter.failure = None
    assert cli(configured, 'recover') == 0
    record = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert record['operation'] == 'recover' and record['status'] == 'rolled-back'
    _assert_original(d)


def test_public_recovery_finishes_genuinely_committed_anchor_without_replaying_download(
        configured, monkeypatch):
    d = configured.data
    actual_write = ManagedUpdateTransaction._write
    def interrupt_final(transaction, record, phase):
        if phase == 'complete':
            raise OSError('Interrupted actual final journal publication.')
        return actual_write(transaction, record, phase)
    with monkeypatch.context() as patch:
        patch.setattr(ManagedUpdateTransaction, '_write', interrupt_final)
        with pytest.raises(OSError, match='final journal'):
            invoke(configured)
    assert d.anchor.load().sequence == 2 and (d.root / 'app/version.txt').read_text() == '3.2.0'
    def refuse_network_or_download(*args, **kwargs):
        pytest.fail('Journal recovery cannot instantiate a transfer client.')
    with monkeypatch.context() as patch:
        patch.setattr(entry, 'LocalRepositoryClient', refuse_network_or_download)
        missing_repository = configured.cache.parent / 'removed-local-repository'
        missing_cache = configured.cache.parent / 'unused-recovery-cache'
        result = invoke(configured, 'recover', repository=missing_repository, cache=missing_cache)
        assert not missing_repository.exists() and not missing_cache.exists()
    assert result['status'] == 'complete'
    assert json.loads(d.tx.journal.read_bytes())['phase'] == 'complete'
    assert d.anchor.load().sequence == 2


def test_public_recovery_restores_actual_missing_app_gap_under_the_same_native_guards(
        configured, monkeypatch):
    d = configured.data
    d.adapter.failure = 'after-old-move'
    def defer_rollback(*args, **kwargs):
        raise RuntimeError('Interrupted before the original rollback owner returned.')
    with monkeypatch.context() as patch:
        patch.setattr(ManagedUpdateTransaction, '_rollback', defer_rollback)
        with pytest.raises(RuntimeError, match='rollback owner'):
            invoke(configured)
    assert not (d.root / 'app').exists()
    d.adapter.failure = None
    assert invoke(configured, 'recover')['status'] == 'rolled-back'
    _assert_original(d)


def test_recovery_does_not_accept_a_new_package_approval(configured):
    with pytest.raises(TrustError, match='existing journal'):
        entry.run_maintenance('recover', **configured.options)


@pytest.mark.parametrize('changed', ['data', 'recovery'])
def test_public_entry_refuses_overlapping_destinations_before_transfer(configured, changed):
    with pytest.raises(TrustError, match='separate'):
        invoke(configured, **{changed: configured.data.root})
    assert not configured.cache.exists() and not configured.anchors
    _assert_original(configured.data)


def test_public_entry_requires_existing_research_without_creating_an_empty_library(configured, tmp_path):
    missing = tmp_path / 'not-an-existing-library'
    with pytest.raises(TrustError, match='does not exist'):
        invoke(configured, data=missing)
    assert not missing.exists() and not configured.cache.exists()


@pytest.mark.parametrize('selection', ['unknown-migration', True, 5])
def test_unknown_migration_selection_is_refused_before_local_transfer_or_library_binding(
        configured, monkeypatch, selection):
    def forbidden(*args, **kwargs):
        pytest.fail('Unknown migration must not instantiate the local client or bind a library.')
    monkeypatch.setattr(entry, 'LocalRepositoryClient', forbidden)
    monkeypatch.setattr(entry, 'open_existing_library', forbidden)
    with pytest.raises(TrustError, match='explicit supported'):
        invoke(configured, data_migration=selection)
    assert not configured.cache.exists() and not configured.anchors
    assert configured.data.adapter.started == 0 and not configured.data.tx.journal.exists()
    _assert_original(configured.data)


def test_v5_without_explicit_migration_is_refused_before_any_writable_admission(
        configured, tmp_path, monkeypatch):
    root = tmp_path / 'actual-unselected-V5'
    root.mkdir()
    (root / 'originals').mkdir()
    database = root / 'library.sqlite'
    with closing(Storage(database, schema_version=5)):
        pass
    before = database.read_bytes()
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 5
    called = []
    actual_download = entry.LocalRepositoryClient.download
    def selected_download(*args, **kwargs):
        result = actual_download(*args, **kwargs)
        called.append(result.release.sha256)
        return result
    def no_writable_admission(*args, **kwargs):
        pytest.fail('A V5 library without the explicit selector cannot enter writable maintenance.')
    monkeypatch.setattr(entry.LocalRepositoryClient, 'download', selected_download)
    monkeypatch.setattr(entry, '_idle_library', no_writable_admission)
    monkeypatch.setattr(LibraryApp, '__init__', no_writable_admission)
    with pytest.raises(ValueError, match='schema'):
        invoke(configured, data=root)
    assert called == [configured.data.package.release.sha256]
    assert database.read_bytes() == before
    assert sorted(path.name for path in root.iterdir()) == ['library.sqlite', 'originals']
    assert configured.data.adapter.started == 0 and not configured.data.tx.journal.exists()
    assert configured.data.anchor.load().sequence == 1
    assert maintenance.inventory(configured.data.root / 'app') == configured.data.old_files


@pytest.mark.parametrize('option', ['--configuration', '--application-handoff', '--network-timeout'])
def test_public_parser_rejects_unavailable_activation_and_remote_surfaces(
        configured, capsys, option):
    options = dict(configured.options)
    options.pop('maintenance')
    args = ['apply']
    for key, item in options.items():
        args.extend(['--' + key.replace('_', '-'), str(item)])
    args.extend([option, 'unreviewed'])
    with pytest.raises(SystemExit) as stopped:
        entry.main(args, maintenance=maintenance)
    assert stopped.value.code == 2
    diagnostic = capsys.readouterr().err
    assert 'Invalid maintenance arguments.' in diagnostic and option not in diagnostic
    assert 'unreviewed' not in diagnostic
    assert not configured.cache.exists() and not configured.anchors
    assert configured.data.adapter.started == 0 and not configured.data.tx.journal.exists()
    _assert_original(configured.data)
