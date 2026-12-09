"""Signed update archive identity, bounded cancellation and recovery admission."""
import io
import zipfile

import pytest

from carr_library.security import installation
from carr_library.security._files import TrustError
from carr_library.security.installation import UpdateTransaction, unpack
from carr_library.security.updates import UpdateCancelled
from .conftest import SyntheticBundleAdapter, bundle
from .test_installation import signed_package


def raw_zip(entries, *, compression=zipfile.ZIP_STORED):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', compression=compression) as archive:
        for name, data in entries:
            archive.writestr(name, data)
    return stream.getvalue()


@pytest.mark.parametrize('name', ['safeXsuffix', 'folderX/', 'folder/safeXsuffix'])
def test_exact_member_name(repository, tmp_path, name):
    raw = raw_zip([(name, b'' if name.endswith('/') else b'payload')])
    raw = raw.replace(name.encode(), name.replace('X', '\x00').encode())
    package = signed_package(repository, tmp_path / 'cache', raw)
    destination = tmp_path / 'stage'
    with pytest.raises(TrustError, match='normalized or truncated'):
        unpack(package, destination, repository.policy())
    assert not destination.exists()
    assert package.path.read_bytes() == raw


@pytest.mark.parametrize('compression', [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
def test_directory_payload_rejected(repository, tmp_path, compression):
    raw = raw_zip([('folder/', b'unexpected')], compression=compression)
    package = signed_package(repository, tmp_path / 'cache', raw)
    destination = tmp_path / 'stage'
    with pytest.raises(TrustError, match='unexpected data'):
        unpack(package, destination, repository.policy())
    assert not destination.exists()


@pytest.mark.parametrize('compression', [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
def test_unicode_and_empty_entries_preserved(repository, tmp_path, compression):
    raw = raw_zip([('Книга/', b''), ('Книга/розділ.txt', 'Ґанок'.encode()), ('empty', b'')],
                  compression=compression)
    package = signed_package(repository, tmp_path / 'cache', raw)
    destination = tmp_path / 'stage'
    assert unpack(package, destination, repository.policy()) == destination
    assert (destination / 'Книга/розділ.txt').read_text(encoding='utf-8') == 'Ґанок'
    assert (destination / 'empty').read_bytes() == b''
    assert package.path.read_bytes() == raw


def test_cancel_central_scan(repository, tmp_path, monkeypatch):
    raw = raw_zip([(f'{i}.txt', b'') for i in range(10)])
    package = signed_package(repository, tmp_path / 'cache', raw)
    destination = tmp_path / 'stage'
    stop, seen = False, 0
    original = installation.struct.unpack

    def checked(fmt, data):
        nonlocal stop, seen
        result = original(fmt, data)
        if fmt == zipfile.structCentralDir:
            seen += 1
            stop = True
        return result

    monkeypatch.setattr(installation.struct, 'unpack', checked)
    with pytest.raises(UpdateCancelled):
        unpack(package, destination, repository.policy(), cancelled=lambda: stop)
    assert seen == 1 and not destination.exists()


def test_cancel_before_staging_directory(repository, tmp_path, monkeypatch):
    package = signed_package(repository, tmp_path / 'cache', raw_zip([('file', b'x')]))
    destination = tmp_path / 'stage'
    stop, checks = False, 0
    original = installation.shutil.disk_usage

    def checked(path):
        nonlocal stop, checks
        checks += 1
        if checks == 2:
            stop = True
        return original(path)

    monkeypatch.setattr(installation.shutil, 'disk_usage', checked)
    with pytest.raises(UpdateCancelled):
        unpack(package, destination, repository.policy(), cancelled=lambda: stop)
    assert not destination.exists()


@pytest.mark.parametrize('entries', [[('directory/', b'')], [('file', b'x')], [('empty', b'')]])
def test_cancel_after_final_stage_sync(repository, tmp_path, monkeypatch, entries):
    raw = raw_zip(entries)
    package = signed_package(repository, tmp_path / 'cache', raw)
    destination = tmp_path / 'stage'
    stop = False
    original = installation.sync_directory

    def checked(path):
        nonlocal stop
        original(path)
        stop = True

    monkeypatch.setattr(installation, 'sync_directory', checked)
    with pytest.raises(UpdateCancelled):
        unpack(package, destination, repository.policy(), cancelled=lambda: stop)
    assert destination.is_dir()
    assert package.path.read_bytes() == raw


def transaction(tmp_path):
    # Exercise rollback with the repository's existing bundle verifier, not an installer.
    result = object.__new__(UpdateTransaction)
    result.installed = tmp_path / 'installed'
    result.adapter = SyntheticBundleAdapter()
    paths = tuple(tmp_path / name for name in ('stage', 'previous', 'failed'))
    result._paths = lambda record: paths
    result._write = lambda record, phase: record.update(phase=phase)
    return result, paths, {'phase': 'new-active'}


def valid(path):
    with zipfile.ZipFile(io.BytesIO(bundle('A'))) as archive:
        archive.extractall(path)


def symlink(path, target):
    try:
        path.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError) as error:
        pytest.skip(f'Symlink unavailable: {type(error).__name__}')


@pytest.mark.parametrize('case', ['missing-evidence', 'symlink', 'invalid-installed',
                                  'symlink-stage', 'both-evidence', 'wrong-stage', 'wrong-failed'])
def test_recovery_refuses_unsafe_fallback(tmp_path, case):
    tx, (stage, previous, failed), record = transaction(tmp_path)
    if case == 'missing-evidence':
        valid(tx.installed)
    elif case == 'symlink':
        stage.mkdir()
        other = tmp_path / 'other'
        valid(other)
        symlink(tx.installed, other)
        record['phase'] = 'prepared'
    elif case == 'invalid-installed':
        stage.mkdir()
        tx.installed.mkdir()
        record['phase'] = 'prepared'
    elif case == 'symlink-stage':
        valid(tx.installed)
        other = tmp_path / 'other'
        other.mkdir()
        symlink(stage, other)
        record['phase'] = 'prepared'
    elif case == 'both-evidence':
        valid(tx.installed)
        stage.mkdir()
        failed.mkdir()
    elif case == 'wrong-stage':
        valid(tx.installed)
        stage.mkdir()
    else:
        valid(tx.installed)
        failed.mkdir()
        record['phase'] = 'prepared'
    phase = record['phase']
    # The existing bundle verifier can raise a filesystem/manifest error.
    errors = (TrustError, OSError, ValueError) if case == 'invalid-installed' else TrustError
    with pytest.raises(errors):
        tx._rollback(record)
    assert record['phase'] == phase


@pytest.mark.parametrize('evidence', ['stage', 'failed', 'previous'])
def test_recovery_keeps_valid_previous_program(tmp_path, evidence):
    tx, (stage, previous, failed), record = transaction(tmp_path)
    if evidence == 'previous':
        valid(previous)
        tx.installed.mkdir()
        (tx.installed / 'candidate').write_text('B', encoding='utf-8')
    else:
        valid(tx.installed)
        if evidence == 'stage':
            record['phase'] = 'prepared'
            stage.mkdir()
        else:
            failed.mkdir()
    tx._rollback(record)
    assert record['phase'] == 'rolled-back'
    assert (tx.installed / 'version.txt').read_text(encoding='utf-8') == 'A'
