"""Synthetic supplement admission: real files, ZIPs, verification and exclusive rename.

No application package is built or installed; no DLL or application code is executed.
"""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from carr_library import file_publication, native_runtime as native

ROOT = Path(__file__).resolve().parents[2]
APP = 'wheelhouse/universal_research_library-fixture.whl'
MANIFEST = 'bundle-manifest.json'


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wheel(compatible):
    buffer = io.BytesIO()
    with ZipFile(buffer, 'w') as archive:
        archive.writestr('carr_library/native_runtime.py', b'synthetic fixture')
        archive.writestr('carr_library/native_checks.py' if compatible else
                         'carr_library/missing_check.py', b'synthetic fixture')
    return buffer.getvalue()


def snapshot(root):
    return {p.relative_to(root).as_posix(): sha(p) for p in root.rglob('*')
            if p.is_file()}


def seal(bundle, **overrides):
    files = snapshot(bundle)
    files.pop(MANIFEST, None)
    manifest = dict(schema=1, target='Windows x64 / CPython 3.11',
                    source_commit='a' * 40, bundled_python=True,
                    bundled_native_runtime=False, files=files)
    manifest.update(overrides)
    (bundle / MANIFEST).write_text(json.dumps(manifest), encoding='utf-8')
    return manifest


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, 'path', list(sys.path))
    module = load_module(ROOT / 'packaging/add_native_runtime.py', 'res14_supplement')
    bundle = tmp_path / 'base'
    runtime = tmp_path / 'supplement'
    output = tmp_path / 'готова поставка'
    for name in ('install.lock', 'install_windows.py', 'Install.cmd', 'ResearchLibrary.cmd',
                 'CheckInstallation.cmd', 'README.txt', 'runtime/python.exe', *(
                     'runtime/' + name for name in native.HOST_DLLS)):
        path = bundle / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(('fixture ' + name).encode())
    path = bundle / APP
    path.parent.mkdir()
    path.write_bytes(wheel(True))
    pins = {name: sha(bundle / 'runtime' / name) for name in native.HOST_DLLS}
    monkeypatch.setattr(native, 'HOST_DLLS', pins)
    seal(bundle)
    binary = bytearray(134)
    binary[:2] = b'MZ'
    struct.pack_into('<I', binary, 60, 128)
    binary[128:] = b'PE\0\0\x64\x86'
    for name in native.FILES:
        path = runtime / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(binary if name.startswith('bin/') else b'synthetic notice\n')
    dlls = {name: (len(binary), sha(runtime / 'bin' / name)) for name in native.DLLS}
    monkeypatch.setattr(native, 'DLLS', dlls)
    lock = {'selected_original_files': {'Library/bin/' + name: {
        'destination': 'bin/' + name, 'size': size, 'sha256': digest}
        for name, (size, digest) in dlls.items()}}
    for name in native.FILES:
        if name.startswith('licenses/'):
            path = runtime / name
            lock['selected_original_files']['info/' + name] = {
                'destination': name, 'size': path.stat().st_size, 'sha256': sha(path)}
    lock_path = runtime / 'provenance/source-lock.json'
    lock_path.write_text(json.dumps(lock), encoding='utf-8')
    lock_hash = sha(lock_path)
    monkeypatch.setattr(native, 'SOURCE_LOCK_SHA256', lock_hash)
    (runtime / native.MANIFEST).write_text(json.dumps(dict(
        schema=1, target='Windows x64', use_scope='private-local-installation',
        source_lock_sha256=lock_hash, files=snapshot(runtime))), encoding='utf-8')
    return SimpleNamespace(module=module, bundle=bundle, runtime=runtime, output=output)


def attach(s):
    return s.module.attach_runtime(s.bundle, s.runtime, s.output)


def after_verify(s, monkeypatch, callback):
    """Inject a change after the actual installer verifier returns successfully."""
    real_spec = importlib.util.spec_from_file_location
    real_module = importlib.util.module_from_spec

    def spec(*args, **kwargs):
        value = real_spec(*args, **kwargs)
        execute = value.loader.exec_module

        def load(module):
            execute(module)
            original = module.verify

            def verify(root, **kw):
                original(root, **kw)
                callback(root)

            module.verify = verify

        value.loader.exec_module = load
        return value

    monkeypatch.setattr(s.module, 'importlib', SimpleNamespace(util=SimpleNamespace(
        spec_from_file_location=spec, module_from_spec=real_module)))


def test_complete_commit_preserves_sources_and_receipt(setup):
    s = setup
    before = snapshot(s.bundle), snapshot(s.runtime)
    receipt = attach(s)
    assert (snapshot(s.bundle), snapshot(s.runtime)) == before
    assert receipt['manifest_sha256'] == sha(s.output / MANIFEST)
    assert receipt['native_windows_execution'] == 'NOT_RUN'
    installer = load_module(ROOT / 'packaging/install_windows.py', 'res14_verify_output')
    installer.verify(s.output)
    assert native.verify_native_runtime(s.output / native.DIRECTORY) == receipt['native_runtime']
    assert not list(s.output.parent.glob('carr-native-bundle-*'))


