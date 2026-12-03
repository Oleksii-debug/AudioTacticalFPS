"""Sealed first-party prerequisite setup; Windows execution has its own probe.

Portable cases use real sealed bundles, filesystem publication and synthetic
HTTP bytes. Only Microsoft/OS boundaries are substituted; no EULA is accepted.
"""
from contextlib import nullcontext
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


setup = load(ROOT / 'packaging/setup_official_prerequisite.py', 'official_prerequisite_under_test')
owner_local = load(ROOT / 'packaging/setup_local_native.py', 'owner_local_setup_under_test')
fixtures = load(ROOT / 'tests/packaging/test_windows_bundle.py', 'native_setup_bundle_fixtures')


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    wheels = tmp_path / 'wheels'
    wheels.mkdir()
    dependency = fixtures.wheel(wheels, 'fixture')
    lock = tmp_path / 'fixture.lock'
    lock.write_text('fixture==1.0 --hash=sha256:' + fixtures.builder.sha256(dependency) + '\n')
    application = fixtures.wheel(tmp_path, 'universal_research_library',
                                 requires=['fixture==1.0'], entrypoint=True)
    root = tmp_path / 'program'
    fixtures.builder.build_bundle(application, wheels, lock, root)
    # Both entrypoints use the full source-bound profile. The interpreter is
    # explicitly nonexecutable fixture data, as in the owner-local setup suite.
    (root / 'runtime').mkdir()
    interpreter = root / 'runtime/python.exe'
    interpreter.write_bytes(b'PUBLIC NONEXECUTABLE PYTHON SENTINEL')
    manifest = json.loads((root / 'bundle-manifest.json').read_bytes())
    manifest.update(bundled_python=True, source_commit='a' * 40, source_tree='b' * 40)
    manifest['files']['runtime/python.exe'] = hashlib.sha256(interpreter.read_bytes()).hexdigest()
    (root / 'bundle-manifest.json').write_text(json.dumps(manifest) + '\n', encoding='utf-8')
    external = tmp_path / 'external'
    external.mkdir()
    monkeypatch.setattr(setup, 'HERE', root / 'tools/native-setup')
    monkeypatch.setattr(setup, '_windows', lambda: None)
    monkeypatch.setattr(setup, '_installed_version', lambda: None)
    monkeypatch.setattr(setup.tempfile, 'gettempdir', lambda: str(external))
    monkeypatch.setattr(setup, 'DETAILS', False)
    monkeypatch.setattr(setup, 'LANGUAGE', 'en')
    monkeypatch.setattr(setup, 'LAST_RECEIPT_FOLDER', None)
    raw = b'PUBLIC NONEXECUTABLE MICROSOFT INSTALLER TEST FIXTURE\n'
    monkeypatch.setattr(setup, 'SHA256', hashlib.sha256(raw).hexdigest())
    calls = []

    class Response(io.BytesIO):
        status = 200

        def geturl(self):
            return setup.URL

    class Opener:
        def open(self, request, *, timeout):
            calls.append((request, timeout))
            return Response(raw)

    monkeypatch.setattr(setup, '_opener', lambda: Opener())
    return SimpleNamespace(root=root, external=external, raw=raw, requests=calls,
                           response=Response, bundle=setup._bundle())


def test_existing_builder_seals_only_helper_and_entrypoint_and_preserves_delivery_gate(prepared):
    manifest = json.loads((prepared.root / 'bundle-manifest.json').read_bytes())
    for relative, source in (
            ('Setup.cmd', ROOT / 'packaging/Setup.cmd'),
            (setup.HELPER, ROOT / 'packaging/setup_official_prerequisite.py'),
            ('LOCAL_NATIVE_SETUP.txt', ROOT / 'docs/LOCAL_NATIVE_SETUP.md')):
        data = (prepared.root / relative).read_bytes()
        assert data == source.read_bytes()
        assert hashlib.sha256(data).hexdigest() == manifest['files'][relative]
    assert not manifest.get('bundled_native_runtime', False)
    assert not any(name.startswith('native-runtime/') or name.endswith('VC_redist.x64.exe')
                   for name in manifest['files'])
    delivery = fixtures.module('create_delivery')
    delivery._require_transferable_runtime_inventory(manifest)
    setup._recheck(prepared.bundle)
    owner_verifier, owner_raw, owner_manifest = owner_local._bundle(prepared.root)
    assert owner_raw == prepared.bundle[1]
    assert all('tools/native-setup/' + name in owner_manifest['files']
               for name in owner_local.SETUP_FILES)
    assert setup.HELPER != 'tools/native-setup/setup_local_native.py'
    owner_verifier.verify(prepared.root, manifest_bytes=owner_raw)


