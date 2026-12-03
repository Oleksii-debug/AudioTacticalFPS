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
        for name in ('native-runtime/native-manifest.json',
                     'native-runtime/bin/msvcp140.dll',
                     'native-runtime/bin/msvcp140_1.dll'):
            path = core / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'Public inert native inventory fixture; never executed.\n')
    fields = {'bundled_native_runtime': True} if case == 'already-native' else {}
    seal(core, **fields)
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


# The continuation uses real sealed fixture files; platform/native execution is
# separately exercised by the Windows recipient-installation workflow.
@pytest.fixture
def prepared_core(core, tmp_path):
    target = tmp_path / 'new installed local'
    shutil.copytree(core, target)
    for name in ('native-runtime/native-manifest.json',
                 'native-runtime/bin/msvcp140.dll',
                 'native-runtime/bin/msvcp140_1.dll'):
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'Public native inventory fixture; never executed.')
    seal(target, bundled_native_runtime=True)
    return target, {'status': 'PREPARED_NOT_INSTALLED', 'bundle': str(target),
                    'source_manifest_sha256': sha(core / 'bundle-manifest.json'),
                    'manifest_sha256': sha(target / 'bundle-manifest.json')}


def test_prepared_identity_cannot_accept_changed_source_or_resealed_app(core, prepared_core):
    target, report = prepared_core
    assert setup._prepared(core, report)[-1] == target
    (target / APP).write_bytes(b'different application, with a new enclosing manifest')
    seal(target, bundled_native_runtime=True)
    changed = dict(report, manifest_sha256=sha(target / 'bundle-manifest.json'))
    with pytest.raises(ValueError, match='exact transferred core'):
        setup._prepared(core, changed)
    (core / 'README.txt').write_bytes(b'changed original source')
    with pytest.raises(ValueError, match='checksum'):
        setup._prepared(core, report)


def test_installer_refuses_existing_environment_before_any_application_import(core, prepared_core, monkeypatch):
    target, report = prepared_core
    (target / '.venv').mkdir()
    (target / '.venv/keep.txt').write_bytes(b'prior installation')
    monkeypatch.setattr(setup, '_require_windows', lambda _: None)
    monkeypatch.setattr(setup, '_application', lambda _: pytest.fail('Do not enter an existing environment.'))
    with pytest.raises(FileExistsError, match='not replaced'):
        setup.install(core, report)
    assert (target / '.venv/keep.txt').read_bytes() == b'prior installation'


@pytest.mark.parametrize('outcome', ['complete', 'missing-marker', 'nonempty-marker', 'changed-core'])
def test_completion_requires_actual_marker_and_unchanged_core(core, prepared_core, monkeypatch, outcome):
    target, report = prepared_core
    before = inventory(core)

    @contextmanager
    def application(_):
        yield SimpleNamespace(verify_native_runtime=lambda path: {'status': 'fixture-only'})

    def installer(destination, work):
        assert destination == target and work.is_dir()
        (target / '.venv/Scripts').mkdir(parents=True)
        (target / '.venv/Scripts/python.exe').write_bytes(b'public inert interpreter fixture')
        if outcome != 'missing-marker':
            (target / '.venv/.installation-complete').write_bytes(
                b'not the completion marker' if outcome == 'nonempty-marker' else b'')
        if outcome == 'changed-core':
            (target / 'README.txt').write_bytes(b'changed while installer was active')

    monkeypatch.setattr(setup, '_require_windows', lambda _: None)
    monkeypatch.setattr(setup, '_application', application)
    monkeypatch.setattr(setup, '_host', lambda *args: None)
    monkeypatch.setattr(setup, '_installer_process', installer)
    if outcome == 'complete':
        result = setup.install(core, report)
        assert result['status'] == 'INSTALLED' and result['installation_complete'] is True
    else:
        with pytest.raises((ValueError, FileNotFoundError)):
            setup.install(core, report)
    assert inventory(core) == before
    assert (target / '.venv/Scripts/python.exe').is_file()
    assert not list(target.parent.glob('resonance-native-install-*'))


