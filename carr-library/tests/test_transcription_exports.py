"""Real retained-data export/commit boundaries, without Whisper inference."""
import hashlib
import json
from pathlib import Path
import shutil

import pytest

from carr_library.audio import jobs
from carr_library.transcription_exports import export_results, PublishedExportError
from tests.test_transcription_service import prepared_environment, real_protocol_child


def complete(prepared_environment):
    service, manifest, source, settings = prepared_environment(settings={'output_srt': True, 'output_json': True})
    identity = service.prepare([source], manifest, settings)
    result = service.run(identity, manifest, timeout=10)
    return service, manifest, source, identity, result


def test_exact_saved_outputs_export_offline_as_independent_files(
        prepared_environment, real_protocol_child, tmp_path):
    service, manifest, source, identity, summary = complete(prepared_environment)
    source.unlink()
    shutil.rmtree(manifest.parent)
    target = tmp_path / 'Транскрипти ü'
    result = export_results(service, identity, target)
    assert result['status'] == 'complete' and result['historical']
    receipt = jobs.read_json(target / 'transcription-export.json', limit=16 * 1024**2)
    assert receipt['completion_sha256'] == service.completed(identity)['completion_sha256']
    assert receipt['runtime_current_verified'] is False
    for row in receipt['outputs']:
        output = target / 'files' / row['path']
        original = Path(summary['results_root']) / row['path']
        assert output.read_bytes() == original.read_bytes()
        assert hashlib.sha256(output.read_bytes()).hexdigest() == row['sha256']
        assert output.stat().st_nlink == original.stat().st_nlink == 1
        output.write_bytes(b'Edited export, never the accepted transcript')
        assert hashlib.sha256(original.read_bytes()).hexdigest() == row['sha256']


def test_reviewed_generation_cannot_be_substituted_after_rerun(
        prepared_environment, real_protocol_child, tmp_path):
    from carr_library.transcription_subtitles import from_verified

    service, manifest, source, settings = prepared_environment(
        mode='timed_json', settings={'output_srt': True, 'output_json': True})
    identity = service.prepare([source], manifest, settings)
    old = service.run(identity, manifest, timeout=10)
    new = service.run(identity, manifest, timeout=10)
    assert old['completion_sha256'] != new['completion_sha256']
    old_sha, new_sha = old['completion_sha256'], new['completion_sha256']
    txt = next(row['path'] for row in old['outputs'] if row['format'] == 'txt')
    json_path = next(row['path'] for row in old['outputs'] if row['format'] == 'json')
    target = tmp_path / 'generation-bound-export'
    for action in (lambda: export_results(service, identity, target, expected_completion_sha256=old_sha),
                   lambda: service.reading_copy(identity, txt, expected_completion_sha256=old_sha),
                   lambda: from_verified(service, identity, json_path, expected_completion_sha256=old_sha)):
        with pytest.raises(ValueError, match='reviewed transcription changed'):
            action()
    assert not target.exists()
    assert not list(tmp_path.glob('.transcription-export-*'))
    assert service.reading_copy(identity, txt, expected_completion_sha256=new_sha).original_text
    project = from_verified(service, identity, json_path, expected_completion_sha256=new_sha)
    assert project['source']['completion_sha256'] == new_sha
    result = export_results(service, identity, target, expected_completion_sha256=new_sha)
    assert result['completion_sha256'] == new_sha
    assert jobs.read_json(target / 'transcription-export.json')['completion_sha256'] == new_sha