def test_manifest_change_after_verification_cannot_expand_inventory(setup, monkeypatch):
    s = setup
    # The unlisted file was never admitted by the initial verifier.
    extra = s.bundle / 'unlisted-local.txt'
    extra.write_bytes(b'synthetic private material')
    def mutate(root):
        if root == s.bundle:
            changed = json.loads((root / MANIFEST).read_text(encoding='utf-8'))
            changed['files'][extra.name] = sha(extra)
            changed['source_commit'] = 'b' * 40
            (root / MANIFEST).write_text(json.dumps(changed), encoding='utf-8')
    after_verify(s, monkeypatch, mutate)
    attach(s)
    published = json.loads((s.output / MANIFEST).read_text(encoding='utf-8'))
    assert published['source_commit'] == 'a' * 40
    assert extra.name not in published['files'] and not (s.output / extra.name).exists()


@pytest.mark.parametrize('which', ['host', 'application'])
def test_compatibility_checks_bind_copied_bytes(setup, monkeypatch, which):
    s = setup
    name = 'runtime/' + next(iter(native.HOST_DLLS)) if which == 'host' else APP
    path = s.bundle / name
    good = path.read_bytes()
    bad = b'incompatible host' if which == 'host' else wheel(False)
    path.write_bytes(bad)
    seal(s.bundle)
    after_verify(s, monkeypatch, lambda root: path.write_bytes(good) if root == s.bundle else None)
    original = s.module.shutil.copy2

    def copy(source, destination, *args, **kwargs):
        if Path(source) == path:
            path.write_bytes(bad)
        return original(source, destination, *args, **kwargs)

    monkeypatch.setattr(s.module.shutil, 'copy2', copy)
    with pytest.raises(ValueError, match='reviewed runtime|activation and diagnostics'):
        attach(s)
    assert not s.output.exists()


@pytest.mark.parametrize('change', ['duplicate', 'bool-schema', 'int-python', 'oversize'])
def test_manifest_metadata_admission(setup, change):
    s = setup
    path = s.bundle / MANIFEST
    if change == 'duplicate':
        raw = path.read_bytes()
        path.write_bytes(b'{"schema": 1,' + raw[1:])
    elif change == 'bool-schema':
        seal(s.bundle, schema=True)
    elif change == 'int-python':
        seal(s.bundle, bundled_python=1)
    else:
        path.write_bytes(path.read_bytes() + b' ' * native.MAX_MANIFEST)
    with pytest.raises(ValueError):
        attach(s)
    assert not s.output.exists()


def test_late_unlisted_supplement_is_not_copied(setup, monkeypatch):
    s = setup
    original = native.verify_native_runtime
    def verify(path):
        report = original(path)
        if path == s.runtime:
            (path / 'unlisted-local.txt').write_bytes(b'synthetic private material')
        return report
    monkeypatch.setattr(native, 'verify_native_runtime', verify)
    attach(s)
    assert not (s.output / native.DIRECTORY / 'unlisted-local.txt').exists()
    assert native.verify_native_runtime(s.output / native.DIRECTORY)['files'] == len(native.FILES)


def test_late_known_supplement_change_is_rejected(setup, monkeypatch):
    s = setup
    original = native.verify_native_runtime
    def verify(path):
        report = original(path)
        if path == s.runtime:
            (path / 'README.txt').write_bytes(b'changed notice')
        return report
    monkeypatch.setattr(native, 'verify_native_runtime', verify)
    with pytest.raises(ValueError, match='checksum'):
        attach(s)
    assert not s.output.exists()


def test_no_incremental_move_of_public_output(setup, monkeypatch):
    s = setup
    def move(*args, **kwargs):
        raise OSError('synthetic incremental publication failure')
    monkeypatch.setattr(s.module.shutil, 'move', move)
    attach(s)
    assert (s.output / MANIFEST).is_file()


def test_publication_failure_leaves_no_output_and_allows_retry(setup, monkeypatch):
    s = setup
    original = file_publication.publish_directory_no_replace
    def fail(stage, destination):
        assert (stage / MANIFEST).is_file()
        assert not destination.exists()
        raise OSError('synthetic commit failure')
    monkeypatch.setattr(file_publication, 'publish_directory_no_replace', fail)
    with pytest.raises(OSError, match='synthetic commit failure'):
        attach(s)
    assert not s.output.exists()
    assert not list(s.output.parent.glob('carr-native-bundle-*'))
    monkeypatch.setattr(file_publication, 'publish_directory_no_replace', original)
    attach(s)
    assert (s.output / MANIFEST).is_file()