def test_completed_in_place_install_uses_existing_forwarder_without_derived_copy(prepared, monkeypatch):
    # The official route completes the same canonical installer in this folder.
    # Exercise the existing owner resolver against the real sealed inventory
    # and synthetic completion marker; the final process launch is substituted.
    environment = prepared.root / '.venv'
    (environment / 'Scripts').mkdir(parents=True)
    (environment / 'Scripts/python.exe').write_bytes(b'synthetic interpreter, never executed')
    (environment / '.installation-complete').write_bytes(b'')
    calls = []
    monkeypatch.setattr(owner_local, '_installed',
                        lambda *args: pytest.fail('An in-place installation must not consult a derived-copy receipt.'))
    monkeypatch.setattr(owner_local, '_install',
                        lambda *args: pytest.fail('An in-place installation must not acquire another native runtime.'))
    monkeypatch.setattr(owner_local, '_forward',
                        lambda target, action, arguments: calls.append((target, action, arguments)) or 0)
    assert owner_local.main(['--bundle', str(prepared.root), '--forward', 'audio']) == 0
    assert calls == [(prepared.root, 'audio', [])]


@pytest.mark.parametrize('relative', ['Setup.cmd', 'install_windows.py', setup.HELPER])
def test_changed_sealed_setup_input_is_refused_before_any_native_execution(prepared, relative):
    (prepared.root / relative).write_bytes(b'changed source')
    with pytest.raises(ValueError):
        setup._bundle()
    assert not prepared.requests and not list(prepared.external.iterdir())


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_read_only_plan_keeps_hash_url_and_native_execution_out_of_main_flow(prepared, monkeypatch, capsys, language):
    monkeypatch.setattr(setup, '_native_check', lambda: pytest.fail('A plan must not load native libraries.'))
    assert setup.main(['--language', language]) == 0
    output = capsys.readouterr().out
    assert setup.URL not in output and setup.SHA256 not in output
    assert not prepared.requests and not list(prepared.external.iterdir())


def test_help_cancels_the_setup_launcher_without_authorizing_installation(prepared, monkeypatch, capsys):
    monkeypatch.setattr(setup, '_bundle', lambda: pytest.fail('Help must not prepare installation.'))
    monkeypatch.setattr(setup, '_native_check', lambda: pytest.fail('Help must not load native libraries.'))
    monkeypatch.setattr('builtins.input', lambda _: pytest.fail('Help must not request download consent.'))
    assert setup.main(['--interactive', '--help']) == 130
    assert setup.main(['-h']) == 0
    assert '--interactive' in capsys.readouterr().out
    assert not prepared.requests and not list(prepared.external.iterdir())
    assert not (prepared.root / '.venv').exists()


def test_details_are_available_in_the_read_only_plan(prepared, capsys):
    assert setup.main(['--details']) == 0
    output = capsys.readouterr().out
    assert setup.URL in output and setup.SHA256 in output
    assert not prepared.requests and not list(prepared.external.iterdir())


@pytest.mark.parametrize('answer', ['NO', '', 'yes'])
def test_refusal_precedes_download_directory_and_application_environment(prepared, monkeypatch, answer):
    monkeypatch.setattr('builtins.input', lambda _: answer)
    assert setup.main(['--interactive']) == 130
    assert not prepared.requests and not list(prepared.external.iterdir())
    assert not (prepared.root / '.venv').exists()


@pytest.mark.parametrize('url', [
    'http://download.visualstudio.microsoft.com/file.exe',
    'https://download.visualstudio.microsoft.com.evil.example/file.exe',
    'https://user:secret@download.visualstudio.microsoft.com/file.exe',
    'https://download.visualstudio.microsoft.com:8443/file.exe',
    'https://download.visualstudio.microsoft.com/file.exe#fragment',
])
def test_unreviewed_download_locations_are_rejected(url):
    with pytest.raises(ValueError):
        setup._url(url)


