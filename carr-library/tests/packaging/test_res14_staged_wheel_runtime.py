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
                   here / 'native-runtime', here / 'qwen-setup', here / 'hymt3-setup/context-v1',
                   here / 'omnivoice-cpu-setup', here / 'research-model-setup',
                   here.parent / 'scripts', docs):
        folder.mkdir(parents=True, exist_ok=True)
    (here / 'wheel-notices/SOURCES.json').write_text('[]', encoding='utf-8')
    (here / 'audio-runtime/source-lock.json').write_text('{}', encoding='utf-8')
    for name in ('install_windows.py', 'Install.cmd', 'ResearchLibrary.cmd', 'CheckInstallation.cmd',
                 'SetupLocalAudio.cmd', 'setup_local_audio.py', 'prepare_ffmpeg_runtime.py',
                 'Setup.cmd', 'SetupUkrainianVoices.cmd', 'SetupLocalModel.cmd', 'StartLocalModel.cmd',
                 'SetupLocalResearchModel.cmd', 'StartLocalResearchModel.cmd',
                 'setup_local_research_model.py', 'setup_local_native.py', 'setup_local_piper.py', 'prepare_native_runtime.py',
                 'setup_local_model.py', 'SetupLocalTranslator.cmd', 'StartLocalTranslator.cmd',
                 'setup_local_translation.py', 'SetupCpuVoice.cmd', 'setup_omnivoice_cpu.py',
                 'SetupOnThisPC.cmd', 'setup_local_install.py', 'local-install-helper.lock.json',
                 'add_native_runtime.py'):
        (here / name).write_bytes(b'synthetic placeholder\n')
    for name in ('prepare_supplied_asr.py', 'supplied_asr_v43_bridge.py'):
        (here.parent / 'scripts' / name).write_bytes(b'synthetic placeholder\n')
    for name in ('source-lock.json', 'pe-compatibility.json', 'README.txt'):
        (here / 'native-runtime' / name).write_bytes(b'synthetic placeholder\n')
    for name in ('source-lock.json', 'LLAMA_LICENSE.txt', 'LLVM_LICENSE.txt',
                 'QWEN_LICENSE.txt', 'QWEN_MODEL_CARD.md'):
        (here / 'qwen-setup' / name).write_bytes(b'synthetic placeholder\n')
    for name in ('source-lock.json', 'resonance_hymt3_protocol.py',
                 'resonance_hymt3_bridge.py', 'NOTICES.txt'):
        (here / 'hymt3-setup' / name).write_bytes(b'synthetic placeholder\n')
    for name in ('resonance_hymt3_protocol.py', 'resonance_hymt3_bridge.py'):
        (here / 'hymt3-setup/context-v1' / name).write_bytes(b'synthetic placeholder\n')
    for name in ('omnivoice-cpu-runtime.json', 'README_UK.txt'):
        (here / 'omnivoice-cpu-setup' / name).write_bytes(b'synthetic placeholder\n')
    for name in ('source-lock.json', 'LLAMA_LICENSE.txt', 'LLVM_LICENSE.txt',
                 'QWEN3_LICENSE.txt', 'QWEN3_MODEL_CARD.md', 'QUANT_MODEL_CARD.md'):
        (here / 'research-model-setup' / name).write_bytes(b'synthetic placeholder\n')
    for name, destination in _RETRIEVAL_SETUP_FILES:
        path = here.parent / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'synthetic optional setup source\n')
    for name in ('LOCAL_AUDIO_SETUP.md', 'RUNNING.md', 'START_UK.txt', 'START_V3_UK.txt',
                 'LOCAL_NATIVE_SETUP.md', 'UKRAINIAN_VOICES_SETUP.txt', 'SAPI4_COMPATIBILITY_UK.md',
                 'LOCAL_MODEL_SETUP_UK.txt', 'LOCAL_MODEL_SETUP_EN.txt', 'START_MUSICGEN_UK.md',
                 'LOCAL_TRANSLATOR_SETUP_UK.txt', 'LOCAL_TRANSLATOR_SETUP_EN.txt', 'LOCAL_INSTALL_SETUP_UK.md'):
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


