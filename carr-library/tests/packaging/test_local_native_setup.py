"""Owner-local completion with public synthetic inputs; no native execution claim."""
import base64
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import struct
import tarfile
from types import SimpleNamespace
import urllib.error
from zipfile import ZipFile

import pytest
import zstandard


ROOT = Path(__file__).resolve().parents[2]


def load(name, parent=None):
    spec = importlib.util.spec_from_file_location('local_native_test_' + name,
                                                  (parent or ROOT / 'packaging') / (name + '.py'))
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


setup = load('setup_local_native')
verifier = load('install_windows')
builder = load('build_windows_bundle')
delivery = load('create_delivery')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def seal(root, value):
    value['files'] = {p.relative_to(root).as_posix(): sha(p.read_bytes())
                      for p in root.rglob('*') if p.is_file() and p.name != 'bundle-manifest.json'}
    raw = (json.dumps(value, indent=2, sort_keys=True) + '\n').encode()
    (root / 'bundle-manifest.json').write_bytes(raw)
    return raw


@pytest.fixture
def core(tmp_path, monkeypatch):
    wheels = tmp_path / 'wheels'
    wheels.mkdir()
    dep = wheels / 'fixture-1.0-py3-none-any.whl'
    with ZipFile(dep, 'w') as archive:
        archive.writestr('fixture-1.0.dist-info/METADATA',
                         'Metadata-Version: 2.3\nName: fixture\nVersion: 1.0\n')
    app = tmp_path / 'universal_research_library-1.0-py3-none-any.whl'
    with ZipFile(app, 'w') as archive:
        archive.writestr('universal_research_library-1.0.dist-info/METADATA',
                         'Metadata-Version: 2.3\nName: universal-research-library\nVersion: 1.0\nRequires-Dist: fixture==1.0\n')
        archive.writestr('carr_library/__main__.py', "print('public synthetic fixture')\n")
        archive.writestr('carr_library/native_runtime.py', '# synthetic inventory only\n')
        archive.writestr('carr_library/native_checks.py', '# synthetic inventory only\n')
    lock = tmp_path / 'synthetic.lock'
    lock.write_text('fixture==1.0 --hash=sha256:' + sha(dep.read_bytes()) + '\n')
    root = tmp_path / 'core with spaces Ω'
    builder.build_bundle(app, wheels, lock, root)
    (root / 'runtime').mkdir()
    (root / 'runtime/python.exe').write_bytes(b'PUBLIC NONEXECUTABLE PYTHON SENTINEL')
    value = json.loads((root / 'bundle-manifest.json').read_bytes())
    value.update(bundled_python=True, source_commit='a' * 40, source_tree='b' * 40)
    raw = seal(root, value)
    local = tmp_path / 'user-local'
    local.mkdir()
    monkeypatch.setenv('LOCALAPPDATA', str(local))
    monkeypatch.setattr(setup, '_require_windows', lambda *args: None)
    monkeypatch.setattr(setup, '_shortcut', lambda *args: None)
    return SimpleNamespace(root=root, value=value, raw=raw, local=local, tmp=tmp_path)


def test_real_builder_seals_only_setup_source_and_transfer_gate_stays_closed(core):
    _, raw, value = setup._bundle(core.root)
    assert raw == core.raw
    assert all('tools/native-setup/' + name in value['files'] for name in setup.SETUP_FILES)
    assert not any(name.startswith('native-runtime/') for name in value['files'])
    delivery._require_transferable_runtime_inventory(value)
    with pytest.raises(ValueError, match='distribution clearance'):
        delivery._require_transferable_runtime_inventory(dict(value, bundled_native_runtime=True))


@pytest.mark.parametrize('arguments,answer', [([], None), (['--interactive'], 'NO'), (['--interactive'], '')])
def test_plan_or_refusal_creates_no_cache_process_or_program(core, monkeypatch, arguments, answer):
    monkeypatch.setattr(setup, '_download', lambda *a, **k: pytest.fail('A declined plan must not download.'))
    monkeypatch.setattr(setup, '_run_owned', lambda *a, **k: pytest.fail('A declined plan must not execute.'))
    if answer is not None:
        monkeypatch.setattr('builtins.input', lambda _: answer)
    assert setup.main(['--bundle', str(core.root), *arguments]) == 0
    assert list(core.local.iterdir()) == []
    assert (core.root / 'bundle-manifest.json').read_bytes() == core.raw