def test_real_staging_publishes_only_exact_download_bytes_without_execution(prepared):
    target = setup._download(prepared.external)
    assert target.read_bytes() == prepared.raw
    assert len(prepared.requests) == 1
    request, timeout = prepared.requests[0]
    assert request.full_url == setup.URL and timeout == 15
    assert request.get_header('Authorization') is None
    assert not list(prepared.external.glob('*.partial'))


@pytest.mark.parametrize('failure', ['corrupt', 'overflow', 'redirect', 'status', 'interrupt', 'deadline'])
def test_failed_download_keeps_existing_files_and_removes_only_its_partial(prepared, monkeypatch, failure):
    retained = prepared.external / 'retained.txt'
    retained.write_bytes(b'preserve existing file')

    class Response(prepared.response):
        status = 206 if failure == 'status' else 200

        def geturl(self):
            return 'https://foreign.example/installer.exe' if failure == 'redirect' else setup.URL

        def read1(self, maximum):
            if failure == 'interrupt':
                raise KeyboardInterrupt
            return super().read1(maximum)

    class Opener:
        def open(self, *args, **kwargs):
            return Response(b'corrupt' if failure == 'corrupt' else prepared.raw)

    monkeypatch.setattr(setup, '_opener', lambda: Opener())
    if failure == 'overflow':
        monkeypatch.setattr(setup, 'MAX_DOWNLOAD', len(prepared.raw) - 1)
    if failure == 'deadline':
        clock = iter((0, 1000))
        monkeypatch.setattr(setup.time, 'monotonic', lambda: next(clock))
    with pytest.raises((ValueError, TimeoutError, KeyboardInterrupt)):
        setup._download(prepared.external)
    assert retained.read_bytes() == b'preserve existing file'
    assert not (prepared.external / 'VC_redist.x64.exe').exists()
    assert not list(prepared.external.glob('*.partial'))


def test_existing_installer_name_is_never_replaced(prepared):
    target = prepared.external / 'VC_redist.x64.exe'
    target.write_bytes(b'previous user file')
    with pytest.raises(FileExistsError):
        setup._download(prepared.external)
    assert target.read_bytes() == b'previous user file' and not prepared.requests


def test_cleanup_does_not_remove_a_substituted_file(tmp_path):
    stage, retained = tmp_path / 'stage', tmp_path / 'retained'
    stage.write_bytes(b'original')
    info = stage.stat()
    stage.rename(retained)
    stage.write_bytes(b'new independently owned file')
    setup._discard_owned(stage, (info.st_dev, info.st_ino))
    assert stage.read_bytes() == b'new independently owned file'
    assert retained.read_bytes() == b'original'


@pytest.mark.parametrize('field,value', [
    ('status', 'NotSigned'), ('publisher', 'Another Publisher'),
    ('version', [14, 52, 37028, 0]), ('version', [14, 52, 37029, False]),
])
def test_authenticode_and_exact_version_are_required(prepared, monkeypatch, field, value):
    report = {'status': 'Valid', 'publisher': 'Microsoft Corporation',
              'version': list(setup.VERSION), 'thumbprint': 'test-only'}
    report[field] = value
    monkeypatch.setattr(setup, '_powershell',
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=json.dumps(report)))
    with pytest.raises(ValueError):
        setup._authenticity(prepared.external / 'unused.exe')


def test_microsoft_launch_remains_interactive_and_preserves_exit_code(prepared, monkeypatch):
    calls = []

    def powershell(script, **kwargs):
        calls.append((script, kwargs))
        return SimpleNamespace(returncode=3010)

    monkeypatch.setattr(setup, '_powershell', powershell)
    assert setup._launch_installer(prepared.external / 'reviewed.exe', prepared.external / 'log.txt') == 3010
    script, options = calls[0]
    assert "'/install'" in script and "'/norestart'" in script
    assert '/quiet' not in script and '/passive' not in script
    assert options['capture'] is False


