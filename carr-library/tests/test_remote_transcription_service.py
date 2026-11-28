"""Retained remote data under the current job, backup, and export owners.

All responses and keys are synthetic. Files, hashes, native locks, Gateway
usage rows, local publications, backups and reading-copy APIs are real.
"""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
from unittest.mock import Mock

import pytest

from carr_library import transcription_remote as remote
from carr_library import transcription_service as service_module
from carr_library.application import LibraryApp
from carr_library.audio.jobs import project_lock
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.providers import ProfileStore
from carr_library.transcription_exports import export_results
from carr_library.transcription_service import TranscriptionService
from carr_library.transcription_state import validate_definition
from tests.remote_transcription_fixture import environment, passive_completed, AUDIO, TOKEN


def capture(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob('*') if path.is_file() and not path.name.endswith('.lock')}


def rewrite(path, change):
    value = json.loads(path.read_bytes())
    change(value)
    path.write_bytes(remote.canonical(value) + b'\n')


def test_prepare_retains_one_exact_original_without_contact_key_or_launch(tmp_path, monkeypatch):
    prepared = environment(tmp_path)
    launched = Mock(side_effect=AssertionError('Preparation and review never launch a provider.'))
    monkeypatch.setattr(subprocess.Popen, '__init__', launched)
    identity = prepared.prepare()
    definition = prepared.service.definition(identity)
    assert definition['schema'] == remote.JOB_SCHEMA
    assert not {'settings', 'runtime_manifest_sha256', 'model_sha256'} & definition.keys()
    assert len(definition['inputs']) == 1
    job = prepared.service._job(identity)
    retained = job / definition['inputs'][0]['path']
    assert retained.read_bytes() == prepared.source.read_bytes() == AUDIO
    assert retained.stat().st_ino != prepared.source.stat().st_ino
    assert prepared.service.jobs() == ()
    assert prepared.service.jobs(remote=True) == (
        dict(id=identity, title=definition['title'], inputs=1),)
    review = prepared.service.review_remote(identity, estimated_micros=12500)
    assert review.definition_sha256 == remote.fingerprint(definition)
    assert review.profile_fingerprint == prepared.profile.fingerprint
    assert review.approval().max_calls == 1 and review.approval().mode == 'APPROVED_REMOTE'
    assert review.expires_at <= remote.time() + 300
    assert capture(job) == {'job.json': (job / 'job.json').read_bytes(),
                           definition['inputs'][0]['path']: AUDIO}
    assert not (prepared.root / 'api-operations.sqlite').exists()
    assert prepared.vault.reads == [] and not launched.called


@pytest.mark.parametrize('change', ('extra-authority', 'multiple-inputs', 'paid-option',
                                    'input-hash', 'profile-model', 'foreign-relative'))
def test_remote_definition_has_closed_portable_request_and_input_binding(tmp_path, change):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    definition = deepcopy(prepared.service.definition(identity))
    if change == 'extra-authority':
        definition['approval'] = {'approved': True}
    elif change == 'multiple-inputs':
        definition['inputs'].append({**definition['inputs'][0], 'path': 'inputs/root-1/second.wav',
                                     'root': 'inputs/root-1', 'relative': 'second.wav'})
        definition['source_provenance'].append({**definition['source_provenance'][0],
                                                'relative': 'second.wav'})
    elif change == 'paid-option':
        definition['request']['fields']['detect_speaker_roles'] = True
    elif change == 'input-hash':
        definition['request']['audio']['sha256'] = '0' * 64
    elif change == 'profile-model':
        definition['profile']['model'] = 'unreviewed-model'
    else:
        definition['inputs'][0]['path'] = '../outside.wav'
    with pytest.raises(ValueError):
        validate_definition(definition)
    assert prepared.source.read_bytes() == AUDIO
    assert not (prepared.service._job(identity) / 'remote-attempt.json').exists()


