"""Windows timestamp collisions cannot admit changed published library bytes."""
from pathlib import Path
from threading import Event

import pytest

from carr_library import library_backup as backup, native_file_metadata, pending_backup as pending
from .test_res12_combined_final_settlement import (
    _assert_clean, _committed, _perform, _prepare,
)
from .test_res12_final_payload_admission import library
from .test_res12_library_final_native_stamps import _mutate


def _member(target, relative, component):
    if component == 'database':
        return target / backup.DATABASE
    if component == 'original':
        return next((target / backup.ORIGINALS).iterdir())
    direct = target / relative
    return direct if direct.is_file() else target / backup.SIDECARS / relative


@pytest.mark.parametrize('route', ['backup', 'restore'])
@pytest.mark.parametrize('boundary', ['after-hash', 'outer-stop'])
@pytest.mark.parametrize('component', ['database', 'original', 'sidecar'])
def test_colliding_library_stamp_rejects_late_mutation(
        library, tmp_path, monkeypatch, route, boundary, component):
    app, relative, _, _, archive, target, digest = _prepare(
        library, tmp_path, True, route)
    # Force indistinguishable timestamp observations on either platform;
    # all path, size, inode, content and native reader checks remain real.
    monkeypatch.setattr(backup, 'identity_timestamp_ns', lambda info: 1)
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 1)
    monkeypatch.setattr(backup, '_needs_final_library_digest', lambda: True, raising=False)
    real_verify = backup._verify_published_payloads
    real_hash = backup.sha256_file
    active = False
    armed = False
    touched = []

    def final_verify(*args, **kwargs):
        nonlocal active, armed
        active = args[0] == target
        try:
            result = real_verify(*args, **kwargs)
        finally:
            active = False
        armed = args[0] == target
        return result

    def change(path):
        before = path.read_bytes()
        _mutate(path)
        assert path.read_bytes() != before
        touched.append(path)

    def hash_then_change(path, *args, **kwargs):
        result = real_hash(path, *args, **kwargs)
        if active and boundary == 'after-hash' and not touched:
            selected = _member(target, relative, component)
            if Path(path) == selected:
                change(selected)
        return result

    def cancelled():
        if armed and boundary == 'outer-stop' and not touched:
            change(_member(target, relative, component))
        return False

    monkeypatch.setattr(backup, '_verify_published_payloads', final_verify)
    monkeypatch.setattr(backup, 'sha256_file', hash_then_change)
    with pytest.raises(ValueError, match='published library payload changed'):
        _perform(app, archive, target, digest, route, cancelled)
    assert len(touched) == 1
    assert not _committed(target, route)
    if route == 'restore':
        assert (target / backup.INCOMPLETE).is_file()
        backup.verify_backup(archive, digest)
    assert (app.root / relative).is_file()


@pytest.mark.parametrize('route', ['backup', 'restore'])
def test_final_library_digest_pass_is_once_per_member_and_dispatches_no_stop(
        library, tmp_path, monkeypatch, route):
    app, relative, _, _, archive, target, digest = _prepare(
        library, tmp_path, True, route)
    monkeypatch.setattr(backup, '_needs_final_library_digest', lambda: True)
    real_verify = backup._verify_published_payloads
    real_hash = backup.sha256_file
    active = False
    final = False
    early_hashes = []
    late_hashes = []

    def final_verify(*args, **kwargs):
        nonlocal active, final
        active = args[0] == target
        try:
            result = real_verify(*args, **kwargs)
        finally:
            active = False
        def settle():
            nonlocal final
            final = True
            return result()
        return settle

    def observed_hash(path, *args, **kwargs):
        path = Path(path)
        if path.is_relative_to(target):
            if active:
                early_hashes.append(path)
            if final and not _committed(target, route):
                late_hashes.append(path)
        return real_hash(path, *args, **kwargs)

    def cancelled():
        assert not final, 'external Stop dispatched during final settlement'
        return False

    monkeypatch.setattr(backup, '_verify_published_payloads', final_verify)
    monkeypatch.setattr(backup, 'sha256_file', observed_hash)
    result = _perform(app, archive, target, digest, route, cancelled)
    assert early_hashes
    assert late_hashes == early_hashes
    assert len(late_hashes) == len(set(late_hashes))
    _assert_clean(app, archive, target, digest, route, result, relative)


@pytest.mark.parametrize('route', ['backup', 'restore'])
@pytest.mark.parametrize('component', ['library', 'pending'])
@pytest.mark.parametrize('query', ['direct-event', 'explicit-pure'])
def test_pure_stop_during_final_streaming_prevents_commit(
        library, tmp_path, monkeypatch, route, component, query):
    app, relative, _, _, archive, target, digest = _prepare(
        library, tmp_path, True, route)
    # Exercise the actual final Windows digest route on both hosts.
    monkeypatch.setattr(backup, '_needs_final_library_digest', lambda: True)
    monkeypatch.setattr(pending, '_needs_final_pending_digest', lambda: True)
    event = Event()
    final = False
    interrupted = []
    real_verify = backup._verify_published_payloads
    real_hash = backup.sha256_file
    real_entry = pending._entry

    def final_verify(*args, **kwargs):
        settle = real_verify(*args, **kwargs)

        def final_settle():
            nonlocal final
            final = True
            return settle()
        return final_settle

    def hash_library(path, *args, **kwargs):
        if final and component == 'library' and Path(path).is_relative_to(target):
            interrupted.append(Path(path))
            event.set()
        return real_hash(path, *args, **kwargs)

    def hash_pending(path, name, cancelled):
        if final and component == 'pending' and name != 'imports.sqlite':
            interrupted.append(path)
            event.set()
        return real_entry(path, name, cancelled)

    def legacy_observer():
        assert not final, 'mutation-capable observer invoked in final content fence'
        return False

    monkeypatch.setattr(backup, '_verify_published_payloads', final_verify)
    monkeypatch.setattr(backup, 'sha256_file', hash_library)
    monkeypatch.setattr(pending, '_entry', hash_pending)
    options = ({'cancelled': event.is_set} if query == 'direct-event' else
               {'cancelled': legacy_observer, 'content_cancelled': event.is_set})
    with pytest.raises(InterruptedError, match='cancelled'):
        if route == 'backup':
            backup.create_backup(app, target, **options)
        else:
            backup.restore_backup(archive, target, digest, **options)
    assert final and event.is_set() and len(interrupted) == 1
    assert not _committed(target, route)
    assert (app.root / relative).is_file()
    if route == 'restore':
        assert (target / backup.INCOMPLETE).is_file()
        backup.verify_backup(archive, digest)
