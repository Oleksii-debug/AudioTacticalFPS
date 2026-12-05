"""Pending receipt admission must retain all previously checked member identities."""
from hashlib import sha256
import os

import pytest

from carr_library import pending_backup as pending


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

    def hash_then_change(path, name, cancelled):
        result = real(path, name, cancelled)
        if member is not None and name == records[member]['filename'] and not touched:
            _mutate(path)
            touched.append(path)
        return result

    monkeypatch.setattr(pending, '_entry', hash_then_change)
    if member is None:
        pending.verify_published_pending(root, records, restored_paths=restored_paths)
        assert not touched
    else:
        with pytest.raises(ValueError, match='changed'):
            pending.verify_published_pending(root, records, restored_paths=restored_paths)
        assert len(touched) == 1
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