def test_changed_helper_is_rejected_before_download_or_execution(core, monkeypatch):
    helper = core.root / 'tools/native-setup/add_native_runtime.py'
    helper.write_bytes(helper.read_bytes() + b'\n# changed\n')
    monkeypatch.setattr(setup, '_download', lambda *a, **k: pytest.fail('Tampered source must not download.'))
    assert setup.main(['--bundle', str(core.root), '--download']) == 1
    assert list(core.local.iterdir()) == []


@pytest.fixture
def downloads(tmp_path, monkeypatch):
    data = b'public synthetic download\x00'
    record = dict(name='fixture.bin', url='https://files.pythonhosted.org/exact-input',
                  size=len(data), sha256=sha(data))
    cache = tmp_path / 'cache'
    cache.mkdir()
    requests = []

    class Response(io.BytesIO):
        status = 200

        def geturl(self):
            return record['url']

    class Opener:
        def open(self, request, *, timeout):
            requests.append((request, timeout))
            return Response(data)

    monkeypatch.setattr(setup, '_opener', lambda: Opener())
    return SimpleNamespace(data=data, record=record, cache=cache, requests=requests, Response=Response)


def test_exact_download_cached_bytes_and_original_are_retained(downloads):
    target = setup._download(downloads.record, downloads.cache, verifier)
    assert target.read_bytes() == downloads.data
    assert setup._download(downloads.record, downloads.cache, verifier) == target
    assert len(downloads.requests) == 1 and downloads.requests[0][1] == 15
    assert not list(downloads.cache.glob('*.partial'))


@pytest.mark.parametrize('kind', ['wrong-hash', 'overlong', 'redirect', 'cancel'])
def test_failed_download_keeps_foreign_data_and_publishes_nothing(downloads, monkeypatch, kind):
    sentinel = downloads.cache / 'keep.txt'
    sentinel.write_bytes(b'foreign bytes')

    class Response(downloads.Response):
        def geturl(self):
            return 'https://unexpected.example/input' if kind == 'redirect' else downloads.record['url']

        def read1(self, count):
            if kind == 'cancel':
                raise KeyboardInterrupt
            return super().read1(count)

    data = downloads.data + b'extra' if kind == 'overlong' else (
        b'x' * len(downloads.data) if kind == 'wrong-hash' else downloads.data)
    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=lambda *a, **k: Response(data)))
    with pytest.raises(KeyboardInterrupt if kind == 'cancel' else ValueError):
        setup._download(downloads.record, downloads.cache, verifier)
    assert sentinel.read_bytes() == b'foreign bytes'
    assert sorted(p.name for p in downloads.cache.iterdir()) == ['keep.txt']


def test_network_retry_is_bounded_and_can_resume_after_transient_failure(downloads, monkeypatch):
    calls = []

    def open(*args, **kwargs):
        calls.append(True)
        if len(calls) == 1:
            raise urllib.error.URLError('synthetic transient connection failure')
        return downloads.Response(downloads.data)

    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=open))
    assert setup._download(downloads.record, downloads.cache, verifier).read_bytes() == downloads.data
    assert len(calls) == 2
    assert not list(downloads.cache.glob('*.partial'))


def test_slow_drip_cannot_hide_overall_download_deadline(downloads, monkeypatch):
    clock = [0.0]
    reads = []
    monkeypatch.setattr(setup.time, 'monotonic', lambda: clock[0])

    class Response(downloads.Response):
        def read(self, count):
            pytest.fail('Aggregating HTTP reads must not hide a slow-drip peer.')

        def read1(self, count):
            reads.append(count)
            clock[0] += setup.DOWNLOAD_SECONDS + 1
            return super().read1(1)

    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=lambda *a, **k: Response(downloads.data)))
    with pytest.raises(TimeoutError):
        setup._download(downloads.record, downloads.cache, verifier)
    assert len(reads) == 1 and not list(downloads.cache.iterdir())


def test_atomic_receipt_failure_leaves_no_partial_final_and_no_foreign_overwrite(tmp_path, monkeypatch):
    target = tmp_path / 'receipt.json'
    with monkeypatch.context() as patch:
        patch.setattr(setup.os, 'fsync', lambda _: (_ for _ in ()).throw(OSError('synthetic disk full')))
        with pytest.raises(OSError):
            setup._write_json(target, {'complete': True})
    assert not list(tmp_path.iterdir())
    target.write_bytes(b'foreign receipt')
    with pytest.raises(FileExistsError):
        setup._write_json(target, {'complete': True})
    assert target.read_bytes() == b'foreign receipt'
    assert sorted(p.name for p in tmp_path.iterdir()) == ['receipt.json']


