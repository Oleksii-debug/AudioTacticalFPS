"""Deterministic catalog races at the typed voice snapshot boundary.

The controlled store exposes the real snapshot interface; file inventory,
renames, hashes and cancellation use the production backup module.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import errno
import json
from pathlib import Path

import pytest

from carr_library.audio import voice_profile_backup as backup


REFERENCE = 'a' * 32 + '.wav'
ORPHAN = 'b' * 32 + '.wav'


@dataclass(frozen=True)
class Snapshot:
    revision: int
    profiles: tuple
    sha256: str | None


class ControlledStore:
    def __init__(self, root):
        self.library_root = Path(root)
        self.root = self.library_root / 'state/studio/voice-profiles'
        self.path = self.root / 'profiles.json'

    def snapshot(self):
        if not self.path.exists():
            return Snapshot(0, (), None)
        raw = self.path.read_bytes()
        value = json.loads(raw)
        return Snapshot(value['revision'], tuple(value['profiles']), sha256(raw).hexdigest())

    def _verified_version(self, row, cancelled):
        backup._cancel(cancelled)
        reference = row['reference']
        assert sha256((self.root / reference['filename']).read_bytes()).hexdigest() == reference['sha256']

    @contextmanager
    def writer(self, *, create, cancelled):
        backup._cancel(cancelled)
        yield


def write_catalog(store, *, deleted=False, revision=1):
    ref = {'filename': REFERENCE, 'sha256': sha256(b'owned reference').hexdigest()}
    profile = {'versions': [] if deleted else [{'reference': ref}],
               'pending_delete': [ref] if deleted else []}
    store.path.write_text(json.dumps({'revision': revision, 'profiles': [profile]}), encoding='utf-8')


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(backup, 'VoiceProfileStore', ControlledStore)
    store = ControlledStore(tmp_path)
    store.root.mkdir(parents=True)
    (store.root / REFERENCE).write_bytes(b'owned reference')
    (store.root / ORPHAN).write_bytes(b'inert orphan')
    write_catalog(store)
    return store


@pytest.mark.parametrize('operation', ['inventory', 'validate', 'guard'])
def test_pre_cancel_never_constructs_store(tmp_path, monkeypatch, operation):
    def forbidden(*args, **kwargs):
        pytest.fail('A cancelled operation touched the store')
    monkeypatch.setattr(backup, 'VoiceProfileStore', forbidden)
    with pytest.raises(InterruptedError):
        if operation == 'inventory':
            backup.state_paths(tmp_path, cancelled=lambda: True)
        elif operation == 'validate':
            backup.validate_state_tree(None, tmp_path, cancelled=lambda: True)
        else:
            with backup.snapshot_guard(tmp_path, cancelled=lambda: True):
                pytest.fail('Cancelled guard yielded')


def test_revocation_during_inventory_never_returns_deleted_copy(store, monkeypatch):
    original = backup._regular
    changed = False
    def mutate(path):
        nonlocal changed
        if not changed and path.name == REFERENCE:
            changed = True
            write_catalog(store, deleted=True, revision=2)
        return original(path)
    monkeypatch.setattr(backup, '_regular', mutate)
    with pytest.raises(ValueError, match='catalog changed'):
        backup.state_paths(store.library_root)
    assert changed and (store.root / REFERENCE).read_bytes() == b'owned reference'
    assert {p.name for p in backup.state_paths(store.library_root)} == {'profiles.json', ORPHAN}


def test_catalog_disappearance_after_initial_snapshot(store, monkeypatch):
    original = ControlledStore.snapshot
    def remove(self):
        value = original(self)
        if self.path.exists():
            self.path.rename(self.root.parent / 'retained-catalog.json')
        return value
    monkeypatch.setattr(ControlledStore, 'snapshot', remove)
    with pytest.raises(ValueError, match='catalog changed'):
        backup.state_paths(store.library_root)
    assert (store.root.parent / 'retained-catalog.json').exists()


def test_catalog_creation_after_initial_snapshot(store, monkeypatch):
    store.path.unlink()
    original = ControlledStore.snapshot
    def create(self):
        value = original(self)
        if not self.path.exists():
            write_catalog(self)
        return value
    monkeypatch.setattr(ControlledStore, 'snapshot', create)
    with pytest.raises(ValueError, match='catalog changed'):
        backup.state_paths(store.library_root)


def test_namespace_disappearance_after_snapshot(store, monkeypatch):
    original = ControlledStore.snapshot
    def move(self):
        value = original(self)
        if self.root.exists():
            self.root.rename(self.root.with_name('retained-voice-profiles'))
        return value
    monkeypatch.setattr(ControlledStore, 'snapshot', move)
    with pytest.raises(ValueError, match='catalog disappeared'):
        backup.state_paths(store.library_root)
    assert (store.root.with_name('retained-voice-profiles') / REFERENCE).exists()


def test_catalog_change_during_reference_validation(store, monkeypatch):
    original = ControlledStore._verified_version
    def mutate(self, row, cancelled):
        original(self, row, cancelled)
        write_catalog(self, deleted=True, revision=2)
    monkeypatch.setattr(ControlledStore, '_verified_version', mutate)
    with pytest.raises(ValueError, match='catalog changed'):
        backup.validate_state_tree(None, store.library_root)


def test_guard_does_not_yield_when_cancelled_after_acquisition(store, monkeypatch):
    stopped, released = False, False
    @contextmanager
    def writer(self, *, create, cancelled):
        nonlocal stopped, released
        stopped = True
        try:
            yield
        finally:
            released = True
    monkeypatch.setattr(ControlledStore, 'writer', writer)
    with pytest.raises(InterruptedError):
        with backup.snapshot_guard(store.library_root, cancelled=lambda: stopped):
            pytest.fail('Cancelled guard yielded')
    assert released


def test_unchanged_inventory_preserves_hashes_and_excludes_activation(store):
    activation = store.library_root / 'state/audio/voice-activations.json'
    activation.parent.mkdir(parents=True)
    activation.write_bytes(b'local binding')
    paths = backup.state_paths(store.library_root)
    assert {p.name for p in paths} == {'profiles.json', REFERENCE, ORPHAN}
    assert sha256((store.root / REFERENCE).read_bytes()).digest() == sha256(b'owned reference').digest()
    assert activation not in paths
    backup.validate_state_tree(None, store.library_root)


def test_deleted_pending_copy_excluded_and_remains_on_disk(store):
    write_catalog(store, deleted=True, revision=2)
    assert {p.name for p in backup.state_paths(store.library_root)} == {'profiles.json', ORPHAN}
    backup.validate_state_tree(None, store.library_root)
    assert (store.root / REFERENCE).read_bytes() == b'owned reference'


def test_empty_namespace_does_not_create_files(tmp_path, monkeypatch):
    monkeypatch.setattr(backup, 'VoiceProfileStore', ControlledStore)
    assert backup.state_paths(tmp_path) == ()
    backup.validate_state_tree(None, tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('operation', ['inventory', 'validate'])
@pytest.mark.parametrize('failure', ['read', 'reject', 'stop', 'interrupt', 'close-only'])
def test_voice_inventory_close_preserves_primary(store, monkeypatch, operation, failure):
    if failure == 'reject':
        (store.root / 'foreign.txt').write_bytes(b'foreign')
    expected_files = {p.name: p.read_bytes() for p in store.root.iterdir()}
    real_scandir = backup.os.scandir
    entered = False
    closed = []

    class Scan:
        def __init__(self):
            self.inner = real_scandir(store.root)

        def __iter__(self):
            return self

        def __next__(self):
            nonlocal entered
            entered = True
            if failure == 'read':
                raise OSError(errno.ENOSPC, 'controlled iteration')
            if failure == 'interrupt':
                raise KeyboardInterrupt('controlled interrupt')
            return next(self.inner)

        def close(self):
            closed.append(True)
            self.inner.close()
            raise OSError(errno.EIO, 'controlled close')

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    expected_type = {'read': OSError, 'reject': ValueError,
                     'stop': InterruptedError, 'interrupt': KeyboardInterrupt,
                     'close-only': OSError}[failure]
    with monkeypatch.context() as patch:
        patch.setattr(backup.os, 'scandir',
                      lambda path: Scan() if path == store.root else real_scandir(path))
        def cancelled():
            return failure == 'stop' and entered
        with pytest.raises(expected_type) as caught:
            if operation == 'inventory':
                backup.state_paths(store.library_root, cancelled=cancelled)
            else:
                backup.validate_state_tree(None, store.library_root, cancelled=cancelled)
    assert closed == [True]
    assert {p.name: p.read_bytes() for p in store.root.iterdir()} == expected_files
    if failure == 'read':
        assert caught.value.errno == errno.ENOSPC
    elif failure == 'reject':
        assert 'unsupported or oversized file' in str(caught.value)
    elif failure == 'stop':
        assert 'cancelled' in str(caught.value)
    elif failure == 'interrupt':
        assert str(caught.value) == 'controlled interrupt'
    else:
        assert caught.value.errno == errno.EIO
    if failure != 'close-only':
        assert any('Voice profile directory scanner close also failed' in note
                   for note in getattr(caught.value, '__notes__', ()))


@pytest.mark.parametrize('operation', ['inventory', 'validate'])
@pytest.mark.parametrize('boundary', ['root-probe', 'directory', 'scanner', 'metadata'])
def test_voice_inventory_honors_stop_at_settled_observation(store, monkeypatch, operation, boundary):
    retained = {p.name: p.read_bytes() for p in store.root.iterdir()}
    moved = store.root.with_name('retained-voice-profiles')
    foreign = store.root / 'foreign.txt'
    if boundary == 'metadata':
        foreign.write_bytes(b'foreign fixture')
    stopped = False
    opened, advanced, closed = [], [], []
    real_present, real_directory = backup.optional_present, backup.checked_directory
    real_scan, real_regular = backup.os.scandir, backup._regular

    def present(path):
        nonlocal stopped
        if path == store.root and boundary == 'root-probe':
            store.root.rename(moved)
            value = real_present(path)
            stopped = True
            return value
        return real_present(path)

    def directory(path):
        nonlocal stopped
        value = real_directory(path)
        if boundary == 'directory' and path == store.root:
            stopped = True
        return value

    class Scan:
        def __init__(self, path):
            nonlocal stopped
            self.inner = real_scan(path)
            opened.append(True)
            if boundary == 'scanner':
                stopped = True

        def __iter__(self):
            return self

        def __next__(self):
            advanced.append(True)
            return next(self.inner)

        def close(self):
            closed.append(True)
            self.inner.close()

    def regular(path):
        nonlocal stopped
        value = real_regular(path)
        if boundary == 'metadata' and path == foreign:
            stopped = True
        return value

    try:
        with monkeypatch.context() as patch:
            patch.setattr(backup, 'optional_present', present)
            patch.setattr(backup, 'checked_directory', directory)
            patch.setattr(backup.os, 'scandir',
                          lambda path: Scan(path) if path == store.root else real_scan(path))
            patch.setattr(backup, '_regular', regular)
            with pytest.raises(InterruptedError, match='cancelled'):
                if operation == 'inventory':
                    backup.state_paths(store.library_root, cancelled=lambda: stopped)
                else:
                    backup.validate_state_tree(None, store.library_root, cancelled=lambda: stopped)
        assert stopped
        if boundary in ('root-probe', 'directory'):
            assert opened == advanced == closed == []
        elif boundary == 'scanner':
            assert opened == closed == [True] and advanced == []
        else:
            assert opened == closed == [True]
    finally:
        if moved.exists():
            moved.rename(store.root)
        if foreign.exists():
            foreign.unlink()
    assert {p.name: p.read_bytes() for p in store.root.iterdir()} == retained
    assert {p.name for p in backup.state_paths(store.library_root)} == set(retained)
    backup.validate_state_tree(None, store.library_root)
