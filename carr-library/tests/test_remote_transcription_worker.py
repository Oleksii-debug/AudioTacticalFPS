"""Actual owned children around the current remote Gateway worker.

Only the provider's credential and transport boundary is synthetic. The real
Gateway, SQLite ledger, retained job, subprocess family and cleanup all run.
No provider endpoint or paid request is contacted by these cases.
"""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

import pytest

from carr_library import transcription_remote as remote
from carr_library.audio import capture_process
from carr_library.audio.capture_types import AudioCancelled, AudioError
from carr_library.providers import BudgetLedger
from tests.remote_transcription_fixture import environment, AUDIO, RESPONSE, TOKEN


ENTRY = 'from carr_library.transcription_remote_worker import cli; raise SystemExit(cli())'


def child_code(marker, scenario):
    return '''
import json, os, sys, time
from pathlib import Path
from carr_library import transcription_remote_worker as worker
from carr_library.providers import ProviderGateway
TOKEN = %r
RESPONSE = %r
MARKER = Path(%r)
SCENARIO = %r
class Vault:
    def get(self, reference, binding):
        assert reference and binding
        return TOKEN
class Transport:
    def post(self, profile, route, payload, headers, **options):
        assert profile.provider == 'elevenlabs' and profile.capabilities == ('transcription',)
        assert route == '/speech-to-text?enable_logging=true'
        assert headers['xi-api-key'] == TOKEN
        assert b'Content-Disposition: form-data; name="file"' in payload
        MARKER.write_text(json.dumps(dict(pid=os.getpid(), isolated=sys.flags.isolated,
            no_user_site=sys.flags.no_user_site, executable=sys.executable,
            route=route, upload_bytes=len(payload), credential_matches=True,
            ambient_override_present=any(name in os.environ for name in (
                'PYTHONHOME', 'PYTHONPATH', '__PYVENV_LAUNCHER__', 'HTTPS_PROXY', 'SSLKEYLOGFILE')))),
            encoding='utf-8')
        if SCENARIO == 'transport-failure':
            raise OSError('Synthetic transport refused after possible submission.')
        if SCENARIO == 'invalid-response':
            return b'{"text":"missing typed fields"}'
        if SCENARIO == 'wait':
            deadline = time.monotonic() + 150
            while time.monotonic() < deadline:
                time.sleep(.01)
            raise AssertionError('The actual parent should have stopped this test child.')
        return RESPONSE
def factory(ledger):
    return ProviderGateway(ledger, vault=Vault(), transport=Transport())
original_execute = worker.execute
def execute(message, *, request_path):
    return original_execute(message, request_path=request_path, gateway_factory=factory)
worker.execute = execute
if SCENARIO in ('request-bytes', 'definition', 'request-alias'):
    request = Path(sys.argv[1])
    alias = None
    if SCENARIO == 'request-bytes':
        request.write_bytes(request.read_bytes() + b' ')
    elif SCENARIO == 'definition':
        observation = {'phase': 'read-request', 'outcome': 'started'}
        diagnostic = MARKER.with_name('definition-mutation.json')
        try:
            value = json.loads(request.read_bytes())
            definition = Path(value['library_root']) / 'transcription-jobs' / value['job_id'] / 'job.json'
            observation['phase'] = 'read-definition'
            value = json.loads(definition.read_bytes())
            value['title'] = 'Changed inside the actual child before provider admission'
            temporary = definition.with_name('changed-definition.tmp')
            observation['phase'] = 'write-replacement'
            temporary.write_bytes(worker.remote.canonical(value))
            observation['phase'] = 'replace-definition'
            os.replace(temporary, definition)
        except BaseException as error:
            # Metadata only: never retain request, audio, credential or provider data.
            observation.update(outcome='raised', exception_type=type(error).__name__,
                errno=getattr(error, 'errno', None), winerror=getattr(error, 'winerror', None))
            try:
                diagnostic.write_text(json.dumps(observation, ensure_ascii=True), encoding='utf-8')
            except OSError as diagnostic_error:
                error.add_note('Fixture diagnostic write failed: ' + type(diagnostic_error).__name__)
            raise
        else:
            observation['outcome'] = 'returned'
            diagnostic.write_text(json.dumps(observation, ensure_ascii=True), encoding='utf-8')
    else:
        alias = MARKER.with_name('private-request-alias.json')
        os.link(request, alias)
        MARKER.with_name('alias-observation.json').write_text(
            json.dumps(dict(links=request.stat().st_nlink, original=request.read_bytes().hex())),
            encoding='utf-8')
    try:
        result = worker.cli()
    finally:
        if alias is not None:
            alias.unlink()
    raise SystemExit(result)
if SCENARIO == 'publication-failure':
    def refuse(source, destination, **options):
        assert source.name == 'call-data' and destination.name == 'remote-call'
        raise OSError('Synthetic failure at actual retained-response publication boundary.')
    worker.publish_noreplace = refuse
raise SystemExit(worker.cli())
''' % (TOKEN, RESPONSE, str(marker), scenario)


