"""Synthetic pinned ZIP/Zstandard/TAR preparation; never execute native files."""
import hashlib
import importlib.util
from io import BytesIO
import json
from pathlib import Path
import struct
import sys
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from carr_library import native_runtime as native

zstandard = pytest.importorskip('zstandard')
ROOT = Path(__file__).resolve().parents[2]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def archive_bytes(files):
    tar_bytes = BytesIO()
    with tarfile.open(fileobj=tar_bytes, mode='w') as archive:
        for name, raw in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            archive.addfile(info, BytesIO(raw))
    result = BytesIO()
    with ZipFile(result, 'w') as archive:
        archive.writestr('pkg-fixture.tar.zst', zstandard.ZstdCompressor().compress(tar_bytes.getvalue()))
    return result.getvalue()


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, 'path', list(sys.path))
    spec = importlib.util.spec_from_file_location('res14_native_preparation',
                                                  ROOT / 'packaging/prepare_native_runtime.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    source = tmp_path / 'repo' / 'packaging' / 'native-runtime'
    source.mkdir(parents=True)
    monkeypatch.setattr(module, 'HERE', source.parent)
    binary = bytearray(134)
    binary[:2] = b'MZ'
    struct.pack_into('<I', binary, 60, 128)
    binary[128:] = b'PE\0\0\x64\x86'
    raw_files = {'Library/bin/' + name: bytes(binary) for name in native.DLLS}
    raw_files.update({'info/' + name: b'synthetic license for ' + name.encode()
                      for name in native.FILES if name.startswith('licenses/')})
    monkeypatch.setattr(native, 'DLLS', {name: (len(binary), digest(binary)) for name in native.DLLS})
    package = tmp_path / 'download' / 'fixture.conda'
    package.parent.mkdir()
    package.write_bytes(archive_bytes(raw_files))
    lock = dict(package={'size': package.stat().st_size, 'sha256': digest(package.read_bytes())},
                selected_original_files={name: {
                    'destination': name.removeprefix('Library/').removeprefix('info/'),
                    'size': len(raw), 'sha256': digest(raw)} for name, raw in raw_files.items()})
    lock_path = source / 'source-lock.json'
    lock_path.write_text(json.dumps(lock), encoding='utf-8')
    monkeypatch.setattr(native, 'SOURCE_LOCK_SHA256', digest(lock_path.read_bytes()))
    (source / 'pe-compatibility.json').write_bytes(b'{}')
    (source / 'README.txt').write_bytes(b'synthetic source notice')
    return SimpleNamespace(module=module, package=package, output=tmp_path / 'готовий runtime',
                           lock=lock_path, raw_files=raw_files)


def prepare(s):
    return s.module.prepare(s.package, s.output)


def test_exact_selected_payload_and_receipt(setup):
    s = setup
    package_hash = digest(s.package.read_bytes())
    result = prepare(s)
    assert digest(s.package.read_bytes()) == package_hash
    assert result == native.verify_native_runtime(s.output)
    for name, data in s.raw_files.items():
        assert (s.output / name.removeprefix('Library/').removeprefix('info/')).read_bytes() == data
    assert not list(s.output.parent.glob('carr-native-prepare-*'))


def test_manifest_identity_survives_host_text_newline_changes(setup, monkeypatch, tmp_path):
    """Both host text defaults must emit the same admitted native inventory."""
    original_open = Path.open
    default_newline = '\n'

    def host_text_open(path, mode='r', buffering=-1, encoding=None, errors=None, newline=None):
        if 'b' not in mode and any(flag in mode for flag in 'wax') and newline is None:
            newline = default_newline
        return original_open(path, mode, buffering, encoding, errors, newline)

    monkeypatch.setattr(Path, 'open', host_text_open)
    first = prepare(setup)
    first_manifest = (setup.output / native.MANIFEST).read_bytes()
    assert b'\n' in first_manifest and b'\r\n' not in first_manifest

    default_newline = '\r\n'
    setup.output = tmp_path / 'windows-text-default-output'
    second = prepare(setup)
    assert (setup.output / native.MANIFEST).read_bytes() == first_manifest
    assert second == first == native.verify_native_runtime(setup.output)
    assert second['native_execution'] == 'NOT_RUN'


def test_archive_is_not_reopened_after_checksum_admission(setup, monkeypatch):
    s = setup
    original = s.package.read_bytes()
    alternate = BytesIO(original)
    with ZipFile(alternate, 'a') as archive:
        archive.writestr('different-package.json', b'{}')
    real_zip = s.module.ZipFile
    def opening(argument, *args, **kwargs):
        if isinstance(argument, Path) and argument == s.package:
            s.package.write_bytes(alternate.getvalue())
        return real_zip(argument, *args, **kwargs)
    monkeypatch.setattr(s.module, 'ZipFile', opening)
    prepare(s)
    assert s.package.read_bytes() == original


def test_provenance_copy_uses_original_admitted_lock_bytes(setup, monkeypatch):
    s = setup
    original = s.lock.read_bytes()
    real_zip = s.module.ZipFile
    def opening(argument, *args, **kwargs):
        s.lock.write_bytes(b'{"changed":true}')
        return real_zip(argument, *args, **kwargs)
    monkeypatch.setattr(s.module, 'ZipFile', opening)
    prepare(s)
    assert (s.output / 'provenance/source-lock.json').read_bytes() == original
    assert s.lock.read_bytes() != original


def test_failed_final_verification_never_publishes_and_retry_succeeds(setup, monkeypatch):
    s = setup
    original = native.verify_native_runtime
    def verify(path):
        original(path)
        raise ValueError('synthetic final verification failure')
    monkeypatch.setattr(native, 'verify_native_runtime', verify)
    with pytest.raises(ValueError, match='synthetic final verification failure'):
        prepare(s)
    assert not s.output.exists()
    assert not list(s.output.parent.glob('carr-native-prepare-*'))
    monkeypatch.setattr(native, 'verify_native_runtime', original)
    prepare(s)
    assert (s.output / native.MANIFEST).is_file()


@pytest.mark.parametrize('populated', [False, True])
def test_competing_output_is_not_replaced(setup, monkeypatch, populated):
    s = setup
    original = native.verify_native_runtime
    def verify(path):
        result = original(path)
        if path != s.output:
            s.output.mkdir()
            if populated:
                (s.output / 'owner.txt').write_bytes(b'owner file')
        return result
    monkeypatch.setattr(native, 'verify_native_runtime', verify)
    with pytest.raises(FileExistsError):
        prepare(s)
    assert {p.name for p in s.output.iterdir()} == ({'owner.txt'} if populated else set())


@pytest.mark.parametrize('which', ['package', 'output'])
def test_linked_ancestor_rejected_without_new_parent(setup, which):
    s = setup
    alias = s.package.parent.parent / 'alias'
    try:
        alias.symlink_to(s.package.parent.parent, target_is_directory=True)
    except OSError as exc:
        pytest.skip('Host does not support symlinks: ' + str(exc))
    if which == 'package':
        s.package = alias / 'download' / s.package.name
    else:
        s.output = alias / 'new-parent' / 'output'
    with pytest.raises(ValueError, match='ordinary'):
        prepare(s)
    assert not s.output.exists()
    if which == 'output':
        assert not s.output.parent.exists()


def test_package_parent_traversal_rejected(setup):
    s = setup
    s.package = s.package.parent / '..' / s.package.parent.name / s.package.name
    with pytest.raises(ValueError, match='traversal'):
        prepare(s)
    assert not s.output.exists()


def test_corrupt_selected_member_does_not_publish(setup, monkeypatch):
    s = setup
    name = 'info/licenses/LICENSE.TXT'
    raw = dict(s.raw_files)
    raw[name] = bytes([raw[name][0] ^ 1]) + raw[name][1:]
    s.package.write_bytes(archive_bytes(raw))
    lock = json.loads(s.lock.read_bytes())
    lock['package'] = {'size': s.package.stat().st_size, 'sha256': digest(s.package.read_bytes())}
    s.lock.write_text(json.dumps(lock), encoding='utf-8')
    monkeypatch.setattr(native, 'SOURCE_LOCK_SHA256', digest(s.lock.read_bytes()))
    with pytest.raises(ValueError, match='reviewed bytes'):
        prepare(s)
    assert not s.output.exists()