# Exact source-to-sealed-payload contract for the mandatory local setup
# sources introduced after the original synthetic fixture. These are plain
# test bytes, never downloaded binaries, weights or real notices.
_RETRIEVAL_SETUP_FILES = (
    ('packaging/SetupRetrievalResource.cmd', 'SetupRetrievalResource.cmd'),
    ('docs/LOCAL_RETRIEVAL_RESOURCE_SETUP_UK_EN.txt', 'LOCAL_RETRIEVAL_RESOURCE_SETUP_UK_EN.txt'),
    *((relative, 'tools/p8-setup/' + relative) for relative in (
        'packaging/prepare_p8_windows.py', 'packaging/p8-setup/source-lock.json',
        'src/carr_library/p8_resource_transform.py', 'src/carr_library/audio/windows_job.py',
        'src/carr_library/semantic_p8_registry.py', 'src/carr_library/file_publication.py',
        'scripts/prepare_p8_qwen3_scoring_head.py', 'packaging/wheel-notices/flatbuffers-LICENSE.txt',
        'src/carr_library/__init__.py', 'src/carr_library/offline_policy.py',
        'src/carr_library/audio/__init__.py', 'src/carr_library/audio/cleanup.py',
        'src/carr_library/audio/capture_types.py', 'src/carr_library/installation_lease.py')),
)