@pytest.fixture
def synthetic_native(core, monkeypatch):
    from carr_library import native_runtime as native
    binary = bytearray(134)
    binary[:2] = b'MZ'
    struct.pack_into('<I', binary, 60, 128)
    binary[128:] = b'PE\x00\x00\x64\x86'
    contents = {'Library/bin/' + name: bytes(binary) for name in native.DLLS}
    contents.update({'info/licenses/' + name: b'Synthetic public license\n'
                     for name in ('LICENSE.TXT', 'LICENSE.RTF', 'LICENSE.DOCX')})
    selected = {name: dict(destination=('bin/' + Path(name).name if name.startswith('Library/')
                                       else 'licenses/' + Path(name).name), size=len(data), sha256=sha(data))
                for name, data in contents.items()}
    archive = core.tmp / 'native.conda'
    tar_bytes = io.BytesIO()
    with tarfile.open(fileobj=tar_bytes, mode='w') as tar:
        for name, data in contents.items():
            member = tarfile.TarInfo(name)
            member.size = len(data)
            tar.addfile(member, io.BytesIO(data))
    with ZipFile(archive, 'w') as zip:
        zip.writestr('pkg-synthetic.tar.zst', zstandard.ZstdCompressor().compress(tar_bytes.getvalue()))
    lock = dict(schema=1, use_scope='private-local-installation', selected_original_files=selected,
                package=dict(url='https://conda.anaconda.org/synthetic', size=archive.stat().st_size,
                             sha256=sha(archive.read_bytes())))
    raw_lock = json.dumps(lock).encode()
    helpers = core.root / 'tools/native-setup'
    (helpers / 'native-runtime/source-lock.json').write_bytes(raw_lock)
    monkeypatch.setattr(setup, 'NATIVE_LOCK_SHA256', sha(raw_lock))
    monkeypatch.setattr(native, 'SOURCE_LOCK_SHA256', sha(raw_lock))
    monkeypatch.setattr(native, 'DLLS', {name: (len(binary), sha(binary)) for name in native.DLLS})
    host = {'vcruntime140.dll': b'public host fixture', 'vcruntime140_1.dll': b'public host fixture 2'}
    for name, data in host.items():
        (core.root / 'runtime' / name).write_bytes(data)
    monkeypatch.setattr(native, 'HOST_DLLS', {name: sha(data) for name, data in host.items()})
    decoder = core.tmp / 'decoder.whl'
    with ZipFile(decoder, 'w') as zip:
        zip.writestr('zstandard/__init__.py', '# public nonexecuted decoder fixture\n')
        zip.writestr('zstandard-0.25.0.dist-info/licenses/LICENSE', 'Public synthetic license')
    monkeypatch.setattr(setup, 'DECODER', dict(name=decoder.name, url='https://files.pythonhosted.org/synthetic',
                                             size=decoder.stat().st_size, sha256=sha(decoder.read_bytes())))
    core.raw = seal(core.root, core.value)
    commands = []

    def run(command, *, cwd, log, timeout=1800):
        commands.append(list(map(str, command)))
        log.write_text('Source test: explicit native-process double, not Windows execution.\n')
        if any(str(arg).endswith('prepare_native_runtime.py') for arg in command):
            prepare = load('prepare_native_runtime', helpers)
            prepare.prepare(archive, Path(command[-1]))
        else:
            target = Path(cwd)
            (target / '.venv/Scripts').mkdir(parents=True)
            (target / '.venv/Scripts/python.exe').write_bytes(b'NONEXECUTABLE INSTALLED FIXTURE')
            (target / '.venv/.installation-complete').touch()

    monkeypatch.setattr(setup, '_run_owned', run)
    monkeypatch.setattr(setup, '_download', lambda *a, **k: pytest.fail('Retained-input mode must stay offline.'))
    return SimpleNamespace(core=core, archive=archive, decoder=decoder, commands=commands)


def install_arguments(fixture, output, report=None):
    args = ['--bundle', str(fixture.core.root), '--download', '--output', str(output),
            '--native-archive', str(fixture.archive), '--decoder-wheel', str(fixture.decoder)]
    if report:
        args += ['--report', str(report)]
    return args


