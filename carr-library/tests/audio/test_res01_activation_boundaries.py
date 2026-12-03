"""Regression tests for local reference metadata and reservation boundaries."""
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
from carr_library.audio import voice_profiles as vp


def row(languages=('uk', 'en')):
    return dict(version=1, record_sha256='a'*64, voice_id='local:synthetic',
                engine_sha256='b'*64, languages=list(languages),
                reviewed_utc='2026-01-01T00:00:00+00:00')


def value(store, bindings):
    return dict(schema=1, library_root=str(store.library_root),
                library_identity=list(store.root_identity), bindings=bindings)


def test_oversize_real_inventory_preserves_previous_file(tmp_path):
    store = vp.VoiceProfileStore(tmp_path)
    store._save_bindings({'0'*32: row()})
    original = store.activation_path.read_bytes()
    languages = ['uk-aaaaaaaa-aaaaaaaa-aaaaaaaa-aaaaaaaa-aaaaaaaa-%08x' % i for i in range(1024)]
    bindings = {f'{i:032x}': row(languages) for i in range(64)}
    assert len(vp._json_bytes(value(store, bindings))) > vp.MAX_STATE_BYTES
    with pytest.raises(ValueError, match='metadata allowance'):
        store._save_bindings(bindings)
    assert store.activation_path.read_bytes() == original


@pytest.mark.parametrize('delta', [0, 1, -1])
def test_exact_byte_budget(tmp_path, monkeypatch, delta):
    store = vp.VoiceProfileStore(tmp_path)
    bindings = {'0'*32: row()}
    expected = vp._json_bytes(value(store, bindings))
    monkeypatch.setattr(vp, 'MAX_STATE_BYTES', len(expected)+delta)
    if delta < 0:
        with pytest.raises(ValueError, match='metadata allowance'):
            store._save_bindings(bindings)
        assert not store.activation_path.parent.exists()
    else:
        store._save_bindings(bindings)
        assert store.activation_path.read_bytes() == expected


def test_profile_count_limit(tmp_path, monkeypatch):
    store = vp.VoiceProfileStore(tmp_path)
    monkeypatch.setattr(vp, 'MAX_PROFILES', 1)
    with pytest.raises(ValueError, match='metadata allowance'):
        store._save_bindings({'0'*32: row(), '1'*32: row()})
    assert not store.activation_path.exists()


def test_changed_root_before_save(tmp_path):
    root = tmp_path / 'Бібліотека'
    root.mkdir()
    store = vp.VoiceProfileStore(root)
    root.rename(tmp_path / 'old')
    root.mkdir()
    with pytest.raises(ValueError, match='library directory changed'):
        store._save_bindings({'0'*32: row()})
    assert not store.activation_path.exists()


def test_changed_root_during_preparation(tmp_path, monkeypatch):
    root = tmp_path / 'Бібліотека'
    root.mkdir()
    store = vp.VoiceProfileStore(root)
    original = vp.checked_directory
    def checked(path, *, create=False):
        if Path(path) == store.activation_path.parent and create:
            root.rename(tmp_path / 'old')
            root.mkdir()
        return original(path, create=create)
    monkeypatch.setattr(vp, 'checked_directory', checked)
    with pytest.raises(ValueError, match='library directory changed'):
        store._save_bindings({'0'*32: row()})
    assert not store.activation_path.exists()


def test_public_bind_cancel_after_directory_preparation(tmp_path, monkeypatch):
    store = vp.VoiceProfileStore(tmp_path)
    identity = '0'*32
    profile = {'id': identity, 'state': 'prepared', 'versions': [{'version': 1, 'languages': ['uk', 'en']}]}
    before = SimpleNamespace(sha256='old', revision=1, profile=lambda identity: profile)
    monkeypatch.setattr(store, 'writer', lambda **kw: nullcontext(), raising=False)
    monkeypatch.setattr(store, '_expected', lambda revision: before, raising=False)
    monkeypatch.setattr(store, 'snapshot', lambda: before, raising=False)
    monkeypatch.setattr(store, '_verified_version', lambda *args: None, raising=False)
    monkeypatch.setattr(store, '_voice', lambda *args: None, raising=False)
    monkeypatch.setattr(store, '_bindings', lambda: {}, raising=False)
    registry = SimpleNamespace(cache_identity=lambda *args, **kw: {'revision': 1})
    stopped = False
    original = vp.checked_directory
    def checked(path, *, create=False):
        nonlocal stopped
        result = original(path, create=create)
        if Path(path) == store.activation_path.parent and create:
            stopped = True
        return result
    monkeypatch.setattr(vp, 'checked_directory', checked)
    with pytest.raises(InterruptedError):
        store.bind(identity, registry, 'local:synthetic', expected_revision=1,
                   consent_confirmed=True, reference_reviewed=True,
                   listened_languages=['uk', 'en'], cancelled=lambda: stopped)
    assert not store.activation_path.exists()


def test_reserve_cancel_before_scan(tmp_path, monkeypatch):
    store = vp.VoiceProfileStore(tmp_path)
    store.root.mkdir(parents=True)
    def unexpected(*args):
        pytest.fail('A cancelled reservation entered the filesystem scan')
    monkeypatch.setattr(vp.os, 'scandir', unexpected)
    with pytest.raises(InterruptedError):
        store.reserve_reference(1, cancelled=lambda: True)


def test_reserve_cancel_after_empty_scan(tmp_path, monkeypatch):
    store = vp.VoiceProfileStore(tmp_path)
    store.root.mkdir(parents=True)
    original = vp.os.scandir
    stopped = False
    class Scan:
        def __enter__(self):
            self.scan = original(store.root)
            return self.scan.__enter__()
        def __exit__(self, *exc):
            nonlocal stopped
            self.scan.__exit__(*exc)
            stopped = True
    monkeypatch.setattr(vp.os, 'scandir', lambda path: Scan())
    def unexpected(*args):
        pytest.fail('A cancelled reservation queried disk space')
    monkeypatch.setattr(vp.shutil, 'disk_usage', unexpected)
    with pytest.raises(InterruptedError):
        store.reserve_reference(1, cancelled=lambda: stopped)


def test_reserve_refuses_replaced_root(tmp_path, monkeypatch):
    root = tmp_path / 'Бібліотека'
    root.mkdir()
    store = vp.VoiceProfileStore(root)
    root.rename(tmp_path / 'old')
    store.root.mkdir(parents=True)
    monkeypatch.setattr(vp.shutil, 'disk_usage', lambda path: SimpleNamespace(free=vp.MAX_SNAPSHOT_BYTES))
    with pytest.raises(ValueError, match='library directory changed'):
        store.reserve_reference(1)


@pytest.mark.parametrize('size', [0, True, 1.0, -1])
def test_reservation_rejects_bad_size(tmp_path, size):
    store = vp.VoiceProfileStore(tmp_path)
    with pytest.raises(ValueError, match='byte allowance'):
        store.reserve_reference(size)


def test_reservation_success_and_disk_limit(tmp_path, monkeypatch):
    store = vp.VoiceProfileStore(tmp_path)
    store.root.mkdir(parents=True)
    (store.root / 'reference.wav').write_bytes(b'synthetic')
    monkeypatch.setattr(vp.shutil, 'disk_usage', lambda path: SimpleNamespace(free=vp.MAX_STATE_BYTES+1))
    store.reserve_reference(1)
    with pytest.raises(ValueError, match='free disk'):
        store.reserve_reference(2)