@pytest.mark.parametrize('operation', ['export', 'subtitles', 'reading_copy'])
def test_reviewed_output_recovers_interrupted_archival_without_relocking(
        prepared_environment, real_protocol_child, tmp_path, monkeypatch, operation):
    from uuid import uuid4
    from carr_library import transcription_service
    from carr_library.transcription_subtitles import from_verified

    service, manifest, source, settings = prepared_environment(
        mode='timed_json', settings={'output_srt': True, 'output_json': True})
    identity = service.prepare([source], manifest, settings)
    summary = service.run(identity, manifest, timeout=10)
    job = service._job(identity)
    receipt = job / 'logs/completion-v1.json'
    original_receipt = receipt.read_bytes()
    # Execute real durable archival, but stop before the new verifying
    # state is published: the actual pre-handoff interruption boundary.
    with (jobs.project_lock(service.root), jobs.project_lock(job),
          jobs.project_lock(job / 'logs', lock_name='.worker-v5.lock')):
        service._archive_execution(job, next_run_id=uuid4().hex)
    assert (job / '.archive-intent.json').is_file()
    assert not receipt.exists()
    # Retained review must never launch a replacement worker.
    monkeypatch.setattr(transcription_service.subprocess, 'Popen',
                        lambda *a, **k: pytest.fail('Historical review launched ASR'))
    expected = summary['completion_sha256']
    if operation == 'export':
        target = tmp_path / 'recovered-export'
        result = export_results(service, identity, target, expected_completion_sha256=expected)
        assert result['completion_sha256'] == expected
        exported = jobs.read_json(target / 'transcription-export.json')
        assert exported['completion_sha256'] == expected
        for row in exported['outputs']:
            assert hashlib.sha256((target / 'files' / row['path']).read_bytes()).hexdigest() == row['sha256']
    elif operation == 'reading_copy':
        selected = next(row for row in summary['outputs'] if row['format'] == 'txt')
        project = service.reading_copy(identity, selected['path'], expected_completion_sha256=expected)
        assert project.original_text == (Path(summary['results_root']) / selected['path']).read_text(encoding='utf-8-sig')
    else:
        selected = next(row for row in summary['outputs'] if row['format'] == 'json')
        project = from_verified(service, identity, selected['path'], expected_completion_sha256=expected)
        assert project['source']['completion_sha256'] == expected
        assert project['source']['output_sha256'] == selected['sha256']
    assert receipt.read_bytes() == original_receipt
    assert not (job / '.archive-intent.json').exists()
    assert service.completed(identity)['completion_sha256'] == expected


def test_reading_copy_excludes_rerun_at_the_verified_output_boundary(
        prepared_environment, real_protocol_child, monkeypatch):
    from carr_library import transcription_service

    service, manifest, _, identity, summary = complete(prepared_environment)
    chosen = next(row for row in summary['outputs'] if row['format'] == 'txt')
    output = Path(summary['results_root']) / chosen['path']
    original_text = output.read_text(encoding='utf-8-sig')
    expected = summary['completion_sha256']
    original_reader = transcription_service.verified_reader
    observed = []

    def competing_reader(path, *args, **kwargs):
        if Path(path) == output and not observed:
            observed.append(True)
            # The real supervisor would otherwise archive the reviewed run
            # and publish another receipt before the editor reads its bytes.
            with pytest.raises(RuntimeError, match='Another render'):
                service.run(identity, manifest, timeout=10)
        return original_reader(path, *args, **kwargs)

    monkeypatch.setattr(transcription_service, 'verified_reader', competing_reader)
    project = service.reading_copy(identity, chosen['path'], expected_completion_sha256=expected)
    assert observed == [True]
    assert project.original_text == original_text
    assert service.completed(identity)['completion_sha256'] == expected
    # The guards belong only to the copy and release before returning.
    newer = service.run(identity, manifest, timeout=10)
    assert newer['completion_sha256'] != expected
    with pytest.raises(ValueError, match='reviewed transcription changed'):
        service.reading_copy(identity, chosen['path'], expected_completion_sha256=expected)


def test_single_format_selection_and_missing_format_refusal(
        prepared_environment, real_protocol_child, tmp_path):
    service, _, _, identity, _ = complete(prepared_environment)
    result = export_results(service, identity, tmp_path / 'only-srt', formats=['srt'])
    assert result['files'] == 1
    assert {row['format'] for row in jobs.read_json(
        tmp_path / 'only-srt/transcription-export.json')['outputs']} == {'srt'}
    for formats, name, message in (
            (['vtt'], 'missing-vtt', 'contains none of the selected formats'),
            (['srt', 'vtt'], 'partly-missing', 'selected format is absent')):
        target = tmp_path / name
        with pytest.raises(ValueError, match=message):
            export_results(service, identity, target, formats=formats)
        assert not target.exists()
    assert not list(tmp_path.glob('.transcription-export-*'))


def test_existing_destination_is_refused_before_verifying_or_reading_transcripts(
        prepared_environment, tmp_path, monkeypatch):
    service, manifest, source, settings = prepared_environment()
    identity = service.prepare([source], manifest, settings)
    target = tmp_path / 'owned-by-user'
    target.mkdir()
    sentinel = target / 'keep.txt'
    sentinel.write_bytes(b'Keep exactly')
    monkeypatch.setattr(service, 'completed', lambda *a, **k: pytest.fail('No output admission'))
    with pytest.raises(FileExistsError):
        export_results(service, identity, target)
    assert sentinel.read_bytes() == b'Keep exactly'