def test_existing_prepare_attach_and_install_composition_preserves_source_and_data(synthetic_native):
    fixture = synthetic_native
    core = fixture.core
    data = core.local / 'Universal Research Library'
    data.mkdir()
    (data / 'keep.bin').write_bytes(b'owned library bytes\x00')
    output = core.tmp / 'new program'
    report = core.tmp / 'setup.json'
    assert setup.main(install_arguments(fixture, output, report)) == 0
    assert (core.root / 'bundle-manifest.json').read_bytes() == core.raw
    assert (data / 'keep.bin').read_bytes() == b'owned library bytes\x00'
    actual = json.loads((output / 'bundle-manifest.json').read_bytes())
    assert actual['bundled_native_runtime'] is True
    assert {k: v for k, v in actual['files'].items() if not k.startswith('native-runtime/')} == core.value['files']
    assert len(fixture.commands) == 2 and fixture.commands[-1][-1] == str(output / 'install_windows.py')
    assert setup._installed(core.root, core.raw, core.value, verifier) == output
    assert json.loads(report.read_bytes())['original_bundle_unchanged'] is True
    assert json.loads(report.read_bytes())['nvda'] == 'NOT_RUN'
    with pytest.raises(ValueError, match='distribution clearance'):
        delivery._require_transferable_runtime_inventory(actual)


def test_installer_failure_retains_owned_program_and_never_advertises_ready(synthetic_native, monkeypatch):
    fixture, core = synthetic_native, synthetic_native.core
    original = setup._run_owned

    def fail_install(command, **kwargs):
        if str(command[-1]).endswith('install_windows.py'):
            raise RuntimeError('synthetic actual-installer failure')
        original(command, **kwargs)

    monkeypatch.setattr(setup, '_run_owned', fail_install)
    output = core.tmp / 'failed program'
    report = core.tmp / 'must-not-exist.json'
    assert setup.main(install_arguments(fixture, output, report)) == 1
    assert output.is_dir() and not (output / '.venv/.installation-complete').exists()
    assert not setup._state_path(core.raw).exists() and not report.exists()
    assert (core.root / 'bundle-manifest.json').read_bytes() == core.raw


def test_retry_after_removed_old_program_preserves_historical_receipt(synthetic_native):
    fixture, core = synthetic_native, synthetic_native.core
    first, second = core.tmp / 'first', core.tmp / 'second'
    assert setup.main(install_arguments(fixture, first)) == 0
    state = setup._state_path(core.raw)
    old = state.read_bytes()
    shutil.rmtree(first)  # Explicit user removal, not a setup side effect.
    assert setup.main(install_arguments(fixture, second)) == 0
    assert setup._installed(core.root, core.raw, core.value, verifier) == second
    assert [p.read_bytes() for p in state.parent.glob('*.retained-*.json')] == [old]


def test_forwarding_ignores_partial_source_environment(synthetic_native, monkeypatch):
    fixture, core = synthetic_native, synthetic_native.core
    target = core.tmp / 'installed'
    assert setup.main(install_arguments(fixture, target)) == 0
    (core.root / '.venv/Scripts').mkdir(parents=True)
    (core.root / '.venv/Scripts/python.exe').write_bytes(b'never execute partial source environment')
    calls = []
    monkeypatch.setattr(setup, '_forward', lambda *args: calls.append(args) or 0)
    assert setup.main(['--bundle', str(core.root), '--forward', 'launch', '--', '--self-test']) == 0
    assert calls == [(target, 'launch', ['--', '--self-test'])]


def test_forward_child_matches_existing_model_and_ocr_launch_contract(tmp_path, monkeypatch):
    target = tmp_path / 'actual target'
    (target / 'models').mkdir(parents=True)
    (target / 'models/minilm-manifest.json').write_bytes(b'{}')
    (target / 'ocr').mkdir()
    (target / 'ocr/ocr-manifest.json').write_bytes(b'{}')
    calls = []
    monkeypatch.setenv('CARR_PROGRAM_DIR', 'unrelated original source')
    monkeypatch.setattr(setup.subprocess, 'call', lambda *a, **k: calls.append((a, k)) or 0)
    assert setup._forward(target, 'launch', ['--', '--self-test']) == 0
    command, kwargs = calls[0][0][0], calls[0][1]
    assert command[-1] == '--self-test' and '--' not in command
    assert command[command.index('--model-dir') + 1] == str(target / 'models/minilm')
    assert kwargs['env']['CARR_PROGRAM_DIR'] == str(target)
    assert kwargs['env']['CARR_OCR_DIR'] == str(target / 'ocr')