_SETUP_FILES = (
    ('packaging/SetupOnThisPC.cmd', 'SetupOnThisPC.cmd'),
    ('packaging/setup_local_install.py', 'tools/install-setup/setup_local_install.py'),
    ('packaging/local-install-helper.lock.json', 'tools/install-setup/local-install-helper.lock.json'),
    ('packaging/add_native_runtime.py', 'tools/install-setup/add_native_runtime.py'),
    ('packaging/install_windows.py', 'tools/install-setup/install_windows.py'),
    ('packaging/prepare_native_runtime.py', 'tools/install-setup/prepare_native_runtime.py'),
    ('packaging/native-runtime/source-lock.json', 'tools/install-setup/native-runtime/source-lock.json'),
    ('packaging/native-runtime/pe-compatibility.json', 'tools/install-setup/native-runtime/pe-compatibility.json'),
    ('packaging/native-runtime/README.txt', 'tools/install-setup/native-runtime/README.txt'),
    ('docs/LOCAL_INSTALL_SETUP_UK.md', 'LOCAL_INSTALL_SETUP_UK.txt'),
    ('scripts/prepare_supplied_asr.py', 'tools/transcription-setup/prepare_supplied_asr.py'),
    ('scripts/supplied_asr_v43_bridge.py', 'tools/transcription-setup/supplied_asr_v43_bridge.py'),
    ('packaging/Setup.cmd', 'Setup.cmd'),
    ('packaging/SetupUkrainianVoices.cmd', 'SetupUkrainianVoices.cmd'),
    ('packaging/SetupLocalModel.cmd', 'SetupLocalModel.cmd'),
    ('packaging/StartLocalModel.cmd', 'StartLocalModel.cmd'),
    ('packaging/setup_local_native.py', 'tools/native-setup/setup_local_native.py'),
    ('docs/LOCAL_NATIVE_SETUP.md', 'LOCAL_NATIVE_SETUP.txt'),
    ('packaging/setup_local_piper.py', 'tools/piper-setup/setup_local_piper.py'),
    ('packaging/prepare_native_runtime.py', 'tools/piper-setup/prepare_native_runtime.py'),
    ('packaging/native-runtime/source-lock.json', 'tools/piper-setup/native-runtime/source-lock.json'),
    ('packaging/native-runtime/pe-compatibility.json', 'tools/piper-setup/native-runtime/pe-compatibility.json'),
    ('packaging/native-runtime/README.txt', 'tools/piper-setup/native-runtime/README.txt'),
    ('docs/UKRAINIAN_VOICES_SETUP.txt', 'UKRAINIAN_VOICES_SETUP.txt'),
    ('docs/SAPI4_COMPATIBILITY_UK.md', 'SAPI4_COMPATIBILITY_UK.txt'),
    ('packaging/setup_local_model.py', 'tools/qwen-setup/setup_local_model.py'),
    ('packaging/qwen-setup/source-lock.json', 'tools/qwen-setup/source-lock.json'),
    ('packaging/qwen-setup/LLAMA_LICENSE.txt', 'tools/qwen-setup/LLAMA_LICENSE.txt'),
    ('packaging/qwen-setup/LLVM_LICENSE.txt', 'tools/qwen-setup/LLVM_LICENSE.txt'),
    ('packaging/qwen-setup/QWEN_LICENSE.txt', 'tools/qwen-setup/QWEN_LICENSE.txt'),
    ('packaging/qwen-setup/QWEN_MODEL_CARD.md', 'tools/qwen-setup/QWEN_MODEL_CARD.md'),
    ('docs/LOCAL_MODEL_SETUP_UK.txt', 'LOCAL_MODEL_SETUP_UK.txt'),
    ('docs/LOCAL_MODEL_SETUP_EN.txt', 'LOCAL_MODEL_SETUP_EN.txt'),
    ('docs/START_MUSICGEN_UK.md', 'START_MUSICGEN_UK.txt'),
    ('packaging/SetupLocalTranslator.cmd', 'SetupLocalTranslator.cmd'),
    ('packaging/StartLocalTranslator.cmd', 'StartLocalTranslator.cmd'),
    ('packaging/setup_local_translation.py', 'tools/hymt3-setup/setup_local_translation.py'),
    ('packaging/hymt3-setup/source-lock.json', 'tools/hymt3-setup/source-lock.json'),
    ('packaging/hymt3-setup/resonance_hymt3_protocol.py', 'tools/hymt3-setup/resonance_hymt3_protocol.py'),
    ('packaging/hymt3-setup/resonance_hymt3_bridge.py', 'tools/hymt3-setup/resonance_hymt3_bridge.py'),
    ('packaging/hymt3-setup/NOTICES.txt', 'tools/hymt3-setup/NOTICES.txt'),
    ('packaging/hymt3-setup/context-v1/resonance_hymt3_protocol.py',
     'tools/hymt3-setup/context-v1/resonance_hymt3_protocol.py'),
    ('packaging/hymt3-setup/context-v1/resonance_hymt3_bridge.py',
     'tools/hymt3-setup/context-v1/resonance_hymt3_bridge.py'),
    ('docs/LOCAL_TRANSLATOR_SETUP_UK.txt', 'LOCAL_TRANSLATOR_SETUP_UK.txt'),
    ('docs/LOCAL_TRANSLATOR_SETUP_EN.txt', 'LOCAL_TRANSLATOR_SETUP_EN.txt'),
    ('packaging/SetupCpuVoice.cmd', 'SetupCpuVoice.cmd'),
    ('packaging/setup_omnivoice_cpu.py', 'tools/omnivoice-cpu-setup/setup_omnivoice_cpu.py'),
    ('packaging/omnivoice-cpu-setup/omnivoice-cpu-runtime.json', 'tools/omnivoice-cpu-setup/omnivoice-cpu-runtime.json'),
    ('packaging/omnivoice-cpu-setup/README_UK.txt', 'tools/omnivoice-cpu-setup/README_UK.txt'),
    ('packaging/SetupLocalResearchModel.cmd', 'SetupLocalResearchModel.cmd'),
    ('packaging/StartLocalResearchModel.cmd', 'StartLocalResearchModel.cmd'),
    ('packaging/setup_local_research_model.py', 'tools/research-model-setup/setup_local_research_model.py'),
    ('packaging/research-model-setup/source-lock.json', 'tools/research-model-setup/source-lock.json'),
    ('packaging/research-model-setup/LLAMA_LICENSE.txt', 'tools/research-model-setup/LLAMA_LICENSE.txt'),
    ('packaging/research-model-setup/LLVM_LICENSE.txt', 'tools/research-model-setup/LLVM_LICENSE.txt'),
    ('packaging/research-model-setup/QWEN3_LICENSE.txt', 'tools/research-model-setup/QWEN3_LICENSE.txt'),
    ('packaging/research-model-setup/QWEN3_MODEL_CARD.md', 'tools/research-model-setup/QWEN3_MODEL_CARD.md'),
    ('packaging/research-model-setup/QUANT_MODEL_CARD.md', 'tools/research-model-setup/QUANT_MODEL_CARD.md'),
    *_RETRIEVAL_SETUP_FILES,
)


def test_required_setup_sources_are_sealed_with_exact_bytes(layout):
    mod, dep, app, lock, output = layout
    expected = {}
    for number, (source, destination) in enumerate(_SETUP_FILES):
        raw = f'synthetic distinct setup source {source}\n'.encode('utf-8')
        (mod.HERE.parent / source).write_bytes(raw)
        expected[destination] = raw
    receipt = build(layout)
    manifest_path = output / 'bundle-manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    for destination, raw in expected.items():
        assert (output / destination).read_bytes() == raw
        assert manifest['files'][destination] == digest(raw)
    assert receipt['manifest_sha256'] == digest(manifest_path.read_bytes())


@pytest.mark.parametrize('source,destination', _SETUP_FILES)
def test_missing_required_setup_source_never_publishes(layout, source, destination):
    mod, dep, app, lock, output = layout
    original = dep.read_bytes(), app.read_bytes(), lock.read_bytes()
    missing = mod.HERE.parent / source
    missing.unlink()
    with pytest.raises(FileNotFoundError) as error:
        build(layout)
    assert Path(error.value.filename) == missing
    no_publication(output)
    assert original == (dep.read_bytes(), app.read_bytes(), lock.read_bytes())
