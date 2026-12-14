"""Retained export scanner settlement and post-commit control signals."""
from contextlib import contextmanager
from pathlib import Path
import os
import json
from hashlib import sha256

import pytest
from carr_library import transcription_exports as exports
from tests.test_res07_export_boundaries import saved, assert_originals


def assert_committed(summary, target):
    receipt = json.loads((target / 'transcription-export.json').read_text(encoding='utf-8'))
    assert receipt['completion_sha256'] == summary['completion_sha256']
    assert receipt['outputs'] == summary['outputs']
    for row in receipt['outputs']:
        assert sha256((target / 'files' / row['path']).read_bytes()).hexdigest() == row['sha256']
    assert_originals(summary)
    assert not list(target.parent.glob('.transcription-export-*'))


def install_scanner(patch, target, *, primary=None, late_stop=None):
    original = os.scandir
    closed = []
    opened = []

    class Scanner:
        def __init__(self, path):
            self.entries = original(path)
            opened.append(self)
        def __iter__(self):
            return self
        def __next__(self):
            if primary is not None:
                raise primary
            while True:
                entry = next(self.entries)
                if late_stop is None or entry.name != 'transcription-export.json':
                    return entry
        def close(self):
            self.entries.close()
            closed.append(self)
            if primary is not None:
                raise OSError('Synthetic scanner close failure')
            if late_stop is not None:
                late_stop.append(True)
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            self.close()

    def scan(path):
        if (isinstance(path, (str, Path)) and Path(path).parent == target.parent
                and Path(path).name.startswith('.transcription-export-') and not opened):
            return Scanner(path)
        return original(path)

    patch.setattr(exports.os, 'scandir', scan)
    return opened, closed


@pytest.mark.parametrize('error_type', [InterruptedError, TimeoutError, OSError, ValueError])
def test_scanner_primary_error_survives_close(saved, monkeypatch, error_type):
    service, identity, summary, target = saved
    primary = error_type('Primary inventory observation')
    with monkeypatch.context() as patch:
        opened, closed = install_scanner(patch, target, primary=primary)
        with pytest.raises(error_type) as caught:
            exports.export_results(service, identity, target)
        assert caught.value is primary
        assert any('inventory close also failed' in note for note in primary.__notes__)
    assert len(opened) == 1 and closed == opened
    assert not target.exists() and not list(target.parent.glob('.transcription-export-*'))
    assert_originals(summary)
    assert exports.export_results(service, identity, target)['status'] == 'complete'
    assert_committed(summary, target)


def test_stop_after_scanner_close_precedes_missing_entry(saved, monkeypatch):
    service, identity, summary, target = saved
    stopped = []
    with monkeypatch.context() as patch:
        opened, closed = install_scanner(patch, target, late_stop=stopped)
        with pytest.raises(InterruptedError):
            exports.export_results(service, identity, target, cancelled=lambda: bool(stopped))
    assert stopped == [True] and len(opened) == 1 and closed == opened
    assert not target.exists() and not list(target.parent.glob('.transcription-export-*'))
    assert_originals(summary)
    assert exports.export_results(service, identity, target)['status'] == 'complete'
    assert_committed(summary, target)


@pytest.mark.parametrize('signal_type', [KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize('boundary', ['before-move', 'after-move', 'release'])
def test_control_signal_preserves_identity_and_commit_state(saved, monkeypatch, signal_type, boundary):
    service, identity, summary, target = saved
    signal = signal_type('Synthetic export control signal')
    original = exports.jobs.publish_noreplace
    with monkeypatch.context() as patch:
        if boundary == 'release':
            base_broker = exports.ResourceBroker
            class Broker(base_broker):
                @contextmanager
                def reserve(self, *args, **kwargs):
                    with super().reserve(*args, **kwargs) as lease:
                        yield lease
                    raise signal
            patch.setattr(exports, 'ResourceBroker', Broker)
        else:
            def publish(source, destination, **kwargs):
                if Path(destination) != target:
                    return original(source, destination, **kwargs)
                if boundary == 'before-move':
                    raise signal
                original(source, destination, **kwargs)
                raise signal
            patch.setattr(exports.jobs, 'publish_noreplace', publish)
        with pytest.raises(signal_type) as caught:
            exports.export_results(service, identity, target)
        assert caught.value is signal
        if boundary == 'after-move':
            assert signal.transcription_export_destination == target
        elif boundary == 'release':
            receipt = signal.transcription_export_receipt
            assert receipt['status'] == 'complete' and receipt['path'] == str(target)
            assert receipt['completion_sha256'] == summary['completion_sha256']
    assert_originals(summary)
    assert not list(target.parent.glob('.transcription-export-*'))
    if boundary == 'before-move':
        assert not target.exists()
        assert exports.export_results(service, identity, target)['status'] == 'complete'
    else:
        with pytest.raises(FileExistsError):
            exports.export_results(service, identity, target)
    assert_committed(summary, target)


@pytest.mark.parametrize('boundary', ['after-move', 'release'])
def test_ordinary_cleanup_failure_keeps_existing_contract(saved, monkeypatch, boundary):
    service, identity, summary, target = saved
    error = OSError('Synthetic durability or cleanup error')
    original = exports.jobs.publish_noreplace
    if boundary == 'after-move':
        def publish(source, destination, **kwargs):
            result = original(source, destination, **kwargs)
            if Path(destination) == target:
                raise error
            return result
        monkeypatch.setattr(exports.jobs, 'publish_noreplace', publish)
        with pytest.raises(exports.PublishedExportError) as caught:
            exports.export_results(service, identity, target)
        assert caught.value.destination == target and caught.value.__cause__ is error
    else:
        base_broker = exports.ResourceBroker
        class Broker(base_broker):
            @contextmanager
            def reserve(self, *args, **kwargs):
                with super().reserve(*args, **kwargs) as lease:
                    yield lease
                raise error
        monkeypatch.setattr(exports, 'ResourceBroker', Broker)
        result = exports.export_results(service, identity, target)
        assert result['status'] == 'complete' and result['cleanup_warning']
    assert_committed(summary, target)
