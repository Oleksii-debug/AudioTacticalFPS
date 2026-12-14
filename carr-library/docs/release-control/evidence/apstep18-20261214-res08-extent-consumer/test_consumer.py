"""Two-item ordinary converter, late extent Stop and primary/cleanup settlement."""
import errno
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import threading
import wave

import pytest
from carr_library.application import LibraryApp
from carr_library.audio import media_conversion as store, media_worker as worker
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio.media_types import ConversionAllowance, ConversionPreset, MediaChoice
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceCancelled, ResourceLimits


def wav(path, value):
    with wave.open(str(path), 'wb') as out:
        out.setparams((1, 2, 24000, 0, 'NONE', ''))
        out.writeframes(struct.pack('<h', value) * 4800)
    return path


@pytest.mark.parametrize('fault', ['restore-stop', 'read-stop', 'read-failure'])
@pytest.mark.parametrize('cleanup', ['normal', 'remove-error'])
def test_extent_stop_and_cleanup_survive_reopen(tmp_path, monkeypatch, fault, cleanup):
    app = LibraryApp(tmp_path / 'Бібліотека Ω')
    app.create_workspace('Synthetic two-item media recovery')
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256 * 1024**2, min_free_disk_bytes=0))
    ffmpeg = resolve_ffmpeg()
    assert ffmpeg is not None
    service = MediaConversionService(app.root, ffmpeg=ffmpeg, broker=broker)
    inputs = [wav(tmp_path / 'Перший Ω.wav', 1000), wav(tmp_path / 'Другий Ω.wav', 3000)]
    originals = [p.read_bytes() for p in inputs]
    preset = ConversionPreset(sample_rate=24000, channels=1)
    job_id = service.prepare([MediaChoice(i, i.streams[0].index, preset)
        for i in service.inspect(inputs)], allowance=ConversionAllowance(disk_bytes=32 * 1024**2))
    job = service.root / job_id
    retained = [job / row['retained'] for row in service.definition(job_id)['inputs']]
    original_definition = (job / 'definition.json').read_bytes()
    event = threading.Event()
    read_error = OSError(errno.EIO, 'controlled retained header read failure')
    restore_error = OSError(errno.EIO, 'controlled reader restoration failure')
    remove_error = PermissionError(errno.EACCES, 'controlled private work cleanup failure')
    convert, check_extent, recipe, runner = (worker.convert_item, worker.check_declared_extent,
        worker.lossless_pcm_recipe, worker._run)
    rmtree = store.shutil.rmtree
    active = [None]
    stages, restores, recipe_after, process_after, encoded = [], [], [], [], []
    boundary = [False]

    class RestoreStream:
        def __init__(self, stream):
            self.stream = stream
            self.position = stream.tell()
            assert self.position > 0
        def tell(self):
            return self.stream.tell()
        def fileno(self):
            return self.stream.fileno()
        def read(self, size):
            value = self.stream.read(size)
            if fault == 'read-stop':
                event.set()
            elif fault == 'read-failure':
                raise read_error
            return value
        def seek(self, offset):
            value = self.stream.seek(offset)
            if offset == self.position:
                restores.append(offset)
                boundary[0] = True
                if fault == 'restore-stop':
                    event.set()
                else:
                    raise restore_error
            return value

    def extent(stream, container, **kwargs):
        if active[0] == 2 and not restores:
            return check_extent(RestoreStream(stream), container, **kwargs)
        return check_extent(stream, container, **kwargs)
    def observed_recipe(*args, **kwargs):
        if active[0] == 2 and boundary[0]:
            recipe_after.append(True)
        return recipe(*args, **kwargs)
    def observed_run(*args, **kwargs):
        if active[0] == 2 and boundary[0]:
            process_after.append(True)
        return runner(*args, **kwargs)
    def observed_convert(job_path, definition, row, stage, ffmpeg, **kwargs):
        active[0] = row['index']
        if active[0] == 2:
            stages.append(stage)
        try:
            result = convert(job_path, definition, row, stage, ffmpeg, **kwargs)
            encoded.append(row['index'])
            return result
        finally:
            active[0] = None
    def observed_remove(path, *args, **kwargs):
        if cleanup == 'remove-error' and Path(path) in stages:
            raise remove_error
        return rmtree(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(worker, 'check_declared_extent', extent)
        patch.setattr(worker, 'lossless_pcm_recipe', observed_recipe)
        patch.setattr(worker, '_run', observed_run)
        patch.setattr(worker, 'convert_item', observed_convert)
        patch.setattr(store.shutil, 'rmtree', observed_remove)
        with pytest.raises(Exception) as caught:
            service.run(job_id, cancelled=event.is_set)
    error = caught.value
    chain = [error]
    while chain[-1].__cause__ is not None:
        chain.append(chain[-1].__cause__)
    primary = chain[-1]
    result = service.verify(job_id)
    first_dir = job / 'results/000001'
    first_audio = first_dir / result['outputs'][0]['path']
    first_bytes = first_audio.read_bytes()
    first_receipt = (first_dir / 'receipt.json').read_bytes()
    assert result['completed'] == 1 and not (job / 'results/000002').exists()
    assert encoded == [1] and len(stages) == len(restores) == 1
    assert stages[0].exists() is (cleanup == 'remove-error')
    assert broker.snapshot()['leases'] == []
    assert not process_after
    assert [p.read_bytes() for p in inputs] == [p.read_bytes() for p in retained] == originals
    # The new ordinary application and service must use the persisted job, not
    # an in-memory result or the original paths.
    del service, app
    reopened_app = LibraryApp(job.parent.parent)
    reopened = MediaConversionService(reopened_app.root, ffmpeg=ffmpeg, broker=broker)
    assert reopened.verify(job_id) == result
    resumed = []
    def resume_convert(job_path, definition, row, *args, **kwargs):
        resumed.append(row['index'])
        return convert(job_path, definition, row, *args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(worker, 'convert_item', resume_convert)
        assert reopened.run(job_id)['completed'] == 2
    final = reopened.verify(job_id)
    assert final['status'] == 'complete' and resumed == [2]
    assert (job / 'definition.json').read_bytes() == original_definition
    assert first_audio.read_bytes() == first_bytes
    assert (first_dir / 'receipt.json').read_bytes() == first_receipt
    output = reopened.export(job_id, tmp_path / 'Готовий Ω експорт')
    for row in final['outputs']:
        assert sha256((output / row['path']).read_bytes()).hexdigest() == row['sha256']
    assert [p.read_bytes() for p in inputs] == [p.read_bytes() for p in retained] == originals
    assert stages[0].exists() is (cleanup == 'remove-error')
    assert broker.snapshot()['leases'] == []
    notes = getattr(primary, '__notes__', ())
    print(json.dumps({'fault':fault,'cleanup':cleanup,'error':type(error).__name__,
        'primary':type(primary).__name__,'primary_message':str(primary),
        'cause_types':[type(e).__name__ for e in chain],
        'status_before_resume':result['status'],'recipe_after':len(recipe_after),
        'process_after':len(process_after),'notes':list(notes),'resume':resumed,
        'first_sha256':sha256(first_bytes).hexdigest(),'final_count':final['completed'],
        'originals_intact':True,'leases':0}, ensure_ascii=False))
    # Assertions after the independently observed recovery: the original
    # implementation must fail the exact boundary/primary contract, not setup.
    assert not recipe_after
    if fault == 'read-failure':
        assert error is read_error and result['status'] == 'failed'
    else:
        assert isinstance(error, InterruptedError)
        assert isinstance(primary, (InterruptedError, ResourceCancelled))
        assert 'stopped' in str(primary).lower() or 'cancelled' in str(primary).lower()
        assert result['status'] == 'cancelled'
    assert any('Media reader position restoration also failed: OSError' in n for n in notes) is (fault != 'restore-stop')
    assert any('Media conversion cleanup also failed (errno=' + str(errno.EACCES) + ')' in n for n in notes) is (cleanup == 'remove-error')
