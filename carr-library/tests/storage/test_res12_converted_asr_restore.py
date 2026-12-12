"""Qualify the new selected-stream ASR provenance through real backup routes.

The WAVs and protocol peer are synthetic. No model, personal data or actual
FFmpeg conversion is claimed by this recovery test.
"""
import hashlib
from pathlib import Path
import shutil

import pytest

from carr_library import transcription_service as service
from carr_library.application import LibraryApp
from carr_library.audio.jobs import atomic_json
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.sync.service import SyncService
from tests.test_transcription_service import (
    _converted_batch_fixture, prepared_environment, real_protocol_child,
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepared_batch(prepared_environment, tmp_path):
    asr, manifest, _, settings = prepared_environment()
    app = LibraryApp(asr.library_root)
    app.create_workspace('Synthetic selected-stream recovery')
    media_id, media_job = _converted_batch_fixture(asr, tmp_path)
    reviewed = asr.review_media_batch(media_id)
    identity = asr.prepare_media_batch(reviewed, manifest, settings)
    return app, asr, identity, manifest, media_job, reviewed


@pytest.mark.parametrize('route', ['direct', 'protected'])
@pytest.mark.parametrize('completed', [False, True], ids=['queued', 'completed'])
def test_res12_converted_asr_roundtrip(
        prepared_environment, real_protocol_child, tmp_path, monkeypatch, route, completed):
    app, asr, identity, manifest, media_job, reviewed = prepared_batch(
        prepared_environment, tmp_path)
    job = asr._job(identity)
    definition = asr.definition(identity)
    assert len(definition['inputs']) == len(reviewed.tracks) == 2
    assert [row['media_conversion']['stream_index']
            for row in definition['source_provenance']] == [1, 2]
    expected_inputs = {row['path']: row['sha256'] for row in definition['inputs']}
    assert {name: digest(job / name) for name in expected_inputs} == expected_inputs
    assert [row['media_conversion'] for row in definition['source_provenance']] == [
        track.receipt() for track in reviewed.tracks]
    # The converter and its output paths must not be required for recovery.
    shutil.rmtree(media_job)
    expected_outputs = None
    if completed:
        asr.run(identity, manifest, timeout=15)
        accepted = asr.completed(identity)
        assert accepted['output_count'] == 2
        expected_outputs = accepted['outputs']
    shutil.rmtree(manifest.parent)
    monkeypatch.setattr(service, 'review_runtime', lambda *a, **k:
                        pytest.fail('Recovery must not review or activate an ASR runtime.'))
    target = tmp_path / 'recovered library ü'
    if route == 'direct':
        archive = tmp_path / 'direct-backup'
        seal = create_backup(app, archive)
        verify_backup(archive, seal)
        restore_backup(archive, target, seal)
    else:
        sync = SyncService(app)
        password = 'Synthetic selected-stream recovery Ω'
        portable = tmp_path / 'protected'
        receipt = sync.publish(portable, 'Selected streams', None, password)
        assert receipt['encrypted']
        assert sync.inspect(portable, receipt['token'], password)['verified']
        assert sync.restore(portable, receipt['token'], target, password)['verified']
    restored = service.TranscriptionService(target)
    moved = restored._job(identity)
    assert restored.definition(identity) == definition
    assert {name: digest(moved / name) for name in expected_inputs} == expected_inputs
    assert {name: digest(job / name) for name in expected_inputs} == expected_inputs
    assert not media_job.exists() and not manifest.exists()
    assert not (target / media_job.relative_to(app.root)).exists()
    if completed:
        accepted = restored.completed(identity)
        assert accepted['historical'] is True
        assert accepted['runtime_current_verified'] is False
        assert accepted['outputs'] == expected_outputs
        assert Path(accepted['job_root']) == moved
        for row in accepted['outputs']:
            assert digest(Path(accepted['results_root']) / row['path']) == row['sha256']
    else:
        assert not (moved / 'execution.json').exists()
    again = tmp_path / 'second-backup'
    verify_backup(again, create_backup(LibraryApp(target), again))


@pytest.mark.parametrize('change', ['receipt-sha', 'receipt-profile', 'owned-pcm',
                                    'receipt-frames', 'coherent-rate',
                                    'coherent-channels', 'coherent-bits'])
def test_res12_converted_asr_invalid_data_cannot_enter_backup(
        prepared_environment, tmp_path, change):
    app, asr, identity, _, media_job, _ = prepared_batch(prepared_environment, tmp_path)
    job = asr._job(identity)
    definition = asr.definition(identity)
    source = job / definition['inputs'][0]['path']
    shutil.rmtree(media_job)
    if change == 'owned-pcm':
        raw = source.read_bytes()
        source.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    else:
        receipt = definition['source_provenance'][0]['media_conversion']
        output = receipt['output']
        if change == 'receipt-sha':
            output['sha256'] = '0' * 64
        elif change == 'receipt-profile':
            output['sample_rate'] *= 2
        elif change == 'receipt-frames':
            output['decoded_frames'] += 1
        elif change == 'coherent-rate':
            receipt['preset']['sample_rate'] = output['sample_rate'] = 32000
        elif change == 'coherent-channels':
            receipt['preset']['channels'] = output['channels'] = 2
        else:
            receipt['preset']['pcm_bits'] = output['pcm_bits'] = 24
            output['codec'] = 'pcm_s24le'
        atomic_json(job / 'job.json', definition)
    with pytest.raises(ValueError):
        asr.definition(identity)
    before = (job / 'job.json').read_bytes(), source.read_bytes()
    target = tmp_path / 'rejected-backup'
    with pytest.raises(ValueError):
        create_backup(app, target)
    assert not target.exists()
    assert ((job / 'job.json').read_bytes(), source.read_bytes()) == before

def test_res12_converted_asr_stop_after_pcm_check(
        prepared_environment, tmp_path, monkeypatch):
    from carr_library import transcription_media
    app, asr, identity, _, media_job, _ = prepared_batch(prepared_environment, tmp_path)
    shutil.rmtree(media_job)
    original = transcription_media.verify_retained_pcm
    stopped = False

    def stop_after(*args, **kwargs):
        nonlocal stopped
        original(*args, **kwargs)
        stopped = True

    monkeypatch.setattr(transcription_media, 'verify_retained_pcm', stop_after)
    job = asr._job(identity)
    before = (job / 'job.json').read_bytes()
    target = tmp_path / 'cancelled-backup'
    with pytest.raises(InterruptedError):
        create_backup(app, target, cancelled=lambda: stopped)
    assert stopped and not target.exists()
    assert (job / 'job.json').read_bytes() == before


def test_res12_converted_asr_same_bytes_replacement_rejected_before_pcm_parse(
        prepared_environment, tmp_path, monkeypatch):
    from carr_library import transcription_media
    _, asr, identity, _, media_job, _ = prepared_batch(prepared_environment, tmp_path)
    shutil.rmtree(media_job)
    original = transcription_media.verify_retained_pcm
    calls = []

    def replace_before(path, receipt, *, expected_identity=None):
        stage = path.with_suffix('.replacement')
        stage.write_bytes(path.read_bytes())
        stage.replace(path)
        calls.append(expected_identity)
        return original(path, receipt, expected_identity=expected_identity)

    monkeypatch.setattr(transcription_media, 'verify_retained_pcm', replace_before)
    with pytest.raises(RuntimeError, match='changed after'):
        asr.definition(identity)
    assert len(calls) == 1 and calls[0] is not None


def _asr_supervisor_crash(root, identity, manifest, boundary, trace):
    """Terminate the real supervisor only after its synthetic worker has exited."""
    from dataclasses import replace
    import os
    import sys
    from carr_library.audio import capture_process

    review = service.review_runtime
    start = capture_process.start_owned_process

    def reviewed(*args, **kwargs):
        return replace(review(*args, **kwargs), interpreter=Path(sys.executable))

    def traced(*args, **kwargs):
        with open(trace, 'ab') as stream:
            stream.write(b'launch\n')
            stream.flush()
            os.fsync(stream.fileno())
        return start(*args, **kwargs)

    service.review_runtime = reviewed
    capture_process.start_owned_process = traced
    asr = service.TranscriptionService(root)
    state = asr._state

    def crash(job, name, run_id, **kwargs):
        if name == 'complete':
            if boundary == 'before':
                os._exit(73)
            state(job, name, run_id, **kwargs)
            os._exit(73)
        return state(job, name, run_id, **kwargs)

    asr._state = crash
    asr.run(identity, manifest, timeout=30)
    os._exit(74)


@pytest.mark.parametrize('route', ['direct', 'protected'])
@pytest.mark.parametrize('boundary', ['before', 'after'])
def test_res12_asr_supervisor_commit_process_death(
        prepared_environment, tmp_path, monkeypatch, route, boundary):
    """Distinguish a worker receipt from a supervisor-accepted transcript."""
    from multiprocessing import get_context
    from carr_library.audio.jobs import read_json
    from carr_library.audio import capture_process

    app, asr, identity, manifest, media_job, _ = prepared_batch(
        prepared_environment, tmp_path)
    job = asr._job(identity)
    definition = asr.definition(identity)
    inputs = {row['path']: row['sha256'] for row in definition['inputs']}
    shutil.rmtree(media_job)
    trace = tmp_path / 'asr-launches.txt'
    worker = get_context('spawn').Process(
        target=_asr_supervisor_crash,
        args=(asr.library_root, identity, manifest, boundary, trace))
    worker.start()
    try:
        worker.join(60)
        assert not worker.is_alive(), 'supervisor did not reach the commit boundary'
        assert worker.exitcode == 73
    finally:
        if worker.is_alive():
            worker.kill()
        worker.join()
        worker.close()
    assert trace.read_bytes() == b'launch\n'
    state = read_json(job / 'execution.json')
    assert state['state'] == ('running' if boundary == 'before' else 'complete')
    receipt_path = job / 'logs/completion-v1.json'
    receipt = read_json(receipt_path)['payload']
    assert receipt['run_id'] == state['run_id']
    assert len(receipt['outputs']) == 2
    result_dir = Path(receipt['results_root'])
    outputs = {(result_dir / row['path']).relative_to(job).as_posix(): row['sha256']
               for row in receipt['outputs']}
    assert {name: digest(job / name) for name in outputs} == outputs
    records = {name: digest(job / name) for name in (
        'job.json', 'job_config.json', 'job_status.json', 'execution.json',
        'logs/completion-v1.json')}

    shutil.rmtree(manifest.parent)

    def forbidden(*args, **kwargs):
        pytest.fail('A saved receipt or restore must not activate a runtime or launch a worker.')

    monkeypatch.setattr(service, 'review_runtime', forbidden)
    monkeypatch.setattr(capture_process, 'start_owned_process', forbidden)
    target = tmp_path / 'recovered supervisor ü'
    if route == 'direct':
        archive = tmp_path / 'crash-backup'
        seal = create_backup(app, archive)
        verify_backup(archive, seal)
        restore_backup(archive, target, seal)
    else:
        sync = SyncService(app)
        password = 'Synthetic supervisor crash Ω'
        portable = tmp_path / 'protected-crash'
        token = sync.publish(portable, 'Supervisor crash', None, password)['token']
        assert sync.restore(portable, token, target, password)['verified']
    restored = service.TranscriptionService(target)
    moved = restored._job(identity)
    assert restored.definition(identity) == definition
    expected = {**inputs, **outputs, **records}
    assert {name: digest(moved / name) for name in expected} == expected
    assert {name: digest(job / name) for name in expected} == expected
    for instance in (asr, restored):
        if boundary == 'before':
            # Durable worker data is retained, but is not falsely certified.
            with pytest.raises(ValueError, match='No successfully completed'):
                instance.completed(identity)
        else:
            for _ in range(2):
                accepted = instance.completed(identity)
                assert accepted['outputs'] == receipt['outputs']
                assert accepted['historical'] is True
                assert accepted['runtime_current_verified'] is False
    assert trace.read_bytes() == b'launch\n'
    assert not manifest.exists() and not media_job.exists()
    again = tmp_path / 'rebackup-crash'
    verify_backup(again, create_backup(LibraryApp(target), again))


_ARCHIVAL_RECORDS = (
    'job_config.json', 'job_status.json', 'execution.json',
    'settings_live.json', 'logs/completion-v1.json',
)


@pytest.mark.parametrize('name', _ARCHIVAL_RECORDS)
@pytest.mark.parametrize('boundary', ['before', 'after'])
def test_res12_asr_archival_controlled_failure_restores_live_records(
        tmp_path, monkeypatch, name, boundary):
    import errno

    library = tmp_path / 'library'
    library.mkdir()
    asr = service.TranscriptionService(library)
    job = tmp_path / 'archive test'
    (job / 'logs').mkdir(parents=True)
    for record in _ARCHIVAL_RECORDS:
        atomic_json(job / record, {'synthetic_record': record})
    before = {record: digest(job / record) for record in _ARCHIVAL_RECORDS}
    move = service.publish_noreplace

    def fault(source, destination, **kwargs):
        if source == job / name:
            if boundary == 'after':
                move(source, destination, **kwargs)
            raise OSError(errno.ENOSPC, 'synthetic ASR archival publication error')
        return move(source, destination, **kwargs)

    monkeypatch.setattr(service, 'publish_noreplace', fault)
    with pytest.raises(OSError) as exc:
        asr._archive_execution(job)
    assert exc.value.errno == errno.ENOSPC
    assert {record: digest(job / record) for record in _ARCHIVAL_RECORDS} == before
    assert not list((job / 'history').iterdir())


def test_res12_asr_archival_does_not_replace_conflicting_live_record(tmp_path, monkeypatch):
    import errno

    library = tmp_path / 'library'
    library.mkdir()
    asr = service.TranscriptionService(library)
    job = tmp_path / 'archive conflict'
    (job / 'logs').mkdir(parents=True)
    for record in _ARCHIVAL_RECORDS:
        atomic_json(job / record, {'synthetic_record': record})
    before = {record: digest(job / record) for record in _ARCHIVAL_RECORDS}
    move = service.publish_noreplace

    def fault(source, destination, **kwargs):
        move(source, destination, **kwargs)
        if source == job / 'job_status.json':
            atomic_json(source, {'new': 'competing live record'})
            raise OSError(errno.ENOSPC, 'synthetic ASR archival publication error')

    monkeypatch.setattr(service, 'publish_noreplace', fault)
    with pytest.raises(OSError) as exc:
        asr._archive_execution(job)
    assert exc.value.errno == errno.ENOSPC
    assert service._read_json_snapshot(job / 'job_status.json')[0] == {'new': 'competing live record'}
    history = list((job / 'history').iterdir())
    assert len(history) == 1
    assert digest(history[0] / 'job_status.json') == before['job_status.json']
    assert {record: digest(job / record) for record in _ARCHIVAL_RECORDS
            if record != 'job_status.json'} == {record: value for record, value in before.items()
                                               if record != 'job_status.json'}
    assert any('rollback also failed' in note for note in exc.value.__notes__)


@pytest.mark.parametrize('boundary', ['before', 'after'])
def test_res12_asr_failed_restart_archival_preserves_accepted_transcript(
        prepared_environment, real_protocol_child, tmp_path, monkeypatch, boundary):
    import errno

    app, asr, identity, manifest, media_job, _ = prepared_batch(
        prepared_environment, tmp_path)
    shutil.rmtree(media_job)
    asr.run(identity, manifest, timeout=15)
    accepted = asr.completed(identity)
    job = asr._job(identity)
    before = {record: digest(job / record) for record in _ARCHIVAL_RECORDS
              if (job / record).is_file()}
    move = service.publish_noreplace

    def fault(source, destination, **kwargs):
        if source == job / 'execution.json':
            if boundary == 'after':
                move(source, destination, **kwargs)
            raise OSError(errno.ENOSPC, 'synthetic ASR archival publication error')
        return move(source, destination, **kwargs)

    monkeypatch.setattr(service, 'publish_noreplace', fault)
    with pytest.raises(OSError) as exc:
        asr.run(identity, manifest, timeout=15)
    assert exc.value.errno == errno.ENOSPC
    assert {record: digest(job / record) for record in before} == before
    assert asr.completed(identity)['run_id'] == accepted['run_id']
    assert asr.completed(identity)['outputs'] == accepted['outputs']
    archive = tmp_path / 'archive-failure-backup'
    verify_backup(archive, create_backup(app, archive))



def _asr_restart_archival_process_death(root, identity, manifest, name, boundary):
    """Stop the actual restart supervisor before any new ASR launch."""
    from dataclasses import replace
    import os
    import sys
    from carr_library.audio import capture_process

    asr = service.TranscriptionService(root)
    job = asr._job(identity)
    review = service.review_runtime
    move = service.publish_noreplace

    def reviewed(*args, **kwargs):
        return replace(review(*args, **kwargs), interpreter=Path(sys.executable))

    def crash(source, destination, **kwargs):
        if source == job / name:
            if boundary == 'after':
                move(source, destination, **kwargs)
            os._exit(73)
        return move(source, destination, **kwargs)

    def unexpected_launch(*args, **kwargs):
        os._exit(75)

    service.review_runtime = reviewed
    service.publish_noreplace = crash
    capture_process.start_owned_process = unexpected_launch
    asr.run(identity, manifest, timeout=30)
    os._exit(74)


@pytest.mark.parametrize('name', ['job_config.json', 'job_status.json', 'execution.json',
                                  'logs/completion-v1.json'])
@pytest.mark.parametrize('boundary', ['before', 'after'])
@pytest.mark.parametrize('first_access', ['reopen', 'backup'])
def test_res12_asr_restart_archival_process_death_preserves_accepted_result(
        prepared_environment, real_protocol_child, tmp_path, monkeypatch, name, boundary,
        first_access):
    """An interrupted restart cannot revoke accepted output or require ASR."""
    from multiprocessing import get_context
    from carr_library.audio import capture_process

    app, asr, identity, manifest, media_job, _ = prepared_batch(
        prepared_environment, tmp_path)
    shutil.rmtree(media_job)
    asr.run(identity, manifest, timeout=15)
    accepted = asr.completed(identity)
    job = asr._job(identity)
    definition = asr.definition(identity)
    inputs = {row['path']: row['sha256'] for row in definition['inputs']}
    result_root = Path(accepted['results_root'])
    outputs = {(result_root / row['path']).relative_to(job).as_posix(): row['sha256']
               for row in accepted['outputs']}
    worker = get_context('spawn').Process(
        target=_asr_restart_archival_process_death,
        args=(asr.library_root, identity, manifest, name, boundary))
    worker.start()
    try:
        worker.join(60)
        assert not worker.is_alive(), 'supervisor did not reach archival boundary'
        assert worker.exitcode == 73, 'must stop before a new worker launches'
    finally:
        if worker.is_alive():
            worker.kill()
        worker.join()
        worker.close()
    assert {name: digest(job / name) for name in {**inputs, **outputs}} == {
        **inputs, **outputs}
    shutil.rmtree(manifest.parent)

    def forbidden(*args, **kwargs):
        pytest.fail('Recovery must not review or activate an ASR runtime.')

    monkeypatch.setattr(service, 'review_runtime', forbidden)
    monkeypatch.setattr(capture_process, 'start_owned_process', forbidden)
    reopened = service.TranscriptionService(asr.library_root)
    archive = tmp_path / 'archival-crash-backup'
    if first_access == 'backup':
        seal = create_backup(app, archive)
        verify_backup(archive, seal)
    recovered = reopened.completed(identity)
    assert recovered['run_id'] == accepted['run_id']
    assert recovered['outputs'] == accepted['outputs']
    assert reopened.completed(identity)['completion_sha256'] == accepted['completion_sha256']
    assert not (job / service._ARCHIVE_INTENT).exists()
    if first_access == 'reopen':
        seal = create_backup(app, archive)
        verify_backup(archive, seal)
    target = tmp_path / 'archival crash restored ü'
    restore_backup(archive, target, seal)
    restored = service.TranscriptionService(target)
    assert restored.completed(identity)['outputs'] == accepted['outputs']
    assert {name: digest(restored._job(identity) / name)
            for name in {**inputs, **outputs}} == {**inputs, **outputs}


def _asr_archival_recovery_process_death(root, identity, name, boundary):
    """Interrupt the real completed() recovery while it returns an owned record."""
    import os
    from carr_library.audio import capture_process

    asr = service.TranscriptionService(root)
    job = asr._job(identity)
    move = service.publish_noreplace

    def crash(source, destination, **kwargs):
        if destination == job / name:
            if boundary == 'after':
                move(source, destination, **kwargs)
            os._exit(73)
        return move(source, destination, **kwargs)

    def unexpected_runtime(*args, **kwargs):
        os._exit(75)

    service.publish_noreplace = crash
    service.review_runtime = unexpected_runtime
    capture_process.start_owned_process = unexpected_runtime
    asr.completed(identity)
    os._exit(74)


@pytest.mark.parametrize('name', ['logs/completion-v1.json', 'job_config.json'])
@pytest.mark.parametrize('boundary', ['before', 'after'])
@pytest.mark.parametrize('next_access', ['reopen', 'backup'])
def test_res12_asr_second_process_death_during_archival_recovery(
        prepared_environment, real_protocol_child, tmp_path, monkeypatch, name,
        boundary, next_access):
    """Two process deaths cannot lose the previous accepted result or launch ASR."""
    from multiprocessing import get_context
    from carr_library.audio import capture_process

    def expect_crash(target, args):
        worker = get_context('spawn').Process(target=target, args=args)
        worker.start()
        try:
            worker.join(60)
            assert not worker.is_alive(), 'child did not reach the crash boundary'
            assert worker.exitcode == 73, 'must stop at the specified publication'
        finally:
            if worker.is_alive():
                worker.kill()
            worker.join()
            worker.close()

    app, asr, identity, manifest, media_job, _ = prepared_batch(
        prepared_environment, tmp_path)
    shutil.rmtree(media_job)
    asr.run(identity, manifest, timeout=15)
    accepted = asr.completed(identity)
    job = asr._job(identity)
    definition = asr.definition(identity)
    records = {record: digest(job / record) for record in service._ARCHIVE_NAMES
               if (job / record).is_file()}
    assert name in records
    inputs = {row['path']: row['sha256'] for row in definition['inputs']}
    result_root = Path(accepted['results_root'])
    outputs = {(result_root / row['path']).relative_to(job).as_posix(): row['sha256']
               for row in accepted['outputs']}
    expect_crash(_asr_restart_archival_process_death,
                 (asr.library_root, identity, manifest, 'logs/completion-v1.json', 'after'))
    marker = job / service._ARCHIVE_INTENT
    assert marker.is_file()
    marker_hash = digest(marker)
    shutil.rmtree(manifest.parent)
    expect_crash(_asr_archival_recovery_process_death,
                 (asr.library_root, identity, name, boundary))
    assert marker.is_file() and digest(marker) == marker_hash
    assert (job / name).is_file() == (boundary == 'after')
    assert {record: digest(job / record) for record in {**inputs, **outputs}} == {
        **inputs, **outputs}

    def forbidden(*args, **kwargs):
        pytest.fail('Repeated recovery must not review or activate an ASR runtime.')

    monkeypatch.setattr(service, 'review_runtime', forbidden)
    monkeypatch.setattr(capture_process, 'start_owned_process', forbidden)
    reopened = service.TranscriptionService(asr.library_root)
    archive = tmp_path / 'second-crash-backup'
    if next_access == 'backup':
        seal = create_backup(app, archive)
        verify_backup(archive, seal)
    recovered = reopened.completed(identity)
    assert recovered['run_id'] == accepted['run_id']
    assert recovered['completion_sha256'] == accepted['completion_sha256']
    assert recovered['outputs'] == accepted['outputs']
    assert {record: digest(job / record) for record in records} == records
    assert not marker.exists()
    assert reopened.completed(identity)['completion_sha256'] == accepted['completion_sha256']
    if next_access == 'reopen':
        seal = create_backup(app, archive)
        verify_backup(archive, seal)
    target = tmp_path / 'second crash restored ü'
    restore_backup(archive, target, seal)
    restored = service.TranscriptionService(target)
    assert restored.completed(identity)['outputs'] == accepted['outputs']
    assert {record: digest(restored._job(identity) / record)
            for record in {**inputs, **outputs}} == {**inputs, **outputs}
    assert not (restored._job(identity) / service._ARCHIVE_INTENT).exists()