@pytest.mark.parametrize('code', [0, 3010, 1603])
def test_installer_outcome_controls_native_gate_and_never_installs_the_application(prepared, monkeypatch, code):
    calls = []
    monkeypatch.setattr(setup, '_held_installer', lambda path: nullcontext())
    monkeypatch.setattr(setup, '_authenticity',
        lambda path: calls.append('signature') or {'status': 'Valid'})
    monkeypatch.setattr(setup, '_launch_installer', lambda *args: calls.append('installer') or code)
    monkeypatch.setattr(setup, '_native_check', lambda: calls.append('native') or {'status': 'PASS'})
    if code == 1603:
        with pytest.raises(RuntimeError, match='1603'):
            setup._prepare(prepared.bundle)
    else:
        assert setup._prepare(prepared.bundle) == code
    assert calls == ['signature', 'installer'] + (['native'] if code == 0 else [])
    assert not (prepared.root / '.venv').exists()
    cache, = prepared.external.iterdir()
    assert (cache / 'VC_redist.x64.exe').read_bytes() == prepared.raw
    result = json.loads((cache / 'installer-result.json').read_bytes())
    assert result['installer_exit_code'] == code
    assert result['application_installation'] == 'NOT_RUN'
    if code == 3010:
        assert result['status'] == 'RESTART_REQUIRED' and not (cache / 'setup-receipt.json').exists()
    if code == 0:
        assert json.loads((cache / 'setup-receipt.json').read_bytes())['status'] == 'PREREQUISITE_READY'


def test_existing_current_runtime_is_checked_without_download_or_machine_changes(prepared, monkeypatch):
    calls = []
    monkeypatch.setattr(setup, '_installed_version', lambda: (14, 53, 1, 0))
    monkeypatch.setattr(setup, '_native_check', lambda: calls.append('native') or {'status': 'PASS'})
    monkeypatch.setattr(setup, '_launch_installer', lambda *args: pytest.fail('No installer is needed.'))
    assert setup._prepare(prepared.bundle) == 0
    assert calls == ['native'] and not prepared.requests and not list(prepared.external.iterdir())


def test_changed_bundle_after_review_stops_before_download(prepared):
    (prepared.root / 'Setup.cmd').write_bytes(b'changed after confirmation')
    with pytest.raises(ValueError):
        setup._prepare(prepared.bundle)
    assert not prepared.requests and not list(prepared.external.iterdir())


def test_primary_failure_survives_failure_receipt_error(prepared, monkeypatch):
    original = setup._write_report

    def write(directory, name, report):
        if name == 'failure.json':
            raise OSError('record storage unavailable')
        return original(directory, name, report)

    monkeypatch.setattr(setup, '_write_report', write)
    monkeypatch.setattr(setup, '_download', lambda path: (_ for _ in ()).throw(ValueError('primary download failure')))
    with pytest.raises(ValueError, match='primary download failure') as error:
        setup._prepare(prepared.bundle)
    assert any('receipt' in note for note in error.value.__notes__)


def test_system_powershell_rebuilds_module_path_without_changing_parent(tmp_path, monkeypatch):
    system = tmp_path / 'synthetic Windows/System32'
    executable = system / 'WindowsPowerShell/v1.0/powershell.exe'
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b'NONEXECUTABLE SYSTEM-SHELL FIXTURE')
    monkeypatch.setattr(setup, '_system_directory', lambda: system)
    calls = []
    result = SimpleNamespace(returncode=3010, stdout='synthetic response')
    monkeypatch.setattr(setup, 'subprocess', SimpleNamespace(
        run=lambda command, **options: calls.append((command, options)) or result))
    selected = tmp_path / 'reviewed Microsoft installer.exe'
    log = tmp_path / 'ordinary installer.log'
    for key in ('PSModulePath', 'PSMODULEPATH', 'psmodulepath'):
        inherited = {key: 'incompatible pwsh modules', 'ProgramFiles': 'kept',
                     'CARR_NATIVE_INSTALLER': 'ambient installer'}
        before = dict(inherited)
        monkeypatch.setattr(setup, 'os', SimpleNamespace(environ=inherited))
        for capture in (True, False):
            assert setup._powershell('EXACT EXISTING SCRIPT', path=selected,
                                     log=log, capture=capture) is result
            command, options = calls[-1]
            assert command == [str(executable), '-NoLogo', '-NoProfile',
                               '-NonInteractive', '-Command', 'EXACT EXISTING SCRIPT']
            assert not any(name.upper() == 'PSMODULEPATH' for name in options['env'])
            assert options['env']['ProgramFiles'] == 'kept'
            assert options['env']['CARR_NATIVE_INSTALLER'] == str(selected)
            assert options['env']['CARR_NATIVE_INSTALL_LOG'] == str(log)
            assert options['capture_output'] is capture and options['text'] is capture
            assert options['encoding'] == ('utf-8' if capture else None)
            assert options['timeout'] == (90 if capture else None)
            assert inherited == before
    assert len(calls) == 6
