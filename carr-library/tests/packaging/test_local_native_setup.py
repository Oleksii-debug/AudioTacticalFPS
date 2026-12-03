"""Pre-install native setup with real sealed sources and inert public fixtures.

Portable tests do not load a Windows DLL or claim native package qualification.
The full Windows bundle workflow executes the actual pinned bootstrap separately.
"""
from contextlib import contextmanager
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / 'packaging/setup_local_native.py'
spec = importlib.util.spec_from_file_location('local_native_setup_tests', HELPER)
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)
APP = 'wheelhouse/universal_research_library-0.2.0.dev3-py3-none-any.whl'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(root):
    return {path.relative_to(root).as_posix(): sha(path)
            for path in root.rglob('*') if path.is_file()}


def seal(root, **fields):
    files = inventory(root)
    files.pop('bundle-manifest.json', None)
    value = dict(schema=1, target='Windows x64 / CPython 3.11',
                 source_commit='a' * 40, source_tree='b' * 40,
                 bundled_python=True, bundled_native_runtime=False,
                 bundled_audio_runtime=False, files=files)
    value.update(fields)
    (root / 'bundle-manifest.json').write_text(json.dumps(value), encoding='utf-8')
    return value


@pytest.fixture
def core(tmp_path):
    root = tmp_path / 'переданий core'
    (root / 'runtime').mkdir(parents=True)
    for name in ('Install.cmd', 'ResearchLibrary.cmd', 'CheckInstallation.cmd',
                 'README.txt', 'install.lock', 'runtime/python.exe'):
        (root / name).write_bytes(('public inert fixture: ' + name).encode())
    shutil.copyfile(ROOT / 'packaging/install_windows.py', root / 'install_windows.py')
    shutil.copyfile(ROOT / 'packaging/SetupLocalNative.cmd', root / 'SetupLocalNative.cmd')
    shutil.copyfile(ROOT / 'docs/LOCAL_NATIVE_SETUP.md', root / 'LOCAL_NATIVE_SETUP.txt')
    for name in setup.SUPPORT:
        target = root / setup.TOOLKIT / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / 'packaging' / name, target)
    (root / 'wheelhouse').mkdir()
    with ZipFile(root / APP, 'w') as archive:
        for name in ('__init__.py', 'offline_policy.py', 'native_runtime.py',
                     'native_file_metadata.py', 'file_publication.py'):
            archive.write(ROOT / 'src/carr_library' / name, 'carr_library/' + name)
    seal(root)
    return root


def test_default_plan_is_stdlib_only_without_writes_or_downloads(tmp_path, monkeypatch, capsys):
    before = set(sys.modules)
    output = tmp_path / 'not-created'
    monkeypatch.setattr(setup, 'prepare', lambda *a, **k: pytest.fail('A plan must not prepare anything.'))
    monkeypatch.setattr(setup, '_opener', lambda: pytest.fail('A plan must not connect.'))
    assert setup.main(['--output', str(output), '--ui-language', 'en']) == 0
    assert not output.exists()
    assert 'Plan only' in capsys.readouterr().out
    assert not any(name.startswith(('carr_library', 'zstandard')) for name in set(sys.modules) - before)


@pytest.mark.parametrize('answer', ['NO', '', 'yes'])
def test_declined_consent_never_reads_or_changes_bundle(tmp_path, monkeypatch, answer):
    monkeypatch.setattr('builtins.input', lambda _: answer)
    monkeypatch.setattr(setup, 'prepare', lambda *a, **k: pytest.fail('Refusal must stop before preparation.'))
    missing = tmp_path / 'absent-source'
    assert setup.main(['--bundle', str(missing), '--output', str(tmp_path / 'new'), '--interactive']) == 0
    assert not missing.exists() and not (tmp_path / 'new').exists()