@pytest.mark.parametrize('change', ('cancelled', 'source-replaced'))
def test_preparation_cancellation_and_real_source_replacement_publish_no_job(tmp_path, monkeypatch, change):
    prepared = environment(tmp_path)
    original = service_module.publish_new
    if change == 'source-replaced':
        def publish(source, target, **options):
            retained = source.with_name('separate-old.wav')
            source.rename(retained)
            source.write_bytes(AUDIO)
            return original(source, target, **options)
        monkeypatch.setattr(service_module, 'publish_new', publish)
    expected = RuntimeError if change == 'source-replaced' else (InterruptedError, ValueError)
    with pytest.raises(expected) as stopped:
        prepared.service.prepare_remote(prepared.source, prepared.profile,
            cancelled=lambda: change == 'cancelled')
    if change == 'source-replaced':
        assert type(stopped.value) is RuntimeError
        assert str(stopped.value) == 'An audio input changed after it was validated. Restart the production.'
    assert prepared.service.jobs(remote=True) == ()
    assert not list(prepared.root.rglob('remote-attempt.json'))
    assert not list(prepared.root.rglob('.prepare-*'))
    assert prepared.source.read_bytes() == AUDIO and prepared.vault.reads == []


def test_profile_change_at_actual_no_replace_boundary_refuses_prepared_job(tmp_path, monkeypatch):
    prepared = environment(tmp_path)
    original = service_module.publish_noreplace
    def publish(source, target, **options):
        rewrite(prepared.root / 'api-connections.json',
                lambda value: value['profiles'][0].update(name='Different reviewed account label'))
        return original(source, target, **options)
    monkeypatch.setattr(service_module, 'publish_noreplace', publish)
    with pytest.raises(ValueError, match='profile changed'):
        prepared.prepare()
    assert prepared.service.jobs(remote=True) == ()
    assert prepared.source.read_bytes() == AUDIO
    assert not list(prepared.root.rglob('.prepare-*'))


@pytest.mark.parametrize('change', ('profile', 'definition', 'input', 'job-directory', 'library-directory'))
def test_explicit_review_cannot_outlive_current_bytes_profile_or_directory_identity(tmp_path, monkeypatch, change):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    review = prepared.service.review_remote(identity, estimated_micros=12500)
    job = prepared.service._job(identity)
    if change == 'profile':
        ProfileStore(prepared.root / 'api-connections.json', prepared.vault).save(
            replace(prepared.profile, name='Changed account label'))
    elif change == 'definition':
        rewrite(job / 'job.json', lambda value: value.update(title='Changed retained title'))
    elif change == 'input':
        path = job / prepared.service.definition(identity)['inputs'][0]['path']
        path.write_bytes(b'X' * len(AUDIO))
    else:
        path = job if change == 'job-directory' else prepared.root
        moved = path.with_name('retained-' + path.name)
        path.rename(moved)
        shutil.copytree(moved, path)
    from carr_library.audio import capture_process
    runner = Mock(side_effect=AssertionError('A stale review must not start its child.'))
    monkeypatch.setattr(capture_process, 'run_process', runner)
    with pytest.raises(ValueError):
        prepared.service.run_remote(identity, review, approved=True)
    assert not runner.called
    assert not (prepared.service._job(identity) / 'remote-attempt.json').exists()
    assert prepared.source.read_bytes() == AUDIO


@pytest.mark.parametrize('action', ('pause', 'resume', 'local-run'))
def test_remote_job_cannot_use_local_runtime_or_pause_resume_authority(tmp_path, monkeypatch, action):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    runtime = Mock(side_effect=AssertionError('No local runtime is selected for remote jobs.'))
    monkeypatch.setattr(service_module, 'review_runtime', runtime)
    with pytest.raises(ValueError, match='remote|Remote'):
        if action == 'local-run':
            prepared.service.run(identity, tmp_path / 'absent-runtime.json')
        else:
            prepared.service.control(identity, action)
    assert not runtime.called
    prepared.service.control(identity, 'stop')
    assert (prepared.service._job(identity) / 'stop.flag').read_bytes() == b''
    assert not (prepared.service._job(identity) / 'remote-attempt.json').exists()


