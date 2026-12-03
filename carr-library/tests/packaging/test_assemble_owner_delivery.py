"""Real transfer admission with synthetic, never-executed model/EXE fixtures.

Native compilation, MiniLM inference and Inno lifecycle execution belong to the
Windows workflow. These tests exercise exact artifacts and refusal boundaries.
"""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


owner = load('test_complete_owner_builder', ROOT / 'packaging/assemble_owner_delivery.py')
builder = load('test_complete_standard_builder', ROOT / 'packaging/windows_installer/build_setup.py')
delivery = load('test_complete_delivery', ROOT / 'packaging/create_delivery.py')


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode('utf-8')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def seal(root, manifest):
    manifest['files'] = {p.relative_to(root).as_posix(): sha(p.read_bytes())
                         for p in root.rglob('*') if p.is_file() and p.name != 'bundle-manifest.json'}
    raw = encoded(manifest)
    (root / 'bundle-manifest.json').write_bytes(raw)
    return sha(raw)


@pytest.fixture
def complete(tmp_path):
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    core = tmp_path / 'complete core Україна'
    core.mkdir()
    names = set(delivery.LOCAL_NATIVE_SETUP_FILES) | {
        'install.lock', 'install_windows.py', 'ResearchLibrary.cmd', 'CheckInstallation.cmd', 'README.txt',
        'runtime/python.exe', 'runtime/Lib/os.py', 'ResearchLibrary.exe', 'native-launcher-build.json',
        'ocr/tesseract.exe', 'ocr/tessdata/eng.traineddata', 'ocr/ocr-manifest.json',
        'ocr-corresponding-source.tar', 'models/minilm/model_optimized.onnx',
        'models/minilm-manifest.json', 'models/MODEL_LICENSE.txt', 'application-source.json',
        'notices/wheels/SOURCES.json',
    }
    for name in names:
        path = core / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(('PUBLIC SYNTHETIC NEVER-EXECUTED FIXTURE: ' + name).encode('utf-8'))
    (core / 'install_windows.py').write_bytes((ROOT / 'packaging/install_windows.py').read_bytes())
    wheels = core / 'wheelhouse'
    wheels.mkdir()
    wheel = wheels / 'universal_research_library-3.0.0-py3-none-any.whl'
    with ZipFile(wheel, 'w') as archive:
        archive.writestr('universal_research_library-3.0.0.dist-info/METADATA',
                         'Metadata-Version: 2.3\nName: universal-research-library\nVersion: 3.0.0\n')
        for name in ('installation_lease.py', '__main__.py'):
            archive.writestr('carr_library/' + name, (ROOT / 'src/carr_library' / name).read_bytes())
    manifest = dict(schema=1, target='Windows x64 / CPython 3.11', source_commit=commit,
                    source_tree='1' * 40, bundled_python=True, bundled_model=True, bundled_ocr=True,
                    bundled_launcher=True, bundled_native_runtime=False, bundled_audio_runtime=False)
    checksum = seal(core, manifest)
    prepared = tmp_path / 'prepared standard setup'
    receipt = builder.prepare(core, prepared, manifest_sha256=checksum)
    compiled = prepared / 'compiled'
    compiled.mkdir()
    binary = b'PUBLIC SYNTHETIC INNO EXE; NEVER EXECUTED'
    (compiled / 'ResonanceSetup.exe').write_bytes(binary)
    receipt.update(status='BUILT_NOT_INSTALLED', setup_sha256=sha(binary), setup_bytes=len(binary),
                   toolchain={'synthetic': 'not actual native compilation'})
    (prepared / 'setup-build.json').write_bytes(encoded(receipt))
    result = dict(schema=1, status='PASS', source_commit=commit, setup_sha256=sha(binary),
                  bundle_manifest_sha256=checksum, **{gate: True for gate in owner.STANDARD_GATES},
                  release_status='unsigned-private-candidate', authenticode_verified=False,
                  nvda_verified=False, unprivileged_account_qualification='NOT_RUN', native_network_trace='NOT_RUN')
    qualification = tmp_path / 'synthetic-native-result.json'
    qualification.write_bytes(encoded(result))
    return SimpleNamespace(core=core, manifest=manifest, commit=commit, prepared=prepared,
                           receipt=receipt, result=result, qualification=qualification,
                           binary=binary, output=tmp_path / 'standard delivery', wheel=wheel)