def test_changed_transcript_cannot_export_as_accepted(prepared_environment, real_protocol_child, tmp_path):
    service, _, _, identity, summary = complete(prepared_environment)
    path = Path(summary['results_root']) / summary['outputs'][0]['path']
    path.write_bytes(b'Unaccepted replacement')
    with pytest.raises((ValueError, RuntimeError)):
        export_results(service, identity, tmp_path / 'refused')
    assert not (tmp_path / 'refused').exists()


def test_copy_cancel_removes_only_owned_stage(prepared_environment, real_protocol_child, tmp_path, monkeypatch):
    service, _, _, identity, _ = complete(prepared_environment)
    target = tmp_path / 'cancelled'
    original = jobs.publish_new
    stopped = [False]
    def copy_then_stop(*args, **kwargs):
        result = original(*args, **kwargs)
        stopped[0] = True
        return result
    monkeypatch.setattr(jobs, 'publish_new', copy_then_stop)
    with pytest.raises(InterruptedError):
        export_results(service, identity, target, cancelled=lambda: stopped[0])
    assert not target.exists() and not list(tmp_path.glob('.transcription-export-*'))
    assert service.completed(identity)['outputs']


def test_cancel_during_final_directory_flush_is_before_commit(
        prepared_environment, real_protocol_child, tmp_path, monkeypatch):
    service, _, _, identity, _ = complete(prepared_environment)
    target = tmp_path / 'before-commit'
    original = jobs._sync_directory
    publish = jobs.publish_noreplace
    stopped, final_move = [False], [False]
    def flush_then_stop(path):
        result = original(path)
        if final_move[0] and Path(path).name.startswith('.transcription-export-'):
            stopped[0] = True
        return result
    def moving(source, destination, **kwargs):
        final_move[0] = Path(destination) == target
        try:
            return publish(source, destination, **kwargs)
        finally:
            final_move[0] = False
    monkeypatch.setattr(jobs, '_sync_directory', flush_then_stop)
    monkeypatch.setattr(jobs, 'publish_noreplace', moving)
    with pytest.raises(InterruptedError):
        export_results(service, identity, target, cancelled=lambda: stopped[0])
    assert not target.exists() and not list(tmp_path.glob('.transcription-export-*'))


def test_post_move_sync_failure_is_explicit_and_retains_published_directory(
        prepared_environment, real_protocol_child, tmp_path, monkeypatch):
    service, _, _, identity, _ = complete(prepared_environment)
    target = tmp_path / 'published-unconfirmed'
    original = jobs._sync_directory
    def fail_after_move(path):
        if Path(path) == target.parent and target.exists():
            raise OSError('Synthetic post-move directory sync failure')
        return original(path)
    monkeypatch.setattr(jobs, '_sync_directory', fail_after_move)
    with pytest.raises(PublishedExportError) as error:
        export_results(service, identity, target)
    assert error.value.destination == target
    receipt = jobs.read_json(target / 'transcription-export.json')
    for row in receipt['outputs']:
        assert hashlib.sha256((target / 'files' / row['path']).read_bytes()).hexdigest() == row['sha256']
    with pytest.raises(FileExistsError):
        export_results(service, identity, target)


def test_stop_after_commit_does_not_relabel_completed_export(
        prepared_environment, real_protocol_child, tmp_path, monkeypatch):
    service, _, _, identity, _ = complete(prepared_environment)
    target = tmp_path / 'accepted'
    stopped = [False]
    original = jobs.publish_noreplace
    def commit_then_stop(source, destination, **kwargs):
        result = original(source, destination, **kwargs)
        if Path(destination) == target:
            stopped[0] = True
        return result
    monkeypatch.setattr(jobs, 'publish_noreplace', commit_then_stop)
    result = export_results(service, identity, target, cancelled=lambda: stopped[0])
    assert result['status'] == 'complete' and stopped[0]


def test_private_library_destination_is_refused(prepared_environment):
    service, manifest, source, settings = prepared_environment()
    identity = service.prepare([source], manifest, settings)
    with pytest.raises(ValueError, match='private library'):
        export_results(service, identity, service.library_root / 'export')


