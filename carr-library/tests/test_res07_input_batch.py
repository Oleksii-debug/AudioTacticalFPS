"""Large, valid synthetic PCM inventory; no model or inference is used."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import wave

import pytest
from carr_library import transcription_service as service, transcription_state as state
from carr_library.transcription_receipt import DEFAULT_SETTINGS


def _wav(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(struct.pack('<h', value) * 160)


@pytest.fixture
def batch(tmp_path):
    roots = [tmp_path / 'джерела', tmp_path / 'Study']
    for i in range(1000):
        _wav(roots[i // 500] / f'група-{i % 5}' / f'clip-{i:04d}.wav', i)
    return roots


def test_maximum_pcm_inventory_and_one_extra(batch):
    rows = service.selected_inputs(batch)
    assert len(rows) == state.MAX_INPUTS == 1000
    assert len({str(row[0]) for row in rows}) == 1000
    assert {root: sum(row[1] == root for row in rows) for root in batch} == dict.fromkeys(batch, 500)
    assert sum(row[3] for row in rows) == 364000
    for path, _, _, _, _ in rows:
        with wave.open(str(path), 'rb') as stream:
            assert (stream.getnchannels(), stream.getsampwidth(), stream.getframerate(), stream.getnframes()) == (1, 2, 16000, 160)
    _wav(batch[1] / 'extra.wav', 1000)
    with pytest.raises(ValueError, match='budget'):
        service.selected_inputs(batch)


def test_relocated_pcm_inventory_rejects_same_size_change_and_recovers(batch, tmp_path):
    rows = service.selected_inputs(batch)
    identity = 'd' * 32
    job = tmp_path / 'first-library' / identity
    inputs, origins, roots = [], [], {}
    for path, root, relative, size, _ in rows:
        owned_root = roots.setdefault(str(root), 'inputs/root-' + str(len(roots)))
        owned = owned_root + '/' + relative
        destination = job / owned
        destination.parent.mkdir(parents=True, exist_ok=True)
        # Fixture creation only. Production preparation/publishing has separate tests.
        shutil.copyfile(path, destination)
        checksum = sha256(path.read_bytes()).hexdigest()
        inputs.append(dict(path=owned, root=owned_root, relative=relative, bytes=size, sha256=checksum))
        origins.append(dict(path=str(path), root=str(root), relative=relative, bytes=size, sha256=checksum))
    value = dict(schema=state.SCHEMA, id=identity, title='Синтетичний PCM',
                 created='2026-11-30T00:00:00+00:00', settings=dict(DEFAULT_SETTINGS),
                 runtime_manifest_sha256='b'*64, model_sha256='c'*64,
                 inputs=inputs, source_provenance=origins)
    (job / 'job.json').write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    assert state.read_definition(job) == value
    assert all(sha256(Path(row['path']).read_bytes()).hexdigest() == row['sha256'] for row in origins)
    for root in batch:
        root.rename(root.with_name(root.name + '-offline'))
    moved = tmp_path / 'друга-бібліотека' / identity
    moved.parent.mkdir()
    job.rename(moved)
    assert not Path(origins[0]['path']).exists()
    assert state.read_definition(moved) == value
    target = moved / inputs[500]['path']
    original = target.read_bytes()
    target.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    with pytest.raises(ValueError, match='content check'):
        state.read_definition(moved)
    target.write_bytes(original)
    assert state.read_definition(moved) == value
    assert len(list((moved / 'inputs').rglob('*.wav'))) == 1000


def _saved_conversion(app, tmp_path):
    """Existing converter schema and real retained PCM, no ASR inference."""
    from carr_library.audio import media_types as mt
    from carr_library.audio.jobs import atomic_json
    from carr_library.audio.media_conversion import MediaConversionService
    job_id = 'e' * 32
    job = app.library_root / mt.DIRECTORY / job_id
    (job / 'inputs').mkdir(parents=True)
    (job / 'results').mkdir()
    preset = mt.ConversionPreset(sample_rate=16000, channels=1).to_dict()
    processor = dict(ffmpeg_sha256='1' * 64, ffprobe_sha256='2' * 64)
    rows = []
    for index in (1, 2):
        name = f'Доріжка-{index}.mov'
        original = b'Synthetic container identity ' + bytes([index])
        retained = f'inputs/{index:06d}.media'
        (job / retained).write_bytes(original)
        rows.append(dict(index=index, name=name, origin=str(tmp_path / name), retained=retained,
            bytes=len(original), sha256=sha256(original).hexdigest(), container='mov', has_video=True,
            streams=[mt.AudioStream(i, 'aac', 16000, 1).to_dict() for i in (1, 2)],
            stream_index=index, preset=preset))
    definition = dict(schema='carr-media-conversion/1', id=job_id, title='Selected streams',
        created='2026-12-07T00:00:00+00:00', processor=processor,
        allowance=mt.ConversionAllowance().to_dict(), inputs=rows)
    atomic_json(job / 'definition.json', mt.validate_definition(definition))
    conversion = MediaConversionService(app.library_root)
    conversion._save(job, definition, 'complete', len(rows), 'f' * 32, 'Verified synthetic fixtures')
    for row in rows:
        directory = job / 'results' / f"{row['index']:06d}"
        directory.mkdir()
        target = directory / mt.output_name(row)
        _wav(target, row['index'])
        raw = target.read_bytes()
        receipt = dict(schema='carr-media-output/1', job=job_id,
            definition_sha256=mt.digest(definition), index=row['index'],
            source={name: row[name] for name in ('name', 'bytes', 'sha256')},
            stream_index=row['stream_index'], preset=preset, processor=processor,
            output=dict(path=target.name, bytes=len(raw), sha256=sha256(raw).hexdigest(), codec='pcm_s16le',
                        sample_rate=16000, channels=1, pcm_bits=16, decoded_frames=160))
        atomic_json(directory / 'receipt.json', mt.validate_receipt(receipt, definition, row))
    return job_id, job


@pytest.mark.parametrize('boundary', ['job-resolution', 'initial-definition', 'initial-state',
                                     'verified-results', 'final-definition', 'final-state',
                                     'changed-final-definition', 'changed-final-state',
                                     'changed-final-definition-no-stop', 'changed-final-state-no-stop'])
def test_saved_media_review_settles_stop_before_next_observation_or_classification(tmp_path, monkeypatch, boundary):
    from contextlib import contextmanager
    from threading import Event
    from carr_library import transcription_media as media
    original_root = tmp_path / 'old-library'
    original_root.mkdir()
    old_app = service.TranscriptionService(original_root)
    job_id, old_job = _saved_conversion(old_app, tmp_path)
    library = tmp_path / 'перенесена бібліотека'
    original_root.rename(library)
    app = service.TranscriptionService(library)
    job = library / old_job.relative_to(original_root)
    expected = app.review_media_batch(job_id)
    assert [track.receipt()['stream_index'] for track in expected.tracks] == [1, 2]
    assert [track.receipt()['output']['decoded_frames'] for track in expected.tracks] == [160, 160]
    assert all(not Path(row['origin']).exists() for row in media.read_definition(job)['inputs'])
    def inventory():
        return {p: p.read_bytes() for p in job.rglob('*') if p.is_file() and not p.name.endswith('.lock')}
    original = inventory()
    stopped = Event()
    later = []
    counts = {}
    actual_job = media.MediaConversionService._job
    actual_current = media.MediaConversionService._current
    actual_lock = media.project_lock
    actual_definition = media.read_definition
    actual_state = media.read_json
    actual_results = media.verified_results
    actual_pcm = media.verify_retained_pcm
    changed = {}

    def note(name):
        if stopped.is_set():
            later.append(name)
        counts[name] = counts.get(name, 0) + 1

    def observed_job(instance, identity):
        note('job')
        result = actual_job(instance, identity)
        if boundary == 'job-resolution':
            stopped.set()
        return result

    def observed_current(instance):
        note('current')
        return actual_current(instance)

    @contextmanager
    def observed_lock(*args, **kwargs):
        note('lock')
        with actual_lock(*args, **kwargs) as result:
            yield result

    def replace_field(path, field, value):
        document = json.loads(path.read_bytes())
        document[field] = value
        path.write_text(json.dumps(document, ensure_ascii=False), encoding='utf-8')
        changed[path] = path.read_bytes()

    def observed_definition(path):
        note('definition')
        if boundary.startswith('changed-final-definition') and counts['definition'] == 2:
            replace_field(path / 'definition.json', 'title', 'Changed selected streams')
        result = actual_definition(path)
        if (boundary == 'initial-definition' and counts['definition'] == 1
                or boundary in ('final-definition', 'changed-final-definition') and counts['definition'] == 2):
            stopped.set()
        return result

    def observed_state(path, **kwargs):
        note('state')
        if boundary.startswith('changed-final-state') and counts['state'] == 2:
            replace_field(path, 'message', 'Changed checkpoint observation')
        result = actual_state(path, **kwargs)
        if (boundary == 'initial-state' and counts['state'] == 1
                or boundary in ('final-state', 'changed-final-state') and counts['state'] == 2):
            stopped.set()
        return result

    def observed_results(*args, **kwargs):
        note('results')
        result = actual_results(*args, **kwargs)
        if boundary == 'verified-results':
            stopped.set()
        return result

    def observed_pcm(*args, **kwargs):
        note('pcm')
        return actual_pcm(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(media.MediaConversionService, '_job', observed_job)
        patch.setattr(media.MediaConversionService, '_current', observed_current)
        patch.setattr(media, 'project_lock', observed_lock)
        patch.setattr(media, 'read_definition', observed_definition)
        patch.setattr(media, 'read_json', observed_state)
        patch.setattr(media, 'verified_results', observed_results)
        patch.setattr(media, 'verify_retained_pcm', observed_pcm)
        if boundary.endswith('-no-stop'):
            with pytest.raises(ValueError, match='batch changed'):
                app.review_media_batch(job_id, cancelled=stopped.is_set)
        else:
            with pytest.raises(InterruptedError, match='stopped'):
                app.review_media_batch(job_id, cancelled=stopped.is_set)
    assert stopped.is_set() == (not boundary.endswith('-no-stop'))
    assert later == []
    assert inventory() == {**original, **changed}
    assert not app.root.exists()
    for path in changed:
        path.write_bytes(original[path])
    assert app.review_media_batch(job_id) == expected
    assert inventory() == original
    assert not app.root.exists()
