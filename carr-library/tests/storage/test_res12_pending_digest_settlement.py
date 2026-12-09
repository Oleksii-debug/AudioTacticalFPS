"""Final pending admission cannot trust colliding file timestamps."""
from hashlib import sha256

import pytest

from carr_library import pending_backup as pending
from .test_res12_pending_final_native_stamps import _seed, _mutate


@pytest.mark.parametrize('restored', [False, True])
@pytest.mark.parametrize('boundary', ['after-hash', 'outer-stop'])
def test_colliding_stamp_does_not_admit_changed_receipt(tmp_path, monkeypatch, restored, boundary):
    root, records, restored_paths = _seed(tmp_path, restored)
    receipt = root / records[1]['filename']
    baseline = pending._component_inventory(root, restored_paths=restored_paths)
    # Force the documented NTFS failure mode deterministically on either OS.
    monkeypatch.setattr(pending, '_component_inventory', lambda *args, **kwargs: baseline)
    monkeypatch.setattr(pending, '_needs_final_pending_digest', lambda: True, raising=False)
    real_entry = pending._entry
    touched = []

    def hash_then_change(path, name, cancelled):
        value = real_entry(path, name, cancelled)
        if boundary == 'after-hash' and path == receipt and not touched:
            _mutate(receipt)
            touched.append(path)
        return value

    monkeypatch.setattr(pending, '_entry', hash_then_change)
    with pytest.raises(ValueError, match='changed'):
        with pending._admitted_published_pending(root, records, restored_paths=restored_paths) as settle:
            if boundary == 'outer-stop':
                _mutate(receipt)
                touched.append(receipt)
            settle()
    assert touched == [receipt]
    assert sha256(receipt.read_bytes()).hexdigest() != records[1]['sha256']


@pytest.mark.parametrize('restored', [False, True])
@pytest.mark.parametrize('rehash', [False, True])
def test_final_digest_is_bounded_and_does_not_dispatch_stop(tmp_path, monkeypatch, restored, rehash):
    root, records, restored_paths = _seed(tmp_path, restored)
    monkeypatch.setattr(pending, '_needs_final_pending_digest', lambda: rehash)
    real_entry = pending._entry
    calls = []
    stops = []
    def entry(path, name, cancelled):
        calls.append(name)
        return real_entry(path, name, cancelled)
    def cancelled():
        stops.append(True)
        return False

    monkeypatch.setattr(pending, '_entry', entry)
    with pending._admitted_published_pending(root, records, restored_paths=restored_paths,
                                             cancelled=cancelled) as settle:
        count = len(stops)
        settle()
        assert len(stops) == count
    names = [item['filename'] for item in records]
    assert calls == names + (names[1:] if rehash else [])
    assert all(sha256((root / item['filename']).read_bytes()).hexdigest() == item['sha256']
               for item in records)
