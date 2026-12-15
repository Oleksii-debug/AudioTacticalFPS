"""Pure content Stop must survive the handoff from canonical backup to Vault."""
from hashlib import sha256
from pathlib import Path
from threading import Event

import pytest
from carr_library import incremental_backup as incremental
from carr_library.application import LibraryApp
from carr_library.sync.vault import Vault


def inventory(root):
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


@pytest.fixture
def repository(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Immutable original')
    app.add_text(workspace, 'Original', 'Railway exact original. Україна.')
    root = tmp_path / 'repository'
    incremental.initialize_repository(root)
    return app, workspace, root


def assert_reopened(repository, token, destination, workspace, count):
    assert incremental.verify_snapshot(repository, token)['payloads_verified']
    assert incremental.restore_snapshot(repository, token, destination)['restored']
    assert len(LibraryApp(destination).search(workspace, 'Railway')) == count


@pytest.mark.parametrize('point', ['canonical-verify', 'first-chunk'])
@pytest.mark.parametrize('successor', [False, True])
def test_pure_stop_reaches_vault_publication_and_retry(repository, tmp_path, monkeypatch, point, successor):
    app, workspace, root = repository
    first = incremental.create_snapshot(app, root) if successor else None
    if successor:
        app.add_text(workspace, 'Successor', 'Railway later revision.')
    parent = first['snapshot_sha256'] if first else None
    before = inventory(root)
    event, visits = Event(), []
    original_verify = incremental.library_backup.verify_backup
    original_chunk = Vault._put_chunk

    def verified(source, *args, **kwargs):
        value = original_verify(source, *args, **kwargs)
        if point == 'canonical-verify' and Path(source).parent.name.startswith('.carr-incremental-'):
            visits.append(True)
            event.set()
        return value

    def chunk(self, *args, **kwargs):
        value = original_chunk(self, *args, **kwargs)
        if point == 'first-chunk' and not visits:
            visits.append(True)
            event.set()
        return value

    with monkeypatch.context() as patch:
        patch.setattr(incremental.library_backup, 'verify_backup', verified)
        patch.setattr(Vault, '_put_chunk', chunk)
        with pytest.raises(InterruptedError):
            incremental.create_snapshot(app, root, parent=parent,
                cancelled=lambda: False, content_cancelled=event.is_set)
    assert event.is_set() and visits == [True]
    after = inventory(root)
    assert all(after.get(name) == digest for name, digest in before.items())
    # Partial verified chunks may remain reusable, but no new completed generation.
    assert [row['snapshot_sha256'] for row in incremental.list_snapshots(root)] == ([parent] if parent else [])
    assert not list(tmp_path.glob('.carr-incremental-*'))
    if parent:
        assert_reopened(root, parent, tmp_path / 'old-reopened', workspace, 1)
    saved = incremental.create_snapshot(app, root, parent=parent)
    assert saved['published'] and saved['parent'] == parent
    assert_reopened(root, saved['snapshot_sha256'], tmp_path / 'new-reopened', workspace, 2 if parent else 1)


def test_pure_precancel_does_not_enter_resource_admission(repository, monkeypatch):
    app, _, root = repository
    before = inventory(root)
    event = Event()
    event.set()
    def forbidden(*args, **kwargs):
        pytest.fail('A pre-cancelled snapshot entered resource admission.')
    monkeypatch.setattr(incremental, '_admitted', forbidden)
    with pytest.raises(InterruptedError):
        incremental.create_snapshot(app, root, cancelled=lambda: False, content_cancelled=event.is_set)
    assert inventory(root) == before


def test_pure_stop_after_commit_retains_published_identity(repository, tmp_path, monkeypatch):
    app, workspace, root = repository
    event = Event()
    publish = Vault.publish
    def published(self, *args, **kwargs):
        result = publish(self, *args, **kwargs)
        event.set()
        return result
    with monkeypatch.context() as patch:
        patch.setattr(Vault, 'publish', published)
        result = incremental.create_snapshot(app, root, cancelled=lambda: False, content_cancelled=event.is_set)
    assert event.is_set() and result['published']
    assert_reopened(root, result['snapshot_sha256'], tmp_path / 'restored', workspace, 1)