@pytest.mark.parametrize('failed', [False, True])
def test_installer_process_settles_before_relay_or_failure(prepared_core, tmp_path, monkeypatch, failed, capsys):
    from carr_library.audio import capture_process
    target, _ = prepared_core
    events = []

    class Child:
        returncode = 23 if failed else 0
        def poll(self):
            return self.returncode

    def start(command, **options):
        assert command == [str(target / 'runtime/python.exe'), '-I', '-B', '-X', 'utf8',
                           str(target / 'install_windows.py')]
        assert options['env']['PIP_NO_INDEX'] == '1'
        assert 'stdin_file' not in options and 'stdin_pipe' not in options
        options['stdout'].write(b'controlled installer result\n')
        events.append('start')
        return Child()

    def stop(child):
        assert 'controlled installer result' not in capsys.readouterr().out
        events.append('settled')

    monkeypatch.setattr(capture_process, 'start_owned_process', start)
    monkeypatch.setattr(capture_process, 'stop_owned_process', stop)
    if failed:
        with pytest.raises(RuntimeError, match='did not complete'):
            setup._installer_process(target, tmp_path)
    else:
        setup._installer_process(target, tmp_path)
    assert events == ['start', 'settled']
    assert 'controlled installer result' in capsys.readouterr().out


def continuation_options(**values):
    return SimpleNamespace(ui_language='uk', setup_audio=True, launch=False,
                           audio_archive=None, audio_output=None, **values)


def test_foreground_failure_is_waited_and_returned_without_shell(prepared_core, monkeypatch):
    target, report = prepared_core
    events = []

    class Child:
        def wait(self):
            events.append('wait')
            return 29
        def poll(self):
            return 29

    def popen(command, **options):
        assert command[0] == str(target / '.venv/Scripts/python.exe')
        assert '--finish' in command and '--setup-audio' in command
        assert command[command.index('--expected-manifest-sha256') + 1] == report['manifest_sha256']
        assert options['shell'] is False and options['cwd'] == target
        assert not {'stdin', 'stdout', 'stderr'} & options.keys()
        events.append('start')
        return Child()

    monkeypatch.setattr(setup.subprocess, 'Popen', popen)
    assert setup._continue_installed(report, continuation_options()) == 29
    assert events == ['start', 'wait']


def test_foreground_interrupt_waits_then_stops_its_own_child(prepared_core, monkeypatch):
    _, report = prepared_core
    events = []

    class Child:
        stopped = False
        def wait(self, timeout=None):
            events.append(('wait', timeout))
            if timeout is None:
                raise KeyboardInterrupt()
            if not self.stopped:
                raise subprocess.TimeoutExpired('public fixture', timeout)
            return 130
        def poll(self):
            return 130 if self.stopped else None
        def terminate(self):
            events.append(('terminate', None))
            self.stopped = True

    monkeypatch.setattr(setup.subprocess, 'Popen', lambda *a, **k: Child())
    with pytest.raises(KeyboardInterrupt):
        setup._continue_installed(report, continuation_options())
    assert events == [('wait', None), ('wait', 5), ('terminate', None), ('wait', 5)]


def test_main_does_not_report_success_when_installed_audio_continuation_fails(tmp_path, monkeypatch, capsys):
    target = tmp_path / 'prepared'
    report = {'bundle': str(target), 'install_command': str(target / 'Install.cmd')}
    calls = []
    monkeypatch.setattr(setup, 'prepare', lambda *a, **k: report)
    monkeypatch.setattr(setup, 'install', lambda *a: calls.append('install') or dict(report, status='INSTALLED'))
    monkeypatch.setattr(setup, '_continue_installed', lambda *a: calls.append('continue') or 31)
    assert setup.main(['--bundle', str(tmp_path / 'core'), '--output', str(target),
                       '--download', '--install', '--setup-audio', '--ui-language', 'en']) == 31
    assert calls == ['install', 'continue']
    assert 'Prepared. To install, open:' not in capsys.readouterr().out


def test_declined_one_start_consent_does_not_prepare_install_or_launch(tmp_path, monkeypatch):
    monkeypatch.setattr('builtins.input', lambda _: 'NO')
    for name in ('prepare', 'install', '_continue_installed'):
        monkeypatch.setattr(setup, name, lambda *a, **k: pytest.fail('Declined setup must stop.'))
    assert setup.main(['--output', str(tmp_path / 'new'), '--interactive',
                       '--install', '--setup-audio', '--launch']) == 0
    assert not (tmp_path / 'new').exists()


@pytest.mark.parametrize('arguments', [
    ['--setup-audio'], ['--launch'], ['--audio-archive', 'public-fixture.zip'],
    ['--audio-output', 'public-output'], ['--finish'],
])
def test_invalid_continuation_cannot_start_work(arguments, monkeypatch):
    monkeypatch.setattr(setup, 'prepare', lambda *a, **k: pytest.fail('Invalid continuation must not prepare.'))
    assert setup.main(arguments) == 1