def publish(fixture):
    return owner.qualify_standard_setup(fixture.prepared, fixture.qualification, fixture.core,
                                         fixture.commit, fixture.output)


def test_qualified_standard_target_contains_only_exact_setup_and_build_receipt(complete):
    before = {p.relative_to(complete.core): p.read_bytes() for p in complete.core.rglob('*') if p.is_file()}
    result = publish(complete)
    archive_path = complete.output / result['target']
    assert sha(archive_path.read_bytes()) == result['sha256']
    with ZipFile(archive_path) as archive:
        assert set(archive.namelist()) == {'ResonanceSetup.exe', 'setup-build.json'}
        assert archive.read('ResonanceSetup.exe') == complete.binary
        assert archive.read('setup-build.json') == (complete.prepared / 'setup-build.json').read_bytes()
    assert (complete.output / 'standard-installer-qualification.json').read_bytes() == complete.qualification.read_bytes()
    assert result['actual_standard_lifecycle'] == 'PASS'
    assert result['native_qualification_sha256'] == sha(complete.qualification.read_bytes())
    assert result['publisher_authority'] == 'NOT_PROVISIONED'
    instructions = (complete.output / 'INSTALL_STANDARD_UK.txt').read_text(encoding='utf-8')
    assert 'ResonanceSetup.exe' in instructions and 'https://aka.ms/vc14/vc_redist.x64.exe' in instructions
    assert {p.relative_to(complete.core): p.read_bytes() for p in complete.core.rglob('*') if p.is_file()} == before


@pytest.mark.parametrize('gate', owner.STANDARD_GATES)
@pytest.mark.parametrize('state', [False, None, 1])
def test_missing_failed_or_numeric_lifecycle_gate_cannot_publish(complete, gate, state):
    result = copy.deepcopy(complete.result)
    if state is None:
        result.pop(gate)
    else:
        result[gate] = state
    complete.qualification.write_bytes(encoded(result))
    with pytest.raises(ValueError, match='complete native standard-installation lifecycle'):
        publish(complete)
    assert not complete.output.exists()


@pytest.mark.parametrize('field,value', [
    ('setup_sha256', '0' * 64), ('bundle_manifest_sha256', '0' * 64),
    ('source_commit', '0' * 40), ('status', 'FAIL'), ('schema', True),
    ('authenticode_verified', True), ('nvda_verified', True),
    ('native_network_trace', 'PASS'), ('unprivileged_account_qualification', 'PASS'),
])
def test_other_setup_or_broader_qualification_is_not_accepted(complete, field, value):
    result = copy.deepcopy(complete.result)
    result[field] = value
    complete.qualification.write_bytes(encoded(result))
    with pytest.raises(ValueError):
        publish(complete)
    assert not complete.output.exists()


@pytest.mark.parametrize('name', ['native-runtime/bin/msvcp140.dll', 'audio-runtime/ffmpeg.exe',
                                  'Native-Runtime/foreign.dll'])
def test_full_core_still_refuses_private_payload_even_with_false_flags(complete, name):
    added = complete.core / name
    added.parent.mkdir(parents=True)
    added.write_bytes(b'PUBLIC PRIVATE-RUNTIME SENTINEL; NEVER EXECUTED')
    seal(complete.core, complete.manifest)
    with pytest.raises(ValueError, match='distribution clearance'):
        publish(complete)
    assert not complete.output.exists() and added.read_bytes().startswith(b'PUBLIC PRIVATE-RUNTIME')


@pytest.mark.parametrize('relative', ['compiled/ResonanceSetup.exe', 'helpers/maintenance.py'])
def test_changed_opaque_setup_or_captured_helper_never_reaches_transfer(complete, relative):
    path = complete.prepared / relative
    path.write_bytes(path.read_bytes() + b' changed after compilation')
    with pytest.raises(ValueError):
        publish(complete)
    assert not complete.output.exists()


