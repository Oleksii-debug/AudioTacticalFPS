"""Actual incremental snapshots: late Stop, commit boundary, and fresh retry."""
from hashlib import sha256
from pathlib import Path
from threading import Event

import pytest

from carr_library import incremental_backup as incremental
from carr_library.application import LibraryApp
from carr_library.library_backup import verify_backup
from carr_library.sync.vault import Vault


def _inventory(root):
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


@pytest.fixture
def repository(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Інкрементальні джерела')
    app.add_text(workspace, 'First original', 'Railway original retained unchanged.')
    root = tmp_path / 'repository'
    incremental.initialize_repository(root)
    return app, workspace, root


@pytest.fixture
def snapshot(repository):
    app, workspace, root = repository
    receipt = incremental.create_snapshot(app, root)
    return app, workspace, root, receipt


def _reopen(snapshot, tmp_path, before):
    _, workspace, root, receipt = snapshot
    token = receipt['snapshot_sha256']
    verified = incremental.verify_snapshot(root, token)
    assert verified['payloads_verified'] and verified['backup_manifest_sha256'] == receipt['backup_manifest_sha256']
    destination = tmp_path / 'fresh-restored'
    result = incremental.restore_snapshot(root, token, destination)
    assert result['restored'] and LibraryApp(destination).search(workspace, 'Railway')[0].quote == 'Railway'
    assert _inventory(root) == before


def test_stop_after_empty_head_read_is_not_reported_as_empty_success(repository, monkeypatch):
    _, _, root = repository
    before = _inventory(root)
    event = Event()
    original = Vault._head
    def stopped_head(self, **kwargs):
        value = original(self, **kwargs)
        event.set()
        return value
    with monkeypatch.context() as patch:
        patch.setattr(Vault, '_head', stopped_head)
        with pytest.raises(InterruptedError):
            incremental.list_snapshots(root, cancelled=event.is_set)
    assert event.is_set() and _inventory(root) == before
    assert incremental.list_snapshots(root) == []


def test_stop_after_last_history_manifest_requires_fresh_list(snapshot, tmp_path, monkeypatch):
    _, _, root, receipt = snapshot
    before = _inventory(root)
    event = Event()
    original = Vault._manifest
    calls = []
    def stopped_manifest(self, identity, token, **kwargs):
        value = original(self, identity, token, **kwargs)
        calls.append(identity)
        # HEAD validates its manifest first; listing reads the row once again.
        if len(calls) == 2:
            event.set()
        return value
    with monkeypatch.context() as patch:
        patch.setattr(Vault, '_manifest', stopped_manifest)
        with pytest.raises(InterruptedError):
            incremental.list_snapshots(root, cancelled=event.is_set)
    assert calls == [receipt['snapshot_sha256']] * 2 and event.is_set()
    rows = incremental.list_snapshots(root)
    assert len(rows) == 1 and rows[0]['snapshot_sha256'] == receipt['snapshot_sha256']
    assert rows[0]['payloads_verified'] is False
    _reopen(snapshot, tmp_path, before)


def test_stop_on_missing_old_parent_does_not_return_partial_history(snapshot, tmp_path, monkeypatch):
    app, workspace, root, first = snapshot
    second = incremental.create_snapshot(app, root, parent=first['snapshot_sha256'])
    (root / 'snapshots' / (first['snapshot_sha256'] + '.json')).unlink()
    before = _inventory(root)
    event = Event()
    original = Vault._manifest
    def stopped_missing(self, identity, token, **kwargs):
        try:
            return original(self, identity, token, **kwargs)
        except FileNotFoundError:
            if identity == first['snapshot_sha256']:
                event.set()
            raise
    with monkeypatch.context() as patch:
        patch.setattr(Vault, '_manifest', stopped_missing)
        with pytest.raises(InterruptedError):
            incremental.list_snapshots(root, cancelled=event.is_set)
    assert event.is_set()
    rows = incremental.list_snapshots(root)
    assert len(rows) == 1 and rows[0]['snapshot_sha256'] == second['snapshot_sha256']
    assert rows[0]['older_history_unavailable'] and not rows[0]['payloads_verified']
    _reopen((app, workspace, root, second), tmp_path, before)


@pytest.mark.parametrize('point', ['full', 'descriptor', 'cleanup', 'content-cleanup'])
def test_verify_stop_after_real_read_or_cleanup_never_reports_verified(snapshot, tmp_path, monkeypatch, point):
    _, _, root, receipt = snapshot
    before = _inventory(root)
    event = Event()
    original_full = incremental._full
    original_manifest = Vault._manifest
    original_temp = incremental.TemporaryDirectory
    full_returned = False
    late_manifest_reads = []

    def full(*args, **kwargs):
        nonlocal full_returned
        value = original_full(*args, **kwargs)
        full_returned = True
        if point == 'full':
            event.set()
        return value

    def manifest(self, identity, token, **kwargs):
        value = original_manifest(self, identity, token, **kwargs)
        if full_returned:
            late_manifest_reads.append(identity)
            if point == 'descriptor':
                event.set()
        return value

    class Temp(original_temp):
        def cleanup(self):
            super().cleanup()
            if point in ('cleanup', 'content-cleanup'):
                event.set()

    options = ({'cancelled': lambda: False, 'content_cancelled': event.is_set}
               if point == 'content-cleanup' else {'cancelled': event.is_set})
    with monkeypatch.context() as patch:
        patch.setattr(incremental, '_full', full)
        patch.setattr(Vault, '_manifest', manifest)
        patch.setattr(incremental, 'TemporaryDirectory', Temp)
        with pytest.raises(InterruptedError):
            incremental.verify_snapshot(root, receipt['snapshot_sha256'], **options)
    assert full_returned and event.is_set()
    if point == 'full':
        assert not late_manifest_reads
    else:
        assert late_manifest_reads == [receipt['snapshot_sha256']]
    assert not list(tmp_path.glob('.carr-incremental-*'))
    _reopen(snapshot, tmp_path, before)


@pytest.mark.parametrize('explicit_content', [False, True])
def test_materialize_stop_during_final_vault_root_observation_prevents_publication(
        snapshot, tmp_path, monkeypatch, explicit_content):
    _, workspace, root, receipt = snapshot
    before = _inventory(root)
    event = Event()
    original_full = incremental._full
    original_root = Vault._check_root
    full_returned = False

    def full(*args, **kwargs):
        nonlocal full_returned
        value = original_full(*args, **kwargs)
        full_returned = True
        return value

    def root_check(self):
        value = original_root(self)
        if full_returned:
            event.set()
        return value

    options = ({'cancelled': lambda: False, 'content_cancelled': event.is_set}
               if explicit_content else {'cancelled': event.is_set})
    target = tmp_path / 'ordinary-full'
    with monkeypatch.context() as patch:
        patch.setattr(incremental, '_full', full)
        patch.setattr(Vault, '_check_root', root_check)
        with pytest.raises(InterruptedError):
            incremental.materialize_snapshot(root, receipt['snapshot_sha256'], target, **options)
    assert full_returned and event.is_set() and not target.exists()
    assert not list(tmp_path.glob('.carr-incremental-*'))
    published = incremental.materialize_snapshot(root, receipt['snapshot_sha256'], target)
    assert published['published'] and verify_backup(target, receipt['backup_manifest_sha256'])
    _reopen(snapshot, tmp_path, before)


def test_materialize_late_stop_after_atomic_publication_keeps_receipt(snapshot, tmp_path, monkeypatch):
    _, _, root, receipt = snapshot
    before = _inventory(root)
    event = Event()
    publish = incremental.publish_directory_no_replace
    target = tmp_path / 'ordinary-full'
    def publish_then_stop(stage, destination):
        result = publish(stage, destination)
        assert Path(destination) == target
        event.set()
        return result
    with monkeypatch.context() as patch:
        patch.setattr(incremental, 'publish_directory_no_replace', publish_then_stop)
        published = incremental.materialize_snapshot(root, receipt['snapshot_sha256'], target,
                                                     cancelled=event.is_set)
    assert event.is_set() and published['published']
    assert verify_backup(target, published['backup_manifest_sha256'])
    _reopen(snapshot, tmp_path, before)


def test_primary_descriptor_read_failure_is_not_relabelled_as_cancelled(snapshot, tmp_path, monkeypatch):
    _, _, root, receipt = snapshot
    before = _inventory(root)
    event = Event()
    original = Vault._manifest
    failure = PermissionError('synthetic descriptor read failure')
    calls = []
    def failed(self, identity, token, **kwargs):
        calls.append(identity)
        if len(calls) == 2:
            event.set()
            raise failure
        return original(self, identity, token, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(Vault, '_manifest', failed)
        with pytest.raises(PermissionError) as error:
            incremental.list_snapshots(root, cancelled=event.is_set)
    assert error.value is failure and event.is_set()
    _reopen(snapshot, tmp_path, before)


@pytest.mark.parametrize('operation', ['list', 'verify', 'materialize'])
def test_cli_late_sigint_returns_cancelled_without_success_receipt(snapshot, tmp_path, monkeypatch, capsys, operation):
    import json
    import signal
    from carr_library import incremental_backup_cli as cli

    _, _, root, receipt = snapshot
    before = _inventory(root)
    previous = signal.getsignal(signal.SIGINT)
    target = tmp_path / 'ordinary-full'
    original_manifest = Vault._manifest
    original_full = incremental._full
    original_root = Vault._check_root
    full_returned = False
    reads = []

    def interrupt():
        assert signal.getsignal(signal.SIGINT) is not previous
        signal.raise_signal(signal.SIGINT)

    def manifest(self, identity, token, **kwargs):
        value = original_manifest(self, identity, token, **kwargs)
        reads.append(identity)
        if (operation == 'list' and len(reads) == 2
                or operation == 'verify' and full_returned):
            interrupt()
        return value

    def full(*args, **kwargs):
        nonlocal full_returned
        value = original_full(*args, **kwargs)
        full_returned = True
        return value

    def root_check(self):
        value = original_root(self)
        if operation == 'materialize' and full_returned:
            interrupt()
        return value

    args = [operation, '--repository', str(root)]
    if operation != 'list':
        args += ['--snapshot-sha256', receipt['snapshot_sha256']]
    if operation == 'materialize':
        args += ['--output', str(target)]
    with monkeypatch.context() as patch:
        patch.setattr(Vault, '_manifest', manifest)
        patch.setattr(Vault, '_check_root', root_check)
        patch.setattr(incremental, '_full', full)
        assert cli.main(args) == 2
    captured = capsys.readouterr()
    assert captured.out == '' and json.loads(captured.err)['status'] == 'cancelled'
    assert signal.getsignal(signal.SIGINT) is previous
    assert not target.exists() and not list(tmp_path.glob('.carr-incremental-*'))
    assert cli.main(args) == 0
    successful = json.loads(capsys.readouterr().out)
    if operation == 'list':
        assert not successful['payloads_verified'] and len(successful['snapshots']) == 1
    elif operation == 'verify':
        assert successful['payloads_verified']
    else:
        assert successful['published'] and verify_backup(target, receipt['backup_manifest_sha256'])
    _reopen(snapshot, tmp_path, before)