def test_install_command_routes_transferable_core_to_single_start():
    install = (ROOT / 'packaging/Install.cmd').read_text()
    native = (ROOT / 'packaging/SetupLocalNative.cmd').read_text()
    route = install.index('call "%~dp0SetupLocalNative.cmd" %*')
    assert install.index('if exist "%~dp0runtime\\python.exe"') < route
    assert 'native-runtime\\native-manifest.json' in install
    assert 'py -3.11 -I -B -X utf8 "%~dp0install_windows.py"' in install
    assert 'call "%~dp0SetupLocalNative.cmd" %*' in install
    assert '--interactive --install --setup-audio --launch' in native
    assert 'exit /b %CARR_NATIVE_SETUP_EXIT%' in native

def test_finish_returns_verified_audio_helper_failure_before_desktop(prepared_core, monkeypatch, capsys):
    target, _ = prepared_core
    path = target / 'tools/audio-setup/setup_local_audio.py'
    path.parent.mkdir(parents=True)
    path.write_text("def main(args):\n"
                    "    assert args == ['--interactive', '--activate']\n"
                    "    return 17\n", encoding='utf-8')
    seal(target, bundled_native_runtime=True)
    executable = target / '.venv/Scripts/python.exe'
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b'public inert installed interpreter')
    (target / '.venv/.installation-complete').touch()
    options = continuation_options(bundle=target, expected_manifest_sha256=sha(target / 'bundle-manifest.json'))
    options.launch = True
    monkeypatch.setattr(setup, 'sys', SimpleNamespace(platform='win32', version_info=(3, 11),
                        executable=str(executable), stderr=sys.stderr))
    assert setup._finish_installation(options) == 17
    captured = capsys.readouterr()
    assert 'Local audio setup needs attention' in captured.err
    assert '"desktop_execution"' not in captured.out


@pytest.mark.parametrize('bad_input', ['changed-manifest', 'missing-marker'])
def test_finish_refuses_unaccepted_installation_before_executing_helper(prepared_core, monkeypatch, bad_input):
    target, _ = prepared_core
    path = target / 'tools/audio-setup/setup_local_audio.py'
    path.parent.mkdir(parents=True)
    path.write_text("raise AssertionError('UNACCEPTED HELPER EXECUTED')\n", encoding='utf-8')
    seal(target, bundled_native_runtime=True)
    expected = sha(target / 'bundle-manifest.json')
    if bad_input == 'changed-manifest':
        with (target / 'bundle-manifest.json').open('ab') as stream:
            stream.write(b' ')
    options = continuation_options(bundle=target, expected_manifest_sha256=expected)
    with pytest.raises((ValueError, FileNotFoundError)):
        setup._finish_installation(options)

def test_declined_audio_with_stale_selection_keeps_basic_desktop_available(prepared_core, monkeypatch, capsys):
    target, _ = prepared_core
    path = target / 'tools/audio-setup/setup_local_audio.py'
    path.parent.mkdir(parents=True)
    path.write_text("def main(args):\n"
                    "    assert args == ['--interactive', '--activate']\n"
                    "    assert input('Type YES to prepare this exact local runtime: ') == 'NO'\n"
                    "    return 0\n", encoding='utf-8')
    seal(target, bundled_native_runtime=True)
    executable = target / '.venv/Scripts/python.exe'
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b'public inert installed interpreter')
    (target / '.venv/.installation-complete').touch()
    options = continuation_options(bundle=target, expected_manifest_sha256=sha(target / 'bundle-manifest.json'))
    options.launch = True
    monkeypatch.setattr(setup, 'sys', SimpleNamespace(platform='win32', version_info=(3, 11),
                        executable=str(executable), stderr=sys.stderr))
    monkeypatch.setattr('builtins.input', lambda prompt: 'NO')
    from carr_library.audio import local_runtime
    from carr_library import __main__ as desktop
    calls = []

    class ExistingSelection:
        def resolve(self):
            raise ValueError('The retained saved runtime was moved.')

    monkeypatch.setattr(local_runtime, 'LocalRuntimeStore', ExistingSelection)
    monkeypatch.setattr(desktop, 'main', lambda args: calls.append(args) or 0)
    assert setup._finish_installation(options) == 0
    captured = capsys.readouterr()
    assert '"local_audio": "NEEDS_REVIEW"' in captured.out
    assert 'SELECTED_VERIFIED' not in captured.out
    assert 'Basic SAPI reading remains available' in captured.err
    assert calls == [['--ui-language', 'uk']]