@pytest.mark.parametrize('mode', ['launcher-check', 'self-test', 'check-installation'])
def test_native_diagnostic_does_not_install_without_receipt(core, monkeypatch, mode):
    monkeypatch.setattr(setup, '_install', lambda *a: pytest.fail('A diagnostic must not install.'))
    assert setup.main(['--bundle', str(core.root), '--native-launcher', mode]) == 10
    assert not list(core.local.iterdir())


def test_native_diagnostic_invalid_receipt_is_not_readiness(core):
    path = setup._state_path(core.raw)
    path.parent.mkdir(parents=True)
    path.write_text('{}')
    assert setup.main(['--bundle', str(core.root), '--native-launcher', 'launcher-check']) == 5
    assert path.read_text() == '{}'


@pytest.mark.parametrize('action', ['launch', 'check'])
def test_completed_in_place_core_forwards_without_external_installation(core, monkeypatch, action):
    environment = core.root / '.venv'
    (environment / 'Scripts').mkdir(parents=True)
    python = environment / 'Scripts/python.exe'
    python.write_bytes(b'PUBLIC NONEXECUTABLE INSTALLED INTERPRETER')
    marker = environment / '.installation-complete'
    marker.touch()
    calls = []
    monkeypatch.setattr(setup, '_installed',
                        lambda *args: pytest.fail('A completed in-place install must not consult another copy.'))
    monkeypatch.setattr(setup, '_install',
                        lambda *args: pytest.fail('A completed install must not be reinstalled.'))
    monkeypatch.setattr(setup, '_forward', lambda *args: calls.append(args) or 0)

    assert setup.main(['--bundle', str(core.root), '--forward', action]) == 0
    assert calls == [(core.root, action, [])]
    assert marker.read_bytes() == b''
    assert python.read_bytes() == b'PUBLIC NONEXECUTABLE INSTALLED INTERPRETER'
    assert (core.root / 'bundle-manifest.json').read_bytes() == core.raw
    assert list(core.local.iterdir()) == []


def test_completed_in_place_core_install_is_a_noop(core, monkeypatch):
    environment = core.root / '.venv'
    (environment / 'Scripts').mkdir(parents=True)
    (environment / 'Scripts/python.exe').write_bytes(b'PUBLIC INSTALLED SENTINEL')
    (environment / '.installation-complete').touch()
    monkeypatch.setattr(setup, '_installed',
                        lambda *args: pytest.fail('No external receipt is needed for this completed root.'))
    monkeypatch.setattr(setup, '_install',
                        lambda *args: pytest.fail('Do not replace an existing completed environment.'))
    monkeypatch.setattr(setup, '_run_owned',
                        lambda *args, **kwargs: pytest.fail('A completed installation needs no setup process.'))

    assert setup.main(['--bundle', str(core.root), '--download']) == 0
    assert list(core.local.iterdir()) == []
    assert (core.root / 'bundle-manifest.json').read_bytes() == core.raw


@pytest.mark.parametrize('state', ['missing-marker', 'nonempty-marker', 'missing-interpreter'])
def test_incomplete_in_place_core_never_becomes_a_completed_root(core, monkeypatch, state):
    environment = core.root / '.venv'
    (environment / 'Scripts').mkdir(parents=True)
    python = environment / 'Scripts/python.exe'
    if state != 'missing-interpreter':
        python.write_bytes(b'PUBLIC INCOMPLETE INTERPRETER')
    marker = environment / '.installation-complete'
    if state != 'missing-marker':
        marker.write_bytes(b'invalid' if state == 'nonempty-marker' else b'')
    before = {path: path.read_bytes() for path in environment.rglob('*') if path.is_file()}
    lookups = []

    def external(*args):
        lookups.append(True)
        return None

    monkeypatch.setattr(setup, '_installed', external)
    monkeypatch.setattr(setup, '_forward',
                        lambda *args: pytest.fail('An incomplete root must never launch a child.'))
    monkeypatch.setattr(setup, '_install',
                        lambda *args: pytest.fail('Forwarding must not start setup.'))
    assert setup.main(['--bundle', str(core.root), '--forward', 'launch']) == 1
    assert lookups == ([True] if state == 'missing-marker' else [])
    assert {path: path.read_bytes() for path in environment.rglob('*') if path.is_file()} == before
    assert (core.root / 'bundle-manifest.json').read_bytes() == core.raw
    assert list(core.local.iterdir()) == []


