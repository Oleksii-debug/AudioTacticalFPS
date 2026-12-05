"""Sealed first-party prerequisite setup; Windows execution has its own probe.

Portable cases use real sealed bundles, filesystem publication and synthetic
HTTP bytes. Only Microsoft/OS boundaries are substituted; no EULA is accepted.
"""
from contextlib import nullcontext
import hashlib
import importlib.util
import io
import json
import os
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


setup = load(ROOT / 'packaging/setup_local_native.py', 'native_setup_under_test')
fixtures = load(ROOT / 'tests/packaging/test_windows_bundle.py', 'native_setup_bundle_fixtures')



class WireInput(io.BytesIO):
    def __init__(self, raw, owner):
        super().__init__(raw)
        self._sock = owner

    @property
    def raw(self):
        return self

    def readinto(self, target):
        if self._sock.maximum_read is not None:
            target = memoryview(target)[:self._sock.maximum_read]
        count = super().readinto(target)
        self._sock.reads.append((count, self.tell()))
        if self._sock.after_read is not None:
            self._sock.after_read(count, self.tell())
        return count

    def close(self):
        if self.closed:
            return
        super().close()
        self._sock.closes += 1


class WireSocket:
    def __init__(self, raw, *, maximum_read=None, after_read=None):
        self.wire = raw
        self.maximum_read, self.after_read = maximum_read, after_read
        self.timeouts, self.reads, self.streams = [], [], []
        self.closes = 0

    def makefile(self, mode, buffering=None):
        assert mode == 'rb' and buffering in (None, 0)
        stream = WireInput(self.wire, self)
        self.streams.append(stream)
        return stream

    def settimeout(self, timeout):
        assert 0 < timeout <= 15
        self.timeouts.append(timeout)


def wire_bytes(body, *, headers=None, status=200):
    headers = [('Content-Length', str(len(body)))] if headers is None else headers
    head = 'HTTP/1.1 ' + str(status) + ' Fixture\r\n'
    head += ''.join(name + ': ' + value + '\r\n' for name, value in headers)
    return head.encode('ascii') + b'\r\n' + body


def http_response(body, *, headers=None, status=200, url=None, factory=None):
    socket = WireSocket(wire_bytes(body, headers=headers, status=status))
    response = (setup.http.client.HTTPResponse if factory is None else factory)(socket)
    response.begin()
    response.url = setup.URL if url is None else url
    response.code, response.msg = response.status, response.reason
    return response, socket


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

    class Response(setup.http.client.HTTPResponse):
        status = 200

        def __init__(self, body):
            socket = WireSocket(wire_bytes(body, status=type(self).status))
            super().__init__(socket)
            self.begin()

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
            (setup.HELPER, ROOT / 'packaging/setup_local_native.py'),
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


@pytest.mark.parametrize('state', ['present', 'missing', 'older', 'unloadable'])
def test_check_only_requires_actual_native_result_without_consent_or_preparation(prepared, monkeypatch, state):
    checks = []
    real_check = setup._native_check
    version = None if state == 'missing' else (14, 51, 1, 0) if state == 'older' else setup.VERSION
    monkeypatch.setattr(setup, '_installed_version', lambda: version)
    def native_check():
        checks.append(state)
        if state in ('missing', 'older'):
            return real_check()
        if state == 'unloadable':
            raise OSError('Explicit synthetic native DLL load failure')
        return {'status': 'PASS', 'registry_version': list(version), 'libraries': []}
    monkeypatch.setattr(setup, '_native_check', native_check)
    monkeypatch.setattr('builtins.input', lambda *_: pytest.fail('Check-only must not request consent.'))
    monkeypatch.setattr(setup, '_prepare', lambda *_: pytest.fail('Check-only must not prepare an installer.'))
    monkeypatch.setattr(setup, '_download', lambda *_: pytest.fail('Check-only must not download.'))
    monkeypatch.setattr(setup, '_launch_installer', lambda *_: pytest.fail('Check-only must not launch Microsoft setup.'))
    assert setup.main(['--check-only']) == (0 if state == 'present' else 1)
    assert checks == [state]
    assert not prepared.requests and not list(prepared.external.iterdir())
    assert not (prepared.root / '.venv').exists()


def test_check_only_rechecks_real_bundle_after_native_validation(prepared, monkeypatch):
    def mutate():
        (prepared.root / 'Setup.cmd').write_bytes(b'changed while checking the host')
        return {'status': 'PASS'}
    monkeypatch.setattr(setup, '_native_check', mutate)
    monkeypatch.setattr('builtins.input', lambda *_: pytest.fail('Check-only must not request consent.'))
    monkeypatch.setattr(setup, '_prepare', lambda *_: pytest.fail('Changed input must not reach preparation.'))
    assert setup.main(['--check-only']) == 1
    assert not prepared.requests and not list(prepared.external.iterdir())
    assert not (prepared.root / '.venv').exists()