def test_complete_retained_text_export_and_reading_copy_never_reinterpret_provider_authority(tmp_path, monkeypatch):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    summary, transport, review = passive_completed(prepared, identity)
    assert len(transport.calls) == 1
    job = prepared.service._job(identity)
    before = capture(job)
    prepared.source.unlink()
    (prepared.root / 'api-connections.json').unlink()
    launched = Mock(side_effect=AssertionError('Historical text cannot launch a service.'))
    monkeypatch.setattr(subprocess.Popen, '__init__', launched)
    assert prepared.service.completed(identity) == summary
    assert summary['historical'] and summary['provider_current_verified'] is False
    assert summary['quality'] == 'NOT_QUALIFIED' and summary['input_count'] == 1
    assert summary['output_count'] == 4 and 'runtime_manifest_sha256' not in summary
    from carr_library.reader.narration import revise
    reading = prepared.service.reading_copy(identity, 'transcript.txt')
    edited = revise(reading, 'Окрема редакторська копія.')
    assert reading.original_text == 'Вітаю, світе!\n'
    assert edited.current_text == 'Окрема редакторська копія.'
    destination = tmp_path / 'exported-remote'
    result = export_results(prepared.service, identity, destination)
    assert result['status'] == 'complete' and result['provider_current_verified'] is False
    receipt = json.loads((destination / 'transcription-export.json').read_bytes())
    assert receipt['schema'] == 'carr-remote-transcription-export/1'
    assert receipt['definition_sha256'] == review.definition_sha256
    assert not {'model_sha256', 'runtime_manifest_sha256', 'job_config_sha256'} & receipt.keys()
    for row in summary['outputs']:
        assert (destination / 'files' / row['path']).read_bytes() == before['results/remote-v1/' + row['path']]
    with pytest.raises(FileExistsError):
        export_results(prepared.service, identity, destination)
    assert capture(job) == before and not launched.called


@pytest.mark.parametrize('change', ('input', 'response', 'usage', 'completion', 'output',
                                    'definition', 'unknown-file', 'hardlink'))
def test_retained_completion_refuses_every_changed_binding_before_export(tmp_path, change):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    passive_completed(prepared, identity)
    job = prepared.service._job(identity)
    if change == 'input':
        (job / prepared.service.definition(identity)['inputs'][0]['path']).write_bytes(b'X' * len(AUDIO))
    elif change == 'response':
        rewrite(job / 'remote-call/response.json', lambda value: value.update(text='Different provider content'))
    elif change == 'usage':
        rewrite(job / 'remote-call/usage.json', lambda value: value['operation'].update(state='uncertain'))
    elif change == 'completion':
        rewrite(job / 'remote-completion.json', lambda value: value.update(profile_fingerprint='0' * 64))
    elif change == 'output':
        (job / 'results/remote-v1/transcript.txt').write_bytes(b'Changed reading result')
    elif change == 'definition':
        rewrite(job / 'job.json', lambda value: value.update(title='Changed retained request'))
    elif change == 'unknown-file':
        (job / 'unreviewed.json').write_bytes(b'{}')
    else:
        os.link(job / 'results/remote-v1/transcript.txt', tmp_path / 'aliased-output.txt')
    destination = tmp_path / 'must-not-publish'
    with pytest.raises(ValueError):
        prepared.service.completed(identity)
    with pytest.raises(ValueError):
        export_results(prepared.service, identity, destination)
    assert not destination.exists() and prepared.source.read_bytes() == AUDIO