def test_shipped_plan_works_before_venv_without_application_imports(core):
    process = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8',
                              str(core / setup.TOOLKIT / 'setup_local_native.py'),
                              '--ui-language', 'en'], capture_output=True, text=True, encoding='utf-8', timeout=15)
    assert process.returncode == 0, process.stderr
    assert 'Plan only' in process.stdout and str(core) in process.stdout
    assert not (core / '.venv').exists()


def test_entire_core_is_verified_with_no_installed_environment(core):
    verifier, manifest, raw, app = setup._verify_bundle(core)
    assert app == APP and manifest['bundled_python'] is True
    assert verifier._manifest(core, raw)['files'] == manifest['files']
    assert not (core / '.venv').exists()


@pytest.mark.parametrize('relative', ['runtime/python.exe', APP,
                                    'tools/native-setup/prepare_native_runtime.py',
                                    'tools/native-setup/setup-dependencies.json'])
def test_changed_sealed_input_is_rejected_before_import_or_download(core, tmp_path, monkeypatch, relative):
    before = inventory(core)
    path = core / relative
    path.write_bytes(path.read_bytes() + b'changed')
    monkeypatch.setattr(setup, '_application', lambda *a: pytest.fail('Unverified app must not load.'))
    monkeypatch.setattr(setup, '_opener', lambda: pytest.fail('Unverified core must not connect.'))
    with pytest.raises(ValueError, match='checksum'):
        setup.prepare(core, tmp_path / 'new', setup._inputs())
    assert not (tmp_path / 'new').exists()
    after = inventory(core)
    assert {name: checksum for name, checksum in after.items() if name != relative} == {
        name: checksum for name, checksum in before.items() if name != relative}


def test_bootstrap_code_is_hash_checked_before_execution(core):
    (core / 'install_windows.py').write_text("raise AssertionError('UNVERIFIED CODE EXECUTED')\n")
    with pytest.raises(ValueError, match='checksum'):
        setup._verify_bundle(core)


@pytest.mark.parametrize('case', ['missing-helper', 'different-verifier', 'already-native'])
def test_incomplete_or_already_extended_input_cannot_start_setup(core, case):
    if case == 'missing-helper':
        (core / setup.TOOLKIT / 'prepare_native_runtime.py').unlink()
    elif case == 'different-verifier':
        with (core / setup.TOOLKIT / 'install_windows.py').open('a') as stream:
            stream.write('\n# different helper\n')
    elif case == 'already-native':
        verifier, _, _, _ = setup._verify_bundle(core)
        for relative in ('native-runtime/native-manifest.json',
                         'native-runtime/bin/msvcp140.dll', 'native-runtime/bin/msvcp140_1.dll'):
            target = core / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(('public inert native fixture: ' + relative).encode())
    fields = {'bundled_native_runtime': True} if case == 'already-native' else {}
    seal(core, **fields)
    if case == 'already-native':
        # Reach the explicit no-supplement admission with a complete sealed
        # inventory, rather than failing first on an absent runtime folder.
        verifier.verify(core, manifest_bytes=(core / 'bundle-manifest.json').read_bytes())
    message = 'without a native runtime supplement' if case == 'already-native' else None
    with pytest.raises(ValueError, match=message):
        setup._verify_bundle(core)


def test_read_only_snapshot_captures_wheel_and_all_helpers(core, tmp_path):
    verifier, manifest, _, app = setup._verify_bundle(core)
    work = tmp_path / 'private-snapshot'
    work.mkdir()
    helpers, wheel = setup._snapshot(core, verifier, manifest, app, work)
    assert sha(wheel) == manifest['files'][APP]
    assert set(inventory(helpers)) == set(setup.SUPPORT)
    assert all(sha(helpers / name) == manifest['files'][setup.TOOLKIT + name]
               for name in setup.SUPPORT)
    original = wheel.read_bytes()
    (core / APP).write_bytes(b'changed source after snapshot')
    assert wheel.read_bytes() == original
    with pytest.raises(ValueError):
        setup._verify_bundle(core)


