"""Bounded installed preparation/reprepare: synthetic runtime, real owned PCM."""
from hashlib import sha256
from pathlib import Path
from threading import Event
import shutil
import pytest
from carr_library import transcription_media as media, transcription_service as service
from carr_library.transcription_receipt import validate_settings
from tests.test_res07_input_batch import _saved_conversion
from tests.storage.legacy_transcription_fixture import current_runtime


def inventory(root):
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file() and not p.name.endswith('.lock')}


def test_prepare_reopen_reprepare_after_review_stop(tmp_path, monkeypatch):
    library = tmp_path / 'бібліотека'
    library.mkdir()
    app = service.TranscriptionService(library)
    job_id, converter = _saved_conversion(app, tmp_path)
    batch = app.review_media_batch(job_id)
    original = inventory(converter)
    runtime = current_runtime(tmp_path / 'runtime')
    settings = validate_settings({'language':'uk'})
    stopped = Event()
    original_read = media.read_definition
    reads = []
    def observed(path):
        value = original_read(path)
        reads.append(path)
        if len(reads) == 2:
            stopped.set()
        return value
    with monkeypatch.context() as patch:
        patch.setattr(media, 'read_definition', observed)
        with pytest.raises(InterruptedError, match='stopped'):
            app.prepare_media_batch(batch, runtime, settings, cancelled=stopped.is_set)
    assert stopped.is_set() and len(reads) == 2
    assert not app.root.exists() and inventory(converter) == original
    assert app.review_media_batch(job_id) == batch
    identity = app.prepare_media_batch(batch, runtime, settings)
    job = app._job(identity)
    definition = app.definition(identity)
    assert [r['media_conversion']['stream_index'] for r in definition['source_provenance']] == [1,2]
    for track,row in zip(batch.tracks,definition['inputs']):
        assert (job/row['path']).read_bytes() == track.path.read_bytes()
    assert inventory(converter) == original
    assert not (job/'execution.json').exists()
    assert not (job/'completion-v1.json').exists()
    saved = inventory(job)
    shutil.rmtree(converter)
    relocated = tmp_path / 'перенесена бібліотека'
    library.rename(relocated)
    reopened = service.TranscriptionService(relocated)
    assert reopened.jobs() == ({'id':identity,'title':definition['title'],'inputs':2},)
    assert reopened.definition(identity) == definition
    assert inventory(reopened._job(identity)) == saved
    repeated = reopened.prepare(None,runtime,settings,retained_job_id=identity)
    after = reopened.definition(repeated)
    assert repeated != identity
    assert after['inputs'] == definition['inputs'] and after['source_provenance'] == definition['source_provenance']
    assert after['model_sha256'] == definition['model_sha256']
    assert after['runtime_manifest_sha256'] == definition['runtime_manifest_sha256']
    assert not (reopened._job(repeated)/'execution.json').exists()
    assert not (reopened._job(repeated)/'completion-v1.json').exists()
    assert reopened.definition(identity) == definition
    assert inventory(reopened._job(identity)) == saved
