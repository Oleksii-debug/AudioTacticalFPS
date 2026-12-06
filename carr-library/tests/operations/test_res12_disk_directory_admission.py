"""Selected disk identity must survive resource admission, not merely its volume."""
import pytest

from carr_library.operations import ResourceBroker, ResourceLimits, ResourceRequest, ResourceStateError, ResourceCancelled
from carr_library.operations.broker import ResourceLease


@pytest.mark.parametrize("additional", [False, True])
@pytest.mark.parametrize("boundary", ["reason", "checkpoint"])
@pytest.mark.parametrize("change", ["replace", "remove"])
def test_disk_directory_change_refuses_work(tmp_path, monkeypatch, additional, boundary, change):
    disk = tmp_path / "selected"
    disk.mkdir()
    broker = ResourceBroker(tmp_path / "broker", limits=ResourceLimits(min_free_disk_bytes=0))
    request = (ResourceRequest(additional_disks=((disk, 1),)) if additional else
               ResourceRequest(disk_path=disk, disk_bytes=1))
    moved = tmp_path / "original"
    changed = False

    def change_directory():
        nonlocal changed
        if changed:
            return
        disk.rename(moved)
        if change == "replace":
            disk.mkdir()
        changed = True

    if boundary == "reason":
        reason = broker._reason

        def changed_reason(*args):
            result = reason(*args)
            assert result is None
            change_directory()
            return result

        monkeypatch.setattr(broker, "_reason", changed_reason)
    else:
        checkpoint = ResourceLease.checkpoint

        def changed_checkpoint(self):
            checkpoint(self)
            change_directory()

        monkeypatch.setattr(ResourceLease, "checkpoint", changed_checkpoint)

    with pytest.raises(ResourceStateError, match="selected disk directory changed"):
        with broker.reserve(request, operation_id="test:disk-identity"):
            pytest.fail("work started with a substituted disk directory")
    assert changed
    assert moved.is_dir()
    assert broker.snapshot()["leases"] == []
    assert not list(broker.leases_root.glob("*.json"))


@pytest.mark.parametrize("additional", [False, True])
def test_unchanged_disk_directory_is_reusable(tmp_path, additional):
    disk = tmp_path / "selected"
    disk.mkdir()
    broker = ResourceBroker(tmp_path / "broker", limits=ResourceLimits(min_free_disk_bytes=0))
    request = (ResourceRequest(additional_disks=((disk, 1),)) if additional else
               ResourceRequest(disk_path=disk, disk_bytes=1))
    for _ in range(2):
        with broker.reserve(request, operation_id="test:disk-identity") as lease:
            assert lease.request.disks == ((disk.resolve(), 1),)
        assert broker.snapshot()["leases"] == []


def test_stop_precedes_directory_identity_failure(tmp_path, monkeypatch):
    disk = tmp_path / "selected"
    disk.mkdir()
    broker = ResourceBroker(tmp_path / "broker", limits=ResourceLimits(min_free_disk_bytes=0))
    reason = broker._reason
    stopped = False

    def stop_after_reason(*args):
        nonlocal stopped
        result = reason(*args)
        assert result is None
        disk.rename(tmp_path / "original")
        stopped = True
        return result

    monkeypatch.setattr(broker, "_reason", stop_after_reason)
    with pytest.raises(ResourceCancelled):
        with broker.reserve(ResourceRequest(disk_path=disk, disk_bytes=1),
                            operation_id="test:disk-identity", cancelled=lambda: stopped):
            pytest.fail("work started after Stop")
    assert broker.snapshot()["leases"] == []
