"""Ordinary converter: retained COMM Stop plus reader and stage settlement."""
import errno
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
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


@pytest.mark.parametrize('kind', ['aiff', 'aifc'])
@pytest.mark.parametrize('cleanup', ['normal', 'remove-error'])
def test_res08_comm_stop_survives_reader_and_stage_settlement(tmp_path, monkeypatch, kind, cleanup):
    app = LibraryApp(tmp_path / 'Бібліотека Ω')
    app.create_workspace('Synthetic header settlement')
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256 * 1024**2, min_free_disk_bytes=0))
    ffmpeg = resolve_ffmpeg()
    assert ffmpeg is not None
    service = MediaConversionService(app.root, ffmpeg=ffmpeg, broker=broker)
    first = wav(tmp_path / 'Перший Ω.wav', 1000)
    pcm = wav(tmp_path / 'Джерело Ω.wav', 3000)
    second = tmp_path / 'Другий Ω.aiff'
    codec = 'pcm_s16be' if kind == 'aiff' else 'pcm_s16le'
    subprocess.run([str(ffmpeg), '-hide_banner', '-nostdin', '-v', 'error', '-n',
                    '-i', str(pcm), '-c:a', codec, '-f', 'aiff', str(second)], check=True, timeout=30)
    originals = [p.read_bytes() for p in (first, second)]
    assert originals[1][8:12] == (b'AIFF' if kind == 'aiff' else b'AIFC')
    comm = originals[1].index(b'COMM') + 8
    prefix_size = 18 if kind == 'aiff' else 22
    preset = ConversionPreset(sample_rate=24000, channels=1)
    job_id = service.prepare([MediaChoice(i, i.streams[0].index, preset)
        for i in service.inspect([first, second])], allowance=ConversionAllowance(disk_bytes=32 * 1024**2))
    job = service.root / job_id
    retained = [job / row['retained'] for row in service.definition(job_id)['inputs']]
    original_definition = (job / 'definition.json').read_bytes()
    event = threading.Event()
    restore_error = OSError(errno.EIO, 'controlled cursor restoration failure')
    forward_error = OSError(errno.EIO, 'controlled forward seek failure')
    forward_seeks = []
    remove_error = PermissionError(errno.EACCES, 'controlled stage removal failure')
    convert, extent, runner, recipe = worker.convert_item, worker.check_declared_extent, worker._run, worker.lossless_pcm_recipe
    rmtree = store.shutil.rmtree
    active, stages, triggered, restores, extra_reads, processes, recipes, encoded = [], [], [], [], [], [], [], []

    class Reader:
        def __init__(self, stream):
            self.stream = stream
            self.position = stream.tell()
            assert self.position == len(originals[1])

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def read(self, size):
            if event.is_set():
                extra_reads.append(size)
            pos = self.stream.tell()
            data = self.stream.read(size)
            if pos == comm and size == prefix_size and not triggered:
                triggered.append(pos)
                event.set()
            return data

        def seek(self, offset, *args):
            if event.is_set() and (args or offset != self.position):
                forward_seeks.append(offset)
                raise forward_error
            value = self.stream.seek(offset, *args)
            if not args and offset == self.position and event.is_set():
                restores.append(offset)
                raise restore_error
            return value

    def observed_extent(stream, container, **kwargs):
        if active == [2] and not triggered:
            return extent(Reader(stream), container, **kwargs)
        return extent(stream, container, **kwargs)

    def observed_convert(job_path, definition, row, stage, ffmpeg, **kwargs):
        active.append(row['index'])
        if row['index'] == 2:
            stages.append(stage)
        try:
            result = convert(job_path, definition, row, stage, ffmpeg, **kwargs)
            encoded.append(row['index'])
            return result
        finally:
            active.pop()

    def observed_run(*args, **kwargs):
        if active == [2] and event.is_set():
            processes.append(True)
        return runner(*args, **kwargs)

    def observed_recipe(*args, **kwargs):
        if active == [2] and event.is_set():
            recipes.append(True)
        return recipe(*args, **kwargs)

    def observed_remove(path, *args, **kwargs):
        if cleanup == 'remove-error' and Path(path) in stages:
            raise remove_error
        return rmtree(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(worker, 'check_declared_extent', observed_extent)
        patch.setattr(worker, 'convert_item', observed_convert)
        patch.setattr(worker, '_run', observed_run)
        patch.setattr(worker, 'lossless_pcm_recipe', observed_recipe)
        patch.setattr(store.shutil, 'rmtree', observed_remove)
        with pytest.raises(Exception) as caught:
            service.run(job_id, cancelled=event.is_set)
    error = caught.value
    chain = [error]
    while chain[-1].__cause__ is not None:
        chain.append(chain[-1].__cause__)
    primary = chain[-1]
    notes = getattr(primary, '__notes__', ())
    result = service.verify(job_id)
    first_dir = job / 'results/000001'
    first_audio = first_dir / result['outputs'][0]['path']
    before_audio, before_receipt = first_audio.read_bytes(), (first_dir / 'receipt.json').read_bytes()
    assert result['completed'] == 1 and not (job / 'results/000002').exists()
    assert len(triggered) == len(restores) == len(stages) == 1 and encoded == [1]
    assert stages[0].exists() is (cleanup == 'remove-error')
    assert not processes and not recipes
    assert broker.snapshot()['leases'] == []
    assert [p.read_bytes() for p in retained] == originals
    del app, service
    reopened_app = LibraryApp(job.parent.parent)
    reopened = MediaConversionService(reopened_app.root, ffmpeg=ffmpeg, broker=broker)
    assert reopened.verify(job_id) == result
    resumed = []

    def observed_resume(job_path, definition, row, *args, **kwargs):
        resumed.append(row['index'])
        return convert(job_path, definition, row, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(worker, 'convert_item', observed_resume)
        assert reopened.run(job_id)['completed'] == 2
    final = reopened.verify(job_id)
    assert final['status'] == 'complete' and resumed == [2]
    assert first_audio.read_bytes() == before_audio and (first_dir / 'receipt.json').read_bytes() == before_receipt
    assert (job / 'definition.json').read_bytes() == original_definition
    output = reopened.export(job_id, tmp_path / 'Готовий Ω експорт')
    for row in final['outputs']:
        assert sha256((output / row['path']).read_bytes()).hexdigest() == row['sha256']
    assert [p.read_bytes() for p in (first, second)] == [p.read_bytes() for p in retained] == originals
    assert stages[0].exists() is (cleanup == 'remove-error') and broker.snapshot()['leases'] == []
    # Distinguish cancellation from secondary errors, after proving recovery.
    print(kind, cleanup, type(error).__name__, type(primary).__name__, result['status'],
          'extra_reads', extra_reads, 'forward_seeks', forward_seeks, 'notes', notes, 'resumed', resumed, flush=True)
    assert not extra_reads and not forward_seeks
    assert isinstance(error, InterruptedError) and isinstance(primary, (InterruptedError, ResourceCancelled))
    assert result['status'] == 'cancelled'
    assert any('Media reader position restoration also failed: OSError' in note for note in notes)
    assert any('Media conversion cleanup also failed (errno=' + str(errno.EACCES) + ')' in note
               for note in notes) is (cleanup == 'remove-error')