def test_check_only_and_interactive_are_exclusive_before_bundle_admission(prepared, monkeypatch):
    monkeypatch.setattr(setup, '_bundle', lambda: pytest.fail('Conflicting modes must fail before bundle I/O.'))
    with pytest.raises(SystemExit) as error:
        setup.main(['--check-only', '--interactive'])
    assert error.value.code == 2
    assert not prepared.requests and not list(prepared.external.iterdir())


def test_check_only_help_does_not_authorize_inno_bootstrap(prepared, monkeypatch, capsys):
    monkeypatch.setattr(setup, '_bundle', lambda: pytest.fail('Help must not admit a bundle.'))
    monkeypatch.setattr(setup, '_native_check', lambda: pytest.fail('Help must not check native libraries.'))
    assert setup.main(['--check-only', '--help']) == 130
    assert '--check-only' in capsys.readouterr().out
    assert not prepared.requests and not list(prepared.external.iterdir())
    assert not (prepared.root / '.venv').exists()


@pytest.mark.parametrize('phase', ['within', 'late-data', 'late-eof'])
def test_actual_http_body_uses_remaining_deadline_including_eof(prepared, monkeypatch, phase):
    clock, opened = [0.0], []
    monkeypatch.setattr(setup.time, 'monotonic', lambda: clock[0])

    class Response(setup.http.client.HTTPResponse):
        def read1(self, maximum):
            raw = super().read1(maximum)
            if phase == 'late-data' and raw or phase == 'late-eof' and not raw:
                clock[0] = 601.0
            elif phase == 'within':
                clock[0] = 599.0
            return raw

    def open_response(request, *, timeout):
        assert timeout == 15 and request._resonance_download_deadline == 600
        response, socket = http_response(prepared.raw, headers=[], factory=Response)
        opened.append((response, socket))
        return response
    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=open_response))
    if phase == 'within':
        assert setup._download(prepared.external).read_bytes() == prepared.raw
    else:
        with pytest.raises(TimeoutError):
            setup._download(prepared.external)
        assert not (prepared.external / 'VC_redist.x64.exe').exists()
    response, socket = opened[0]
    assert response.closed and socket.closes == 1
    assert socket.timeouts[0] == 15
    if phase == 'within':
        assert socket.timeouts[-1] == 1
    assert not list(prepared.external.glob('*.partial'))


@pytest.mark.parametrize('failure', ['read', 'late-read', 'response-close', 'output-close'])
def test_actual_response_and_file_close_preserve_first_failure(prepared, monkeypatch, failure):
    clock, responses, outputs = [0.0], [], []
    first, secondary = OSError('authentic response read'), OSError('later owned close')
    monkeypatch.setattr(setup.time, 'monotonic', lambda: clock[0])

    class Response(setup.http.client.HTTPResponse):
        def read1(self, maximum):
            if failure == 'read':
                raise first
            raw = super().read1(maximum)
            if failure == 'late-read':
                clock[0] = 601.0
            return raw

        def close(self):
            already_closed = self.closed
            super().close()
            if not already_closed and failure != 'output-close':
                raise secondary

    def open_response(request, *, timeout):
        response, socket = http_response(prepared.raw, factory=Response)
        responses.append((response, socket))
        return response
    real_fdopen = setup.os.fdopen

    class Output:
        def __init__(self, stream):
            self.stream = stream
            outputs.append(stream)

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def close(self):
            self.stream.close()
            raise secondary
    if failure == 'output-close':
        monkeypatch.setattr(setup.os, 'fdopen', lambda descriptor, mode: Output(real_fdopen(descriptor, mode)))
    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=open_response))
    with pytest.raises((OSError, TimeoutError)) as caught:
        setup._download(prepared.external)
    if failure == 'read':
        assert caught.value is first
    elif failure == 'late-read':
        assert isinstance(caught.value, TimeoutError) and caught.value is not secondary
    else:
        assert caught.value is secondary
    assert responses[0][0].closed and responses[0][1].closes == 1
    assert all(stream.closed for stream in outputs)
    assert not (prepared.external / 'VC_redist.x64.exe').exists()
    assert not list(prepared.external.glob('*.partial'))