@pytest.mark.parametrize('missing', ('response.json', 'usage.json'))
def test_partial_remote_call_never_counts_as_completion_or_backup(tmp_path, missing):
    prepared = environment(tmp_path)
    app = LibraryApp(prepared.root)
    app.create_workspace('Remote backup boundary')
    identity = prepared.prepare()
    _, transport, _ = passive_completed(prepared, identity, complete=False)
    job = prepared.service._job(identity)
    (job / 'remote-call' / missing).unlink()
    with pytest.raises(ValueError, match='incomplete'):
        prepared.service.recover_remote(identity)
    destination = tmp_path / 'incomplete-backup'
    with pytest.raises(ValueError):
        create_backup(app, destination)
    assert not destination.exists() and not (job / 'remote-completion.json').exists()
    assert len(transport.calls) == 1


@pytest.mark.parametrize('complete', (False, True), ids=('prepared-only', 'complete-data'))
def test_actual_complete_library_backup_relocates_passive_remote_data_without_approval(tmp_path, monkeypatch, complete):
    prepared = environment(tmp_path)
    app = LibraryApp(prepared.root)
    app.create_workspace('Actual remote data backup')
    identity = prepared.prepare()
    review = prepared.service.review_remote(identity, estimated_micros=12500)
    if complete:
        summary, transport, review = passive_completed(prepared, identity)
        assert len(transport.calls) == 1
    expected = capture(prepared.service._job(identity))
    prepared.source.unlink()
    launched = Mock(side_effect=AssertionError('Backup, verification and restore are passive.'))
    monkeypatch.setattr(subprocess.Popen, '__init__', launched)
    backup = tmp_path / 'backup'
    digest = create_backup(app, backup)
    snapshot = capture(backup)
    verify_backup(backup, digest)
    assert capture(backup) == snapshot
    restored = restore_backup(backup, tmp_path / 'restored', digest)
    service = TranscriptionService(restored)
    assert capture(service._job(identity)) == expected
    assert not list(service._job(identity).rglob('request.json'))
    if complete:
        observed = service.completed(identity)
        assert observed['outputs'] == summary['outputs']
        assert observed['provider_current_verified'] is False and observed['historical']
        assert service.recover_remote(identity)['completion_sha256'] == observed['completion_sha256']
        with pytest.raises(ValueError, match='attempt'):
            service.review_remote(identity, estimated_micros=12500)
    else:
        with pytest.raises(ValueError):
            service.completed(identity)
    with pytest.raises(ValueError):
        service.run_remote(identity, review, approved=True)
    assert not launched.called and capture(backup) == snapshot
    assert all(TOKEN.encode('ascii') not in raw for raw in capture(restored).values())
    second = tmp_path / 'rebackup'
    second_digest = create_backup(LibraryApp(restored), second)
    verify_backup(second, second_digest)


@pytest.mark.parametrize('phase', ('output-published', 'completion-before-write'))
def test_interrupted_local_publication_recovers_exact_response_without_another_upload(tmp_path, monkeypatch, phase):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    _, transport, _ = passive_completed(prepared, identity, complete=False)
    job = prepared.service._job(identity)
    response = (job / 'remote-call/response.json').read_bytes()
    failure = OSError('Observed local publication acknowledgment failure')
    original_publish, original_write = service_module.publish_noreplace, remote.write_new
    if phase == 'output-published':
        def publish(source, target, **options):
            result = original_publish(source, target, **options)
            if target == job / 'results/remote-v1':
                raise failure
            return result
        monkeypatch.setattr(service_module, 'publish_noreplace', publish)
    else:
        def write(path, raw, **options):
            if path == job / 'remote-completion.json':
                raise failure
            return original_write(path, raw, **options)
        monkeypatch.setattr(remote, 'write_new', write)
    with pytest.raises(OSError) as caught:
        prepared.service.recover_remote(identity)
    assert caught.value is failure
    assert (job / 'remote-call/response.json').read_bytes() == response
    assert not (job / 'remote-completion.json').exists()
    assert not list(job.rglob('.remote-text-*'))
    monkeypatch.setattr(service_module, 'publish_noreplace', original_publish)
    monkeypatch.setattr(remote, 'write_new', original_write)
    complete = prepared.service.recover_remote(identity)
    assert complete['output_count'] == 4 and len(transport.calls) == 1
    assert (job / 'remote-call/response.json').read_bytes() == response
    assert not prepared.service._broker.snapshot()['leases']


