"""Synthetic native supplement verifier tests; no Windows DLLs are loaded."""
import hashlib
import json
from pathlib import Path
import struct
from types import SimpleNamespace

import pytest
from carr_library import native_runtime as native


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def raw_json(value):
    return json.dumps(value, sort_keys=True).encode('utf-8')


def write_manifest(runtime, lock_hash, **overrides):
    files = {name: digest((runtime / name).read_bytes()) for name in native.FILES}
    files.update(overrides)
    value = dict(schema=1, target='Windows x64', use_scope='private-local-installation',
                 source_lock_sha256=lock_hash, files=files)
    (runtime / native.MANIFEST).write_bytes(raw_json(value))
    return value


def enclosing(bundle, inner):
    inventory = {native.DIRECTORY + '/' + name: checksum
                 for name, checksum in inner['files'].items()}
    inventory[native.DIRECTORY + '/' + native.MANIFEST] = digest(raw_json(inner))
    value = dict(schema=1, target='Windows x64 / CPython 3.11',
                 bundled_native_runtime=True, files=inventory)
    (bundle / 'bundle-manifest.json').write_bytes(raw_json(value))
    return value


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    root = tmp_path / 'bundle' / native.DIRECTORY
    binary = bytearray(134)
    binary[:2] = b'MZ'
    struct.pack_into('<I', binary, 60, 128)
    binary[128:] = b'PE\0\0\x64\x86'
    for name in native.FILES:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(binary if name.startswith('bin/') else b'synthetic notice\n')
    pins = {name: (len(binary), digest(binary)) for name in native.DLLS}
    monkeypatch.setattr(native, 'DLLS', pins)
    source = {'selected_original_files': {'Library/bin/' + name: {
        'destination': 'bin/' + name, 'size': size, 'sha256': checksum}
        for name, (size, checksum) in pins.items()}}
    for name in native.FILES:
        if name.startswith('licenses/'):
            raw = (root / name).read_bytes()
            source['selected_original_files']['info/' + name] = {
                'destination': name, 'size': len(raw), 'sha256': digest(raw)}
    lock = root / 'provenance/source-lock.json'
    lock.write_bytes(raw_json(source))
    lock_hash = digest(lock.read_bytes())
    monkeypatch.setattr(native, 'SOURCE_LOCK_SHA256', lock_hash)
    enclosing(root.parent, write_manifest(root, lock_hash))
    return root


def replace_after_parse(monkeypatch, predicate, callback):
    original = json.loads
    called = False
    def loads(*args, **kwargs):
        nonlocal called
        value = original(*args, **kwargs)
        if not called and predicate(value):
            called = True
            callback()
        return value
    monkeypatch.setattr(native, 'json', SimpleNamespace(loads=loads))


def test_manifest_receipt_is_not_hash_of_a_later_unverified_manifest(runtime, monkeypatch):
    path = runtime / native.MANIFEST
    original = json.loads(path.read_bytes())
    changed = dict(original, files=dict(original['files'], **{'README.txt': 'b' * 64}))
    replace_after_parse(monkeypatch, lambda v: 'use_scope' in v,
                        lambda: path.write_bytes(raw_json(changed)))
    with pytest.raises(ValueError, match='manifest changed'):
        native.verify_native_runtime(runtime)


def test_outer_inventory_cannot_admit_later_inner_manifest(runtime, monkeypatch):
    path = runtime / native.MANIFEST
    original = json.loads(path.read_bytes())
    changed = dict(original, files=dict(original['files'], **{'README.txt': 'b' * 64}))
    enclosing(runtime.parent, changed)
    replace_after_parse(monkeypatch, lambda v: 'use_scope' in v,
                        lambda: path.write_bytes(raw_json(changed)))
    with pytest.raises(ValueError, match='manifest changed|enclosing installation'):
        native._bundle(runtime.parent)


def test_enclosing_manifest_replacement_is_visible(runtime, monkeypatch):
    path = runtime.parent / 'bundle-manifest.json'
    changed = json.loads(path.read_bytes())
    changed['files'][native.DIRECTORY + '/README.txt'] = 'b' * 64
    replace_after_parse(monkeypatch, lambda v: v.get('bundled_native_runtime') is True,
                        lambda: path.write_bytes(raw_json(changed)))
    with pytest.raises(ValueError, match='manifest changed'):
        native._bundle(runtime.parent)


