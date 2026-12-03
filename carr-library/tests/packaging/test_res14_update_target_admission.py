"""Synthetic update ZIP and report admission; no setup execution or signing."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
from zipfile import ZipFile, ZIP_STORED

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    'res14_update_target_admission', ROOT / 'packaging/windows_installer/create_update_target.py')
target = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(target)
COMMIT = 'a' * 40
SETUP = b'Synthetic setup fixture, not executable.\n'
RAW = b'{"fixture": true}\n'


def sha(value):
    return hashlib.sha256(value).hexdigest()


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    prepared = tmp_path / 'prepared'
    prepared.mkdir()
    setup = prepared / 'synthetic.exe'
    setup.write_bytes(SETUP)
    receipt = dict(setup_bytes=len(SETUP), setup_sha256=sha(SETUP), application_version='0.2.0.dev3',
                   bundle_manifest_sha256='b' * 64, managed_upgrade_protocol=1,
                   release_status='unsigned-private-candidate', authenticode_verified=False)
    # The upstream setup receipt/compiler admission is intentionally isolated.
    # Exercise the actual target builder and delivery ZIP/filesystem helpers.
    monkeypatch.setattr(target.builder, 'outside_repository', lambda p: Path(p).absolute())
    monkeypatch.setattr(target, '_checked_source', lambda *_: (RAW, receipt, setup))
    return prepared, tmp_path / 'published'


def staged(tmp_path):
    return next(tmp_path.glob('.carr-managed-target-*'))


def assert_clean(tmp_path, output):
    assert not output.exists()
    assert not list(tmp_path.glob('.carr-managed-target-*'))


def fault_on_sync(monkeypatch, nth, action):
    original = os.fsync
    count = 0

    def sync(fd):
        nonlocal count
        original(fd)
        count += 1
        if count == nth:
            action()

    monkeypatch.setattr(os, 'fsync', sync)


@pytest.mark.parametrize('fault', ['setup', 'receipt', 'extra', 'missing', 'trailer'])
def test_rejects_replaced_archive_before_digest(tmp_path, monkeypatch, inputs, fault):
    prepared, output = inputs

    def mutate():
        path = staged(tmp_path) / target.TARGET
        if fault == 'trailer':
            with path.open('ab') as stream:
                stream.write(b'unlisted envelope')
            return
        replacement = path.with_suffix('.replacement')
        with ZipFile(replacement, 'w', compression=ZIP_STORED) as archive:
            if fault != 'missing':
                archive.writestr('ResonanceSetup.exe', b'other installer' if fault == 'setup' else SETUP)
            archive.writestr('setup-build.json', b'other receipt' if fault == 'receipt' else RAW)
            if fault == 'extra':
                archive.writestr('unlisted.txt', b'private synthetic data')
        # In-place overwrite is portable even while the original writer is open.
        path.write_bytes(replacement.read_bytes())
        replacement.unlink()

    fault_on_sync(monkeypatch, 1, mutate)
    with pytest.raises(ValueError):
        target.create_update_target(prepared, COMMIT, output)
    assert_clean(tmp_path, output)
    assert (prepared / 'synthetic.exe').read_bytes() == SETUP


def test_rejects_forged_report_before_stamp(tmp_path, monkeypatch, inputs):
    prepared, output = inputs

    def mutate():
        (staged(tmp_path) / 'target-build.json').write_bytes(b'{"publisher_authority":"forged"}')

    fault_on_sync(monkeypatch, 2, mutate)
    with pytest.raises(ValueError):
        target.create_update_target(prepared, COMMIT, output)
    assert_clean(tmp_path, output)


def test_roundtrip_exact_archive_and_report(inputs):
    prepared, output = inputs
    report = target.create_update_target(prepared, COMMIT, output)
    path = output / target.TARGET
    with ZipFile(path) as archive:
        assert set(archive.namelist()) == {'ResonanceSetup.exe', 'setup-build.json'}
        assert archive.read('ResonanceSetup.exe') == SETUP
        assert archive.read('setup-build.json') == RAW
    assert report['sha256'] == sha(path.read_bytes())
    assert report['bytes'] == path.stat().st_size
    assert json.loads((output / 'target-build.json').read_bytes()) == report
    assert report['publisher_authority'] == 'NOT_PROVISIONED'
    assert report['native_update'] == 'NOT_RUN'
    assert report['setup_release_status'] == 'unsigned-private-candidate'
    assert report['setup_authenticode_verified'] is False


def test_late_cancellation_preserves_inputs_and_allows_retry(tmp_path, monkeypatch, inputs):
    prepared, output = inputs
    cancelled = False

    def stop():
        nonlocal cancelled
        cancelled = True

    fault_on_sync(monkeypatch, 2, stop)
    with pytest.raises(InterruptedError):
        target.create_update_target(prepared, COMMIT, output, cancelled=lambda: cancelled)
    assert_clean(tmp_path, output)
    assert (prepared / 'synthetic.exe').read_bytes() == SETUP
    report = target.create_update_target(prepared, COMMIT, output)
    assert report['sha256'] == sha((output / target.TARGET).read_bytes())


def test_publish_conflict_preserves_existing_directory(tmp_path, monkeypatch, inputs):
    prepared, output = inputs
    publish = target.delivery._publish

    def conflict(stage, path, parent_fd):
        path.mkdir()
        (path / 'keep.txt').write_bytes(b'existing')
        publish(stage, path, parent_fd)

    monkeypatch.setattr(target.delivery, '_publish', conflict)
    with pytest.raises(OSError):
        target.create_update_target(prepared, COMMIT, output)
    assert (output / 'keep.txt').read_bytes() == b'existing'
    assert not list(tmp_path.glob('.carr-managed-target-*'))
