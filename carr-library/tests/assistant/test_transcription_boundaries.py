"""Canonical ASR boundary assertions on the current profile and intent owners.

The real child is the retained synthetic protocol fixture. No recognition,
private model or external request is exercised. Current committed-publication
semantics and explicit profile authority remain unchanged.
"""
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
import io
import json
from pathlib import Path
import sys
from threading import Event

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant import AssistantService
from carr_library.assistant import cli
from carr_library.assistant import transcription_tools as tools
from carr_library.assistant.validation import validate_job
from carr_library.audio import jobs
from carr_library import transcription_service as domain
from tests.assistant.transcription_fixture import make_environment, protocol_interpreter


@pytest.fixture
def environment(tmp_path):
    with protocol_interpreter():
        yield make_environment(tmp_path / 'boundary')


def forbidden(*args, **kwargs):
    pytest.fail('This retained boundary must not prepare or execute another ASR job.')


def observe_runs(monkeypatch):
    actual, observed = domain.TranscriptionService.run, []
    def run(owner, identity, runtime, **options):
        observed.append(identity)
        return actual(owner, identity, runtime, **options)
    monkeypatch.setattr(domain.TranscriptionService, 'run', run)
    return observed


def stop_on_source_read(monkeypatch, source, stopped, reached):
    actual = jobs.verified_reader
    @contextmanager
    def reader(path, **options):
        with actual(path, **options) as stream:
            if Path(path) != source:
                yield stream
                return
            class Observed:
                def read(self, size=-1):
                    data = stream.read(size)
                    if not reached:
                        reached.append('source')
                        stopped.set()
                    return data
                def __getattr__(self, name):
                    return getattr(stream, name)
            yield Observed()
    monkeypatch.setattr(jobs, 'verified_reader', reader)


@pytest.mark.parametrize('phase', ['source', 'runtime'])
def test_validation_signal_reaches_actual_held_source_and_runtime_review(environment, monkeypatch, phase):
    e = environment
    stopped, reached = Event(), []
    plan = e.plan()
    service = AssistantService(e.app, transcription=e.adapter, validation_cancelled=stopped.is_set)
    if phase == 'source':
        stop_on_source_read(monkeypatch, e.source, stopped, reached)
    else:
        actual = domain.review_runtime
        def reviewing(*args, **options):
            assert callable(options['cancelled'])
            reached.append('runtime')
            stopped.set()
            return actual(*args, **options)
        monkeypatch.setattr(domain, 'review_runtime', reviewing)
    monkeypatch.setattr(domain.TranscriptionService, 'prepare', forbidden)
    with pytest.raises(InterruptedError):
        service.preview(plan.to_json(), plan.scope)
    assert reached == [phase] and service.jobs() == ()
    assert not (e.app.root / 'transcription-jobs').exists()
    assert not tuple(e.outputs.iterdir())


def test_initial_intent_second_review_keeps_the_same_validation_signal(environment, monkeypatch):
    e = environment
    stopped, calls = Event(), []
    service = AssistantService(e.app, transcription=e.adapter, validation_cancelled=stopped.is_set)
    plan = e.plan()
    actual = tools.review_step
    def reviewing(*args, **options):
        assert callable(options['cancelled'])
        calls.append(options['cancelled'])
        if len(calls) == 2:
            stopped.set()
        return actual(*args, **options)
    monkeypatch.setattr(tools, 'review_step', reviewing)
    monkeypatch.setattr(domain.TranscriptionService, 'prepare', forbidden)
    with pytest.raises(InterruptedError):
        service.submit(plan)
    assert len(calls) == 2 and calls[0] is calls[1]
    assert service.jobs() == () and not (e.app.root / 'transcription-jobs').exists()
    assert not tuple(e.outputs.iterdir())