def test_actual_opener_redirect_dispatch_closes_without_drain_or_deadline_reset(prepared, monkeypatch):
    clock, calls, responses = [0.0], [], []
    monkeypatch.setattr(setup.time, 'monotonic', lambda: clock[0])
    next_url = 'https://download.visualstudio.microsoft.com/download/pr/next.exe'

    class Redirect(setup.http.client.HTTPResponse):
        def read(self, *args, **kwargs):
            pytest.fail('A redirect body must never be drained.')

        def read1(self, *args, **kwargs):
            pytest.fail('A redirect body must never be read.')

        def close(self):
            super().close()
            clock[0] = 599.0

    class HTTPS(setup.urllib.request.HTTPSHandler):
        def https_open(self, request):
            calls.append((request.full_url, request.timeout, request._resonance_download_deadline))
            if len(calls) == 1:
                response, socket = http_response(b'unread redirect body', status=302,
                    headers=[('Location', next_url)], factory=Redirect)
            else:
                response, socket = http_response(prepared.raw, url=next_url)
            responses.append((response, socket))
            return response

    opener = setup.urllib.request.build_opener(setup.urllib.request.ProxyHandler({}), setup._Redirects(), HTTPS())
    monkeypatch.setattr(setup, '_opener', lambda: opener)
    assert setup._download(prepared.external).read_bytes() == prepared.raw
    assert calls == [(setup.URL, 15, 600), (next_url, 1, 600)]
    assert all(response.closed and socket.closes == 1 for response, socket in responses)


@pytest.mark.parametrize('failure', ['foreign', 'loop', 'fourth', 'duplicate-location', 'late-close'])
def test_redirect_refusals_preserve_fixed_host_count_and_original_window(prepared, monkeypatch, failure):
    clock, calls, responses = [0.0], [], []
    monkeypatch.setattr(setup.time, 'monotonic', lambda: clock[0])

    class Redirect(setup.http.client.HTTPResponse):
        def read(self, *args, **kwargs):
            pytest.fail('A refused redirect must not drain its body.')

        def read1(self, *args, **kwargs):
            pytest.fail('A refused redirect must not read its body.')

        def close(self):
            super().close()
            if failure == 'late-close':
                clock[0] = 601

    class HTTPS(setup.urllib.request.HTTPSHandler):
        def https_open(self, request):
            calls.append(request.full_url)
            destination = ('https://foreign.example/installer.exe' if failure == 'foreign'
                           else setup.URL if failure == 'loop'
                           else 'https://download.visualstudio.microsoft.com/next-' + str(len(calls)))
            headers = [('Location', destination)]
            if failure == 'duplicate-location':
                headers.append(('Location', destination))
            response, socket = http_response(b'unread', status=302, headers=headers,
                                             url=request.full_url, factory=Redirect)
            responses.append((response, socket))
            return response

    opener = setup.urllib.request.build_opener(setup.urllib.request.ProxyHandler({}), setup._Redirects(), HTTPS())
    monkeypatch.setattr(setup, '_opener', lambda: opener)
    with pytest.raises((ValueError, TimeoutError)):
        setup._download(prepared.external)
    assert len(calls) == (4 if failure == 'fourth' else 1)
    assert all(response.closed and socket.closes == 1 for response, socket in responses)
    assert not (prepared.external / 'VC_redist.x64.exe').exists()
    assert not list(prepared.external.glob('*.partial'))


@pytest.mark.parametrize('close_error', [False, True])
def test_actual_http_error_retains_its_status_through_owned_close(prepared, monkeypatch, close_error):
    responses = []

    class Refused(setup.http.client.HTTPResponse):
        def close(self):
            already_closed = self.closed
            super().close()
            if not already_closed and close_error:
                raise OSError('secondary response close')

    class HTTPS(setup.urllib.request.HTTPSHandler):
        def https_open(self, request):
            response, socket = http_response(b'refused', status=403, factory=Refused)
            responses.append((response, socket))
            return response

    opener = setup.urllib.request.build_opener(setup.urllib.request.ProxyHandler({}), setup._Redirects(), HTTPS())
    monkeypatch.setattr(setup, '_opener', lambda: opener)
    with pytest.raises(setup.urllib.error.HTTPError) as caught:
        setup._download(prepared.external)
    assert caught.value.code == 403
    assert responses[0][0].closed and responses[0][1].closes == 1
    assert not (prepared.external / 'VC_redist.x64.exe').exists()
    assert not list(prepared.external.glob('*.partial'))