def instrument(monkeypatch, prepared, marker, scenario='complete', *, short_timeout=False):
    processes, calls = [], []
    if os.name == 'nt':
        from carr_library.audio.windows_job import JobProcess
        constructor = JobProcess
    else:
        constructor = subprocess.Popen
    original_init = constructor.__init__
    def initialized(process, *args, **kwargs):
        result = original_init(process, *args, **kwargs)
        processes.append(process)
        return result
    monkeypatch.setattr(constructor, '__init__', initialized)
    original_run = capture_process.run_process
    def run(command, **options):
        assert command[:5] == [sys.executable, '-I', '-B', '-X', 'utf8']
        assert command[5] == '-c' and command[6].count(ENTRY) == 1
        assert options['owned_tree'] is True
        assert options['budget'].timeout == 120 and options['budget'].max_log_bytes == 65536
        assert prepared.service._broker.snapshot()['leases']
        request = Path(command[7])
        assert request.name == 'request.json'
        assert request.parent.name.startswith('.remote-call-')
        assert sha256(request.read_bytes()).hexdigest() == command[8]
        assert all(name not in options['env'] for name in (
            'PYTHONHOME', 'PYTHONPATH', '__PYVENV_LAUNCHER__', 'HTTPS_PROXY', 'SSLKEYLOGFILE'))
        changed = list(command)
        code = child_code(marker, scenario)
        if short_timeout:
            # A negative ownership control blocks before importing a provider.
            # It never changes the production operation's 120-second setting.
            code = ("from pathlib import Path; import time; Path(" + repr(str(marker))
                    + ").write_bytes(b'actual child entered'); time.sleep(150)")
            options['budget'] = replace(options['budget'], timeout=1)
        changed[6] = changed[6].replace(ENTRY, code)
        calls.append((tuple(command), request))
        return original_run(changed, **options)
    monkeypatch.setattr(capture_process, 'run_process', run)
    return processes, calls


def assert_settled(prepared, processes, *, complete):
    assert len(processes) == 1
    process = processes[0]
    assert process.poll() is not None
    assert process.stdout.closed and process.stderr.closed
    if process.stdin is not None:
        assert process.stdin.closed
    if os.name == 'nt':
        assert process._job is None
        assert process._process.hProcess is None and process._process.hThread is None
    assert not prepared.service._broker.snapshot()['leases']
    assert not list(prepared.service.root.rglob('request.json'))
    if complete:
        assert process.returncode == 0 and not list(prepared.service.root.rglob('.remote-call-*'))


def test_real_owned_gateway_child_publishes_one_exact_response_usage_and_text(tmp_path, monkeypatch):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    review = prepared.service.review_remote(identity, estimated_micros=12500)
    marker = tmp_path / 'wire-observation.json'
    processes, calls = instrument(monkeypatch, prepared, marker)
    for name in ('PYTHONHOME', 'PYTHONPATH', '__PYVENV_LAUNCHER__', 'HTTPS_PROXY', 'SSLKEYLOGFILE'):
        monkeypatch.setenv(name, 'unreviewed ambient override')
    summary = prepared.service.run_remote(identity, review, approved=True)
    observed = json.loads(marker.read_bytes())
    assert observed['isolated'] == observed['no_user_site'] == 1
    assert observed['credential_matches'] and not observed['ambient_override_present']
    assert observed['upload_bytes'] > len(AUDIO)
    assert len(calls) == 1
    assert_settled(prepared, processes, complete=True)
    job = prepared.service._job(identity)
    assert (job / 'remote-call/response.json').read_bytes() == RESPONSE
    rows = BudgetLedger(prepared.root / 'api-operations.sqlite').report(identity)
    assert len(rows) == 1 and rows[0]['state'] == 'complete'
    assert rows[0]['output_sha256'] == sha256(RESPONSE).hexdigest()
    assert summary['output_count'] == 4 and summary['provider_current_verified'] is False
    assert prepared.service.completed(identity) == summary
    assert prepared.source.read_bytes() == AUDIO
    assert all(TOKEN.encode('ascii') not in path.read_bytes()
               for path in job.rglob('*') if path.is_file())