def test_invalid_validation_callback_does_not_create_assistant_state(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    with pytest.raises(TypeError, match='callable cancellation'):
        AssistantService(app, validation_cancelled=False)
    assert not (app.root / 'state' / 'assistant').exists()


@pytest.mark.parametrize('phase', ['source', 'copy'])
def test_mid_input_cancel_pauses_without_a_job_and_reuses_only_its_reserved_identity(
        environment, monkeypatch, phase):
    e = environment
    identity = e.submit()
    reserved = e.service.store.load(identity)['steps'][0]['intent']['transcription']['reserved_job_id']
    original = e.source.read_bytes()
    stopped, reached = Event(), []
    runs = observe_runs(monkeypatch)
    if phase == 'source':
        stop_on_source_read(monkeypatch, e.source, stopped, reached)
    else:
        actual = domain.publish_new
        def copying(source, destination, **options):
            if Path(source) == e.source and not reached:
                reached.append('copy')
                stopped.set()
            return actual(source, destination, **options)
        monkeypatch.setattr(domain, 'publish_new', copying)
    result = e.service.run(identity, cancelled=stopped.is_set)
    assert reached == [phase] and result.status == 'paused' and result.completed == 0
    assert runs == [] and not (e.app.root / 'transcription-jobs' / reserved).exists()
    assert not list((e.app.root / 'transcription-jobs').glob('.prepare-*'))
    assert e.source.read_bytes() == original and not tuple(e.outputs.iterdir())
    stopped.clear()
    resumed = e.service.resume(identity)
    assert resumed.status == 'complete', resumed.message
    assert runs == [reserved]
    assert e.service.store.load(identity)['steps'][0]['intent']['transcription']['prepared']['job_id'] == reserved


def test_direct_prepare_copy_cancellation_uses_the_public_asr_exception(environment, monkeypatch):
    e = environment
    owner = domain.TranscriptionService(e.app.root)
    stopped, reached = Event(), []
    actual = domain.publish_new
    def copying(source, destination, **options):
        reached.append(Path(source))
        stopped.set()
        return actual(source, destination, **options)
    monkeypatch.setattr(domain, 'publish_new', copying)
    before = e.source.read_bytes()
    with pytest.raises(InterruptedError, match='Transcription stopped'):
        owner.prepare([e.source], e.manifest, e.settings, cancelled=stopped.is_set, job_id='a' * 32)
    assert reached == [e.source] and owner.jobs() == ()
    assert not list(owner.root.glob('.prepare-*'))
    assert e.source.read_bytes() == before


def unicode_arguments(e):
    name = 'Розшифрування Україна Ω'
    plan = e.plan(name=name)
    value = plan.to_dict()
    value.pop('scope')
    instruction = e.root / 'unicode-instructions.json'
    instruction.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    arguments = ['--data-dir', str(e.app.root), '--instructions', str(instruction),
        '--input-root', str(e.source.parent), '--output-root', str(e.outputs),
        '--transcription-profile', e.profile.id, '--run']
    for field in ('max_bytes', 'max_files', 'max_steps', 'max_seconds'):
        arguments.extend(['--' + field.replace('_', '-'), str(getattr(plan.scope, field))])
    return arguments, e.outputs / name


def test_actual_cli_commit_and_completed_reopen_emit_lossless_ascii_json(environment, monkeypatch):
    e = environment
    arguments, destination = unicode_arguments(e)
    runs = observe_runs(monkeypatch)
    output, diagnostics = io.BytesIO(), io.BytesIO()
    stdout = io.TextIOWrapper(output, encoding='cp1252', errors='strict', write_through=True, newline='\n')
    stderr = io.TextIOWrapper(diagnostics, encoding='cp1252', errors='strict', write_through=True, newline='\n')
    with monkeypatch.context() as patch:
        patch.setattr(sys, 'stdout', stdout)
        patch.setattr(sys, 'stderr', stderr)
        assert cli.main(arguments) == 0
        stdout.flush()
        first = output.getvalue()
        result = json.loads(first.decode('ascii'))
        assert result['status'] == 'complete'
        assert result['results'][0]['directory'] == str(destination)
        assert e.service.get(result['id']).status == 'complete' and len(runs) == 1
        output.seek(0)
        output.truncate()
        patch.setattr(domain.TranscriptionService, 'run', forbidden)
        assert cli.main(['--data-dir', str(e.app.root), '--resume', result['id'], '--run']) == 0
        stdout.flush()
        reopened = json.loads(output.getvalue().decode('ascii'))
        assert reopened['results'] == result['results'] and len(runs) == 1
    assert b'\\u0420' in first and len(tuple(destination.iterdir())) == 5


@pytest.mark.parametrize('failure', ['write', 'flush'])
def test_cli_progress_failure_cannot_relabel_an_actual_committed_transcription(
        environment, monkeypatch, failure):
    e = environment
    arguments, destination = unicode_arguments(e)
    runs = observe_runs(monkeypatch)
    class Observer:
        armed = False
        faults = 0
        def write(self, value):
            if self.armed and failure == 'write':
                self.faults += 1
                raise OSError('Synthetic disconnected progress stream.')
            return len(value)
        def flush(self):
            if self.armed and failure == 'flush':
                self.faults += 1
                raise OSError('Synthetic disconnected progress flush.')
    observer = Observer()
    actual_run = AssistantService.run
    def after_actual_commit(owner, identity, **options):
        report = actual_run(owner, identity, **options)
        assert report.status == 'complete' and owner.store.load(identity)['status'] == 'complete'
        observer.armed = True
        options['progress'](1, 1, 'Збережено: ' + str(destination))
        return report
    monkeypatch.setattr(AssistantService, 'run', after_actual_commit)
    output = io.BytesIO()
    stdout = io.TextIOWrapper(output, encoding='cp1252', errors='strict', write_through=True, newline='\n')
    with monkeypatch.context() as patch:
        patch.setattr(sys, 'stdout', stdout)
        patch.setattr(sys, 'stderr', observer)
        assert cli.main(arguments) == 0
        stdout.flush()
        result = json.loads(output.getvalue().decode('ascii'))
    assert observer.faults > 0 and result['status'] == 'complete'
    assert result['results'][0]['directory'] == str(destination)
    assert e.service.get(result['id']).status == 'complete' and len(runs) == 1


def test_cli_progress_is_bounded_ascii_and_missing_stderr_never_pollutes_json(monkeypatch):
    output, diagnostics = io.StringIO(), io.BytesIO()
    stderr = io.TextIOWrapper(diagnostics, encoding='cp1252', errors='strict', write_through=True, newline='\n')
    with monkeypatch.context() as patch:
        patch.setattr(sys, 'stdout', output)
        patch.setattr(sys, 'stderr', stderr)
        cli._message('Україна ' * 2000)
        stderr.flush()
        encoded = diagnostics.getvalue()
        assert len(encoded) <= 4097 and encoded.decode('ascii').endswith('...\n')
        patch.setattr(sys, 'stderr', None)
        cli._message('This is observation, not a JSON result.')
        assert output.getvalue() == ''


@pytest.mark.parametrize('damage', ['output', 'provenance', 'extra'])
def test_completed_export_damage_is_visible_without_another_inference(environment, monkeypatch, damage):
    e = environment
    identity = e.submit()
    runs = observe_runs(monkeypatch)
    complete = e.service.run(identity)
    assert complete.status == 'complete', complete.message
    destination = e.outputs / 'transcript'
    if damage == 'output':
        (destination / 'transcript.txt').write_bytes(b'Changed completed output.')
    elif damage == 'provenance':
        (destination / 'provenance.json').write_bytes(b'{}')
    else:
        (destination / 'unexpected.txt').write_bytes(b'Independent file must remain.')
    before = {p.name: p.read_bytes() for p in destination.iterdir()}
    monkeypatch.setattr(domain.TranscriptionService, 'run', forbidden)
    result = e.service.resume(identity)
    assert result.status == 'attention' and result.completed == 0
    assert len(runs) == 1 and {p.name: p.read_bytes() for p in destination.iterdir()} == before


def test_damaged_accepted_completion_never_becomes_an_implicit_run(environment, monkeypatch):
    e = environment
    identity = e.submit()
    runs = observe_runs(monkeypatch)
    actual = tools._publish
    def pause(*args, **kwargs):
        raise InterruptedError('Synthetic stop before export publication.')
    monkeypatch.setattr(tools, '_publish', pause)
    result = e.service.run(identity)
    assert result.status == 'paused' and len(runs) == 1
    saved = e.service.store.load(identity)['steps'][0]['intent']['transcription']
    assert saved['completion'] is not None and saved['publication'] is None
    job = e.app.root / 'transcription-jobs' / saved['prepared']['job_id']
    (job / 'logs' / 'completion-v1.json').write_bytes(b'{}')
    monkeypatch.setattr(tools, '_publish', actual)
    monkeypatch.setattr(domain.TranscriptionService, 'run', forbidden)
    result = e.service.resume(identity)
    assert result.status == 'attention' and len(runs) == 1
    assert not (e.outputs / 'transcript').exists()


def test_complete_export_budget_is_checked_before_publication_intent(environment, monkeypatch):
    e = environment
    plan = e.plan()
    plan = replace(plan, scope=replace(plan.scope, max_bytes=max(e.source.stat().st_size, 100)))
    identity = e.service.submit(plan)
    runs = observe_runs(monkeypatch)
    result = e.service.run(identity)
    assert result.status == 'failed' and 'budget' in result.message
    saved = e.service.store.load(identity)['steps'][0]['intent']['transcription']
    assert saved['publication'] is None and saved['completion'] is None
    assert len(runs) == 1 and not (e.outputs / 'transcript').exists()


def test_postcommit_parent_flush_warning_preserves_exact_owned_publication(environment, monkeypatch):
    e = environment
    identity = e.submit()
    destination = e.outputs / 'transcript'
    original, refused = jobs._sync_directory, []
    def fail_after_move(path):
        if Path(path) == destination.parent and destination.exists():
            refused.append(Path(path))
            raise OSError('Synthetic post-move parent flush failure.')
        return original(path)
    monkeypatch.setattr(jobs, '_sync_directory', fail_after_move)
    runs = observe_runs(monkeypatch)
    result = e.service.run(identity)
    assert result.status == 'complete' and refused and len(runs) == 1
    assert 'durability flush' in result.results[0]['warning']
    before = {p.name: (p.read_bytes(), p.stat().st_ino) for p in destination.iterdir()}
    monkeypatch.setattr(domain.TranscriptionService, 'run', forbidden)
    reopened = e.service.resume(identity)
    assert reopened.status == 'complete' and reopened.results == result.results
    assert {p.name: (p.read_bytes(), p.stat().st_ino) for p in destination.iterdir()} == before


@pytest.mark.parametrize('field', ['job', 'source', 'destination', 'coverage', 'result'])
def test_passive_checkpoint_rejects_forged_current_bindings(environment, field):
    e = environment
    identity = e.submit()
    result = e.service.run(identity)
    assert result.status == 'complete', result.message
    record = deepcopy(e.service.store.load(identity))
    step = record['steps'][0]
    value = step['intent']['transcription']
    if field == 'job':
        value['prepared']['job_id'] = '0' * 32
    elif field == 'source':
        step['result']['transcription_receipt']['source']['path'] += '-foreign'
    elif field == 'destination':
        step['result']['directory'] += '-foreign'
    elif field == 'coverage':
        value['completion']['outputs'][0]['source_indexes'] = [1]
    else:
        step['result']['transcription_receipt']['runtime_manifest_sha256'] = 'f' * 64
    with pytest.raises(ValueError):
        validate_job(record)


def test_cli_help_keeps_profile_authority_explicit_and_starts_no_runtime(monkeypatch, capsys):
    monkeypatch.setattr(domain, 'review_runtime', forbidden)
    monkeypatch.setattr(domain.TranscriptionService, 'prepare', forbidden)
    with pytest.raises(SystemExit) as stopped:
        cli.main(['--help'])
    assert stopped.value.code == 0
    output = capsys.readouterr().out
    assert '--transcription-profile' in output and 'Transcribe' in output
    assert 'profile outside the plan' in output
