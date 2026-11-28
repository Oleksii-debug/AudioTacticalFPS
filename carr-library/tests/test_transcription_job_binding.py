"""Real protocol/job/owner boundaries; no ASR model or speech-quality claim."""
import hashlib
import json
import os
from pathlib import Path
import time

import pytest

from carr_library import transcription_service as service
from carr_library.audio import capture_process, jobs
from carr_library.audio.models import canonical
from carr_library.transcription_exports import export_results
from tests.test_transcription_service import prepared_environment, real_protocol_child


def definition_sha(app, identity):
    return hashlib.sha256(canonical(app.definition(identity)).encode('utf-8')).hexdigest()


def replace_peer(manifest, appended):
    worker = manifest.parent / 'worker.py'
    worker.write_text(worker.read_text(encoding='utf-8') + appended, encoding='utf-8')
    value = json.loads(manifest.read_text(encoding='utf-8'))
    value['files']['worker.py'] = hashlib.sha256(worker.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(value), encoding='utf-8')


@pytest.mark.parametrize('identity', ['', 'A' * 32, 'a' * 31, '../outside', True, b'a' * 32])
def test_preallocated_job_identity_is_validated_before_runtime_review(
        prepared_environment, monkeypatch, identity):
    app, manifest, source, settings = prepared_environment()
    monkeypatch.setattr(service, 'review_runtime',
                        lambda *args, **kwargs: pytest.fail('Invalid ID reached runtime admission'))
    with pytest.raises(ValueError, match='32 lowercase'):
        app.prepare([source], manifest, settings, job_id=identity)
    assert app.jobs() == () and source.is_file()


def test_preallocated_prepare_retains_exact_identity_and_existing_random_default(prepared_environment):
    app, manifest, source, settings = prepared_environment()
    fixed = 'b' * 32
    assert app.prepare([source], manifest, settings, job_id=fixed) == fixed
    random_id = app.prepare([source], manifest, settings)
    assert random_id != fixed and len(random_id) == 32
    assert app.definition(fixed)['id'] == fixed
    assert app.definition(random_id)['inputs'] == app.definition(fixed)['inputs']
    assert len(app.jobs()) == 2


@pytest.mark.parametrize('kind', ['directory', 'file'])
def test_preallocated_prepare_never_adopts_or_overwrites_existing_job(
        prepared_environment, kind):
    app, manifest, source, settings = prepared_environment()
    fixed = 'c' * 32
    # Construct the foreign entry inside the deliberately lazy job namespace.
    assert not app.root.exists()
    app.root.mkdir()
    existing = app.root / fixed
    if kind == 'directory':
        existing.mkdir()
        target = existing / 'foreign'
    else:
        target = existing
    target.write_bytes(b'Unrelated existing retained data')
    with pytest.raises(FileExistsError, match='already exists'):
        app.prepare([source], manifest, settings, job_id=fixed)
    assert target.read_bytes() == b'Unrelated existing retained data'
    assert not list(app.root.glob('.prepare-*'))


@pytest.mark.parametrize('expected', ['', 'g' * 64, 'a' * 63, True])
def test_definition_pin_rejects_invalid_hash_before_reading_job(
        prepared_environment, monkeypatch, expected):
    app, manifest, _, _ = prepared_environment()
    monkeypatch.setattr(app, '_job', lambda *args: pytest.fail('Invalid hash opened a job'))
    with pytest.raises(ValueError):
        app.run('d' * 32, manifest, expected_definition_sha256=expected)


def test_changed_definition_pin_refuses_before_execution_archival_or_launch(
        prepared_environment, monkeypatch):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    before = (app._job(identity) / 'job.json').read_bytes()
    monkeypatch.setattr(app, '_archive_execution',
                        lambda *args: pytest.fail('Wrong definition archived prior execution'))
    monkeypatch.setattr(service, '_start_process',
                        lambda *args, **kwargs: pytest.fail('Wrong definition launched'))
    with pytest.raises(ValueError, match='differs from its reviewed'):
        app.run(identity, manifest, expected_definition_sha256='0' * 64)
    assert (app._job(identity) / 'job.json').read_bytes() == before
    assert not (app._job(identity) / 'execution.json').exists()


def test_exact_definition_pin_uses_current_bootstrap_and_accepts_real_protocol(
        prepared_environment, real_protocol_child, monkeypatch):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings, job_id='e' * 32)
    checksum = definition_sha(app, identity)
    launch, commands = service._start_process, []
    def observed(command, **options):
        commands.append(command)
        assert command[1:4] == ['-B', '-I', '-c']
        assert command[4] == service._SUPPLIED_WORKER_BOOTSTRAP
        assert options['shell'] is False
        return launch(command, **options)
    monkeypatch.setattr(service, '_start_process', observed)
    result = app.run(identity, manifest, expected_definition_sha256=checksum, timeout=10)
    assert result['input_count'] == result['output_count'] == 1 and len(commands) == 1
    assert definition_sha(app, identity) == checksum
    assert app.completed(identity)['outputs'] == result['outputs']