def test_another_valid_core_cannot_borrow_the_setup_lifecycle_result(complete):
    (complete.core / 'README.txt').write_bytes(b'An independently sealed later core')
    seal(complete.core, complete.manifest)
    with pytest.raises(ValueError, match='exact core and setup'):
        publish(complete)
    assert not complete.output.exists()


def test_complete_core_requires_both_model_and_native_launcher(complete):
    complete.manifest['bundled_launcher'] = False
    for name in ('ResearchLibrary.exe', 'native-launcher-build.json'):
        (complete.core / name).unlink()
    seal(complete.core, complete.manifest)
    with pytest.raises(ValueError, match='complete transfer core'):
        publish(complete)
    assert not complete.output.exists()


def test_source_only_owner_route_is_required_before_standard_delivery(complete):
    (complete.core / 'tools/native-setup/setup_local_native.py').unlink()
    seal(complete.core, complete.manifest)
    with pytest.raises(ValueError, match='existing owner-local installation sources'):
        publish(complete)
    assert not complete.output.exists()


def test_assembly_requires_windows_before_creating_output(tmp_path, monkeypatch):
    monkeypatch.setattr(owner, 'sys', SimpleNamespace(platform='linux'))
    output = tmp_path / 'never created'
    with pytest.raises(RuntimeError, match='Windows x64'):
        owner.assemble(output, 'a' * 40)
    assert not output.exists()


