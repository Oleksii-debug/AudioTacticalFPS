"""Real archive/staging contracts for local CPU setup, without native model execution."""
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
from types import SimpleNamespace
import zipfile

import pytest

from carr_library.audio import omnivoice_cpu_runtime as cpu
from carr_library.audio.model_manifest import ModelManifestError
from carr_library.audio.models import digest

PATH = Path(__file__).resolve().parents[2] / 'packaging/setup_omnivoice_cpu.py'
SPEC = importlib.util.spec_from_file_location('_cpu_setup_contract', PATH)
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def _json(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':')) + '\n').encode()


def _archive(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w') as archive:
        for name, raw in sorted(files.items()):
            info = zipfile.ZipInfo(M.ARCHIVE_PREFIX + name)
            # Preserve intentionally hostile wire spelling on Windows, too.
            info.filename = M.ARCHIVE_PREFIX + name
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            info.compress_type = zipfile.ZIP_STORED
            archive.writestr(info, raw)
    return output.getvalue()


@pytest.fixture
def package(tmp_path, monkeypatch):
    files = {
        cpu.PYTHON: b'physical-python-fixture',
        cpu.LOADER: b'unchanged-loader-fixture',
        cpu.CATALOG: b'language_id\tname\nen\tEnglish\nuk\tUkrainian\n',
        cpu.NATIVE + '/libomnivoice.dll': b'native-fixture',
        cpu.NATIVE + '/libc++.dll': b'cxx-fixture',
        cpu.NATIVE + '/libunwind.dll': b'unwind-fixture',
        cpu.MODELS + '/omnivoice-base-Q4_K_M.gguf': b'base-model-fixture',
        cpu.MODELS + '/omnivoice-tokenizer-Q4_K_M.gguf': b'tokenizer-fixture',
        'runtime/Lib/site-packages/reviewed.py': b'FIXED = True\n',
    }
    manifest = {'schema': 1, 'profile': 'omnivoice-cpu-avx2-fma-v1',
                'minimum_cpu': list(cpu.MINIMUM_CPU),
                'files': {name: {'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}
                          for name, raw in files.items()}}
    raw_manifest = _json(manifest)
    manifest_sha = sha256(raw_manifest).hexdigest()
    monkeypatch.setattr(cpu, 'MANIFEST_SHA256', manifest_sha)
    monkeypatch.setattr(cpu, 'RUNTIME_ID', digest({'profile': manifest['profile'], 'manifest_sha256': manifest_sha}))
    support = tmp_path / 'support'
    support.mkdir()
    marker = support / cpu.MANIFEST_NAME
    marker.write_bytes(raw_manifest)
    monkeypatch.setattr(M, 'MANIFEST', marker)
    archive = tmp_path / 'delivered.zip'
    raw_archive = _archive(files)
    archive.write_bytes(raw_archive)
    monkeypatch.setattr(M, 'ARCHIVE_BYTES', len(raw_archive))
    monkeypatch.setattr(M, 'ARCHIVE_SHA256', sha256(raw_archive).hexdigest())
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        assert command[1:6] == ['-I', '-B', '-X', 'utf8', '-c']
        assert command[6] == cpu._CPU_PROBE
        assert Path(command[0]).is_file()
        return _json({'python': [3, 11, 18], 'numpy': '1.26.4',
                      'features': {'AVX': True, 'AVX2': True, 'FMA3': True}})

    monkeypatch.setattr(M, '_run', run)
    return archive, files, raw_manifest, calls


def _repin_archive(monkeypatch, archive, files):
    raw = _archive(files)
    archive.write_bytes(raw)
    monkeypatch.setattr(M, 'ARCHIVE_BYTES', len(raw))
    monkeypatch.setattr(M, 'ARCHIVE_SHA256', sha256(raw).hexdigest())


def test_complete_local_package_is_published_only_after_exact_inventory_and_cpu_probe(package, tmp_path):
    archive, files, manifest, calls = package
    output = tmp_path / 'prepared'
    before = archive.read_bytes()
    result = M.prepare_package(archive, output, accept_model_license=True)
    assert result['status'] == 'READY' and result['voice_profile'] == 'NOT_CREATED'
    assert result['voice_inference'] == 'NOT_RUN'
    assert len(calls) == 1
    assert {p.relative_to(output).as_posix() for p in output.rglob('*') if p.is_file()} == set(files) | {cpu.MANIFEST_NAME}
    assert (output / cpu.MANIFEST_NAME).read_bytes() == manifest
    assert all((output / name).read_bytes() == raw for name, raw in files.items())
    assert archive.read_bytes() == before
    assert not list(tmp_path.glob('.omnivoice-cpu-setup-*'))


def test_short_disk_refuses_before_staging_or_parent_creation(package, tmp_path, monkeypatch):
    archive, files, manifest, calls = package
    required = sum(len(value) for value in files.values()) + len(manifest) + M.DISK_RESERVE
    monkeypatch.setattr(M.shutil, 'disk_usage', lambda _: SimpleNamespace(free=required - 1))
    output = tmp_path / 'not-created-parent' / 'prepared'
    with pytest.raises(OSError, match='512 MiB reserve'):
        M.prepare_package(archive, output, accept_model_license=True)
    assert not output.parent.exists() and not calls
    assert not list(tmp_path.glob('.omnivoice-cpu-setup-*'))


def test_disk_reserve_is_protected_during_each_archive_copy(package, tmp_path, monkeypatch):
    archive, _, _, calls = package
    checks = 0

    def usage(_):
        nonlocal checks
        checks += 1
        return SimpleNamespace(free=10 * 1024**3 if checks < 3 else M.DISK_RESERVE)

    monkeypatch.setattr(M.shutil, 'disk_usage', usage)
    output = tmp_path / 'prepared'
    with pytest.raises(OSError, match='512 MiB reserve'):
        M.prepare_package(archive, output, accept_model_license=True)
    assert checks == 3 and not output.exists() and not calls
    assert not list(tmp_path.glob('.omnivoice-cpu-setup-*'))


def test_interactive_decline_does_not_request_paths_or_create_default_folders(tmp_path, monkeypatch):
    base = tmp_path / 'not-created-local-data'
    monkeypatch.setenv('LOCALAPPDATA', str(base))
    monkeypatch.setattr(M, 'selected_interface_language', lambda: 'uk')
    prompts = []

    def answer(prompt):
        prompts.append(prompt)
        return 'ні'

    monkeypatch.setattr('builtins.input', answer)
    monkeypatch.setattr(M, 'prepare_package', lambda *a, **k: pytest.fail('Decline must not enter preparation.'))
    assert M.main(['--interactive']) == 0
    assert len(prompts) == 1 and '[так/ні]' in prompts[0]
    assert not base.exists()


def test_interactive_enter_uses_the_safe_external_default_after_consent(package, tmp_path, monkeypatch):
    archive, _, _, calls = package
    base = tmp_path / 'LocalAppData'
    base.mkdir()
    monkeypatch.setenv('LOCALAPPDATA', str(base))
    monkeypatch.setattr(M, 'selected_interface_language', lambda: 'uk')
    answers = iter(['так', str(archive), ''])
    monkeypatch.setattr('builtins.input', lambda _: next(answers))
    expected = base / 'Resonance/runtimes/omnivoice-cpu-avx2'
    assert not expected.parent.exists()
    assert M.main(['--interactive']) == 0
    assert expected.is_dir() and len(calls) == 1
    assert (expected / cpu.MANIFEST_NAME).is_file()


def test_missing_explicit_consent_never_reads_the_package_or_creates_parents(package, tmp_path, monkeypatch):
    archive, _, _, calls = package
    monkeypatch.setattr(M, '_hash', lambda *a, **k: pytest.fail('No package read without consent.'))
    output = tmp_path / 'missing-parent' / 'prepared'
    with pytest.raises(PermissionError):
        M.prepare_package(archive, output, accept_model_license=False)
    assert not output.parent.exists() and not calls


def test_existing_destination_is_never_replaced(package, tmp_path):
    archive, _, _, calls = package
    output = tmp_path / 'prepared'
    output.mkdir()
    existing = output / 'user.txt'
    existing.write_bytes(b'existing private data')
    with pytest.raises(FileExistsError):
        M.prepare_package(archive, output, accept_model_license=True)
    assert existing.read_bytes() == b'existing private data' and not calls


def test_whole_archive_mutation_is_refused_before_output_parent_creation(package, tmp_path):
    archive, _, _, calls = package
    raw = archive.read_bytes()
    archive.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    output = tmp_path / 'missing-parent' / 'prepared'
    with pytest.raises(ModelManifestError, match='archive changed'):
        M.prepare_package(archive, output, accept_model_license=True)
    assert not output.parent.exists() and not calls


@pytest.mark.parametrize('change', ['same-count-pth', 'missing-model', 'raw-backslash', 'raw-nul'])
def test_even_a_rehashed_archive_requires_the_exact_ordinary_member_set(package, tmp_path, monkeypatch, change):
    archive, files, _, calls = package
    files = dict(files)
    if change == 'missing-model':
        del files[cpu.MODELS + '/omnivoice-base-Q4_K_M.gguf']
    else:
        raw = files.pop('runtime/Lib/site-packages/reviewed.py')
        replacement = {'same-count-pth': 'runtime/Lib/site-packages/unexpected.pth',
                       'raw-backslash': 'runtime\\Lib\\reviewed.py',
                       'raw-nul': 'runtime/Lib/reviewed.py\x00tail'}[change]
        files[replacement] = raw
    _repin_archive(monkeypatch, archive, files)
    output = tmp_path / 'not-created-parent' / 'prepared'
    with pytest.raises(ModelManifestError):
        M.prepare_package(archive, output, accept_model_license=True)
    assert not output.parent.exists() and not calls


def test_member_checksum_remains_mandatory_after_complete_archive_rehash(package, tmp_path, monkeypatch):
    archive, files, _, calls = package
    files = dict(files)
    name = cpu.NATIVE + '/libomnivoice.dll'
    original = files[name]
    files[name] = bytes([original[0] ^ 1]) + original[1:]
    _repin_archive(monkeypatch, archive, files)
    output = tmp_path / 'prepared'
    with pytest.raises(ModelManifestError, match='member changed'):
        M.prepare_package(archive, output, accept_model_license=True)
    assert not output.exists() and not calls
    assert not list(tmp_path.glob('.omnivoice-cpu-setup-*'))


def test_cancellation_after_copy_begins_does_not_publish_or_run_python(package, tmp_path, monkeypatch):
    archive, _, _, calls = package
    stop = False
    room = M._disk_room

    def check(path, required):
        nonlocal stop
        room(path, required)
        if Path(path).name == 'runtime':
            stop = True

    monkeypatch.setattr(M, '_disk_room', check)
    output = tmp_path / 'prepared'
    with pytest.raises(InterruptedError):
        M.prepare_package(archive, output, accept_model_license=True, cancelled=lambda: stop)
    assert stop and not output.exists() and not calls
    assert not list(tmp_path.glob('.omnivoice-cpu-setup-*'))


def test_output_inside_the_running_application_is_refused_before_mutation(tmp_path, monkeypatch):
    application = tmp_path / 'application'
    tools = application / 'tools/omnivoice-cpu-setup'
    tools.mkdir(parents=True)
    monkeypatch.setattr(M, 'HERE', tools)
    with pytest.raises(ValueError, match='outside the application'):
        M._guard_output(application / 'model-runtime')
    assert not (application / 'model-runtime').exists()


def test_interactive_cli_cannot_inherit_hidden_paths_or_approval(package, tmp_path, monkeypatch):
    archive, _, _, calls = package
    monkeypatch.setattr(M, 'selected_interface_language', lambda: 'en')
    monkeypatch.setattr('builtins.input', lambda _: pytest.fail('Hidden interactive arguments must fail first.'))
    with pytest.raises(SystemExit) as rejected:
        M.main(['--interactive', '--package', str(archive), '--output', str(tmp_path / 'prepared'),
                '--accept-model-license'])
    assert rejected.value.code == 2 and not calls
    assert not (tmp_path / 'prepared').exists()