@pytest.fixture
def shortcut_case(tmp_path, monkeypatch):
    """Synthetic process doubles; actual .lnk creation is a Windows release gate."""
    target = tmp_path / "Резонанс local Ω 'quoted'"
    target.mkdir()
    (target / 'ResearchLibrary.cmd').write_bytes(b'PUBLIC NONEXECUTABLE COMMAND SENTINEL')
    roaming = tmp_path / 'Профіль Ω'
    folder = roaming / 'Microsoft/Windows/Start Menu/Programs'
    folder.mkdir(parents=True)
    windows = tmp_path / 'Windows'
    windows.mkdir()
    work = tmp_path / 'work'
    work.mkdir()
    monkeypatch.setenv('APPDATA', str(roaming))
    monkeypatch.setenv('SystemRoot', str(windows))
    value = dict(source_commit='a' * 40)
    final = folder / ('Резонанс — Resonance (' + 'a' * 12 + ').lnk')
    return SimpleNamespace(target=target, folder=folder, windows=windows,
                           work=work, value=value, final=final)


def test_shortcut_passes_exact_unicode_and_quotes_to_native_creator(shortcut_case, monkeypatch):
    case = shortcut_case
    calls = []

    def run(command, **options):
        calls.append(command)
        assert command[-2] == '-EncodedCommand' and command[-1].isascii()
        assert '-Sta' in command
        script = base64.b64decode(command[-1], validate=True).decode('utf-16-le')
        assert str(case.target).replace("'", "''") in script
        assert str(case.target / 'ResearchLibrary.cmd').replace("'", "''") in script
        assert options['cwd'] == case.target
        temporary, = case.folder.glob('.resonance-shortcut-*.lnk')
        temporary.write_bytes(b'PUBLIC SYNTHETIC SHORTCUT SENTINEL')

    monkeypatch.setattr(setup, '_run_owned', run)
    assert setup._shortcut(case.target, case.value, case.work) == case.final
    assert case.final.read_bytes() == b'PUBLIC SYNTHETIC SHORTCUT SENTINEL'
    assert len(calls) == 1
    assert list(case.folder.iterdir()) == [case.final]


@pytest.mark.parametrize('moment', ['before', 'during'])
def test_shortcut_retains_a_foreign_destination(shortcut_case, monkeypatch, moment):
    case = shortcut_case
    if moment == 'before':
        case.final.write_bytes(b'FOREIGN LINK MUST REMAIN')

    def run(command, **options):
        if moment == 'before':
            pytest.fail('An existing shortcut must be refused before native execution.')
        case.final.write_bytes(b'FOREIGN LINK MUST REMAIN')
        temporary, = case.folder.glob('.resonance-shortcut-*.lnk')
        temporary.write_bytes(b'PUBLIC SYNTHETIC SHORTCUT SENTINEL')

    monkeypatch.setattr(setup, '_run_owned', run)
    assert setup._shortcut(case.target, case.value, case.work) is None
    assert case.final.read_bytes() == b'FOREIGN LINK MUST REMAIN'
    assert list(case.folder.iterdir()) == [case.final]


@pytest.mark.parametrize('failure', ['process', 'empty', 'overlarge', 'symlink'])
def test_failed_shortcut_does_not_publish_a_placeholder(shortcut_case, monkeypatch, failure):
    case = shortcut_case
    foreign = case.work / 'foreign.txt'
    foreign.write_bytes(b'FOREIGN BYTES MUST REMAIN')

    def run(command, **options):
        temporary, = case.folder.glob('.resonance-shortcut-*.lnk')
        if failure == 'process':
            raise RuntimeError('Synthetic native readback refused a different target.')
        if failure == 'overlarge':
            temporary.write_bytes(b'x' * (1024 * 1024 + 1))
        if failure == 'symlink':
            temporary.unlink()
            temporary.symlink_to(foreign)
        # The empty case retains mkstemp's zero-byte placeholder.

    monkeypatch.setattr(setup, '_run_owned', run)
    assert setup._shortcut(case.target, case.value, case.work) is None
    assert not case.final.exists()
    assert list(case.folder.iterdir()) == []
    assert foreign.read_bytes() == b'FOREIGN BYTES MUST REMAIN'