def test_resource_cleanup_failure_does_not_hide_committed_export(
        prepared_environment, real_protocol_child, tmp_path, monkeypatch):
    service, _, _, identity, _ = complete(prepared_environment)
    from carr_library.operations import ResourceLease
    original = ResourceLease.release
    def release_then_fail(lease):
        original(lease)
        raise OSError('Synthetic cleanup failure after native release')
    monkeypatch.setattr(ResourceLease, 'release', release_then_fail)
    target = tmp_path / 'completed-despite-cleanup'
    result = export_results(service, identity, target)
    assert result['status'] == 'complete' and result['cleanup_warning']
    receipt = jobs.read_json(target / 'transcription-export.json')
    for row in receipt['outputs']:
        assert hashlib.sha256((target / 'files' / row['path']).read_bytes()).hexdigest() == row['sha256']


def test_parent_substitution_during_final_flush_cannot_redirect_publication(
        prepared_environment, real_protocol_child, tmp_path, monkeypatch):
    service, _, _, identity, _ = complete(prepared_environment)
    parent = tmp_path / 'chosen-parent'
    parent.mkdir()
    moved = tmp_path / 'moved-owned-parent'
    target = parent / 'requested'
    original, publish = jobs._sync_directory, jobs.publish_noreplace
    final_move = [False]
    def replace_parent_after_flush(path):
        result = original(path)
        if final_move[0] and Path(path).name.startswith('.transcription-export-'):
            parent.rename(moved)
            parent.mkdir()
            (parent / 'foreign.txt').write_bytes(b'Unrelated new parent')
        return result
    def moving(source, destination, **kwargs):
        final_move[0] = Path(destination) == target
        try:
            return publish(source, destination, **kwargs)
        finally:
            final_move[0] = False
    monkeypatch.setattr(jobs, '_sync_directory', replace_parent_after_flush)
    monkeypatch.setattr(jobs, 'publish_noreplace', moving)
    with pytest.raises(ValueError, match='parent changed'):
        export_results(service, identity, target)
    assert not target.exists()
    assert (parent / 'foreign.txt').read_bytes() == b'Unrelated new parent'
    retained, = moved.glob('.transcription-export-*')
    assert (retained / 'transcription-export.json').exists()


def test_stage_substitution_during_final_flush_never_publishes_foreign_content(
        prepared_environment, real_protocol_child, tmp_path, monkeypatch):
    service, _, _, identity, _ = complete(prepared_environment)
    target = tmp_path / 'requested'
    original, publish = jobs._sync_directory, jobs.publish_noreplace
    final_move, retained = [False], []
    def replace_stage_after_flush(path):
        result = original(path)
        path = Path(path)
        if final_move[0] and path.name.startswith('.transcription-export-'):
            saved = path.with_name('retained-original-stage')
            path.rename(saved)
            retained.append(saved)
            path.mkdir()
            (path / 'foreign.txt').write_bytes(b'Never publish or remove this')
        return result
    def moving(source, destination, **kwargs):
        final_move[0] = Path(destination) == target
        try:
            return publish(source, destination, **kwargs)
        finally:
            final_move[0] = False
    monkeypatch.setattr(jobs, '_sync_directory', replace_stage_after_flush)
    monkeypatch.setattr(jobs, 'publish_noreplace', moving)
    with pytest.raises(ValueError, match='stage'):
        export_results(service, identity, target)
    assert not target.exists()
    other, = tmp_path.glob('.transcription-export-*')
    assert (other / 'foreign.txt').read_bytes() == b'Never publish or remove this'
    assert (retained[0] / 'transcription-export.json').exists()


