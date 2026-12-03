"""Native runtime admission under concurrent local changes (no DLL execution)."""
import json
import os
from pathlib import Path
import shutil
import sys
from unittest.mock import Mock

import pytest
from carr_library import native_runtime as native
from test_res14_native_authority import runtime, digest, raw_json, write_manifest, enclosing


@pytest.mark.parametrize('name', ['unexpected', 'bin/unexpected'])
def test_extra_empty_directory_is_not_part_of_the_reviewed_inventory(runtime, name):
    (runtime / name).mkdir()
    with pytest.raises(ValueError, match='Unexpected'):
        native.verify_native_runtime(runtime)


@pytest.mark.parametrize('name', ['README.txt', native.MANIFEST])
def test_external_hardlink_rejected(runtime, name):
    target = runtime / name
    alias = runtime.parent / 'unreviewed-alias'
    try:
        os.link(target, alias)
    except OSError as exc:
        pytest.skip(str(exc))
    with pytest.raises(ValueError, match='hard link'):
        native.verify_native_runtime(runtime)
    assert alias.read_bytes() == target.read_bytes()


@pytest.mark.parametrize('names', [('native-runtime',), ('NATIVE-RUNTIME',), ('Foo', 'foo')])
def test_outer_inventory_rejects_file_directory_and_case_aliases(runtime, names):
    path = runtime.parent / 'bundle-manifest.json'
    value = json.loads(path.read_bytes())
    for name in names:
        value['files'][name] = 'a' * 64
    path.write_bytes(raw_json(value))
    with pytest.raises(ValueError, match='Ambiguous'):
        native._bundle(runtime.parent)


def test_late_change_after_initial_read_is_rejected(runtime, monkeypatch):
    target = runtime / 'bin/msvcp140.dll'
    real_read = native._read_bytes
    changed = False
    def read(path, limit):
        nonlocal changed
        raw = real_read(path, limit)
        if path == target and not changed:
            changed = True
            target.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        return raw
    monkeypatch.setattr(native, '_read_bytes', read)
    with pytest.raises(ValueError, match='changed|checksum'):
        native.verify_native_runtime(runtime)
    assert changed


@pytest.fixture
def host(runtime, monkeypatch):
    root = runtime.parent / 'runtime'
    root.mkdir()
    pins = {}
    for name in native.HOST_DLLS:
        raw = ('synthetic host ' + name).encode()
        (root / name).write_bytes(raw)
        pins[name] = digest(raw)
    monkeypatch.setattr(native, 'HOST_DLLS', pins)
    monkeypatch.setattr(sys, 'base_prefix', str(root))
    return root


def test_host_hash_is_bounded_even_when_digest_matches(runtime, host, monkeypatch):
    name = next(iter(native.HOST_DLLS))
    raw = b'x' * (native.MAX_BYTES + 1)
    (host / name).write_bytes(raw)
    monkeypatch.setitem(native.HOST_DLLS, name, digest(raw))
    with pytest.raises(ValueError, match='size'):
        native._check_host(runtime.parent)


def test_host_same_bytes_replacement_after_lstat_rejected(runtime, host, monkeypatch):
    target = host / next(iter(native.HOST_DLLS))
    replacement = host / 'replacement'
    replacement.write_bytes(target.read_bytes())
    real_plain = native._plain
    changed = False
    def plain(path, **kwargs):
        nonlocal changed
        info = real_plain(path, **kwargs)
        if path == target and not changed:
            changed = True
            replacement.replace(target)
        return info
    monkeypatch.setattr(native, '_plain', plain)
    with pytest.raises(ValueError, match='changed'):
        native._check_host(runtime.parent)
    assert changed


@pytest.mark.parametrize('change', ['dll', 'disappear', 'reseal'])
def test_late_change_during_host_check_never_registers_directory(runtime, monkeypatch, change):
    loader = Mock()
    monkeypatch.setattr(sys, 'platform', 'win32')
    monkeypatch.setattr(os, 'add_dll_directory', loader, raising=False)
    monkeypatch.setattr(native, '_check_host', lambda _: None)
    def check_loaded():
        if change == 'dll':
            (runtime / 'bin/msvcp140.dll').write_bytes(b'changed')
        elif change == 'disappear':
            shutil.rmtree(runtime)
        else:
            (runtime / 'README.txt').write_bytes(b'changed but resealed notice')
            enclosing(runtime.parent, write_manifest(runtime, native.SOURCE_LOCK_SHA256))
    monkeypatch.setattr(native, '_check_loaded_host', check_loaded)
    with pytest.raises(ValueError, match='changed|checksum|missing'):
        native.activate_bundled_runtime(runtime.parent)
    loader.assert_not_called()


def test_stable_runtime_still_registers_once(runtime, monkeypatch):
    loader = Mock()
    monkeypatch.setattr(sys, 'platform', 'win32')
    monkeypatch.setattr(os, 'add_dll_directory', loader, raising=False)
    monkeypatch.setattr(native, '_check_host', lambda _: None)
    monkeypatch.setattr(native, '_check_loaded_host', lambda: None)
    assert native.activate_bundled_runtime(runtime.parent) is loader.return_value
    loader.assert_called_once_with(str(runtime / 'bin'))