@pytest.mark.parametrize('change', ('not-approved', 'wrong-job', 'expired'))
def test_only_a_current_explicit_review_can_launch_the_owned_child(tmp_path, monkeypatch, change):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    review = prepared.service.review_remote(identity, estimated_micros=12500)
    if change == 'wrong-job':
        review = replace(review, job_id='f' * 32)
    elif change == 'expired':
        review = replace(review, expires_at=remote.time() - 1)
    runner = Mock(side_effect=AssertionError('An unapproved review cannot launch.'))
    monkeypatch.setattr(capture_process, 'run_process', runner)
    with pytest.raises(ValueError):
        prepared.service.run_remote(identity, review, approved=change != 'not-approved')
    assert not runner.called and not (prepared.service._job(identity) / 'remote-attempt.json').exists()
    assert not (prepared.root / 'api-operations.sqlite').exists()


@pytest.mark.parametrize('kind', (InterruptedError, TimeoutError))
def test_original_prelaunch_control_objects_are_preserved_without_a_recorded_attempt(tmp_path, kind):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    review = prepared.service.review_remote(identity, estimated_micros=12500)
    failure = kind('Original caller control')
    def cancelled():
        raise failure
    with pytest.raises(kind) as caught:
        prepared.service.run_remote(identity, review, approved=True, cancelled=cancelled)
    assert caught.value is failure
    assert not (prepared.service._job(identity) / 'remote-attempt.json').exists()
    assert not (prepared.root / 'api-operations.sqlite').exists()


@pytest.mark.parametrize('scenario', ('transport-failure', 'invalid-response'))
def test_real_child_uncertain_request_is_retained_and_never_automatically_resent(tmp_path, monkeypatch, scenario):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    review = prepared.service.review_remote(identity, estimated_micros=12500)
    marker = tmp_path / 'submitted.json'
    processes, calls = instrument(monkeypatch, prepared, marker, scenario)
    with pytest.raises(AudioError):
        prepared.service.run_remote(identity, review, approved=True)
    assert marker.is_file()
    assert_settled(prepared, processes, complete=False)
    job = prepared.service._job(identity)
    attempt = (job / 'remote-attempt.json').read_bytes()
    rows = BudgetLedger(prepared.root / 'api-operations.sqlite').report(identity)
    assert len(rows) == 1 and rows[0]['state'] == 'uncertain'
    assert not (job / 'remote-completion.json').exists()
    with pytest.raises(ValueError, match='attempt'):
        prepared.service.run_remote(identity, review, approved=True)
    with pytest.raises(ValueError, match='attempt'):
        prepared.service.review_remote(identity, estimated_micros=12500)
    assert len(calls) == 1 and (job / 'remote-attempt.json').read_bytes() == attempt


@pytest.mark.parametrize('stop', ('callback', 'existing-stop-control'))
def test_actual_remote_child_is_reaped_before_stop_releases_job_and_admission(tmp_path, monkeypatch, stop):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    review = prepared.service.review_remote(identity, estimated_micros=12500)
    marker = tmp_path / 'entered-transport.json'
    processes, calls = instrument(monkeypatch, prepared, marker, 'wait')
    requested = []
    def cancelled():
        if not marker.exists():
            return False
        if stop == 'existing-stop-control':
            if not requested:
                prepared.service.control(identity, 'stop')
                requested.append(True)
            return False
        return True
    with pytest.raises((InterruptedError, AudioCancelled)):
        prepared.service.run_remote(identity, review, approved=True, cancelled=cancelled)
    assert marker.is_file() and len(calls) == 1
    assert_settled(prepared, processes, complete=False)
    job = prepared.service._job(identity)
    assert (job / 'remote-attempt.json').is_file() and not (job / 'remote-completion.json').exists()
    assert not list(job.glob('.remote-call-*'))
    assert prepared.source.read_bytes() == AUDIO


def test_finite_parent_timeout_retains_actual_child_ownership_until_quiescent(tmp_path, monkeypatch):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    review = prepared.service.review_remote(identity, estimated_micros=12500)
    marker = tmp_path / 'child-entered'
    processes, calls = instrument(monkeypatch, prepared, marker, short_timeout=True)
    with pytest.raises(AudioError, match='time allowance'):
        prepared.service.run_remote(identity, review, approved=True)
    # The finite parent limit may expire during interpreter startup. The
    # actual native process must still be settled before the lease is released.
    assert len(calls) == 1
    assert_settled(prepared, processes, complete=False)
    assert not (prepared.root / 'api-operations.sqlite').exists()