@pytest.mark.parametrize('kind', ['stop', 'io', 'validation'])
@pytest.mark.parametrize('cleanup_mode', ['remove', 'replace'])
def test_primary_export_error_survives_failed_owned_stage_cleanup(
        prepared_environment, real_protocol_child, tmp_path, monkeypatch, kind, cleanup_mode):
    service, _, _, identity, _ = complete(prepared_environment)
    summary = service.completed(identity)
    target = tmp_path / 'Транскрипт retry'
    primary = {'stop': InterruptedError('Primary Stop'),
               'io': OSError('Primary export I/O failure'),
               'validation': ValueError('Primary export validation failure')}[kind]
    publish, remove = jobs.publish_noreplace, shutil.rmtree
    stages = []
    saved = tmp_path / 'retained-original-stage'

    def fail_final_publish(source, destination, **kwargs):
        if Path(destination) != target:
            return publish(source, destination, **kwargs)
        stage = Path(source)
        assert stage.name.startswith('.transcription-export-')
        stages.append(stage)
        if cleanup_mode == 'replace':
            stage.rename(saved)
            stage.mkdir()
            (stage / 'foreign.txt').write_bytes(b'Unrelated replacement must survive')
        raise primary

    def fail_stage_remove(path, *args, **kwargs):
        if stages and Path(path) == stages[0]:
            raise OSError('Synthetic owned-stage cleanup failure')
        return remove(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(jobs, 'publish_noreplace', fail_final_publish)
        if cleanup_mode == 'remove':
            patch.setattr(shutil, 'rmtree', fail_stage_remove)
        with pytest.raises(type(primary)) as caught:
            export_results(service, identity, target)
        assert caught.value is primary
        assert any('stage cleanup also failed' in note for note in primary.__notes__)
    assert not target.exists()
    stage, = stages
    if cleanup_mode == 'replace':
        assert (stage / 'foreign.txt').read_bytes() == b'Unrelated replacement must survive'
        retained = saved
    else:
        retained = stage
    old_receipt = (retained / 'transcription-export.json').read_bytes()
    assert service.completed(identity)['completion_sha256'] == summary['completion_sha256']
    result = export_results(service, identity, target,
                            expected_completion_sha256=summary['completion_sha256'])
    assert result['status'] == 'complete'
    receipt = jobs.read_json(target / 'transcription-export.json')
    for row in receipt['outputs']:
        original = Path(summary['results_root']) / row['path']
        assert (target / 'files' / row['path']).read_bytes() == original.read_bytes()
        assert hashlib.sha256(original.read_bytes()).hexdigest() == row['sha256']
    assert (retained / 'transcription-export.json').read_bytes() == old_receipt
    if cleanup_mode == 'replace':
        assert (stage / 'foreign.txt').read_bytes() == b'Unrelated replacement must survive'

@pytest.mark.parametrize('signal', [KeyboardInterrupt, SystemExit, GeneratorExit])
@pytest.mark.parametrize('phase', ['before', 'move', 'release'])
def test_export_retains_process_control_and_committed_receipt(
        prepared_environment, real_protocol_child, tmp_path, monkeypatch, signal, phase):
    from carr_library.operations import ResourceLease

    service, _, _, identity, _ = complete(prepared_environment)
    summary = service.completed(identity)
    target = tmp_path / 'Транскрипт ü'
    injected = signal('Synthetic process-control signal')
    publish, release = jobs.publish_noreplace, ResourceLease.release

    def signal_at_publication(source, destination, **kwargs):
        if Path(destination) == target and phase == 'before':
            raise injected
        result = publish(source, destination, **kwargs)
        if Path(destination) == target and phase == 'move':
            raise injected
        return result

    def signal_at_release(lease):
        release(lease)
        if target.exists():
            raise injected

    with monkeypatch.context() as patch:
        if phase == 'release':
            patch.setattr(ResourceLease, 'release', signal_at_release)
        else:
            patch.setattr(jobs, 'publish_noreplace', signal_at_publication)
        with pytest.raises(signal) as caught:
            export_results(service, identity, target)
        assert caught.value is injected

    assert service.completed(identity)['completion_sha256'] == summary['completion_sha256']
    assert not list(tmp_path.glob('.transcription-export-*'))
    if phase == 'before':
        assert not target.exists()
        assert export_results(service, identity, target)['status'] == 'complete'
    else:
        assert any('already published' in note for note in injected.__notes__)
        with pytest.raises(FileExistsError):
            export_results(service, identity, target)
    receipt = jobs.read_json(target / 'transcription-export.json')
    assert receipt['completion_sha256'] == summary['completion_sha256']
    for row in receipt['outputs']:
        original = Path(summary['results_root']) / row['path']
        exported = target / 'files' / row['path']
        assert exported.read_bytes() == original.read_bytes()
        assert hashlib.sha256(exported.read_bytes()).hexdigest() == row['sha256']
    receipt_bytes = (target / 'transcription-export.json').read_bytes()
    retry = tmp_path / 'explicit-new-export'
    assert export_results(service, identity, retry)['status'] == 'complete'
    assert (target / 'transcription-export.json').read_bytes() == receipt_bytes

@pytest.mark.parametrize('signal', [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_export_process_control_after_publish_before_result_marks_destination_committed(
        prepared_environment, real_protocol_child, tmp_path, monkeypatch, signal):
    """A signal after the atomic move but before result construction must identify the commit."""
    import carr_library.transcription_exports as exports

    service, _, _, identity, _ = complete(prepared_environment)
    summary = service.completed(identity)
    target = tmp_path / 'Транскрипт ü'
    injected = signal('Synthetic process-control after publication')
    real_dict = dict

    def interrupt_result(*args, **kwargs):
        if kwargs.get('status') == 'complete':
            raise injected
        return real_dict(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(exports, 'dict', interrupt_result, raising=False)
        with pytest.raises(signal) as caught:
            export_results(service, identity, target)

    assert caught.value is injected
    assert any('already published' in note for note in caught.value.__notes__)
    assert not list(tmp_path.glob('.transcription-export-*'))
    receipt = jobs.read_json(target / 'transcription-export.json')
    assert receipt['completion_sha256'] == summary['completion_sha256']
    for row in receipt['outputs']:
        original = Path(summary['results_root']) / row['path']
        exported = target / 'files' / row['path']
        assert exported.read_bytes() == original.read_bytes()
        assert hashlib.sha256(exported.read_bytes()).hexdigest() == row['sha256']
    with pytest.raises(FileExistsError):
        export_results(service, identity, target)

@pytest.mark.parametrize('signal', [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_export_process_control_between_publish_return_and_flag_uses_stage_identity(
        prepared_environment, real_protocol_child, tmp_path, signal):
    """Exercise the exact post-rename/pre-published-flag bytecode boundary."""
    import inspect
    import sys
    import carr_library.transcription_exports as exports

    service, _, _, identity, _ = complete(prepared_environment)
    summary = service.completed(identity)
    target = tmp_path / 'Транскрипт identity fallback'
    injected = signal('Synthetic process-control between publish return and flag')

    source_lines, first_line = inspect.getsourcelines(exports.export_results)
    publish_index = next(
        index for index, line in enumerate(source_lines)
        if 'jobs.publish_noreplace(stage, destination' in line
    )
    published_lines = [
        first_line + index for index, line in enumerate(source_lines)
        if index > publish_index and line.strip() == 'published = True'
    ]
    # The first assignment is the documented post-move error path; the
    # second is the assignment immediately after a successful publisher return.
    assert len(published_lines) == 2
    interruption_line = published_lines[-1]
    observations = []
    previous_trace = sys.gettrace()

    def interrupt_at_commit_gap(frame, event, arg):
        if (frame.f_code is exports.export_results.__code__
                and event == 'line' and frame.f_lineno == interruption_line):
            local = frame.f_locals
            stage = Path(local['stage'])
            destination = Path(local['destination'])
            assert local['published'] is False
            assert local['result'] is None
            assert not stage.exists()
            assert destination.is_dir()
            assert exports._directory_identity(destination) == local['stage_identity']
            observations.append((stage, destination))
            raise injected
        return interrupt_at_commit_gap if frame.f_code is exports.export_results.__code__ else None

    sys.settrace(interrupt_at_commit_gap)
    try:
        with pytest.raises(signal) as caught:
            export_results(service, identity, target)
    finally:
        sys.settrace(previous_trace)

    assert caught.value is injected
    assert len(observations) == 1
    assert any('already published' in note for note in injected.__notes__)
    assert not list(tmp_path.glob('.transcription-export-*'))

    receipt = jobs.read_json(target / 'transcription-export.json')
    assert receipt['completion_sha256'] == summary['completion_sha256']
    for row in receipt['outputs']:
        original = Path(summary['results_root']) / row['path']
        exported = target / 'files' / row['path']
        assert exported.read_bytes() == original.read_bytes()
        assert hashlib.sha256(exported.read_bytes()).hexdigest() == row['sha256']

    receipt_bytes = (target / 'transcription-export.json').read_bytes()
    with pytest.raises(FileExistsError):
        export_results(service, identity, target)
    retry = tmp_path / 'explicit-new-export'
    assert export_results(service, identity, retry)['status'] == 'complete'
    assert (target / 'transcription-export.json').read_bytes() == receipt_bytes