@pytest.mark.parametrize('which', ['source-lock', 'dll'])
def test_no_reopening_provenance_or_pe_after_second_hash(runtime, monkeypatch, which):
    if which == 'source-lock':
        path = runtime / 'provenance/source-lock.json'
        changed = json.loads(path.read_bytes())
        changed['unexpected'] = 'synthetic replacement'
        replacement = raw_json(changed)
    else:
        path = runtime / 'bin' / next(iter(native.DLLS))
        changed = bytearray(path.read_bytes())
        changed[70] ^= 1
        replacement = bytes(changed)
    expected = digest(path.read_bytes())
    real_sha = native._sha
    count = 0
    def sha(p):
        nonlocal count
        result = real_sha(p)
        if p == path:
            count += 1
            if count == 2:
                path.write_bytes(replacement)
        return result
    monkeypatch.setattr(native, '_sha', sha)
    try:
        native.verify_native_runtime(runtime)
    except ValueError:
        return  # A verifier may reject a changed source instead of retaining the admitted bytes.
    assert digest(path.read_bytes()) == expected


def test_actual_byte_budget_rejects_growth_after_inventory_stat(runtime, monkeypatch):
    notice = runtime / 'README.txt'
    large = b'x' * (native.MAX_BYTES + 1)
    write_manifest(runtime, native.SOURCE_LOCK_SHA256, **{'README.txt': digest(large)})
    real_lstat = Path.lstat
    changed = False
    def lstat(path, *args, **kwargs):
        nonlocal changed
        info = real_lstat(path, *args, **kwargs)
        if path == notice and not changed:
            changed = True
            notice.write_bytes(large)
        return info
    monkeypatch.setattr(Path, 'lstat', lstat)
    with pytest.raises(ValueError, match='size'):
        native.verify_native_runtime(runtime)
    assert changed


def test_metadata_read_rejects_same_size_path_replacement(tmp_path, monkeypatch):
    target = tmp_path / 'metadata.json'
    other = tmp_path / 'replacement.json'
    target.write_bytes(b'{"a":1}')
    other.write_bytes(b'{"a":2}')
    original = native._plain
    changed = False
    def plain(path, **kwargs):
        nonlocal changed
        info = original(path, **kwargs)
        if path == target and not changed:
            changed = True
            other.replace(target)
        return info
    monkeypatch.setattr(native, '_plain', plain)
    with pytest.raises(ValueError, match='changed before reading'):
        native._read(target)
    assert changed


def test_fractional_size_is_not_an_exact_source_lock_record(runtime, monkeypatch):
    lock = runtime / 'provenance/source-lock.json'
    source = json.loads(lock.read_bytes())
    record = next(iter(source['selected_original_files'].values()))
    record['size'] = float(record['size'])
    lock.write_bytes(raw_json(source))
    checksum = digest(lock.read_bytes())
    monkeypatch.setattr(native, 'SOURCE_LOCK_SHA256', checksum)
    write_manifest(runtime, checksum)
    with pytest.raises(ValueError, match='package/file identity'):
        native.verify_native_runtime(runtime)


def test_valid_receipt_retains_schema_and_exact_inventory(runtime):
    result = native.verify_native_runtime(runtime)
    assert result == dict(target='Windows x64', use_scope='private-local-installation',
                          dlls=sorted(native.DLLS), files=len(native.FILES),
                          bytes=sum((runtime / name).stat().st_size for name in native.FILES),
                          manifest_sha256=digest((runtime / native.MANIFEST).read_bytes()),
                          source_lock_sha256=native.SOURCE_LOCK_SHA256, native_execution='NOT_RUN')
    assert native._bundle(runtime.parent) == runtime


@pytest.mark.parametrize('name', ['LICENSE.TXT', 'LICENSE.RTF', 'LICENSE.DOCX'])
def test_original_license_pins_cannot_be_replaced_by_regenerated_manifests(runtime, name):
    (runtime / 'licenses' / name).write_bytes(b'changed synthetic license')
    inner = write_manifest(runtime, native.SOURCE_LOCK_SHA256)
    enclosing(runtime.parent, inner)
    with pytest.raises(ValueError, match='package/file identity'):
        native._bundle(runtime.parent)


@pytest.mark.parametrize('change', ['missing', 'destination', 'hash', 'size', 'extra'])
def test_selected_license_source_record_is_exact(runtime, monkeypatch, change):
    lock = runtime / 'provenance/source-lock.json'
    source = json.loads(lock.read_bytes())
    records = source['selected_original_files']
    key = 'info/licenses/LICENSE.TXT'
    if change == 'missing':
        del records[key]
    elif change == 'destination':
        records[key]['destination'] = 'licenses/LICENSE.DOCX'
    elif change == 'hash':
        records[key]['sha256'] = 'a' * 64
    elif change == 'size':
        records[key]['size'] = float(records[key]['size'])
    else:
        records['info/licenses/unreviewed.txt'] = dict(records[key])
    lock.write_bytes(raw_json(source))
    checksum = digest(lock.read_bytes())
    monkeypatch.setattr(native, 'SOURCE_LOCK_SHA256', checksum)
    write_manifest(runtime, checksum)
    with pytest.raises(ValueError, match='package/file identity'):
        native.verify_native_runtime(runtime)
