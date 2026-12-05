"""Pending receipt admission must retain all previously checked member identities."""
from hashlib import sha256
import os
import shutil

import pytest

from carr_library import pending_backup as pending
from .test_pending_backup import app, _partial, _snapshot


def _seed(tmp_path, restored):
    root = tmp_path / 'pending'
    root.mkdir()
    (root / 'import-batches').mkdir()
    names = ('imports.sqlite', 'import-batches/' + 'a' * 32 + '.json')
    records = []
    for index, name in enumerate(names):
        raw = f'synthetic receipt {index}'.encode()
        (root / name).write_bytes(raw)
        records.append(dict(filename=name, size_bytes=len(raw), sha256=sha256(raw).hexdigest()))
    return root, records, ['imports.sqlite', 'import-batches'] if restored else None


def _mutate(path):
    stamp = path.stat()
    raw = path.read_bytes()
    path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert path.stat().st_size == stamp.st_size
    assert path.stat().st_mtime_ns == stamp.st_mtime_ns


@pytest.mark.parametrize('restored', [False, True])
@pytest.mark.parametrize('member', [0, 1, None])
def test_pending_final_stamp(tmp_path, monkeypatch, restored, member):
    root, records, restored_paths = _seed(tmp_path, restored)
    real = pending._entry
    touched = []
    blocked = []

    def hash_then_change(path, name, cancelled):
        result = real(path, name, cancelled)
        if member is not None and name == records[member]['filename'] and not touched:
            try:
                _mutate(path)
            except PermissionError:
                blocked.append(path)
            else:
                touched.append(path)
        return result

    monkeypatch.setattr(pending, '_entry', hash_then_change)
    if member is None or (os.name == 'nt' and member == 0):
        pending.verify_published_pending(root, records, restored_paths=restored_paths)
        assert not touched
        if member is None:
            assert not blocked
        else:
            assert blocked == [root / records[0]['filename']]
            assert sha256(blocked[0].read_bytes()).hexdigest() == records[0]['sha256']
            _mutate(blocked[0])  # the native lease must have been released
    else:
        with pytest.raises(ValueError, match='changed'):
            pending.verify_published_pending(root, records, restored_paths=restored_paths)
        assert len(touched) == 1 and not blocked
        assert all((root / record['filename']).is_file() for record in records)


@pytest.mark.parametrize('restored', [False, True])
def test_no_callback_after_final_pending_member_snapshot(tmp_path, monkeypatch, restored):
    root, records, restored_paths = _seed(tmp_path, restored)
    real_inventory, real_stamp = pending._component_inventory, pending._stamp
    final_inventory = False
    inventory_calls = 0
    captured = False
    touched = False

    def inventory(*args, **kwargs):
        nonlocal inventory_calls, final_inventory
        inventory_calls += 1
        final_inventory = inventory_calls == 2
        try:
            return real_inventory(*args, **kwargs)
        finally:
            final_inventory = False

    def stamp(info):
        nonlocal captured
        result = real_stamp(info)
        if final_inventory:
            captured = True
        return result

    def cancelled():
        nonlocal touched
        if final_inventory and captured and not touched:
            # Mutate whichever member has already been captured. Identify it
            # independently of scandir order by retaining its inode in stamp.
            _mutate(root / captured_name[0])
            touched = True
        return False

    captured_name = []
    def bind_stamp(info):
        result = stamp(info)
        if final_inventory and not captured_name:
            for record in records:
                path = root / record['filename']
                current = path.stat()
                if (current.st_dev, current.st_ino) == (info.st_dev, info.st_ino):
                    captured_name.append(record['filename'])
                    break
        return result

    monkeypatch.setattr(pending, '_component_inventory', inventory)
    monkeypatch.setattr(pending, '_stamp', bind_stamp)
    pending.verify_published_pending(root, records, restored_paths=restored_paths, cancelled=cancelled)
    assert inventory_calls == 2 and captured_name
    assert not touched


@pytest.mark.parametrize('restored', [False, True])
def test_stop_before_final_pending_inventory(tmp_path, monkeypatch, restored):
    root, records, restored_paths = _seed(tmp_path, restored)
    real = pending._entry
    stopped = False

    def stop_after_last(path, name, cancelled):
        nonlocal stopped
        result = real(path, name, cancelled)
        if name == records[-1]['filename']:
            stopped = True
        return result

    monkeypatch.setattr(pending, '_entry', stop_after_last)
    with pytest.raises(InterruptedError):
        pending.verify_published_pending(root, records, restored_paths=restored_paths,
                                         cancelled=lambda: stopped)
    assert stopped


@pytest.mark.parametrize('restored', [False, True])
def test_existing_journal_writer_cannot_enter_native_admission(tmp_path, restored):
    root, records, restored_paths = _seed(tmp_path, restored)
    journal = root / 'imports.sqlite'
    with journal.open('r+b'):
        if os.name == 'nt':
            with pytest.raises(OSError):
                pending.verify_published_pending(root, records, restored_paths=restored_paths)
        else:
            pending.verify_published_pending(root, records, restored_paths=restored_paths)
    pending.verify_published_pending(root, records, restored_paths=restored_paths)
    assert sha256(journal.read_bytes()).hexdigest() == records[0]['sha256']


@pytest.mark.parametrize('restored', [False, True])
def test_cancel_releases_journal_lease(tmp_path, monkeypatch, restored):
    root, records, restored_paths = _seed(tmp_path, restored)
    journal = root / 'imports.sqlite'
    real = pending._entry
    def fail_after_read(path, name, cancelled):
        real(path, name, cancelled)
        raise InterruptedError('controlled stop after journal read')
    monkeypatch.setattr(pending, '_entry', fail_after_read)
    with pytest.raises(InterruptedError, match='controlled stop'):
        pending.verify_published_pending(root, records, restored_paths=restored_paths)
    _mutate(journal)


@pytest.mark.parametrize('route', ['verify', 'restore'])
def test_archive_journal_lease_across_validated_contents(app, tmp_path, monkeypatch, route):
    _partial(app, tmp_path)
    archive, metadata = _snapshot(app, tmp_path)
    component = archive / 'pending'
    journal = component / 'imports.sqlite'
    stage = tmp_path / 'stage'
    stage.mkdir()
    shutil.copyfile(archive / 'library.sqlite', stage / 'library.sqlite')
    expected = journal.read_bytes()
    real = pending._validated_contents
    attempted = []

    def after_validation(*args, **kwargs):
        result = real(*args, **kwargs)
        try:
            _mutate(journal)
        except PermissionError:
            attempted.append('blocked')
        else:
            attempted.append('written')
        return result

    monkeypatch.setattr(pending, '_validated_contents', after_validation)

    def perform():
        if route == 'verify':
            pending.verify_pending(component, stage, metadata)
        else:
            pending.restore_pending(component, stage, tmp_path / 'destination', metadata)

    if os.name == 'nt':
        perform()
        assert attempted == ['blocked']
        assert journal.read_bytes() == expected
        _mutate(journal)
    else:
        with pytest.raises(ValueError, match='changed'):
            perform()
        assert attempted == ['written']