def test_changed_profile_after_actual_submission_stops_publication_and_releases_owned_child(tmp_path, monkeypatch):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    review = prepared.service.review_remote(identity, estimated_micros=12500)
    marker = tmp_path / 'submitted.json'
    processes, calls = instrument(monkeypatch, prepared, marker, 'wait')
    changed = []
    def cancelled():
        if marker.exists() and not changed:
            path = prepared.root / 'api-connections.json'
            value = json.loads(path.read_bytes())
            value['profiles'][0]['name'] = 'Changed exact profile during the call'
            path.write_bytes(remote.canonical(value))
            changed.append(True)
        return False
    with pytest.raises(ValueError, match='provider changed'):
        prepared.service.run_remote(identity, review, approved=True, cancelled=cancelled)
    assert changed and len(calls) == 1
    assert_settled(prepared, processes, complete=False)
    assert not (prepared.service._job(identity) / 'remote-completion.json').exists()


def test_failed_response_publication_retains_paid_data_but_erases_ephemeral_approval_after_real_cleanup(tmp_path, monkeypatch):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    review = prepared.service.review_remote(identity, estimated_micros=12500)
    marker = tmp_path / 'submitted.json'
    processes, calls = instrument(monkeypatch, prepared, marker, 'publication-failure')
    with pytest.raises(AudioError):
        prepared.service.run_remote(identity, review, approved=True)
    assert_settled(prepared, processes, complete=False)
    job = prepared.service._job(identity)
    retained = list(job.glob('.remote-call-*/call-data'))
    assert len(retained) == 1
    assert (retained[0] / 'response.json').read_bytes() == RESPONSE
    usage = json.loads((retained[0] / 'usage.json').read_bytes())
    assert usage['operation']['state'] == 'complete'
    assert not (job / 'remote-call').exists() and not (job / 'remote-completion.json').exists()
    assert len(calls) == 1
    with pytest.raises(ValueError, match='attempt'):
        prepared.service.run_remote(identity, review, approved=True)
    assert (retained[0] / 'response.json').read_bytes() == RESPONSE
    attempt = (job / 'remote-attempt.json').read_bytes()
    recovered = prepared.service.recover_remote(identity)
    assert recovered['output_count'] == 4 and recovered['quality'] == 'NOT_QUALIFIED'
    assert (job / 'remote-call/response.json').read_bytes() == RESPONSE
    assert (job / 'remote-attempt.json').read_bytes() == attempt
    assert not retained[0].exists() and not list(job.glob('.remote-call-*'))
    assert len(calls) == 1 and prepared.service.completed(identity) == recovered


@pytest.mark.parametrize('change', ('request-bytes', 'definition', 'request-alias'))
def test_actual_child_refuses_changed_private_request_before_provider_or_ledger(tmp_path, monkeypatch, change):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    review = prepared.service.review_remote(identity, estimated_micros=12500)
    marker = tmp_path / 'must-not-submit'
    processes, calls = instrument(monkeypatch, prepared, marker, change)
    with pytest.raises((AudioError, ValueError)) as caught:
        prepared.service.run_remote(identity, review, approved=True)
    assert not marker.exists() and len(calls) == 1
    assert_settled(prepared, processes, complete=False)
    assert not (prepared.root / 'api-operations.sqlite').exists()
    if change == 'request-alias':
        observed = json.loads((tmp_path / 'alias-observation.json').read_bytes())
        assert observed['links'] == 2 and observed['original']
        assert not (tmp_path / 'private-request-alias.json').exists()
    elif change == 'definition':
        definition = json.loads((prepared.service._job(identity) / 'job.json').read_bytes())
        diagnostic = marker.with_name('definition-mutation.json')
        observation = {'outcome': 'not-recorded'}
        if diagnostic.is_file():
            raw = diagnostic.read_bytes()
            assert len(raw) <= 2048
            observation = json.loads(raw)
        assert definition['title'] == 'Changed inside the actual child before provider admission', {
            'caught_type': type(caught.value).__name__,
            'caught_message': str(caught.value).replace(TOKEN, '[credential omitted]')[:512],
            'child_mutation': observation,
        }