@pytest.mark.parametrize('headers', [
    [('Transfer-Encoding', 'chunked')],
    [('Content-Encoding', 'gzip')],
    [('Content-Length', '1'), ('Content-Length', '1')],
    [('Content-Length', '0')],
    [('Content-Length', str(64 * 1024 * 1024 + 1))],
    [('Content-Length', 'not-a-number')],
    [('Content-Encoding', 'identity'), ('Content-Encoding', 'identity')],
], ids=['chunked', 'encoded', 'duplicate-length', 'empty', 'too-large', 'invalid-length', 'duplicate-encoding'])
def test_real_response_framing_refuses_before_payload_io(prepared, monkeypatch, headers):
    opened = []

    class Response(setup.http.client.HTTPResponse):
        def read1(self, maximum):
            pytest.fail('Invalid framing must fail before payload I/O.')

    def open_response(request, *, timeout):
        response, socket = http_response(b'1\r\nx\r\n0\r\n\r\n', headers=headers, factory=Response)
        opened.append((response, socket))
        return response
    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=open_response))
    with pytest.raises(ValueError):
        setup._download(prepared.external)
    assert opened[0][0].closed and opened[0][1].closes == 1
    assert not (prepared.external / 'VC_redist.x64.exe').exists()
    assert not list(prepared.external.glob('*.partial'))


@pytest.mark.parametrize('phase', ['within', 'late-header', 'late-body'])
def test_real_http_line_filling_checks_original_deadline_on_each_socket_read(prepared, monkeypatch, phase):
    clock = [0.0]
    monkeypatch.setattr(setup.time, 'monotonic', lambda: clock[0])
    wire = wire_bytes(prepared.raw)
    header_size = wire.index(b'\r\n\r\n') + 4

    def received(count, position):
        if phase == 'late-header' and position == 4 or phase == 'late-body' and position > header_size:
            clock[0] = 601
        else:
            clock[0] = 599
    socket = WireSocket(wire, maximum_read=1, after_read=received)
    response = setup._DownloadResponse(socket, deadline=600)
    output = io.BytesIO()

    def consume():
        with setup._download_owner(response, 600):
            response.begin()
            response.url = setup.URL
            return setup._download_body(response, output, prepared.external, 600)
    if phase == 'within':
        assert consume() == len(prepared.raw)
        assert output.getvalue() == prepared.raw
    else:
        with pytest.raises(TimeoutError):
            consume()
    assert socket.timeouts[0] == 15 and socket.timeouts[1] == 1
    assert all(0 < timeout <= 1 for timeout in socket.timeouts[1:])
    assert response.closed and all(stream.closed for stream in socket.streams)
    assert socket.closes == 1


@pytest.mark.parametrize('boundary', ['flush', 'fsync', 'rename'])
def test_late_real_file_completion_never_returns_a_ready_installer(prepared, monkeypatch, boundary):
    clock = [0.0]
    monkeypatch.setattr(setup.time, 'monotonic', lambda: clock[0])
    real_fdopen, real_fsync, real_rename = setup.os.fdopen, setup.os.fsync, setup.os.rename
    outputs = []

    class Output:
        def __init__(self, stream):
            self.stream = stream
            outputs.append(stream)

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def flush(self):
            result = self.stream.flush()
            clock[0] = 601
            return result
    if boundary == 'flush':
        monkeypatch.setattr(setup.os, 'fdopen', lambda descriptor, mode: Output(real_fdopen(descriptor, mode)))
    elif boundary == 'fsync':
        def sync(descriptor):
            real_fsync(descriptor)
            clock[0] = 601
        monkeypatch.setattr(setup.os, 'fsync', sync)
    else:
        def rename(source, target):
            real_rename(source, target)
            clock[0] = 601
        monkeypatch.setattr(setup.os, 'rename', rename)
    with pytest.raises(TimeoutError):
        setup._download(prepared.external)
    assert all(stream.closed for stream in outputs)
    target = prepared.external / 'VC_redist.x64.exe'
    assert target.exists() is (boundary == 'rename')
    if target.exists():
        assert target.read_bytes() == prepared.raw
    assert not list(prepared.external.glob('*.partial'))


