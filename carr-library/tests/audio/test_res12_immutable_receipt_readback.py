import os
import pytest
from carr_library.audio import jobs


@pytest.mark.parametrize('change', ['same-size-edit', 'parent-replaced'])
def test_immutable_receipt_rejects_late_change(tmp_path, monkeypatch, change):
    parent = tmp_path / 'cache'
    parent.mkdir()
    receipt = parent / 'chunk.json'
    value = {'status': 'good'}
    original = jobs.publish_noreplace

    def publish_then_change(source, destination, **kwargs):
        original(source, destination, **kwargs)
        if change == 'same-size-edit':
            info = destination.stat()
            destination.write_bytes(destination.read_bytes().replace(b'good', b'evil'))
            os.utime(destination, ns=(info.st_atime_ns, info.st_mtime_ns))
        else:
            parked = parent.with_name('parked')
            parent.rename(parked)
            parent.mkdir()
            (parked / receipt.name).rename(receipt)

    monkeypatch.setattr(jobs, 'publish_noreplace', publish_then_change)
    with pytest.raises((ValueError, RuntimeError)):
        jobs.atomic_json(receipt, value, create_only=True)
    # Post-commit uncertainty is never authority to delete the destination.
    assert receipt.exists()
    assert not list(parent.glob('.checkpoint-*'))


def test_immutable_receipt_stays_reusable_and_no_overwrite(tmp_path):
    receipt = tmp_path / 'chunk.json'
    value = {'status': 'good'}
    jobs.atomic_json(receipt, value, create_only=True)
    assert receipt.read_bytes() == jobs._json_bytes(value)
    with pytest.raises(FileExistsError):
        jobs.atomic_json(receipt, {'status': 'evil'}, create_only=True)
    assert receipt.read_bytes() == jobs._json_bytes(value)