def test_new_only_text_publication_never_overwrites_an_independent_competitor(tmp_path, monkeypatch):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    passive_completed(prepared, identity, complete=False)
    job = prepared.service._job(identity)
    original = service_module.publish_noreplace
    competitor = b'Independent data: preserve exactly.'
    def publish(source, target, **options):
        if target == job / 'results/remote-v1':
            target.mkdir()
            (target / 'independent.txt').write_bytes(competitor)
        return original(source, target, **options)
    monkeypatch.setattr(service_module, 'publish_noreplace', publish)
    with pytest.raises((FileExistsError, OSError)):
        prepared.service.recover_remote(identity)
    assert (job / 'results/remote-v1/independent.txt').read_bytes() == competitor
    assert not (job / 'remote-completion.json').exists()
    assert not list(job.rglob('.remote-text-*'))


@pytest.mark.parametrize('guard', ('namespace', 'worker'))
def test_actual_existing_namespace_and_worker_locks_prevent_remote_recovery(tmp_path, guard):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    passive_completed(prepared, identity, complete=False)
    job = prepared.service._job(identity)
    logs = job / 'logs'
    logs.mkdir(exist_ok=True)
    selected = prepared.service.root if guard == 'namespace' else logs
    name = '.render.lock' if guard == 'namespace' else '.worker-v5.lock'
    with project_lock(selected, lock_name=name):
        with pytest.raises(RuntimeError, match='already'):
            prepared.service.recover_remote(identity)
    assert not (job / 'remote-completion.json').exists()
    assert prepared.service.recover_remote(identity)['output_count'] == 4


def private_paid_stage(prepared, identity, *, include_usage=True):
    summary, transport, review = passive_completed(prepared, identity, complete=False)
    assert summary is None and len(transport.calls) == 1
    job = prepared.service._job(identity)
    work = job / '.remote-call-retained-test'
    work.mkdir()
    stage = work / 'call-data'
    (job / 'remote-call').rename(stage)
    if not include_usage:
        (stage / 'usage.json').unlink()
    return work, stage, transport, review


@pytest.mark.parametrize('include_usage', (False, True))
def test_explicit_private_paid_response_recovery_uses_real_ledger_without_key_profile_or_new_child(
        tmp_path, monkeypatch, include_usage):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    work, stage, transport, review = private_paid_stage(prepared, identity, include_usage=include_usage)
    job = prepared.service._job(identity)
    response = (stage / 'response.json').read_bytes()
    attempt = (job / 'remote-attempt.json').read_bytes()
    prepared.source.unlink()
    (prepared.root / 'api-connections.json').unlink()
    launch = Mock(side_effect=AssertionError('Local paid-data recovery cannot launch a provider.'))
    monkeypatch.setattr(subprocess.Popen, '__init__', launch)
    result = prepared.service.recover_remote(identity)
    assert result['output_count'] == 4 and result['quality'] == 'NOT_QUALIFIED'
    assert result['requires_new_upload_review'] is True
    assert (job / 'remote-call/response.json').read_bytes() == response
    assert (job / 'remote-attempt.json').read_bytes() == attempt
    assert not work.exists() and not launch.called and len(transport.calls) == 1
    assert prepared.service.recover_remote(identity) == result
    assert prepared.service.completed(identity) == result
    assert not list(job.rglob('request.json'))


@pytest.mark.parametrize('fault', ('extra-work', 'request', 'extra-stage', 'duplicate-stage',
    'usage', 'ledger-state', 'ledger-hash', 'missing-ledger', 'response-alias', 'ledger-alias'))