@pytest.mark.parametrize('populated', [False, True])
def test_concurrent_destination_is_not_replaced(setup, monkeypatch, populated):
    s = setup
    def mutate(root):
        if root != s.bundle:
            s.output.mkdir()
            if populated:
                (s.output / 'owner.txt').write_bytes(b'owner file')
    after_verify(s, monkeypatch, mutate)
    with pytest.raises(FileExistsError):
        attach(s)
    assert snapshot(s.output) == ({'owner.txt': hashlib.sha256(b'owner file').hexdigest()}
                                  if populated else {})


def test_output_inside_supplement_rejected_before_stage(setup, monkeypatch):
    s = setup
    s.output = s.runtime / 'new-parent' / 'output'
    def unexpected(*args, **kwargs):
        raise AssertionError('must not begin recursive staging')
    monkeypatch.setattr(s.module, 'TemporaryDirectory', unexpected)
    with pytest.raises(ValueError, match='outside'):
        attach(s)
    assert not s.output.parent.exists()


@pytest.mark.parametrize('which', ['bundle-ancestor', 'output-ancestor', 'manifest'])
def test_linked_source_or_destination_rejected(setup, which):
    s = setup
    alias = s.bundle.parent / 'alias'
    try:
        if which == 'manifest':
            actual = s.bundle.parent / 'real-manifest.json'
            (s.bundle / MANIFEST).rename(actual)
            (s.bundle / MANIFEST).symlink_to(actual)
        else:
            alias.symlink_to(s.bundle.parent, target_is_directory=True)
            if which == 'bundle-ancestor':
                s.bundle = alias / s.bundle.name
            else:
                s.output = alias / 'new-parent' / 'output'
    except OSError as exc:
        pytest.skip('Host does not support symlinks: ' + str(exc))
    with pytest.raises(ValueError, match='ordinary'):
        attach(s)
    assert not s.output.exists()
    if which == 'output-ancestor':
        assert not s.output.parent.exists()


def test_bundle_parent_traversal_is_rejected(setup):
    s = setup
    s.bundle = s.bundle / '..' / s.bundle.name
    with pytest.raises(ValueError, match='traversal'):
        attach(s)
    assert not s.output.exists()


@pytest.mark.parametrize('which', ['payload', 'inner-manifest', 'extra-file'])
def test_final_seal_preserves_verified_native_authority(setup, monkeypatch, which):
    s = setup
    original = native.verify_native_runtime
    def verify(path):
        report = original(path)
        if path != s.runtime:
            if which == 'payload':
                (path / 'README.txt').write_bytes(b'changed after admission')
            elif which == 'inner-manifest':
                with (path / native.MANIFEST).open('ab') as stream:
                    stream.write(b' ')
            else:
                (path / 'unlisted-local.txt').write_bytes(b'synthetic unadmitted bytes')
        return report
    monkeypatch.setattr(native, 'verify_native_runtime', verify)
    before = snapshot(s.bundle), snapshot(s.runtime)
    with pytest.raises(ValueError):
        attach(s)
    assert not s.output.exists()
    assert not list(s.output.parent.glob('carr-native-bundle-*'))
    assert (snapshot(s.bundle), snapshot(s.runtime)) == before
    monkeypatch.setattr(native, 'verify_native_runtime', original)
    receipt = attach(s)
    assert receipt['manifest_sha256'] == sha(s.output / MANIFEST)


@pytest.mark.parametrize('which', ['outer-manifest', 'base-payload', 'native-payload',
                                   'extra-file', 'extra-directory', 'base-missing',
                                   'base-link', 'root-link'])
def test_final_seal_rejects_changes_after_installer_verification(setup, monkeypatch, which):
    s = setup
    def mutate(root):
        if root == s.bundle:
            return
        if which == 'outer-manifest':
            with (root / MANIFEST).open('ab') as stream:
                stream.write(b' ')
        elif which == 'base-payload':
            (root / 'install.lock').write_bytes(b'synthetic changed lock')
        elif which == 'native-payload':
            (root / native.DIRECTORY / 'README.txt').write_bytes(b'changed notice')
        elif which == 'extra-file':
            (root / 'unlisted-local.txt').write_bytes(b'synthetic unadmitted bytes')
        elif which == 'extra-directory':
            (root / 'unlisted-directory').mkdir()
        elif which == 'base-missing':
            (root / 'install.lock').unlink()
        elif which == 'base-link':
            (root / 'install.lock').unlink()
            try:
                (root / 'install.lock').symlink_to(s.bundle / 'install.lock')
            except OSError as exc:
                pytest.skip('Host does not support symlinks: ' + str(exc))
        else:
            moved = root.with_name('moved-stage')
            root.rename(moved)
            try:
                root.symlink_to(moved, target_is_directory=True)
            except OSError as exc:
                pytest.skip('Host does not support symlinks: ' + str(exc))
    after_verify(s, monkeypatch, mutate)
    before = snapshot(s.bundle), snapshot(s.runtime)
    with pytest.raises(ValueError):
        attach(s)
    assert not s.output.exists()
    assert not list(s.output.parent.glob('carr-native-bundle-*'))
    assert (snapshot(s.bundle), snapshot(s.runtime)) == before