def test_verified_application_can_zipimport_without_venv_or_native_dependencies(core):
    script = '''
import importlib.util,pathlib,sys
spec=importlib.util.spec_from_file_location('setup_under_test',sys.argv[1])
module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
with module._application(pathlib.Path(sys.argv[2])) as native:
 assert native.SOURCE_LOCK_SHA256==module.NATIVE_LOCK_SHA256
 assert 'zstandard' not in sys.modules
print('SEALED_APPLICATION_STDLIB_BOOTSTRAP_PASS')
'''
    result = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', script, str(HELPER), str(core / APP)],
                            capture_output=True, text=True, encoding='utf-8', timeout=15)
    assert result.returncode == 0, result.stderr
    assert 'SEALED_APPLICATION_STDLIB_BOOTSTRAP_PASS' in result.stdout


@pytest.mark.parametrize('kind', ['existing', 'child', 'parent'])
def test_output_refuses_replacement_or_overlap(core, tmp_path, kind):
    output = tmp_path / 'existing'
    if kind == 'existing':
        output.mkdir()
        (output / 'mine.txt').write_bytes(b'keep')
    elif kind == 'child':
        output = core / 'new'
    else:
        output = core.parent
    with pytest.raises((ValueError, FileExistsError)):
        setup._output(core, output)
    if kind == 'existing':
        assert (output / 'mine.txt').read_bytes() == b'keep'


def test_exact_setup_dependency_pin_and_original_license_are_declared():
    value = setup._inputs()
    assert value['native']['bytes'] == 836810
    assert value['zstandard']['sha256'] == setup.ZSTANDARD_SHA256
    assert value['zstandard']['name'] == setup.ZSTANDARD_WHEEL
    data = json.loads((ROOT / 'packaging/setup-dependencies.json').read_text())
    assert data['runtime_dependency'] is False
    assert data['license_file'].endswith('/licenses/LICENSE')


def test_changed_setup_wheel_identity_is_rejected(core):
    folder = core / setup.TOOLKIT
    path = folder / 'setup-dependencies.json'
    record = json.loads(path.read_text())
    record['wheel']['sha256'] = '0' * 64
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match='reviewed wheel'):
        setup._inputs(folder)


@pytest.mark.parametrize('url', [
    'http://conda.anaconda.org/package', 'https://conda.anaconda.org.example/package',
    'https://files.pythonhosted.org:444/package', 'https://user:pass@files.pythonhosted.org/package',
    'https://localhost/package', 'https://files.pythonhosted.org/package#fragment',
])
def test_setup_egress_refuses_foreign_hosts_or_credentials(url):
    with pytest.raises(ValueError):
        setup._url(url)


def test_setup_tls_does_not_honor_ambient_keylog_file(tmp_path, monkeypatch):
    path = tmp_path / 'unexpected-ssl-log'
    monkeypatch.setenv('SSLKEYLOGFILE', str(path))
    setup._opener()
    assert not path.exists()