def test_private_recovery_refuses_ambiguous_or_unbacked_data_without_mutation_or_launch(
        tmp_path, monkeypatch, fault):
    from carr_library.providers import BudgetLedger
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    work, stage, transport, review = private_paid_stage(prepared, identity)
    job = prepared.service._job(identity)
    if fault in ('extra-work', 'request'):
        (work / ('unowned.bin' if fault == 'extra-work' else 'request.json')).write_bytes(b'unreviewed')
    elif fault == 'extra-stage':
        (stage / 'unowned.json').write_bytes(b'{}')
    elif fault == 'duplicate-stage':
        (job / '.remote-call-another').mkdir()
    elif fault == 'usage':
        rewrite(stage / 'usage.json', lambda value: value['operation'].__setitem__('estimate_micros', 1))
    elif fault in ('ledger-state', 'ledger-hash'):
        BudgetLedger(prepared.root / 'api-operations.sqlite').finish(review.operation_id,
            output_sha256='f' * 64 if fault == 'ledger-hash' else None)
    elif fault == 'missing-ledger':
        (prepared.root / 'api-operations.sqlite').unlink()
    elif fault == 'response-alias':
        os.link(stage / 'response.json', tmp_path / 'response-alias.json')
    else:
        os.link(prepared.root / 'api-operations.sqlite', tmp_path / 'ledger-alias.sqlite')
    before = capture(job)
    launch = Mock(side_effect=AssertionError('An ambiguous response cannot authorize another request.'))
    monkeypatch.setattr(subprocess.Popen, '__init__', launch)
    with pytest.raises(ValueError):
        prepared.service.recover_remote(identity)
    assert capture(job) == before and not launch.called
    assert work.is_dir() and not (job / 'remote-call').exists()
    assert not (job / 'remote-completion.json').exists() and len(transport.calls) == 1
    if fault == 'missing-ledger':
        assert not (prepared.root / 'api-operations.sqlite').exists()


@pytest.mark.parametrize('fault', ('original-cancellation', 'same-byte-response-replacement'))
def test_private_recovery_rechecks_actual_payload_and_original_stop_at_publication_boundary(
        tmp_path, monkeypatch, fault):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    work, stage, transport, review = private_paid_stage(prepared, identity)
    job = prepared.service._job(identity)
    before = capture(job)
    armed = []
    original = InterruptedError('Original stop before actual response adoption.')
    publish = service_module.publish_noreplace
    def boundary(source, destination, **options):
        if Path(destination) == job / 'remote-call':
            armed.append(True)
            if fault == 'same-byte-response-replacement':
                response = stage / 'response.json'
                raw = response.read_bytes()
                response.rename(tmp_path / 'prior-response.json')
                response.write_bytes(raw)
        return publish(source, destination, **options)
    def cancelled():
        if armed and fault == 'original-cancellation':
            raise original
        return False
    monkeypatch.setattr(service_module, 'publish_noreplace', boundary)
    with pytest.raises(InterruptedError if fault == 'original-cancellation' else ValueError) as caught:
        prepared.service.recover_remote(identity, cancelled=cancelled)
    if fault == 'original-cancellation':
        assert caught.value is original
    assert armed == [True] and capture(job) == before
    assert not (job / 'remote-call').exists() and stage.is_dir()
    assert len(transport.calls) == 1 and not prepared.service._broker.snapshot()['leases']


def test_private_recovery_never_replaces_an_actual_competing_published_call(tmp_path, monkeypatch):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    work, stage, transport, review = private_paid_stage(prepared, identity)
    job = prepared.service._job(identity)
    publish = service_module.publish_noreplace
    competitor = []
    def boundary(source, destination, **options):
        target = Path(destination)
        if target == job / 'remote-call':
            target.mkdir()
            competitor.append((target.stat().st_dev, target.stat().st_ino))
        return publish(source, destination, **options)
    monkeypatch.setattr(service_module, 'publish_noreplace', boundary)
    with pytest.raises(FileExistsError):
        prepared.service.recover_remote(identity)
    target = job / 'remote-call'
    assert competitor == [(target.stat().st_dev, target.stat().st_ino)]
    assert tuple(target.iterdir()) == () and (stage / 'response.json').is_file()
    assert not (job / 'remote-completion.json').exists() and len(transport.calls) == 1