@pytest.mark.parametrize('signing', [False, True])
def test_full_assembly_reuses_native_free_inputs_and_the_current_owner_route(complete, tmp_path, monkeypatch, signing):
    calls = []
    existing = SimpleNamespace(CORE_METADATA=('ocr/ocr-manifest.json', 'notices/wheels/SOURCES.json'))
    existing.source = lambda commit: calls.append(('source', commit))
    existing.digest = lambda path: sha(path.read_bytes())

    def inputs(path, commit, *, transfer_core):
        assert transfer_core is True and commit == complete.commit
        calls.append(('inputs', path, transfer_core))
        (path / 'application').mkdir(parents=True)
        shutil.copyfile(complete.wheel, path / 'application' / complete.wheel.name)
        evidence = path / 'public-evidence'
        evidence.mkdir()
        (evidence / 'wheel-license-evidence.json').write_bytes(encoded({'synthetic': True}))

    def download(record, path):
        calls.append(('download', record, path))
        path.write_bytes(b'PUBLIC SYNTHETIC DOWNLOAD; NEVER EXECUTED')

    def tool(name, *args):
        calls.append(('tool', name, args))
        if name == 'build_windows_bundle.py':
            destination = args[args.index('--output') + 1]
            shutil.copytree(complete.core, destination)

    existing.assemble, existing.download, existing.tool = inputs, download, tool
    spelling = SimpleNamespace(UPSTREAM_NAME='upstream.whl', UPSTREAM_SHA256='a' * 64,
                               UPSTREAM_SIZE=1, OUTPUT_NAME='code-only-spelling.whl',
                               repack=lambda old, new: new.write_bytes(b'SYNTHETIC CODE-ONLY SPELLING'))
    original_load = owner.load
    monkeypatch.setattr(owner, 'load', lambda name, path: (
        existing if name == 'owner_existing_profile' else spelling if name == 'owner_spelling'
        else original_load(name, path)))
    monkeypatch.setattr(owner, 'sys', SimpleNamespace(platform='win32', executable='synthetic-python'))
    monkeypatch.setenv('SystemRoot', str(tmp_path / 'synthetic Windows'))
    inherited_modules = r'C:\Program Files\PowerShell\7\Modules'
    monkeypatch.setenv('PSModulePath', inherited_modules)
    monkeypatch.setattr(owner, 'subprocess', SimpleNamespace(run=lambda *args, **kwargs: calls.append(('process', args, kwargs))))
    work = tmp_path / 'new full assembly'
    profile = None
    if signing:
        monkeypatch.chdir(tmp_path)
        profile = Path('explicit public signing profile.json')
        profile.write_bytes(b'PUBLIC NONEXECUTABLE PROFILE FIXTURE; NATIVE BUILDERS ARE CAPTURED')
    result = owner.assemble(work, complete.commit, signing_profile=profile)
    assert result['status'] == 'ASSEMBLED_NOT_QUALIFIED'
    shell_calls = [item for item in calls if item[0] == 'process'
                   and item[1][0][0].endswith('powershell.exe')]
    assert len(shell_calls) == 1
    command, options = shell_calls[0][1][0], shell_calls[0][2]
    assert command[0] == str(tmp_path / 'synthetic Windows/System32/WindowsPowerShell/v1.0/powershell.exe')
    assert not any(key.upper() == 'PSMODULEPATH' for key in options['env'])
    assert options['env']['RESONANCE_ZIG_ARCHIVE'] == str(work / 'zig-x86_64-windows-0.14.1.zip')
    assert options['env']['RESONANCE_ZIG_OUTPUT'] == str(work / 'launcher-tools')
    assert owner.os.environ['PSModulePath'] == inherited_modules
    assert result['local_native_runtime'] == result['local_audio_runtime'] == 'NOT_TRANSFERRED'
    assert not (work / 'inputs/native-runtime').exists()
    assert len([item for item in calls if item[0] == 'inputs']) == 1
    builds = [item for item in calls if item[:2] == ('tool', 'build_windows_bundle.py')]
    assert len(builds) == 1
    args = builds[0][2]
    assert args[args.index('--model-dir') + 1] == work / 'model'
    assert args[args.index('--launcher-dir') + 1] == work / 'launcher'
    assert args[args.index('--spellcheck-wheel') + 1] == work / 'spelling/code-only-spelling.whl'
    assert args[args.index('--source-commit') + 1] == complete.commit
    launcher_builds = [item for item in calls if item[:2] == ('tool', 'native-launcher/build_launcher.py')]
    assert len(launcher_builds) == 1
    launcher_args = launcher_builds[0][2]
    assert calls.index(launcher_builds[0]) < calls.index(builds[0])
    if signing:
        assert launcher_args[launcher_args.index('--signing-profile') + 1] == profile.absolute()
        assert args[args.index('--launcher-signing-profile') + 1] == profile.absolute()
    else:
        assert '--signing-profile' not in launcher_args
        assert '--launcher-signing-profile' not in args
    observed = (work / 'public-evidence/bundle-manifest.json').read_bytes()
    assert observed == (work / 'transfer-base/bundle-manifest.json').read_bytes()
    assert json.loads(observed)['bundled_model'] is True
    assert (work / 'public-evidence/models/minilm-manifest.json').read_bytes() == (complete.core / 'models/minilm-manifest.json').read_bytes()


def test_signing_profile_cli_only_enters_preseal_assembly(tmp_path, monkeypatch):
    calls = []

    def assembled(work, commit, *, signing_profile=None):
        calls.append((work, commit, signing_profile))
        return {'status': 'SOURCE_ARGUMENT_FIXTURE_NOT_NATIVE'}

    monkeypatch.setattr(owner, 'assemble', assembled)
    work, profile = tmp_path / 'work', tmp_path / 'public profile.json'
    for selected in (None, profile):
        arguments = ['--work', str(work), '--source-commit', 'a' * 40]
        if selected is not None:
            arguments += ['--signing-profile', str(selected)]
        owner.main(arguments)
        assert calls[-1] == (work, 'a' * 40, selected)
    monkeypatch.setattr(owner, 'qualify_standard_setup',
                        lambda *args: pytest.fail('The profile must not be ignored in qualification mode.'))
    with pytest.raises(SystemExit) as error:
        owner.main(['--prepared-setup', str(tmp_path / 'prepared'), '--setup-result', 'result.json',
                    '--core', 'core', '--output', 'output', '--source-commit', 'a' * 40,
                    '--signing-profile', str(profile)])
    assert error.value.code == 2 and len(calls) == 2
