"""Read-only installer admission on synthetic local files; no install/build."""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path

import pytest


@pytest.fixture
def installer():
    path = Path(__file__).resolve().parents[2] / 'packaging/install_windows.py'
    spec = importlib.util.spec_from_file_location('res14_installer', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def put(root, name, raw=b'fixture'):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return sha256(raw).hexdigest()


def seal(root, manifest):
    raw = json.dumps(manifest, ensure_ascii=True).encode('utf-8')
    (root / 'bundle-manifest.json').write_bytes(raw)
    return raw


@pytest.fixture
def bundle(tmp_path):
    root = tmp_path / 'Пакет Ω'
    root.mkdir()
    names = ('install.lock', 'install_windows.py', 'Install.cmd', 'ResearchLibrary.cmd',
             'CheckInstallation.cmd', 'README.txt', 'wheelhouse/fixture.whl')
    manifest = {'schema': 1, 'files': {name: put(root, name) for name in names}}
    seal(root, manifest)
    return root, manifest


@pytest.mark.parametrize('key,value', [
    ('schema', True), ('schema', 1.0), ('bundled_model', 1), ('bundled_ocr', 0),
    ('bundled_python', []), ('source_commit', 'x' * 40), ('source_tree', 'a' * 39),
    ('target', 'Linux'), ('extension', float('nan')), ('extension', float('inf')),
])
def test_invalid_manifest_shape_and_values(installer, bundle, key, value):
    root, manifest = bundle
    manifest[key] = value
    seal(root, manifest)
    with pytest.raises(ValueError):
        installer.verify(root)


@pytest.mark.parametrize('nested', [False, True])
@pytest.mark.parametrize('supplied', [False, True])
def test_duplicate_fields_even_when_values_match(installer, bundle, nested, supplied):
    root, manifest = bundle
    raw = seal(root, manifest)
    if nested:
        raw = raw.replace(b'"files": {', b'"files": {"README.txt": "' +
                          manifest['files']['README.txt'].encode() + b'", ', 1)
    else:
        raw = raw.replace(b'"schema": 1', b'"schema": 1, "schema": 1', 1)
    (root / 'bundle-manifest.json').write_bytes(raw)
    with pytest.raises(ValueError):
        installer.verify(root, **({'manifest_bytes': raw} if supplied else {}))


@pytest.mark.parametrize('supplied', [False, True])
def test_manifest_limit_applies_to_supplied_and_read_bytes(installer, bundle, supplied):
    root, manifest = bundle
    raw = seal(root, manifest)
    raw += b' ' * (8 * 1024 * 1024 + 1 - len(raw))
    (root / 'bundle-manifest.json').write_bytes(raw)
    with pytest.raises(ValueError):
        installer.verify(root, **({'manifest_bytes': raw} if supplied else {}))


def test_manifest_entry_limit_is_checked_before_payload_reads(installer, bundle, monkeypatch):
    root, manifest = bundle
    monkeypatch.setattr(installer, 'MAX_FILES', len(manifest['files']) - 1, raising=False)
    with pytest.raises(ValueError):
        installer.verify(root)


@pytest.mark.parametrize('name', ['notes//item.txt', 'notes/./item.txt', './README.txt',
    'notes/item.txt/', 'notes/CON.txt', 'notes/COM¹.txt', 'notes/NUL .txt',
    'notes/CONOUT$', 'notes/item. ', 'notes/what?.txt', 'notes/bad\x7f.txt'])
def test_ambiguous_or_nonportable_inventory_paths(installer, bundle, name):
    root, manifest = bundle
    try:
        manifest['files'][name] = put(root, name)
    except (OSError, ValueError):
        pytest.skip('Host refuses this test path before verification')
    seal(root, manifest)
    with pytest.raises(ValueError):
        installer.verify(root)


@pytest.mark.parametrize('names', [('Notes/a.txt', 'notes/b.txt'),
    ('notes/item.txt', 'notes/ITEM.txt'), ('notes/Entry', 'notes/entry/file.txt')])
def test_case_aliases_and_file_directory_conflicts(installer, bundle, names):
    root, manifest = bundle
    try:
        for name in names:
            manifest['files'][name] = put(root, name)
    except OSError:
        pytest.skip('Host refuses conflicting file and directory names')
    seal(root, manifest)
    with pytest.raises(ValueError):
        installer.verify(root)


@pytest.mark.parametrize('name', ['bundle-manifest.json', 'BUNDLE-MANIFEST.JSON'])
def test_manifest_cannot_list_itself(installer, bundle, name):
    root, manifest = bundle
    # Case-sensitive alias is a real separate file; self-reference on all
    # hosts must be rejected before attempting to hash it.
    manifest['files'][name] = 'a' * 64
    if name != 'bundle-manifest.json' and os.name != 'nt':
        manifest['files'][name] = put(root, name)
    seal(root, manifest)
    with pytest.raises(ValueError):
        installer.verify(root)


@pytest.mark.parametrize('kind', ['manifest-link', 'manifest-hardlink', 'payload-hardlink'])
def test_linked_inputs_are_not_admitted(installer, bundle, tmp_path, kind):
    root, manifest = bundle
    path = root / ('bundle-manifest.json' if kind.startswith('manifest') else 'README.txt')
    external = tmp_path / 'outside'
    external.write_bytes(path.read_bytes())
    path.unlink()
    try:
        if kind == 'manifest-link':
            path.symlink_to(external)
        else:
            os.link(external, path)
    except OSError:
        pytest.skip('Host denies link creation')
    with pytest.raises(ValueError):
        installer.verify(root)
    assert external.read_bytes() == path.read_bytes()


def test_same_bytes_replacement_between_admission_and_open_is_rejected(installer, bundle, tmp_path, monkeypatch):
    root, manifest = bundle
    target = root / 'README.txt'
    replacement = tmp_path / 'replacement'
    replacement.write_bytes(target.read_bytes())
    original = Path.lstat
    changed = []

    def mutate(path, *args, **kwargs):
        info = original(path, *args, **kwargs)
        if path == target and not changed:
            replacement.replace(target)
            changed.append(True)
        return info

    monkeypatch.setattr(Path, 'lstat', mutate)
    with pytest.raises(ValueError):
        installer.verify(root)
    assert changed == [True]
    monkeypatch.undo()
    assert target.read_bytes() == b'fixture'
    installer.verify(root)  # Explicit fresh verification succeeds.


@pytest.mark.parametrize('name,flag', [('runtime/python.exe', 'bundled_python'),
    ('ocr/ocr-manifest.json', 'bundled_ocr'), ('models/minilm-manifest.json', 'bundled_model')])
@pytest.mark.parametrize('listed', [False, True])
def test_undeclared_automatically_selected_runtime_is_refused(installer, bundle, name, flag, listed):
    root, manifest = bundle
    digest = put(root, name)
    manifest[flag] = False
    if listed:
        manifest['files'][name] = digest
    seal(root, manifest)
    with pytest.raises(ValueError):
        installer.verify(root)


@pytest.mark.parametrize('kind', ['directory-link', 'fifo'])
def test_unlisted_runtime_special_entries_do_not_disappear_from_inventory(installer, bundle, tmp_path, kind):
    root, manifest = bundle
    manifest['bundled_python'] = True
    manifest['files']['runtime/python.exe'] = put(root, 'runtime/python.exe')
    seal(root, manifest)
    special = root / 'runtime' / 'special'
    try:
        if kind == 'directory-link':
            external = tmp_path / 'directory'
            external.mkdir()
            special.symlink_to(external, target_is_directory=True)
        elif hasattr(os, 'mkfifo'):
            os.mkfifo(special)
        else:
            pytest.skip('FIFO unsupported')
    except OSError:
        pytest.skip('Host denies special file creation')
    with pytest.raises(ValueError):
        installer.verify(root)


def spelling(installer, root, manifest, monkeypatch, *, oversized=False):
    wheel = b'x' * 224323
    digest = sha256(wheel).hexdigest()
    monkeypatch.setattr(installer, 'SPELLCHECK_SHA256', digest)
    manifest['files']['wheelhouse/' + installer.SPELLCHECK_WHEEL] = put(
        root, 'wheelhouse/' + installer.SPELLCHECK_WHEEL, wheel)
    raw = json.dumps({'wheel': installer.SPELLCHECK_WHEEL, 'size': len(wheel), 'sha256': digest,
                      'provenance': {'version': '0.1.7+carr.1', 'license': 'MPL-2.0', 'note': 'a'}}).encode()
    manifest['files']['spelling-component.json'] = put(root, 'spelling-component.json', raw)
    lock = f'spylls==0.1.7+carr.1 --hash=sha256:{digest}\n'.encode()
    if oversized:
        lock += b'#' + b'x' * (1024 * 1024)
    manifest['files']['install.lock'] = put(root, 'install.lock', lock)
    for name in ('notices/spelling/LICENSE', 'notices/spelling/spellcheck-sbom.json', 'runtime-sbom.cdx.json'):
        manifest['files'][name] = put(root, name)
    seal(root, manifest)


@pytest.mark.parametrize('name', ['spelling-component.json', 'install.lock'])
def test_spelling_metadata_is_rebound_to_sealed_bytes_on_consumption(installer, bundle, monkeypatch, name):
    root, manifest = bundle
    spelling(installer, root, manifest, monkeypatch)
    original = installer._verify_spelling
    target = root / name
    before = target.read_bytes()
    after = before.replace(b'"note": "a"', b'"note": "b"') if name.endswith('.json') else before + b'# altered\n'
    assert before != after

    def mutate(directory, files):
        target.write_bytes(after)
        original(directory, files)

    monkeypatch.setattr(installer, '_verify_spelling', mutate)
    with pytest.raises(ValueError):
        installer.verify(root)
    assert target.read_bytes() == after


def test_spelling_lock_size_is_bounded_even_when_sealed(installer, bundle, monkeypatch):
    root, manifest = bundle
    spelling(installer, root, manifest, monkeypatch, oversized=True)
    with pytest.raises(ValueError):
        installer.verify(root)


def test_valid_legacy_and_full_manifest_and_unicode_payload(installer, bundle):
    root, manifest = bundle
    installer.verify(root)
    manifest.update(target='Windows x64 / CPython 3.11', bundled_python=True,
                    bundled_ocr=False, bundled_model=False, bundled_launcher=False,
                    bundled_native_runtime=False, bundled_audio_runtime=False,
                    source_commit='a' * 40, source_tree='b' * 40)
    for name in ('runtime/python.exe', 'runtime/Lib/читання.txt', 'notices/ліцензія.txt'):
        manifest['files'][name] = put(root, name, 'Український текст'.encode())
    raw = seal(root, manifest)
    installer.verify(root)
    installer.verify(root, manifest_bytes=raw)
    assert (root / 'bundle-manifest.json').read_bytes() == raw
    assert not (root / '.venv').exists()


def test_valid_optional_spelling_and_existing_unrelated_receipts(installer, bundle, monkeypatch):
    root, manifest = bundle
    spelling(installer, root, manifest, monkeypatch)
    put(root, '.venv/installation-receipt.json')
    put(root, 'child-processes.jsonl')
    installer.verify(root)


def test_tampered_payload_still_rejected(installer, bundle):
    root, _ = bundle
    (root / 'README.txt').write_bytes(b'changed')
    with pytest.raises(ValueError, match='checksum'):
        installer.verify(root)


def test_bundled_model_is_complete_and_has_no_unlisted_files(installer, bundle):
    root, manifest = bundle
    manifest['bundled_model'] = True
    for name in ('models/minilm-manifest.json', 'models/MODEL_LICENSE.txt', 'models/minilm/model_optimized.onnx'):
        manifest['files'][name] = put(root, name)
    seal(root, manifest)
    installer.verify(root)
    put(root, 'models/minilm/unlisted.json')
    with pytest.raises(ValueError):
        installer.verify(root)