def test_private_recovery_retains_real_committed_call_on_sync_error_and_finishes_locally_on_next_review(
        tmp_path, monkeypatch):
    prepared = environment(tmp_path)
    identity = prepared.prepare()
    work, stage, transport, review = private_paid_stage(prepared, identity)
    job = prepared.service._job(identity)
    response = (stage / 'response.json').read_bytes()
    publish = service_module.publish_noreplace
    original = OSError('Synthetic directory acknowledgment failure after the actual move.')
    def boundary(source, destination, **options):
        result = publish(source, destination, **options)
        if Path(destination) == job / 'remote-call':
            raise original
        return result
    monkeypatch.setattr(service_module, 'publish_noreplace', boundary)
    with pytest.raises(OSError) as caught:
        prepared.service.recover_remote(identity)
    assert caught.value is original
    assert (job / 'remote-call/response.json').read_bytes() == response
    assert work.is_dir() and tuple(work.iterdir()) == () and not stage.exists()
    assert not (job / 'remote-completion.json').exists()
    monkeypatch.setattr(service_module, 'publish_noreplace', publish)
    result = prepared.service.recover_remote(identity)
    assert result['output_count'] == 4 and not work.exists()
    assert len(transport.calls) == 1 and not list(job.rglob('request.json'))


@pytest.mark.parametrize('microseconds, residual_ticks', ((0, 0), (123456, 7), (999999, 7)))
def test_real_review_retains_strict_approval_interval_on_one_fractional_system_clock_tick(
        tmp_path, monkeypatch, microseconds, residual_ticks):
    from dataclasses import asdict
    from datetime import datetime, timezone
    from types import SimpleNamespace

    prepared = environment(tmp_path)
    identity = prepared.prepare()
    definition = prepared.service.definition(identity)
    job = prepared.service._job(identity)
    before = capture(job)
    # Windows FILETIME has 100ns ticks, while datetime stores whole microseconds.
    epoch = 1_800_000_000
    approved = datetime.fromtimestamp(epoch, timezone.utc).replace(microsecond=microseconds)
    tick = epoch + microseconds / 1_000_000 + residual_ticks / 10_000_000
    if residual_ticks:
        assert tick > approved.timestamp()
        assert tick + 300 > approved.timestamp() + 300
    monkeypatch.setattr(service_module, 'time', SimpleNamespace(time=lambda: tick))
    monkeypatch.setattr(remote, 'time', lambda: tick)
    launch = Mock(side_effect=AssertionError('Review and retained validation never launch a provider.'))
    monkeypatch.setattr(subprocess.Popen, '__init__', launch)
    review = prepared.service.review_remote(identity, estimated_micros=12500)
    assert 0 < review.expires_at - approved.timestamp() <= 300
    assert 0 <= tick + 300 - review.expires_at < 1
    remote.review_current(review.expires_at)
    attempt = dict(schema=remote.ATTEMPT_SCHEMA, job_id=identity,
        operation_id=review.operation_id, definition_sha256=review.definition_sha256,
        profile_fingerprint=review.profile_fingerprint, request_sha256=review.request_sha256,
        estimate_micros=review.estimate_micros, currency='USD',
        approval_sha256=remote.fingerprint(asdict(review.approval())),
        approved_utc=approved.isoformat(), review_expires_at=review.expires_at)
    assert remote.validate_attempt(attempt, definition) is attempt
    for invalid_expiry in (approved.timestamp(), approved.timestamp() + 301):
        with pytest.raises(ValueError, match='finite approval interval'):
            remote.validate_attempt(dict(attempt, review_expires_at=invalid_expiry), definition)
    monkeypatch.setattr(remote, 'time', lambda: review.expires_at)
    with pytest.raises(ValueError, match='review expired'):
        remote.review_current(review.expires_at)
    assert capture(job) == before and not launch.called
    assert prepared.vault.reads == []
    assert not (prepared.root / 'api-operations.sqlite').exists()