@pytest.mark.parametrize('missing', [None, 'msvcp140.dll', 'msvcp140_1.dll'], ids=['present', 'missing-main', 'missing-extra'])
def test_check_only_reaches_both_actual_system_dll_requirements(prepared, monkeypatch, missing):
    system = prepared.external / 'System32'
    system.mkdir()
    for name in ('msvcp140.dll', 'msvcp140_1.dll'):
        if name != missing:
            (system / name).write_bytes(b'INERT VERSION-BOUND FIXTURE')
    monkeypatch.setattr(setup, '_installed_version', lambda: setup.VERSION)
    monkeypatch.setattr(setup, '_system_directory', lambda: system)
    checked, loaded, handles = [], [], {}

    def version(path):
        checked.append(path.name)
        assert path.read_bytes() == b'INERT VERSION-BOUND FIXTURE'
        return setup.VERSION

    def module_path(handle, buffer, capacity):
        buffer.value = handles[handle]
        return len(buffer.value)

    def library(name, **options):
        if name == 'kernel32':
            return SimpleNamespace(GetModuleFileNameW=module_path)
        path = Path(name)
        assert path.parent == system and options['winmode'] == 0x00000800
        loaded.append(path.name)
        handle = len(handles) + 1
        handles[handle] = str(path)
        return SimpleNamespace(_handle=handle)

    monkeypatch.setattr(setup, '_file_version', version)
    monkeypatch.setattr(setup.ctypes, 'WinDLL', library, raising=False)
    monkeypatch.setattr('builtins.input', lambda *_: pytest.fail('Check-only must never ask for consent.'))
    monkeypatch.setattr(setup, '_prepare', lambda *_: pytest.fail('Check-only must never prepare an installer.'))
    assert setup.main(['--check-only']) == (0 if missing is None else 1)
    assert checked == (['msvcp140.dll'] if missing == 'msvcp140.dll' else ['msvcp140.dll', 'msvcp140_1.dll'])
    assert loaded == ([] if missing == 'msvcp140.dll' else ['msvcp140.dll'] if missing else ['msvcp140.dll', 'msvcp140_1.dll'])
    assert not prepared.requests
    assert sorted(path.name for path in prepared.external.iterdir()) == ['System32']
    assert not (prepared.root / '.venv').exists()


@pytest.mark.parametrize('failure', ['within', 'request', 'header', 'late-header', 'socket-close'])
def test_actual_https_dispatch_preserves_pre_return_error_and_closes_every_owner(prepared, monkeypatch, failure):
    clock, connections, sockets = [0.0], [], []
    first = OSError('authentic finite request or header failure')
    response_close = OSError('later finite response close')
    socket_close = OSError('finite socket close')
    monkeypatch.setattr(setup.time, 'monotonic', lambda: clock[0])

    class Input(WireInput):
        def readinto(self, target):
            if failure == 'header':
                raise first
            count = super().readinto(target)
            if failure == 'late-header':
                clock[0] = 601
            return count

        def close(self):
            already_closed = self.closed
            super().close()
            if not already_closed and failure != 'within':
                raise response_close

    class Socket(WireSocket):
        def __init__(self):
            super().__init__(wire_bytes(prepared.raw, headers=[
                ('Content-Length', str(len(prepared.raw))), ('Connection', 'close')]),
                maximum_read=1)
            self.sent, self.socket_closes = [], 0

        def sendall(self, data):
            self.sent.append(bytes(data))
            if failure == 'request':
                raise first

        def makefile(self, mode, buffering=None):
            assert mode == 'rb' and buffering == 0
            stream = Input(self.wire, self)
            self.streams.append(stream)
            return stream

        def close(self):
            self.socket_closes += 1
            if failure != 'within':
                raise socket_close

    def connect(connection):
        connections.append(connection)
        socket = Socket()
        sockets.append(socket)
        connection.sock = socket

    # Only the physical network endpoint is finite. The actual request writer,
    # HTTPResponse.begin, HTTPConnection.getresponse and urllib.do_open run.
    monkeypatch.setattr(setup.http.client.HTTPSConnection, 'connect', connect)
    context = setup.ssl.SSLContext(setup.ssl.PROTOCOL_TLS_CLIENT)
    opener = setup.urllib.request.build_opener(setup.urllib.request.ProxyHandler({}),
                                               setup._Redirects(), setup._DownloadHTTPS(context=context))
    monkeypatch.setattr(setup, '_opener', lambda: opener)
    if failure == 'within':
        assert setup._download(prepared.external).read_bytes() == prepared.raw
    else:
        with pytest.raises((OSError, TimeoutError)) as caught:
            setup._download(prepared.external)
        if failure == 'request':
            assert isinstance(caught.value, setup.urllib.error.URLError)
            assert caught.value.reason is first
        elif failure == 'header':
            assert caught.value is first
        elif failure == 'late-header':
            assert isinstance(caught.value, TimeoutError)
            assert caught.value not in (first, response_close, socket_close)
        else:
            assert caught.value is socket_close
        assert not (prepared.external / 'VC_redist.x64.exe').exists()
    assert len(connections) == len(sockets) == 1
    socket = sockets[0]
    assert socket.sent and socket.sent[0].startswith(b'GET ')
    assert connections[0].sock is None and socket.socket_closes == 1
    assert socket.closes == (0 if failure == 'request' else 1)
    assert all(stream.closed for stream in socket.streams)
    assert not list(prepared.external.glob('*.partial'))