def test_owned_family_is_settled_before_completion_and_regular_log_close(
        prepared_environment, real_protocol_child, monkeypatch):
    app, manifest, source, settings = prepared_environment()
    replace_peer(manifest, r'''
import subprocess
heartbeat = job / 'descendant-heartbeat'
child = "import pathlib,sys,time; p=pathlib.Path(sys.argv[1]); f=p.open('xb');\nwhile True:\n f.write(b'.'); f.flush(); time.sleep(.01)\n"
subprocess.Popen([sys.executable, '-I', '-B', '-c', child, str(heartbeat)],
                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                 stderr=subprocess.DEVNULL, close_fds=True)
deadline = time.monotonic() + 5
while not heartbeat.exists() or heartbeat.stat().st_size == 0:
    if time.monotonic() >= deadline:
        raise RuntimeError('Synthetic descendant did not reach its real output barrier.')
    time.sleep(.01)
''')
    identity = app.prepare([source], manifest, settings)
    job = app._job(identity)
    launch, stop, verify = service._start_process, capture_process.stop_owned_process, service.verify_completion
    streams, phases = [], []
    def observed_launch(command, **options):
        streams.append(options['stdout'])
        assert options['stderr'] is streams[-1]
        return launch(command, **options)
    def observed_stop(process):
        assert len(streams) == 1 and not streams[0].closed
        assert (job / 'descendant-heartbeat').stat().st_size > 0
        result = stop(process)
        assert not streams[0].closed and process.poll() is not None
        if os.name == 'nt':
            assert process._carr_job.handle is None
        else:
            from carr_library.ingest.worker import _posix_group_quiescent
            assert _posix_group_quiescent(process.pid)
        phases.append('settled')
        return result
    def verified(*args, **kwargs):
        assert phases == ['settled'] and not streams[0].closed
        before = (job / 'descendant-heartbeat').read_bytes()
        time.sleep(.05)
        assert (job / 'descendant-heartbeat').read_bytes() == before
        phases.append('verified')
        return verify(*args, **kwargs)
    monkeypatch.setattr(service, '_start_process', observed_launch)
    monkeypatch.setattr(capture_process, 'stop_owned_process', observed_stop)
    monkeypatch.setattr(service, 'verify_completion', verified)
    result = app.run(identity, manifest, timeout=10)
    assert result['output_count'] == 1 and phases == ['settled', 'verified']
    assert streams[0].closed and jobs.read_json(job / 'execution.json')['state'] == 'complete'


@pytest.mark.parametrize('reason', ['cancelled', 'deadline'])
def test_cancelled_or_timed_out_worker_keeps_log_until_owned_shutdown(
        prepared_environment, real_protocol_child, monkeypatch, reason):
    app, manifest, source, settings = prepared_environment('wait')
    identity = app.prepare([source], manifest, settings)
    job = app._job(identity)
    launch, stop = service._start_process, capture_process.stop_owned_process
    streams, processes, settled = [], [], []
    def observed_launch(command, **options):
        streams.append(options['stdout'])
        process = launch(command, **options)
        processes.append(process)
        return process
    def observed_stop(process):
        assert not streams[0].closed and (job / 'stop.flag').read_bytes() == b''
        result = stop(process)
        settled.append(True)
        assert not streams[0].closed
        return result
    monkeypatch.setattr(service, '_start_process', observed_launch)
    monkeypatch.setattr(capture_process, 'stop_owned_process', observed_stop)
    with pytest.raises(InterruptedError if reason == 'cancelled' else TimeoutError):
        app.run(identity, manifest, timeout=1,
                cancelled=lambda: bool(processes) and reason == 'cancelled')
    assert settled == [True] and streams[0].closed
    assert jobs.read_json(job / 'execution.json')['state'] == (
        'cancelled' if reason == 'cancelled' else 'failed')
    assert not (job / 'logs' / 'completion-v1.json').exists()


@pytest.mark.parametrize('exit_code', [0, 7])
def test_final_diagnostic_bound_catches_real_child_bytes_written_after_last_poll_check(
        prepared_environment, real_protocol_child, monkeypatch, exit_code):
    app, manifest, source, settings = prepared_environment()
    replace_peer(manifest, r'''
(job / 'log-ready').write_bytes(b'')
deadline = time.monotonic() + 5
while not (job / 'log-release').exists():
    if time.monotonic() >= deadline:
        raise RuntimeError('Synthetic diagnostic release was not supplied.')
    time.sleep(.01)
os.write(2, b'x' * 2048)
raise SystemExit(EXIT_CODE)
'''.replace('EXIT_CODE', str(exit_code)))
    identity = app.prepare([source], manifest, settings)
    job = app._job(identity)
    launch = service._start_process
    def finished_between_check_and_poll(command, **options):
        process = launch(command, **options)
        deadline = time.monotonic() + 5
        while not (job / 'log-ready').exists():
            assert time.monotonic() < deadline
            time.sleep(.01)
        poll, released = process.poll, [False]
        def observed_poll():
            if not released[0]:
                released[0] = True
                (job / 'log-release').write_bytes(b'')
                process.wait(timeout=5)
            return poll()
        process.poll = observed_poll
        return process
    monkeypatch.setattr(service, '_start_process', finished_between_check_and_poll)
    monkeypatch.setattr(service, 'MAX_LOG_BYTES', 1024)
    with pytest.raises(RuntimeError, match='diagnostic byte budget'):
        app.run(identity, manifest, timeout=10)
    assert jobs.read_json(job / 'execution.json')['state'] == 'failed'


def test_export_rechecks_copied_bytes_against_accepted_receipt_before_publication(
        prepared_environment, real_protocol_child, monkeypatch, tmp_path):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    summary = app.run(identity, manifest, timeout=10)
    original = jobs.publish_new
    rows = {str(Path(summary['results_root']) / row['path']): row for row in summary['outputs']}
    calls = []
    def changed_after_review(source, target, **options):
        row = rows[str(source)]
        assert options['expected_sha256'] == row['sha256']
        source.write_bytes(b'Changed between receipt verification and source capture')
        calls.append(target)
        return original(source, target, **options)
    monkeypatch.setattr(jobs, 'publish_new', changed_after_review)
    destination = tmp_path / 'not-published'
    with pytest.raises((ValueError, RuntimeError)):
        export_results(app, identity, destination)
    assert len(calls) == 1 and not destination.exists()
    assert not list(tmp_path.glob('.transcription-export-*'))
