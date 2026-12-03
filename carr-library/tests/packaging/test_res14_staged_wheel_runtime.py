"""Synthetic wheel/runtime admission; no application compilation or installation."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
from zipfile import ZipFile

import pytest


@pytest.fixture
def layout(tmp_path, monkeypatch):
    source = Path(__file__).resolve().parents[2] / 'packaging/build_windows_bundle.py'
    spec = importlib.util.spec_from_file_location('res14_builder', source)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    here = tmp_path / 'fixture' / 'packaging'
    docs = here.parent / 'docs'
    for folder in (here / 'wheel-notices', here / 'runtime-notices', here / 'audio-runtime',
                   here / 'native-runtime', docs):
        folder.mkdir(parents=True, exist_ok=True)
    (here / 'wheel-notices/SOURCES.json').write_text('[]', encoding='utf-8')
    (here / 'audio-runtime/source-lock.json').write_text('{}', encoding='utf-8')
    for name in ('install_windows.py', 'Install.cmd', 'ResearchLibrary.cmd', 'CheckInstallation.cmd',
                 'SetupLocalAudio.cmd', 'setup_local_audio.py', 'prepare_ffmpeg_runtime.py',
                 'SetupLocalNative.cmd', 'setup_local_native.py', 'prepare_native_runtime.py',
                 'add_native_runtime.py', 'setup-dependencies.json', 'Setup.cmd',
                 'SetupUkrainianVoices.cmd', 'setup_windows_prerequisites.py', 'setup_local_piper.py',
                 'SetupLocalTranslation.cmd', 'madlad_companion_delivery.py', 'build_madlad_companion.py',
                 'build_supplied_asr_companion.py', 'build_windows_bundle.py', 'windows-python.json',
                 'windows-madlad-cp311.lock', 'build_qwen_companion.py', 'qwen-owner-inputs.json'):
        (here / name).write_bytes(b'synthetic placeholder\n')
    (here / 'madlad-owner-inputs.json').write_text('{"support_blobs": {}}\n', encoding='utf-8')
    scripts = here.parent / 'scripts'
    scripts.mkdir()
    for name in ('prepare_supplied_asr.py', 'madlad_companion.py',
                 'windows_companion_process.py', 'res09_madlad_diagnostic.py', 'qwen_companion.py'):
        (scripts / name).write_bytes(b'synthetic placeholder\n')
    support = here.parent / 'src/carr_library'
    for name in ('file_publication.py', '__init__.py', 'offline_policy.py', 'native_file_metadata.py',
                 'native_runtime.py', 'audio/__init__.py', 'audio/model_manifest.py', 'audio/jobs.py',
                 'audio/paths.py', 'audio/capture_process.py', 'audio/capture_types.py',
                 'audio/windows_job.py', 'audio/cleanup.py'):
        path = support / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'synthetic placeholder\n')
    for name in ('audio/jobs.py', 'audio/capture_process.py', 'audio/model_manifest.py'):
        retained = here / 'qwen-retained-support' / name
        retained.parent.mkdir(parents=True, exist_ok=True)
        retained.write_bytes((source.parent / 'qwen-retained-support' / name).read_bytes())
    for name in ('LICENSE.bzip2.txt', 'LICENSE.cpython.txt', 'LICENSE.libffi.txt', 'LICENSE.liblzma.txt',
                 'LICENSE.libuuid.txt', 'LICENSE.openssl-3.txt', 'LICENSE.sqlite.txt', 'LICENSE.tcl.txt',
                 'LICENSE.tix.txt', 'SOURCES.json'):
        (here / 'runtime-notices' / name).write_bytes(b'synthetic placeholder\n')
    (here / 'qwen-notices').mkdir()
    (here / 'qwen-notices/llama.cpp-LICENSE.txt').write_bytes(b'synthetic placeholder\n')
    for name in ('source-lock.json', 'pe-compatibility.json', 'README.txt'):
        (here / 'native-runtime' / name).write_bytes(b'synthetic placeholder\n')
    for name in ('LOCAL_AUDIO_SETUP.md', 'LOCAL_NATIVE_SETUP.md', 'RUNNING.md', 'START_UK.txt', 'START_V3_UK.txt',
                 'WINDOWS_PREREQUISITES_SETUP.md', 'UKRAINIAN_VOICES_SETUP.txt', 'AUDIO_STUDIO_V3.md',
                 'COMPLETE_BACKUP.md', 'MANAGED_PLAYBACK_QUEUE.md', 'LEGACY_PLAYBACK_QUEUE_MIGRATION.md',
                 'SUPPLIED_TRANSCRIPTION_BACKUP.md', 'LOCAL_TRANSLATION_SETUP.txt', 'LOCAL_PLANNER_SETUP.txt'):
        (docs / name).write_text('Синтетичний матеріал\n', encoding='utf-8')
    monkeypatch.setattr(mod, 'HERE', here)
    wheels = tmp_path / 'Колекція wheels'
    wheels.mkdir()
    dep = wheels / 'fixture-1.0-py3-none-any.whl'
    app = tmp_path / 'universal_research_library-1.0-py3-none-any.whl'
    lock = tmp_path / 'windows.lock'
    output = tmp_path / 'Поставка'
    dep.write_bytes(wheel('fixture'))
    app.write_bytes(wheel('universal_research_library', requires=('fixture==1.0',), entry=True))
    lock.write_text(f'fixture==1.0 --hash=sha256:{digest(dep.read_bytes())}\n', encoding='utf-8')
    return mod, dep, app, lock, output


def digest(data):
    return hashlib.sha256(data).hexdigest()


def wheel(name, *, declared=None, version='1.0', requires=(), entry=False):
    data = io.BytesIO()
    with ZipFile(data, 'w') as archive:
        metadata = f'Metadata-Version: 2.3\nName: {declared or name}\nVersion: {version}\n'
        metadata += ''.join(f'Requires-Dist: {item}\n' for item in requires)
        archive.writestr(f'{name}-1.0.dist-info/METADATA', metadata)
        if entry:
            archive.writestr('carr_library/__main__.py', '# synthetic only\n')
    return data.getvalue()


def build(layout, **kw):
    mod, dep, app, lock, output = layout
    return mod.build_bundle(app, dep.parent, lock, output, **kw)


def swap_on_hash(monkeypatch, mod, target, replacement, *, after=False):
    real = mod.sha256
    changed = False

    def hashing(path):
        nonlocal changed
        if path == target and not changed:
            changed = True
            if after:
                observed = real(path)
                path.write_bytes(replacement)
                return observed
            path.write_bytes(replacement)
        return real(path)

    monkeypatch.setattr(mod, 'sha256', hashing)


def no_publication(output):
    assert not output.exists()
    assert not list(output.parent.glob('carr-bundle-*'))


@pytest.mark.parametrize('bad,reason', [
    (dict(requires=('missing==1.0',)), 'unsatisfied Windows dependency'),
    (dict(requires=('missing==1.0; sys_platform == "win32"',)), 'unsatisfied Windows dependency'),
    (dict(requires=('fixture==9.0',)), 'unsatisfied Windows dependency'),
    (dict(requires=('fixture @ https://example.invalid/fixture.whl',)), 'unsatisfied Windows dependency'),
    (dict(declared='unrelated'), 'wheel name and metadata differ'),
    (dict(version='2.0'), 'wheel name and metadata differ'),
])
def test_approved_dependency_metadata_not_earlier_path_version(layout, monkeypatch, bad, reason):
    mod, dep, app, lock, output = layout
    admitted = wheel('fixture', **bad)
    lock.write_text(f'fixture==1.0 --hash=sha256:{digest(admitted)}\n', encoding='utf-8')
    swap_on_hash(monkeypatch, mod, dep, admitted)
    with pytest.raises(ValueError, match=reason):
        build(layout)
    no_publication(output)


@pytest.mark.parametrize('bad,reason', [
    (dict(entry=False), 'production entrypoint'),
    (dict(entry=True, requires=('missing==1.0',)), 'unsatisfied Windows dependency'),
    (dict(entry=True, declared='unrelated'), 'wheel name and metadata differ'),
    (dict(entry=True, version='2.0'), 'wheel name and metadata differ'),
])
def test_application_metadata_and_entrypoint_from_staged_wheel(layout, monkeypatch, bad, reason):
    mod, dep, app, lock, output = layout
    swap_on_hash(monkeypatch, mod, app, wheel('universal_research_library', **bad))
    with pytest.raises(ValueError, match=reason):
        build(layout)
    no_publication(output)


def test_source_receipt_does_not_replace_staged_dependency_preflight(layout, monkeypatch):
    mod, dep, app, lock, output = layout
    admitted = wheel('universal_research_library', requires=('missing==1.0',), entry=True)

    def verify(path, commit):
        assert path == app
        app.write_bytes(admitted)
        return {'wheel_sha256': digest(admitted), 'source_tree': 'b' * 40}

    monkeypatch.setattr(mod, 'verify_application_source', verify)
    with pytest.raises(ValueError, match='unsatisfied Windows dependency'):
        build(layout, source_commit='a' * 40)
    no_publication(output)


def test_admitted_valid_dependency_and_windows_marker(layout, monkeypatch):
    mod, dep, app, lock, output = layout
    admitted = wheel('fixture', requires=('missing==1.0; sys_platform == "linux"',))
    lock.write_text(f'fixture==1.0 --hash=sha256:{digest(admitted)}\n', encoding='utf-8')
    swap_on_hash(monkeypatch, mod, dep, admitted)
    result = build(layout)
    assert result['wheels'] == 2
    assert (output / 'wheelhouse' / dep.name).read_bytes() == admitted
    assert digest(admitted) in (output / 'install.lock').read_text(encoding='utf-8')


def test_late_application_replacement_after_admission_rejected(layout, monkeypatch):
    mod, dep, app, lock, output = layout
    swap_on_hash(monkeypatch, mod, app, wheel('universal_research_library', entry=False), after=True)
    with pytest.raises(ValueError, match='wheel changed during bundle assembly'):
        build(layout)
    no_publication(output)


def runtime_archive(payload):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode='w:gz') as archive:
        member = tarfile.TarInfo('python/fixture.txt')
        member.size = len(payload)
        archive.addfile(member, io.BytesIO(payload))
    return data.getvalue()


def runtime_fixture(layout):
    mod, dep, app, lock, output = layout
    runtime = output.parent / 'runtime.tar.gz'
    admitted = runtime_archive(b'approved synthetic runtime')
    runtime.write_bytes(admitted)
    provenance = mod.HERE / 'windows-python.json'
    original = (json.dumps({'download': {'sha256': digest(admitted)}}) + '\n').encode()
    provenance.write_bytes(original)
    return runtime, provenance, original


@pytest.mark.parametrize('replacement', [b'changed synthetic runtime!', b'other runtime content'])
def test_runtime_archive_replacement_after_initial_digest(layout, monkeypatch, replacement):
    mod, dep, app, lock, output = layout
    runtime, provenance, original = runtime_fixture(layout)
    swap_on_hash(monkeypatch, mod, runtime, runtime_archive(replacement), after=True)
    with pytest.raises(ValueError, match='Python runtime archive changed during bundle assembly'):
        build(layout, python_archive=runtime)
    no_publication(output)


def test_runtime_provenance_exact_admitted_bytes(layout, monkeypatch):
    mod, dep, app, lock, output = layout
    runtime, provenance, original = runtime_fixture(layout)
    real = mod.sha256

    def hashing(path):
        observed = real(path)
        if path == runtime:
            provenance.write_bytes(b'{"download":{"sha256":"changed"}}\n')
        return observed

    monkeypatch.setattr(mod, 'sha256', hashing)
    build(layout, python_archive=runtime)
    assert (output / 'python-provenance.json').read_bytes() == original
    assert (output / 'runtime/fixture.txt').read_bytes() == b'approved synthetic runtime'
    assert not (output / '_python-input.tar.gz').exists()


def test_runtime_provenance_read_budget(layout):
    mod, dep, app, lock, output = layout
    runtime, provenance, original = runtime_fixture(layout)
    provenance.write_bytes(original + b' ' * (1024 * 1024))
    with pytest.raises(ValueError, match='provenance exceeds its build budget'):
        build(layout, python_archive=runtime)
    no_publication(output)


def test_valid_runtime_and_bundle_manifest(layout):
    mod, dep, app, lock, output = layout
    runtime, provenance, original = runtime_fixture(layout)
    build(layout, python_archive=runtime)
    manifest = json.loads((output / 'bundle-manifest.json').read_bytes())
    assert manifest['bundled_python'] is True
    assert manifest['files']['runtime/fixture.txt'] == digest(b'approved synthetic runtime')
    assert manifest['files']['python-provenance.json'] == digest(original)
    assert (output / 'python-provenance.json').read_bytes() == original
    assert not (output / '_python-input.tar.gz').exists()