def record(raw):
    return {'name': 'public-fixture.bin', 'url': 'https://files.pythonhosted.org/public-fixture.bin',
            'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def test_existing_exact_inputs_are_copied_without_network(tmp_path, monkeypatch):
    raw = b'public local pinned setup input'
    source = tmp_path / 'original.bin'
    source.write_bytes(raw)
    stage = tmp_path / 'stage'
    stage.mkdir()
    monkeypatch.setattr(setup, '_opener', lambda: pytest.fail('Existing exact input needs no network.'))
    target = setup._acquire(record(raw), stage, source)
    assert target.read_bytes() == raw and source.read_bytes() == raw
    assert target != source


@pytest.mark.parametrize('mutation', ['short', 'long', 'corrupt', 'foreign-redirect', 'status'])
def test_downloaded_bytes_are_admitted_before_any_native_use(tmp_path, monkeypatch, mutation):
    raw = b'public pinned input'
    value = record(raw)
    data = {'short': raw[:-1], 'long': raw + b'x', 'corrupt': b'x' + raw[1:]}.get(mutation, raw)

    class Response(io.BytesIO):
        status = 403 if mutation == 'status' else 200

        def geturl(self):
            return 'https://unexpected.example/x' if mutation == 'foreign-redirect' else value['url']

    class Opener:
        def open(self, request, *, timeout):
            assert request.get_header('Authorization') is None
            assert timeout == 15
            return Response(data)

    monkeypatch.setattr(setup, '_opener', Opener)
    with pytest.raises(ValueError):
        setup._acquire(value, tmp_path)


def test_download_cannot_overwrite_an_existing_stage_file(tmp_path, monkeypatch):
    raw = b'public input'
    value = record(raw)
    destination = tmp_path / value['name']
    destination.write_bytes(b'owned elsewhere')
    source = tmp_path / 'selected-source'
    source.write_bytes(raw)
    with pytest.raises(FileExistsError):
        setup._acquire(value, tmp_path, source)
    assert destination.read_bytes() == b'owned elsewhere'


def test_setup_dependency_retains_exact_code_and_license(tmp_path):
    wheel = tmp_path / 'setup.whl'
    files = {'zstandard/__init__.py': b'# public fixture\n',
             'zstandard-0.25.0.dist-info/licenses/LICENSE': b'public license fixture\n',
             'zstandard-0.25.0.dist-info/RECORD': b'installer updates this inventory'}
    target = tmp_path / 'temporary-python'
    with ZipFile(wheel, 'w') as archive:
        for name, raw in files.items():
            archive.writestr(name, raw)
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
    setup._verify_setup_install(wheel, target)
    (target / 'zstandard/__init__.py').write_bytes(b'# changed native setup code')
    with pytest.raises(ValueError):
        setup._verify_setup_install(wheel, target)


@pytest.mark.parametrize('failed', [False, True])
def test_owned_worker_is_stopped_before_setup_stage_can_be_released(core, tmp_path, monkeypatch, failed):
    from carr_library.audio import capture_process
    events = []

    class Child:
        returncode = 1 if failed else 0

        def poll(self):
            return self.returncode

    def start(command, **options):
        assert command[0] == str(core / 'runtime/python.exe')
        assert command[1:5] == ['-I', '-B', '-X', 'utf8']
        assert options['env']['PIP_CONFIG_FILE'] == os.devnull
        assert options['env']['PIP_NO_INDEX'] == '1'
        assert options['stdout'] is options['stderr']
        events.append('start')
        return Child()

    monkeypatch.setattr(capture_process, 'start_owned_process', start)
    monkeypatch.setattr(capture_process, 'stop_owned_process', lambda child: events.append('stopped'))
    if failed:
        with pytest.raises(RuntimeError, match='worker failed'):
            setup._worker_process(core, core / setup.TOOLKIT, tmp_path / 'config.json', tmp_path)
    else:
        setup._worker_process(core, core / setup.TOOLKIT, tmp_path / 'config.json', tmp_path)
    assert events == ['start', 'stopped']


def test_worker_failure_preserves_entire_source_and_cleans_only_owned_stage(core, tmp_path, monkeypatch):
    before = inventory(core)
    calls = []

    @contextmanager
    def application(_):
        yield SimpleNamespace()

    monkeypatch.setattr(setup, '_require_windows', lambda _: None)
    monkeypatch.setattr(setup, '_application', application)
    monkeypatch.setattr(setup, '_host', lambda *a: None)

    def acquire(value, work, existing=None):
        path = work / value['name']
        path.write_bytes(b'inert fixture; worker is not executed')
        calls.append(path)
        return path

    monkeypatch.setattr(setup, '_acquire', acquire)
    monkeypatch.setattr(setup, '_worker_process', lambda *a: (_ for _ in ()).throw(RuntimeError('controlled worker failure')))
    with pytest.raises(RuntimeError, match='controlled worker failure'):
        setup.prepare(core, tmp_path / 'new-local', setup._inputs())
    assert inventory(core) == before
    assert not (tmp_path / 'new-local').exists()
    assert len(calls) == 2 and not any(path.exists() for path in calls)
    assert not list(tmp_path.glob('resonance-native-setup-*'))


def test_no_space_refuses_before_import_or_download(core, tmp_path, monkeypatch):
    monkeypatch.setattr(setup, '_require_windows', lambda _: None)
    usage = shutil.disk_usage(tmp_path)
    monkeypatch.setattr(shutil, 'disk_usage', lambda _: usage._replace(free=0))
    monkeypatch.setattr(setup, '_snapshot', lambda *a: pytest.fail('Do not snapshot without sufficient space.'))
    with pytest.raises(OSError, match='free space'):
        setup.prepare(core, tmp_path / 'new', setup._inputs())
    assert not (tmp_path / 'new').exists()


def test_launcher_uses_bundled_python_before_installed_environment():
    raw = (ROOT / 'packaging/SetupLocalNative.cmd').read_text()
    assert 'runtime\\python.exe' in raw
    assert '.venv' not in raw
    assert '-I -B -X utf8' in raw and '--interactive' in raw
    assert '%ERRORLEVEL%' in raw


@pytest.fixture
def shortcut_diagnostic_case(tmp_path, monkeypatch):
    target = tmp_path / "Резонанс Ω 'literal'"
    target.mkdir()
    (target / 'ResearchLibrary.cmd').write_bytes(b'PUBLIC INERT TARGET; NEVER EXECUTED')
    roaming = tmp_path / 'owned-roaming'
    folder = roaming / 'Microsoft/Windows/Start Menu/Programs'
    folder.mkdir(parents=True)
    windows = tmp_path / 'Windows'
    windows.mkdir()
    work = tmp_path / 'owned-log-directory'
    work.mkdir()
    monkeypatch.setenv('APPDATA', str(roaming))
    monkeypatch.setenv('SystemRoot', str(windows))
    value = {'source_commit': 'c' * 40}
    final = folder / ('Резонанс — Resonance (' + 'c' * 12 + ').lnk')
    return SimpleNamespace(target=target, folder=folder, work=work, value=value,
                           final=final, log=work / 'shortcut.log')


def _write_owned_shortcut_log(options, raw):
    # Use a real exclusive file descriptor for the diagnostic's ownership token.
    with options['log'].open('xb') as stream:
        info = os.fstat(stream.fileno())
        options['on_log_open']((info.st_dev, info.st_ino))
        stream.write(raw)


def _shortcut_diagnostic(capsys):
    output = capsys.readouterr()
    reports = [json.loads(line) for line in output.err.splitlines()]
    assert len(reports) == 1
    report = reports[0]
    assert report['schema'] == 'res14-shortcut-failure/1' and report['status'] == 'FAIL'
    assert report['elapsed_seconds'] >= 0
    return report, output.err


@pytest.mark.parametrize('failure', ['process', 'timeout', 'filesystem'])
def test_shortcut_failure_preserves_typed_cause_and_exact_owned_log(
        shortcut_diagnostic_case, monkeypatch, capsys, failure):
    import base64
    import errno
    case = shortcut_diagnostic_case
    raw = b'PUBLIC RAW LOG\x00\xff' + b'x' * (setup.SHORTCUT_LOG_TAIL + 31)
    encoded = []

    def run(command, **options):
        assert options['timeout'] == 30
        assert command[-2] == '-EncodedCommand'
        encoded.append(command[-1])
        _write_owned_shortcut_log(options, raw)
        if failure == 'process':
            raise subprocess.CalledProcessError(23, command)
        if failure == 'timeout':
            raise TimeoutError('EXCEPTION_ARGUMENTS_MUST_NOT_BE_EMITTED')
        raise PermissionError(errno.EACCES, 'EXCEPTION_ARGUMENTS_MUST_NOT_BE_EMITTED')

    monkeypatch.setattr(setup, '_run_owned', run)
    assert setup._shortcut(case.target, case.value, case.work) is None
    report, stderr = _shortcut_diagnostic(capsys)
    assert report['stage'] == 'native-creator'
    assert report['exception_type'] == {
        'process': 'CalledProcessError', 'timeout': 'TimeoutError',
        'filesystem': 'PermissionError',
    }[failure]
    if failure == 'process':
        assert report['returncode'] == 23
    elif failure == 'filesystem':
        assert report['errno'] == errno.EACCES
    else:
        assert 'returncode' not in report and 'errno' not in report
    observed = report['log']
    assert observed['status'] == 'CAPTURED'
    assert Path(observed['path']).samefile(case.log)
    assert observed['bytes'] == len(raw)
    assert observed['sha256'] == hashlib.sha256(raw).hexdigest()
    assert observed['tail_bytes'] == setup.SHORTCUT_LOG_TAIL
    assert observed['tail_truncated'] is True
    assert base64.b64decode(observed['tail_base64'], validate=True) == raw[-setup.SHORTCUT_LOG_TAIL:]
    assert encoded[0] not in stderr and '-EncodedCommand' not in stderr
    assert 'EXCEPTION_ARGUMENTS_MUST_NOT_BE_EMITTED' not in stderr
    assert case.log.read_bytes() == raw
    assert not case.final.exists() and list(case.folder.iterdir()) == []


def test_shortcut_diagnostic_refuses_log_replaced_before_its_fresh_read(
        shortcut_diagnostic_case, monkeypatch, capsys):
    case = shortcut_diagnostic_case
    foreign = b'FOREIGN LOG CONTENT MUST NOT BE READ OR EMITTED'
    real_read = setup._read
    saved = case.work / 'retained-original-shortcut.log'

    def run(command, **options):
        _write_owned_shortcut_log(options, b'PUBLIC OWNED ORIGINAL LOG')
        raise TimeoutError('Synthetic native timeout')

    def replace_before_fresh_stat(path, limit, expected=None, **options):
        assert path == case.log and options.get('owned_identity') is not None
        path.rename(saved)
        path.write_bytes(foreign)
        return real_read(path, limit, expected, **options)

    monkeypatch.setattr(setup, '_run_owned', run)
    monkeypatch.setattr(setup, '_read', replace_before_fresh_stat)
    assert setup._shortcut(case.target, case.value, case.work) is None
    report, stderr = _shortcut_diagnostic(capsys)
    assert report['log'] == {
        'status': 'UNAVAILABLE', 'relative_path': 'shortcut.log',
        'exception_type': 'ValueError',
    }
    assert 'tail_base64' not in stderr and 'sha256' not in report['log']
    assert case.log.read_bytes() == foreign
    assert saved.read_bytes() == b'PUBLIC OWNED ORIGINAL LOG'
    assert not case.final.exists()


def test_shortcut_diagnostic_refuses_replaced_owned_log_directory(
        shortcut_diagnostic_case, monkeypatch, capsys):
    case = shortcut_diagnostic_case
    foreign = b'FOREIGN DIRECTORY LOG MUST REMAIN'
    saved = case.work.with_name('retained-original-log-directory')

    def run(command, **options):
        _write_owned_shortcut_log(options, b'PUBLIC OWNED LOG')
        case.work.rename(saved)
        case.work.mkdir()
        case.log.write_bytes(foreign)
        raise TimeoutError('Synthetic native timeout')

    monkeypatch.setattr(setup, '_run_owned', run)
    monkeypatch.setattr(setup, '_read', lambda *a, **kw: pytest.fail('Do not read a replaced log directory.'))
    assert setup._shortcut(case.target, case.value, case.work) is None
    report, _ = _shortcut_diagnostic(capsys)
    assert report['log']['status'] == 'UNAVAILABLE'
    assert report['log']['exception_type'] == 'ValueError'
    assert 'tail_base64' not in report['log']
    assert case.log.read_bytes() == foreign
    assert (saved / 'shortcut.log').read_bytes() == b'PUBLIC OWNED LOG'


def test_shortcut_diagnostic_does_not_adopt_an_unowned_existing_log(
        shortcut_diagnostic_case, monkeypatch, capsys):
    import errno
    case = shortcut_diagnostic_case
    foreign = b'FOREIGN EXISTING LOG MUST NOT BE ADOPTED'
    case.log.write_bytes(foreign)

    def run(command, **options):
        # The real exclusive open would fail before on_log_open is called.
        raise FileExistsError(errno.EEXIST, 'EXCEPTION_ARGUMENTS_MUST_NOT_BE_EMITTED')

    monkeypatch.setattr(setup, '_run_owned', run)
    monkeypatch.setattr(setup, '_read', lambda *a, **kw: pytest.fail('An unowned log is not diagnostic input.'))
    assert setup._shortcut(case.target, case.value, case.work) is None
    report, stderr = _shortcut_diagnostic(capsys)
    assert report['exception_type'] == 'FileExistsError' and report['errno'] == errno.EEXIST
    assert report['log'] == {'status': 'NOT_CAPTURED', 'relative_path': 'shortcut.log'}
    assert 'EXCEPTION_ARGUMENTS_MUST_NOT_BE_EMITTED' not in stderr
    assert case.log.read_bytes() == foreign


def test_shortcut_diagnostic_failure_does_not_change_refusal(
        shortcut_diagnostic_case, monkeypatch):
    case = shortcut_diagnostic_case

    def run(command, **options):
        _write_owned_shortcut_log(options, b'PUBLIC OWNED LOG')
        raise TimeoutError('Synthetic native timeout')

    def broken_stderr(*args, **kwargs):
        raise OSError('Synthetic unavailable diagnostic output')

    monkeypatch.setattr(setup, '_run_owned', run)
    monkeypatch.setattr(setup, 'print', broken_stderr, raising=False)
    assert setup._shortcut(case.target, case.value, case.work) is None
    assert case.log.read_bytes() == b'PUBLIC OWNED LOG'
    assert not case.final.exists() and list(case.folder.iterdir()) == []


def test_shortcut_reports_native_file_admission_failure(
        shortcut_diagnostic_case, monkeypatch, capsys):
    case = shortcut_diagnostic_case

    def run(command, **options):
        _write_owned_shortcut_log(options, b'')
        # Retain the zero-byte placeholder to exercise the real lstat guard.

    monkeypatch.setattr(setup, '_run_owned', run)
    assert setup._shortcut(case.target, case.value, case.work) is None
    report, _ = _shortcut_diagnostic(capsys)
    assert report['stage'] == 'native-file-admission'
    assert report['exception_type'] == 'ValueError'
    assert report['log']['status'] == 'CAPTURED'
    assert report['log']['bytes'] == 0
    assert report['log']['sha256'] == hashlib.sha256(b'').hexdigest()
    assert report['log']['tail_base64'] == '' and report['log']['tail_truncated'] is False
    assert not case.final.exists() and list(case.folder.iterdir()) == []


def test_shortcut_reports_publication_collision_and_preserves_foreign_link(
        shortcut_diagnostic_case, monkeypatch, capsys):
    case = shortcut_diagnostic_case
    foreign = b'FOREIGN PUBLISHED LINK MUST REMAIN'

    def run(command, **options):
        _write_owned_shortcut_log(options, b'PUBLIC OWNED CREATOR LOG')
        temporary, = case.folder.glob('.resonance-shortcut-*.lnk')
        temporary.write_bytes(b'PUBLIC SYNTHETIC NATIVE LINK')
        case.final.write_bytes(foreign)

    monkeypatch.setattr(setup, '_run_owned', run)
    assert setup._shortcut(case.target, case.value, case.work) is None
    report, _ = _shortcut_diagnostic(capsys)
    assert report['stage'] == 'publish-no-replace'
    assert report['exception_type'] == 'FileExistsError'
    assert report['log']['status'] == 'CAPTURED'
    assert case.final.read_bytes() == foreign
    assert list(case.folder.iterdir()) == [case.final]
